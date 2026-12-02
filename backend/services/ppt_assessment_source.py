"""Read authored PPTX text/notes before conversion; never execute uploaded content."""
import base64
import hashlib
import io
from pathlib import Path
import posixpath
import re
import zipfile
from xml.etree import ElementTree as ET


def extract(source, project_id, projects_dir):
    from PIL import Image
    payload = io.BytesIO(source) if isinstance(source,bytes) else source
    result={'projectId':project_id,'pages':[],'warnings':[],'version':1}
    if not zipfile.is_zipfile(payload):
        result['warnings']=['PPT legado: serão usados textos e imagens disponibilizados pelo conversor.']
        return result
    if hasattr(payload,'seek'):payload.seek(0)
    folder=Path(projects_dir)/project_id/'assets';folder.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(payload) as archive:
        names=set(archive.namelist())
        if len(names)>10000:raise ValueError('PPTX excede o limite de entradas para leitura.')
        file_names=[n.filename for n in archive.infolist() if not n.is_dir()]
        if len(file_names)!=len(set(file_names)):raise ValueError('PPTX contém entradas duplicadas.')
        def xml(name):
            if archive.getinfo(name).file_size>2*1024*1024:raise ValueError('XML do PPTX excede o limite seguro.')
            raw=archive.read(name)
            if b'<!DOCTYPE' in raw or b'<!ENTITY' in raw:raise ValueError('XML não permitido.')
            return ET.fromstring(raw)
        def rels(name):
            rel=posixpath.join(posixpath.dirname(name),'_rels',posixpath.basename(name)+'.rels')
            if rel not in names:return {}
            result={}
            for node in xml(rel):
                if node.get('TargetMode')=='External':continue
                target=posixpath.normpath(posixpath.join(posixpath.dirname(name),node.get('Target','')))
                if target in names and not target.startswith(('../','/')):result[node.get('Id')]=target
            return result
        def text(root):
            return '\n'.join(''.join(n.text or '' for n in p.iter() if n.tag.endswith('}t'))
                for p in root.iter() if p.tag.endswith('}p')).strip()[:5000]
        presentation=xml('ppt/presentation.xml');references=rels('ppt/presentation.xml')
        ids=[next((value for key,value in node.attrib.items() if key.endswith('}id')),None)
             for node in presentation.iter() if node.tag.endswith('}sldId')]
        if not 1<=len(ids)<=500:raise ValueError('PPTX requer de 1 a 500 slides.')
        for number,rid in enumerate(ids,1):
            name=references.get(rid)
            if not name:continue
            root=xml(name);links=rels(name)
            page={'number':number,'text':text(root),'notes':'','imageUrl':''}
            note=next((path for path in links.values() if '/notesSlides/' in path and path.endswith('.xml')),None)
            if note:page['notes']=text(xml(note))[:3000]
            image_names={links.get(next((v for k,v in n.attrib.items() if k.endswith('}embed')),None))
                         for n in root.iter() if n.tag.endswith('}blip')}
            candidates=[n for n in image_names if n and re.search(r'\.(png|jpe?g|webp)$',n,re.I)
                        and archive.getinfo(n).file_size<=4*1024*1024]
            if candidates:
                image_name=max(candidates,key=lambda n:archive.getinfo(n).file_size)
                try:
                    raw=archive.read(image_name)
                    with Image.open(io.BytesIO(raw)) as picture:
                        if picture.width*picture.height>20_000_000:raise ValueError('Imagem muito grande para ilustração.')
                        picture.thumbnail((1024,768))
                        filename='ppt_context_'+hashlib.sha256(raw).hexdigest()[:20]+'.jpg'
                        path=folder/filename
                        if not path.exists():picture.convert('RGB').save(path,'JPEG',quality=82,optimize=True)
                    page['imageUrl']=f'/api/projects/{project_id}/assets/{filename}'
                except (OSError,ValueError):
                    result['warnings'].append(f'Imagem do slide {number} não usada como ilustração; original preservado.')
            result['pages'].append(page)
    return result


def persist_sync(database, source, project_id, projects_dir):
    result=extract(source,project_id,projects_dir)
    for url in {p['imageUrl'] for p in result['pages'] if p['imageUrl']}:
        filename=url.rsplit('/',1)[1];path=Path(projects_dir)/project_id/'assets'/filename
        database.project_assets.update_one({'project_id':project_id,'filename':filename},{'$set':{
            'project_id':project_id,'filename':filename,'content_type':'image/jpeg',
            'data':base64.b64encode(path.read_bytes()).decode()}},upsert=True)
    database.ppt_assessment_sources.update_one({'projectId':project_id},{'$set':result},upsert=True)
    return result


async def persist_async(database, source, project_id, projects_dir):
    import asyncio
    from services.asset_store import store_asset_async
    result=await asyncio.to_thread(extract,source,project_id,projects_dir)
    for url in {p['imageUrl'] for p in result['pages'] if p['imageUrl']}:
        filename=url.rsplit('/',1)[1];path=Path(projects_dir)/project_id/'assets'/filename
        if not await store_asset_async(database,project_id,filename,str(path)):
            raise ValueError('Não foi possível guardar a imagem de apoio do PPT.')
    await database.ppt_assessment_sources.update_one({'projectId':project_id},{'$set':result},upsert=True)
    return result


def fallback(project):
    pages=[]
    for i,slide in enumerate(project.get('course',{}).get('slides',[]),1):
        parts=[slide.get('extractedText',''),slide.get('notes','')]
        parts.extend(re.sub('<[^>]*>',' ',str(e.get('content') or '')) for e in slide.get('elements',[]) if e.get('type')=='text')
        pages.append({'number':i,'text':'\n'.join(filter(None,parts))[:8000],'notes':'','imageUrl':slide.get('backgroundImage') or ''})
    return {'projectId':project['id'],'pages':pages,'warnings':[], 'version':1}
