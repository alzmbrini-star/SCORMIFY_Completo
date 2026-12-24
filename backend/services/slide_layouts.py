"""Explicit, deterministic layout proposals. No AI, media or course writes here."""
import base64,copy,hashlib,json,re
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field
from services.astryx_compositions import COMPOSITIONS,compatibility as astryx_compatibility,styles as astryx_styles
from services.astryx_gradients import DARK_MODEL

Layout=Literal['auto','split','visual','banner','cards','cover','reading',
               'astryx-editorial','astryx-diagram','astryx-comparison','astryx-journey','astryx-example']
CATALOG=[{'id':key,'name':name,'description':description} for key,name,description in [
 ('auto','Variado automático','Alterna composições compatíveis; sem imagem usa cartões ou leitura.'),
 ('split','Texto à esquerda','Texto à esquerda e imagem à direita.'),
 ('visual','Imagem à esquerda','Imagem em destaque à esquerda; texto à direita.'),
 ('banner','Banner superior','Imagem panorâmica no topo; texto abaixo.'),
 ('cards','Cartões','Tópicos e blocos distribuídos em cartões.'),
 ('cover','Capa com imagem','Imagem ao fundo e texto em painel de leitura; pode recortar a imagem.'),
 ('reading','Leitura centralizada','Coluna de leitura central, com imagem de apoio abaixo.')]]
CATALOG += [{'id':key,'name':name,'description':description,'group':'astryx'}
            for key,(name,description) in COMPOSITIONS.items()]

class LayoutRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    layout:Layout='auto'
    slideIds:list[str]=Field(default_factory=list,max_length=500)
    previewIndex:int=Field(default=0,ge=0,le=499)
    fingerprint:str=''
    confirm:bool=Field(default=False,strict=True)

BLOCK_KEYS=('assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig','practicePause','guidedActivity')
BLOCK_HTML=re.compile(r'(?i)<(?:iframe|button|input|form|canvas|video|audio|select|textarea)\b|\son\w+\s*=|assessment-data|scenario-data|data-sim-engine|data-practice|data-slidekiln|data-pptx')

def unpack(value):
    if value.startswith('__B64__:'):
        return base64.b64decode(value[8:],validate=True).decode('utf-8'),True
    return value,False

def eligible(slide,*,allow_separate_astryx_images=False):
    if slide.get('contentType',slide.get('type','content')) not in ('content','title','cover','summary','conclusion'):
        return False,'Atividade ou recurso protegido.'
    if slide.get('annotations') or any(slide.get(k) for k in ('sourceImageOnly','didacticSourceBlocks','guidedActivity','assessmentActivity','quizQuestions','quizQuestionIds')):
        return False,'Formas, fonte original ou atividade preservada.'
    elements=slide.get('elements') or []
    if not elements:return False,'Sem conteúdo editável.'
    managed=[];text=False;images=0
    for e in elements:
        if e.get('type') not in ('html','text','image') or e.get('hyperlink') or e.get('locked') or any(e.get(k) for k in BLOCK_KEYS):return False,'Interação, elemento bloqueado ou mídia protegida.'
        if e.get('type')=='text':text=text or bool(str(e.get('content') or '').strip())
        if e.get('type')=='image':images+=1
        if e.get('type')=='html':
            try:raw,_=unpack(e.get('htmlContent') or '')
            except (ValueError,UnicodeError):return False,'HTML codificado inválido.'
            if BLOCK_HTML.search(raw):return False,'HTML interativo ou importado preservado.'
            scripts=re.findall(r'<script\b([^>]*)>([\s\S]*?)</script>',raw,re.I)
            from services.didactic_highlights import IMAGE_RESIZE_HELPER
            if any(not re.search(r'\bid=["\'](?:astryx-[\w-]+|scormify-lesson-block-motion-(?:config-)?v1|scormify-native-block-runtime|scormify-slide-layout-mount)["\']',attrs) and body.strip()!=IMAGE_RESIZE_HELPER for attrs,body in scripts):return False,'Script autoral preservado.'
            if 'data-astryx-lesson=' in raw:managed.append(e)
            else:
                if scripts or '<html' in raw.lower() or re.search(r'position\s*:\s*(?:absolute|fixed)',raw,re.I):return False,'Layout HTML complexo preservado.'
                text=text or bool(re.sub('<[^>]*>','',raw).strip())
    if managed:
        if len(elements)==len(managed)==1:
            return True,'Astryx editável; texto, imagem e nós animados preservados.'
        # Only CSS-only appearance tools may opt in. Compositions can move
        # elements, so they must keep rejecting mixed Astryx slides.
        if allow_separate_astryx_images and len(managed)==1 and len(elements)==1+images:
            return True,'Astryx editável com imagens em camadas separadas.'
        return False,'Composição mista preservada.'
    if not text:return False,'Imagem sem texto editável; não reconstrói PPT/Gamma.'
    if len(elements)>16 or images>1:return False,'Composição complexa preservada; use o Editor manual.'
    return True,'Texto/HTML estático e imagem editáveis; preserva os elementos.'

def resolved(layout,slide,index):
    if layout!='auto':return layout
    image=any(e.get('type')=='image' or e.get('type')=='html' and '<img ' in unpack(e.get('htmlContent') or '')[0] for e in slide.get('elements',[]))
    return ('split','visual','banner','reading')[index%4] if image else ('cards','reading')[index%2]

def layout_css(layout):
    # Later stylesheet; no node replacement, timing, font or color rewrites.
    if layout in COMPOSITIONS:
        return '.ax-page.ax-viewport{max-width:none!important}'+astryx_styles(layout)
    base='.ax-page.ax-viewport{max-width:none!important}.ax-viewport>.ax-grid{gap:24px!important;position:relative;isolation:isolate}.ax-viewport-text,.ax-reading{min-width:0!important}.ax-reading{overflow:auto!important}'
    if layout=='split':base+='.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1.15fr) minmax(0,1fr)!important;grid-template-rows:minmax(0,1fr)!important}.ax-viewport-text{order:0}.ax-viewport>.ax-grid>.astryx-card{order:1}'
    elif layout=='visual':base+='.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1.25fr) minmax(0,1fr)!important;grid-template-rows:minmax(0,1fr)!important}.ax-viewport-text{order:1}.ax-viewport>.ax-grid>.astryx-card{order:0}'
    elif layout in ('banner','reading'):
        base+='.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1fr)!important;grid-template-rows:minmax(0,.8fr) minmax(0,1fr)!important}.ax-viewport-text{order:1}.ax-viewport>.ax-grid>.astryx-card{order:0}' if layout=='banner' else '.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1fr)!important;grid-template-rows:minmax(0,1fr) minmax(0,.8fr)!important;max-width:1440px;width:100%;margin-inline:auto}.ax-viewport-text{order:0}.ax-viewport>.ax-grid>.astryx-card{order:1}'
    elif layout=='cards':base+='.ax-viewport>.ax-grid{grid-template-columns:minmax(0,1.6fr) minmax(0,1fr)!important}.ax-reading>.ax-copy{margin-bottom:16px}.ax-reading .ax-copy>ul,.ax-reading .ax-copy>ol{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;list-style-position:inside;padding:0}.ax-reading .ax-copy>ul>li,.ax-reading .ax-copy>ol>li{padding:16px!important;border:1px solid var(--ax-border,#94a3b8);border-radius:12px;background:var(--ax-surface,#ffffff18);margin:0!important;min-width:0}'
    elif layout=='cover':base+='.ax-viewport>.ax-grid{display:block!important}.ax-viewport>.ax-grid>.astryx-card{position:absolute!important;inset:0;z-index:0}.ax-viewport-text{position:relative;z-index:1;width:58%;height:100%;padding:20px;box-sizing:border-box;border-radius:16px;background:var(--ax-appearance-bg,#f4f7fc);box-shadow:0 0 24px #0002}.ax-viewport>.ax-grid>.astryx-card .ax-picture{width:100%!important;height:100%!important}.ax-viewport>.ax-grid>.astryx-card .ax-picture img{object-fit:cover!important}'
    if layout=='reading':base+='.ax-viewport>.ax-viewport-text{max-width:1120px;width:100%;margin-inline:auto}'
    base+='@media(max-width:700px){.ax-viewport>.ax-grid{display:grid!important;grid-template-columns:minmax(0,1fr)!important;grid-template-rows:minmax(0,1fr) minmax(0,.4fr)!important;gap:12px!important}.ax-viewport-text{order:0;width:100%;padding:0}.ax-viewport>.ax-grid>.astryx-card{order:1;position:static!important}.ax-reading .ax-copy>ul,.ax-reading .ax-copy>ol{grid-template-columns:minmax(0,1fr)}}'
    if layout in ('banner','reading'):
        rows='minmax(0,.8fr) minmax(0,1fr)' if layout=='banner' else 'minmax(0,1fr) minmax(0,.8fr)'
        base+='@media(max-width:700px){.ax-viewport>.ax-grid{grid-template-rows:'+rows+'!important}.ax-viewport-text{order:'+('1' if layout=='banner' else '0')+'}.ax-viewport>.ax-grid>.astryx-card{order:'+('0' if layout=='banner' else '1')+'}}'
    return base

def document_layout(raw,layout):
    document,encoded=unpack(raw)
    document=re.sub(r'<style id="scormify-slide-layout-v1">[\s\S]*?</style>','',document,flags=re.I)
    snippet='<style id="scormify-slide-layout-v1">'+layout_css(layout)+'</style>'
    # Existing viewport script injects its CSS at runtime: append our style on
    # DOM ready after its mount, without moving any author/animation nodes.
    document=re.sub(r'<script id="scormify-slide-layout-mount">[\s\S]*?</script>','',document,flags=re.I)
    mount='<script id="scormify-slide-layout-mount">(function(){function m(){var s=document.getElementById("scormify-slide-layout-v1");if(s)document.head.appendChild(s);}if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",m);else m();})();</script>'
    document=document.replace('</body>',snippet+mount+'</body>') if '</body>' in document else document+snippet+mount
    return '__B64__:'+base64.b64encode(document.encode()).decode() if encoded else document

def transform(slide,layout,index=0):
    ok,reason=eligible(slide)
    if not ok:return copy.deepcopy(slide),False,reason
    if layout in COMPOSITIONS:
        elements=slide['elements']
        raw=unpack(elements[0].get('htmlContent') or '')[0] if len(elements)==1 and elements[0].get('type')=='html' else ''
        ok,reason=astryx_compatibility(raw,layout)
        if not ok:return copy.deepcopy(slide),False,reason
    target=copy.deepcopy(slide);choice=resolved(layout,slide,index)
    if any(e.get('type')=='html' and 'data-astryx-lesson=' in unpack(e.get('htmlContent') or '')[0] for e in target['elements']):
        for e in target['elements']:e['htmlContent']=document_layout(e['htmlContent'],choice)
    else:
        width=target.get('width') or 1920;height=target.get('height') or 820
        texts=[e for e in target['elements'] if e['type']!='image'];images=[e for e in target['elements'] if e['type']=='image']
        header=[e for e in texts if (e.get('y') or 0)<height*.16 and 0<(e.get('height') or height)<height*.14]
        texts=[e for e in texts if e not in header] or texts
        left,top,tw,th=.06,.07,.88,.86
        if images:
            tx,ty,tw,th=.06,.08,.45,.84;ix,iy,iw,ih=.55,.08,.39,.84
            if choice=='visual':tx,tw,ix,iw=.57,.37,.06,.47
            elif choice=='banner':tx,ty,tw,th=.06,.51,.88,.43;ix,iy,iw,ih=.06,.05,.88,.41
            elif choice=='reading':tx,ty,tw,th=.12,.05,.76,.45;ix,iy,iw,ih=.12,.55,.76,.39
            elif choice=='cover':tx,ty,tw,th=.08,.12,.52,.76;ix,iy,iw,ih=0,0,1,1
            else:pass
            image=images[0];image.update(x=ix*width,y=iy*height,width=iw*width,height=ih*height)
            if choice=='cover':
                image['zIndex']=0
                for e in texts:e['zIndex']=max(1,e.get('zIndex') or 0)
            left,top=tx,ty
        columns=2 if choice=='cards' and len(texts)>1 else 1
        rows=(len(texts)+columns-1)//columns;gap=.02
        for n,e in enumerate(texts):
            cellw=(tw-gap*(columns-1))/columns;cellh=(th-gap*(rows-1))/rows
            e.update(x=(left+(n%columns)*(cellw+gap))*width,y=(top+(n//columns)*(cellh+gap))*height,width=cellw*width,height=cellh*height)
    target['presentationLayout']={'version':1,'requested':layout,'resolved':choice}
    return target,True,reason

def token(project,layout,ids):
    value={'course':project.get('course'),'updatedAt':project.get('updatedAt'),'layout':layout,'ids':ids}
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()

def plan(project,layout,ids):
    source=(project.get('course') or {}).get('slides') or []
    if len(ids)!=len(set(ids)) or set(ids)-{s.get('id') for s in source}:raise ValueError('Seleção de slides inválida.')
    changes={};rows=[];previews=[]
    for i,s in enumerate(source):
        if ids and s.get('id') not in ids:continue
        transformed,ok,reason=transform(s,layout,i)
        rows.append({'id':s.get('id'),'slide':i+1,'title':s.get('title','Slide'),'eligible':ok,'reason':reason,'resolved':transformed.get('presentationLayout',{}).get('resolved')})
        if ok:
            changes[f'course.slides.{i}']=transformed;previews.append(transformed)
    return changes,rows,previews

def preview_media(slide,backend_url):
    """Resolve saved API media before JSON embedding; never fetch or mutate source."""
    from urllib.parse import urlsplit
    base=backend_url.rstrip('/')
    origin=urlsplit(base)
    if origin.scheme not in ('http','https') or not origin.netloc:return copy.deepcopy(slide)
    def resolve(value):
        if isinstance(value,dict):return {k:resolve(v) for k,v in value.items()}
        if isinstance(value,list):return [resolve(v) for v in value]
        if not isinstance(value,str):return value
        if value.startswith('__B64__:'):
            raw,encoded=unpack(value)
            return '__B64__:'+base64.b64encode(resolve(raw).encode()).decode()
        if re.match(r'^/api/(?:projects/|assets/)',value):return base+value
        # Raw HTML attributes, srcset candidates and CSS url() references. External
        # URLs/data URIs and all scripts/animation markup otherwise remain intact.
        return re.sub(r'([\"\'(\s])(/api/(?:projects/|assets/))',lambda m:m[1]+base+m[2],value)
    return resolve(slide)

def render_layout_preview(slide,title,backend_url):
    from services.html_exporter import generate_html_template
    selected=preview_media(slide,backend_url)
    selected['order']=0
    return generate_html_template(title,{'slides':[selected]},selected.get('width') or 1920,selected.get('height') or 820,enable_vlibras=False)


def preview(project,data,backend_url=''):
    changes,rows,slides=plan(project,data.layout,data.slideIds)
    document=render_layout_preview(slides[min(data.previewIndex,len(slides)-1)],'Prévia do layout',backend_url) if slides else ''
    return {'rows':rows,'eligible':len(slides),'fingerprint':token(project,data.layout,data.slideIds),'html':document,'previewIndex':min(data.previewIndex,max(0,len(slides)-1)),'catalog':CATALOG}

def storyboard_project(storyboard,config):
    from services.ai_agent import DESIGN_TEMPLATES,_build_content_slide,_build_title_slide,_build_summary_slide
    from services.astryx_agent import TEMPLATE
    template=next((t for t in DESIGN_TEMPLATES if t['id']==config.get('designTemplateId')),DESIGN_TEMPLATES[0])
    if config.get('designTemplateId')=='astryx':template=TEMPLATE
    palette={**template['palette'],'designTemplateId':template['id'],'astryxDesign':template['id']=='astryx','astryxAppearance':config.get('astryxAppearance'), 'fontHeading':template['fonts']['heading'],'fontBody':template['fonts']['body']}
    slides=[]
    for i,s in enumerate(storyboard.get('slides') or []):
        s=copy.deepcopy(s)
        kind=s.get('type','content');elements=[]
        if kind in ('title','cover'):elements=_build_title_slide(s,palette,s.get('title','Prévia'),[],None)
        elif kind in ('summary','conclusion'):elements=_build_summary_slide(s,palette,s.get('moduleName',''))
        elif kind=='content' and not any(s.get(k) for k in ('sourceImageOnly','didacticSourceBlocks','guidedActivity')):
            # A local placeholder, not generated media or a proposed client image.
            svg='<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540"><rect width="960" height="540" fill="#e2e8f0"/><text x="480" y="270" text-anchor="middle" fill="#334155" font-size="30">Espaço de imagem · prévia da composição</text></svg>'
            image='data:image/svg+xml;base64,'+base64.b64encode(svg.encode()).decode() if (s.get('imageKeyword') or s.get('imagePrompt') or s.get('imageDescription')) else None
            elements=_build_content_slide(s,palette,s.get('moduleName',''),image)
        slides.append({**copy.deepcopy(s),'id':str(i),'contentType':kind,'width':1920,'height':820,'elements':elements})
    return {'course':{'slides':slides}}

def agent_token(session):
    return hashlib.sha256(json.dumps({'storyboard':session.get('storyboard'),'config':session.get('config')},sort_keys=True,default=str).encode()).hexdigest()

def check_agent_approval(session):
    config=session.get('config') or {}
    options=config.get('slideLayouts') or config.get('astryxLayoutGradients') or {}
    if options and (session.get('slideLayoutApproval') or {}).get('revision')!=agent_token(session):raise ValueError('O Storyboard ou a configuração mudou. Revise e confirme os layouts novamente antes de gerar.')

def apply_agent_gradient(slide,gradient,intensity='soft',model=DARK_MODEL):
    from services.astryx_gradients import PALETTES,decorate
    if gradient not in PALETTES or not eligible(slide)[0]:return slide
    elements=slide.get('elements') or []
    if len(elements)!=1 or elements[0].get('type')!='html':return slide
    raw,encoded=unpack(elements[0].get('htmlContent') or '')
    if 'data-astryx-lesson=' not in raw:return slide
    target=copy.deepcopy(slide)
    html=decorate(raw,gradient,intensity,slide.get('presentationLayout',{}).get('resolved'),model)
    target['elements'][0]['htmlContent']='__B64__:'+base64.b64encode(html.encode()).decode() if encoded else html
    return target


def apply_agent(slides,indices,options,gradients=None,intensities=None,gradient_model=DARK_MODEL):
    result=[]
    for slide in slides:
        index=indices.get(slide.get('id'))
        selected=options.get(str(index))
        revised=transform(slide,selected,index if isinstance(index,int) else 0)[0] if selected else slide
        gradient=(gradients or {}).get(str(index))
        intensity=(intensities or {}).get(str(index),'soft')
        result.append(apply_agent_gradient(revised,gradient,intensity,gradient_model) if gradient else revised)
    return result
