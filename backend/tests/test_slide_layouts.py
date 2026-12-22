import ast,asyncio,base64,copy,json,hashlib
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi import HTTPException,Request
from services.slide_layouts import LayoutRequest,CATALOG,eligible,transform,plan,preview,token,agent_token,check_agent_approval,apply_agent,storyboard_project
from services.astryx_compositions import COMPOSITIONS

LEGACY_LAYOUTS=[option['id'] for option in CATALOG if option['id'] not in COMPOSITIONS]
STEPS='<ol><li>Descreva o fato</li><li>Explique o impacto</li><li>Proponha um combinado</li></ol>'
PAIR='<blockquote>Você é desorganizado.</blockquote><blockquote>O relatório chegou duas horas depois.</blockquote>'
CASES=[
    ('astryx-editorial','<p>O que de fato aconteceu?</p>','Georgia'),
    ('astryx-diagram',STEPS,'li:nth-child(3):last-child'),
    ('astryx-comparison',PAIR,'blockquote:first-child+blockquote:last-child'),
]


def astryx(body, slide_id='s', image=None):
    from services.astryx_agent import build_elements,TEMPLATE
    source={'title':'Feedback sem julgamento','type':'content','elements':[{'type':'text','content':body}]}
    return {'id':slide_id,'title':source['title'],'contentType':'content','width':1920,'height':820,
            'audio':[{'id':'n','src':'assets/narracao.mp3'}],
            'elements':build_elements(source,TEMPLATE['palette'],image_url=image)}

def native():
    return {'id':'s','title':'Conceito','contentType':'content','width':1920,'height':820,'duration':12,'audio':[{'id':'a','src':'keep.mp3'}],
     'elements':[{'id':'t','type':'text','content':'Conteúdo original','style':{'fontSize':32,'color':'#123456'},'animations':[{'effect':'fade','duration':1.2}],'timelineMotion':{'enabled':True,'entrance':'left'},'startTime':1,'endTime':10,'x':20,'y':30,'width':600,'height':500},
      {'id':'i','type':'image','src':'assets/keep.png','alt':'Imagem original','rotation':8,'animations':[{'effect':'zoom'}],'x':700,'y':20,'width':600,'height':500}]}

@pytest.mark.parametrize('layout',LEGACY_LAYOUTS)
def test_native_layout_preserves_every_non_geometry_field(layout):
    source=native();before=copy.deepcopy(source);fixed,ok,_=transform(source,layout)
    assert ok and source==before
    assert {k:v for k,v in fixed.items() if k not in ('elements','presentationLayout')}=={k:v for k,v in before.items() if k!='elements'}
    for a,b in zip(fixed['elements'],before['elements']):
        assert {k:v for k,v in a.items() if k not in ('x','y','width','height','zIndex')}=={k:v for k,v in b.items() if k not in ('x','y','width','height','zIndex')}
        assert a['width']>0 and a['height']>0
    assert transform(source,layout)[0]==fixed

@pytest.mark.parametrize('patch',[{'contentType':'quiz'},{'annotations':[{'type':'circle'}]},{'sourceImageOnly':True},{'didacticSourceBlocks':[{'original':True}]}])
def test_protected_slides_are_untouched(patch):
    source={**native(),**patch};fixed,ok,_=transform(source,'cover');assert not ok and fixed==source

@pytest.mark.parametrize('element',[{'id':'q','type':'quiz','quizConfig':{'fontSize':24}}, {'id':'v','type':'video'},
 {'id':'a','type':'html','htmlContent':'<script id="assessment-data">{}</script>'},
 {'id':'p','type':'html','htmlContent':'<button>Responder</button>'},
 {'id':'j','type':'html','htmlContent':'<p>Texto</p><script>custom()</script>'},
 {'id':'s','type':'html','htmlContent':'<p onclick="keep()">Texto</p>'},
 {'id':'ppt','type':'image','src':'original.png'}])
def test_activities_authored_scripts_and_image_only_are_preserved(element):
    source={**native(),'elements':[element]};fixed,ok,_=transform(source,'cards');assert not ok and fixed==source

@pytest.mark.parametrize('encoded',[False,True])
@pytest.mark.parametrize('layout',LEGACY_LAYOUTS)
def test_astryx_keeps_scripts_images_markup_and_supports_reapplying(layout,encoded):
    from services.astryx_agent import build_elements,TEMPLATE
    source={'id':'ax','elements':build_elements({'title':'Conceito','type':'content','elements':[{'type':'text','content':'<p>Explicação</p><ul><li>Passo 1</li><li>Passo 2</li></ul>'}]},TEMPLATE['palette'],image_url='https://example.com/keep.png')}
    raw=source['elements'][0]['htmlContent']
    if encoded:source['elements'][0]['htmlContent']='__B64__:'+base64.b64encode(raw.encode()).decode()
    before=copy.deepcopy(source);fixed,ok,reason=transform(source,layout);assert ok,reason
    assert source==before
    result=fixed['elements'][0]['htmlContent'];result=base64.b64decode(result[8:]).decode() if encoded else result
    assert 'https://example.com/keep.png' in result and '<p>Explicação</p>' in result
    assert 'astryx-viewport-v2' in result and 'scormify-slide-layout-v1' in result
    reapplied,ok,_=transform(fixed,layout);assert ok and reapplied==fixed


@pytest.mark.parametrize('layout,body,signature',CASES)
def test_astryx_composition_changes_only_styles_and_preserves_images_audio(layout,body,signature):
    source=astryx(body,image='/api/projects/p/assets/original.png')
    before=copy.deepcopy(source)
    raw=source['elements'][0]['htmlContent']
    fixed,ok,reason=transform(source,layout)
    assert ok,reason
    doc=fixed['elements'][0]['htmlContent']
    assert body in doc and 'original.png' in doc
    assert signature in doc and doc.count('id="scormify-slide-layout-v1"')==1
    import re
    restored=re.sub(r'<(?:style|script) id="scormify-slide-layout-[^"]+">[\s\S]*?</(?:style|script)>','',doc)
    assert restored==raw and source==before
    assert fixed['audio']==source['audio'] and fixed['elements'][0]['id']==source['elements'][0]['id']
    assert transform(fixed,layout)[0]==fixed
    assert transform(fixed,'reading')[0]['elements'][0]['htmlContent'].count('id="scormify-slide-layout-v1"')==1


@pytest.mark.parametrize('layout,body',[
    ('astryx-diagram','<ul><li>A</li><li>B</li><li>C</li></ul>'),
    ('astryx-diagram','<ol><li>A</li><li></li><li>C</li></ol>'),
    ('astryx-comparison',STEPS),
    ('astryx-comparison','<p>Frases corridas, sem dois blocos a comparar.</p>'),
])
def test_astryx_structures_are_not_invented_and_legacy_slides_are_not_converted(layout,body):
    for source in (astryx(body),native(),{**astryx(STEPS),'contentType':'quiz'}):
        result,ok,reason=transform(source,layout)
        assert not ok and result==source and reason


def test_agent_and_editor_preview_same_composition_and_skip_incompatible():
    storyboard={'slides':[{'title':'Passos','type':'content','elements':[{'type':'text','content':STEPS}]},
                          {'title':'Quiz','type':'quiz'}]}
    saved=storyboard_project(storyboard,{'designTemplateId':'astryx'})
    before=copy.deepcopy(saved)
    result=preview(saved,LayoutRequest(layout='astryx-diagram'))
    assert saved==before and result['eligible']==1 and result['html']
    assert [row['eligible'] for row in result['rows']]==[True,False]
    result=apply_agent(saved['course']['slides'],{'0':0,'1':1},{'0':'astryx-diagram','1':'astryx-diagram'})
    assert result[0]['presentationLayout']['resolved']=='astryx-diagram'
    assert result[1]==saved['course']['slides'][1]
    non_astryx=storyboard_project(storyboard,{})
    assert not preview(non_astryx,LayoutRequest(layout='astryx-diagram'))['eligible']


@pytest.mark.asyncio
async def test_three_compositions_survive_new_html_and_scorm_exports(tmp_path):
    import re,zipfile
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    from services.slide_layouts import unpack
    slides=[]
    for i,(layout,body,_) in enumerate(CASES):
        lesson=astryx(body,str(i))
        lesson.update(order=i,audio=[])
        slides.append(transform(lesson,layout)[0])
    project={'id':'local-layout-fixture','name':'Feedback','enableVlibras':False,'course':{'slides':slides}}
    assets=tmp_path/project['id']/'assets'
    assets.mkdir(parents=True)
    original=copy.deepcopy(project)
    html=await generate_standalone_html(project,str(assets))
    html_docs=[base64.b64decode(value).decode() for value in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',html)]
    archive=export_scorm_package(Project(**project),str(tmp_path),str(tmp_path))
    with zipfile.ZipFile(archive) as zip_file:
        scorm=json.loads(zip_file.read('course.json'))
        scorm_docs=[unpack(s['elements'][0]['htmlContent'])[0] for s in scorm['slides']]
    for layout,body,signature in CASES:
        for docs in (html_docs,scorm_docs):
            assert any(body in document and signature in document and 'scormify-slide-layout-v1' in document for document in docs),layout
    assert project==original


def test_tutor_finds_the_three_compositions_and_explains_safe_usage():
    from services.creator_guide import search_topics,topics_for
    topics=topics_for({'role':'super_admin','permissions':{'agent':True}})
    found=search_topics('Como usar capa editorial, explicação com diagrama e comparação em cartões do Astryx?',topics)
    guide=next(topic for topic in found if topic['id']=='slide-layouts')
    steps=' '.join(guide['steps'])
    for text in ('Capa editorial','Explicação com diagrama','Comparação em cartões','versão já salva','sem confirmação','não consome créditos'):
        assert text in steps

def test_scope_and_revision_protect_unselected_slides_and_changed_options():
    a=native();b={**native(),'id':'other'};project={'id':'p','updatedAt':'v1','course':{'slides':[a,b]}}
    before=copy.deepcopy(project);changes,rows,_=plan(project,'visual',['s'])
    assert list(changes)==['course.slides.0'] and len(rows)==1 and project==before
    assert token(project,'visual',['s'])!=token(project,'split',['s'])
    assert token(project,'visual',['s'])!=token(project,'visual',[])
    with pytest.raises(ValueError):plan(project,'visual',['missing'])
    with pytest.raises(ValueError):plan(project,'visual',['s','s'])

def test_agent_review_is_pure_and_approval_is_invalidated_on_edits():
    storyboard={'slides':[{'title':'Conceito','type':'content','elements':[{'type':'text','content':'<p>Texto original</p>'}]},{'title':'Quiz','type':'quiz'}]}
    before=copy.deepcopy(storyboard);project=storyboard_project(storyboard,{'designTemplateId':'astryx'})
    assert storyboard==before and eligible(project['course']['slides'][0])[0]
    assert not eligible(project['course']['slides'][1])[0]
    session={'storyboard':storyboard,'config':{'slideLayouts':{'0':'split'}}}
    with pytest.raises(ValueError):check_agent_approval(session)
    session['slideLayoutApproval']={'revision':agent_token(session)};check_agent_approval(session)
    session['storyboard']['slides'][0]['title']='Changed'
    with pytest.raises(ValueError):check_agent_approval(session)
    protected={'id':'q','contentType':'quiz','elements':[{'type':'quiz'}]}
    result=apply_agent([native(),protected],{'s':0,'q':1},{'0':'visual','1':'cover'})
    assert result[0]['presentationLayout']['resolved']=='visual' and result[1]==protected

def handlers(db):
    source=Path(__file__).resolve().parents[1]/'routes/projects_crud.py'
    tree=ast.parse(source.read_text(encoding='utf-8'))
    nodes=[n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name in ('slide_layout_preview','slide_layout_apply')]
    for n in nodes:n.decorator_list=[];n.args.defaults=[ast.Constant(None)]*(2 if n.name=='slide_layout_preview' else 1)
    async def authorized(pid,user):
        if user.get('denied'):raise HTTPException(403,'Denied')
        return db.project
    def role(user):
        if user.get('viewer'):raise HTTPException(403,'Viewer')
    ns={'db':db,'LayoutRequest':LayoutRequest,'Request':Request,'HTTPException':HTTPException,'_astryx_editor':role,'load_authorized_project':authorized,'now_utc':lambda:datetime.now(timezone.utc)}
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),str(source),'exec'),ns)
    return ns

class DB:
    def __init__(self):self.project={'id':'p','updatedAt':'v1','course':{'slides':[native()]}};self.projects=self;self.writes=[]
    async def find_one(self,*args):return copy.deepcopy(self.project)
    async def update_one(self,guard,patch):
        match=guard['course']==self.project['course'] and guard.get('updatedAt')==self.project['updatedAt']
        if match:self.writes.append(patch)
        return SimpleNamespace(matched_count=int(match))

def test_editor_requires_preview_confirm_and_cas_without_paid_calls(monkeypatch):
    db=DB();api=handlers(db);backups=[]
    async def backup(*args):backups.append(args);return 'backup'
    monkeypatch.setattr('services.layout_recovery.backup_layout_source',backup)
    async def run():
        data=LayoutRequest(layout='visual',slideIds=['s'])
        result=await api['slide_layout_preview']('p',data,{})
        assert result['eligible']==1 and not db.writes and not backups
        with pytest.raises(HTTPException):await api['slide_layout_apply']('p',data,{})
        data.confirm=True;data.fingerprint=result['fingerprint']
        assert (await api['slide_layout_apply']('p',data,{}))['changed']==1
        assert len(db.writes)==len(backups)==1
        data.layout='cards'
        with pytest.raises(HTTPException):await api['slide_layout_apply']('p',data,{})
        for user in ({'viewer':True},{'denied':True}):
            with pytest.raises(HTTPException):await api['slide_layout_preview']('p',data,user)
    asyncio.run(run())

def test_generation_checks_layout_approval_before_budget_claim():
    source=(Path(__file__).resolve().parents[1]/'routes/agent.py').read_text(encoding='utf-8')
    start=source.index('replace_project_id = s.get("projectId")')
    assert source.index('check_agent_approval(s)',start)<source.index("claim = {'id': session_id",start)
    assert 'check_agent_approval(_s)' in source

def test_managed_motion_config_and_exact_legacy_image_helper_remain_eligible():
    from services.astryx_agent import build_elements,TEMPLATE
    from services.didactic_highlights import IMAGE_RESIZE_HELPER
    elements=build_elements({'type':'content','title':'Conceito','elements':[{'type':'text','content':'<p>Original</p>'}]},TEMPLATE['palette'])
    helper='<script>'+IMAGE_RESIZE_HELPER+'</script>'
    config='<script id="scormify-lesson-block-motion-config-v1" type="application/json">{"duration":1.2}</script>'
    runtime='<script id="scormify-lesson-block-motion-v1">/* managed fixture */</script>'
    elements[0]['htmlContent']=elements[0]['htmlContent'].replace('</body>',helper+config+runtime+'</body>')
    source={'id':'s','elements':elements};fixed,ok,reason=transform(source,'reading')
    assert ok,reason
    for part in (helper,config,runtime):assert part in fixed['elements'][0]['htmlContent']
    # A look-alike anonymous author script is not whitelisted.
    source['elements'][0]['htmlContent']=source['elements'][0]['htmlContent'].replace(IMAGE_RESIZE_HELPER,IMAGE_RESIZE_HELPER+'custom();')
    assert not eligible(source)[0]

def test_cas_conflict_during_backup_does_not_write_course(monkeypatch):
    db=DB();api=handlers(db)
    async def backup(*args):db.project['updatedAt']='other author';return 'backup'
    monkeypatch.setattr('services.layout_recovery.backup_layout_source',backup)
    data=LayoutRequest(layout='cards',confirm=True,fingerprint=token(db.project,'cards',[]))
    with pytest.raises(HTTPException) as error:asyncio.run(api['slide_layout_apply']('p',data,{}))
    assert error.value.status_code==409 and not db.writes
