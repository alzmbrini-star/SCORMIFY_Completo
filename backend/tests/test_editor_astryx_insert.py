import ast
import base64
import copy
import json
import re
import zipfile
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException, Request
from pydantic import ValidationError

from services.editor_astryx_insert import CARD_MODELS, AstryxInsertRequest, build_slide, insert, preview
from services.slide_layouts import eligible, unpack


def project():
    return {'id':'p-local', 'name':'Curso local', 'companyId':'company-a', 'updatedAt':'r1', 'enableVlibras':False,
            'course':{'metadata':{'astryxAppearance':{'theme':'midnight'}},'slides':[
                {'id':'evaluation','title':'Avaliação','order':0,'width':1600,'height':900,
                 'contentType':'quiz','elements':[{'id':'q','type':'quiz','quizConfig':{'original':'Pergunta existente'}}]},
                {'id':'lesson','title':'Lição preservada','order':1,'width':1600,'height':900,'duration':8,
                 'elements':[{'id':'t','type':'text','content':'Conteúdo existente','animations':[{'type':'entrance','effect':'fade'}]}]},
            ]}}


def request(template='explanation', **patch):
    payload = {'requestId': uuid4(), 'template': template, 'title': 'Feedback claro', 'topic': 'Comunicação',
               'body': 'Pratique com fatos.\nExplique o impacto.', 'stepOne': 'Observe', 'stepTwo': 'Pergunte',
               'stepThree': 'Combine', 'leftTitle': 'Observação', 'leftText': 'Cite o ocorrido.',
               'rightTitle': 'Julgamento', 'rightText': 'Evite atribuir uma intenção.'}
    return AstryxInsertRequest(**{**payload, **patch})


NEW_MODELS = [
    ('timeline', {'milestones':[{'label':'Semana 1','text':'Observe o contexto.'},
                                 {'label':'Semana 2','text':'Converse com a equipe.'}]}, '<strong>Semana 2</strong>'),
    ('case', {'caseSituation':'Uma mensagem ficou sem resposta.', 'caseAction':'Pergunte pelo contexto.',
              'caseLearning':'Separar fatos de suposições.'}, '<h3>Como agir</h3>'),
    ('checklist', {'points':['Observe o fato.', 'Escute a outra pessoa.']}, '<ul><li>Observe o fato.</li>'),
    ('summary', {'keyMessage':'Antes de concluir, ouça.', 'points':['Separe fatos de suposições.', 'Combine o próximo passo.']},
     '<blockquote>Antes de concluir, ouça.</blockquote>'),
]


@pytest.mark.parametrize('model,composition,marker',[
    ('cover','astryx-editorial','<h1>Feedback claro</h1>'),
    ('explanation',None,'<p>Pratique com fatos.</p><p>Explique o impacto.</p>'),
    ('steps','astryx-diagram','<ol><li>Observe</li><li>Pergunte</li><li>Combine</li></ol>'),
    ('comparison','astryx-comparison','<blockquote><strong>Observação</strong>'),
])
def test_four_models_safe_layout_matches_preview(model, composition, marker):
    p = project()
    saved = copy.deepcopy(p)
    data = request(model)
    slide = build_slide(p,data)
    result = preview(p,data,'')
    e = slide['elements'][0]
    assert p == saved and slide['title']=='Feedback claro' and result['position']==3
    assert slide['width']==e['width']==1600 and slide['height']==e['height']==900
    assert marker in e['htmlContent'] and e['astryxAppearance']['theme']=='midnight'
    assert (slide.get('presentationLayout') or {}).get('resolved')==composition
    assert eligible(slide)[0] and e['astryxDesign'] and not slide['audio']
    docs = [base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',result['html'])]
    assert e['htmlContent'] in docs


def test_template_validation_and_plain_text_never_inject_html():
    safe = request(title='<img src=x onerror=oops()>', body='A < B e <script>run()</script>', theme='dark')
    raw = build_slide(project(),safe)['elements'][0]['htmlContent']
    assert '&lt;script&gt;run()&lt;/script&gt;' in raw and '&lt;img src=x onerror=oops()&gt;' in raw
    assert '<script>run()' not in raw and '<img src=x onerror=' not in raw
    assert 'data-theme="dark"' in raw
    for model, patch in (('cover',{'body':'  '}),('comparison',{'rightTitle':''}),('steps',{'stepTwo':''}),('explanation',{'title':' '})):
        with pytest.raises(ValidationError):
            request(model,**patch)
    with pytest.raises(ValidationError):
        request(html='<p>HTML não é aceito</p>')


@pytest.mark.parametrize('model,fields,marker', NEW_MODELS)
def test_new_models_keep_their_contents_and_appearance_in_preview(model, fields, marker):
    p = project()
    before = copy.deepcopy(p)
    data = request(model, **fields)
    slide = build_slide(p, data)
    raw = slide['elements'][0]['htmlContent']
    assert f'data-astryx-insert-template="{model}"' in raw and marker in raw
    version = 'v2' if model in CARD_MODELS else 'v1'
    assert f'id="astryx-insert-model-{version}"' in raw and eligible(slide)[0]
    assert ('data-astryx-card-model="v2"' in raw) == (model in CARD_MODELS)
    assert slide['contentType'] == 'content' and slide['elements'][0]['astryxAppearance']['theme'] == 'midnight'
    assert re.search(r'<script id="astryx-appearance-data"[^>]*>\{[^<]*"theme": "midnight"', raw)
    assert '<input ' not in raw and '<button ' not in raw
    proposed = preview(p, data, '')
    docs = [base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)', proposed['html'])]
    assert raw in docs and proposed['position'] == 3 and p == before


@pytest.mark.parametrize('model,fields', [
    ('timeline', {'milestones':[{'label':'Um','text':'Um único marco'}]}),
    ('timeline', {'milestones':[{'label':'  ','text':'Sem rótulo'}]*2}),
    ('timeline', {'milestones':[{'label':'Março','text':'Válido'}]*7}),
    ('case', {'caseSituation':'Uma situação','caseAction':' ','caseLearning':'Um aprendizado'}),
    ('checklist', {'points':['Um item', ' ']}),
    ('checklist', {'points':['Válido']*9}),
    ('summary', {'points':['Válido']*6}),
    ('summary', {'points':['a'*241,'Segundo']}),
])
def test_new_model_validation(model, fields):
    with pytest.raises(ValidationError):
        request(model, **fields)


def test_new_model_treats_markup_as_plain_text():
    raw = build_slide(project(), request('checklist', points=['<img src=x onerror=oops()>', '<script>run()</script>']))['elements'][0]['htmlContent']
    assert '&lt;img src=x onerror=oops()&gt;' in raw and '&lt;script&gt;run()&lt;/script&gt;' in raw
    assert '<img src=x onerror=' not in raw and '<script>run()' not in raw


def test_original_signatures_stay_compatible():
    from services.editor_astryx_insert import _content_signature, _signature
    data = request('comparison')
    old = data.model_dump(mode='json', exclude={'fingerprint','confirm','milestones','caseSituation','caseAction',
                                              'caseLearning','points','keyMessage'})
    assert _content_signature(data) == _signature(old)


@pytest.mark.parametrize('theme', ['light', 'dark', 'midnight'])
def test_revised_template_styles_keep_theme_and_author_milestone_labels(theme):
    data = request('timeline', theme=theme, milestones=[
        {'label':'01 · Antes','text':'Planeje a sequência.'},
        {'label':'02 · Depois','text':'Revise no Editor.'},
    ])
    element = build_slide(project(), data)['elements'][0]
    raw = element['htmlContent']
    assert element['astryxAppearance']['theme'] == theme
    marker = re.search(r'<style id="astryx-insert-model-v2">([\s\S]+?)</style>', raw)[1]
    assert 'var(--ax-surface)' in marker and 'var(--ax-appearance-bg)' in marker
    assert 'max-width: none !important' in marker and 'min(3.8vw, 9vh)' in marker
    assert 'min-width: 0' in marker and '@media (max-width: 720px)' in marker
    assert '<ol><li><strong>01 · Antes</strong><p>Planeje a sequência.</p></li>' in raw
    assert raw.count('01 · Antes') == raw.count('02 · Depois') == 1


@pytest.mark.parametrize('theme', ['light', 'dark', 'midnight'])
def test_case_study_inherits_appearance_and_highlights_situation_without_rewriting_copy(theme):
    data = request('case', theme=theme, caseSituation='Contexto < original',
                   caseAction='Ação do autor', caseLearning='Aprendizado do autor')
    element = build_slide(project(), data)['elements'][0]
    raw = element['htmlContent']
    assert element['astryxAppearance']['theme'] == theme
    assert '<div><h3>Situação</h3><p>Contexto &lt; original</p></div>' in raw
    assert '<div><h3>Como agir</h3><p>Ação do autor</p></div>' in raw
    assert '<div><h3>O que aprender</h3><p>Aprendizado do autor</p></div>' in raw
    assert raw.index('<h3>Situação') < raw.index('<h3>Como agir') < raw.index('<h3>O que aprender')
    css = re.search(r'<style id="astryx-insert-model-v2">([\s\S]+?)</style>', raw)[1]
    case = re.search(r'data-astryx-insert-template="case"[^\n]+div:first-child \{([^}]+)', css)[1]
    assert 'grid-column: 1 / -1' in case and 'background: var(--ax-model-tint)' in case
    assert 'grid-template-columns: minmax(0, 1fr)' in css.partition('@media (max-width: 720px)')[2]


class DB:
    def __init__(self):
        self.project = project()
        self.projects = self
        self.writes = []
    async def load(self):
        return copy.deepcopy(self.project)
    async def find_one(self,*args):
        return await self.load()
    async def update_one(self, guard, patch):
        slides = self.project['course']['slides']
        current = all(guard[k]==self.project[k] for k in ('id','companyId','updatedAt'))
        distinct = not any(s['id']==guard['course.slides.id']['$ne'] for s in slides)
        length = guard.get(f'course.slides.{len(slides)}')=={'$exists':False}
        if not (current and distinct and length):
            return SimpleNamespace(matched_count=0)
        if slides:
            assert guard[f'course.slides.{len(slides)-1}.id']==slides[-1]['id']
        assert set(patch)=={'$push','$set'} and set(patch['$set'])=={'updatedAt'}
        assert set(patch['$push'])=={'course.slides'}
        self.writes.append(patch)
        self.project['updatedAt']=patch['$set']['updatedAt']
        slides.append(copy.deepcopy(patch['$push']['course.slides']))
        return SimpleNamespace(matched_count=1)


@pytest.mark.asyncio
async def test_confirm_appends_exactly_once_no_replacement_or_renumbering():
    db=DB()
    before=copy.deepcopy(db.project)
    data=request('comparison')
    review=preview(await db.load(),data,'')
    assert db.project==before and not db.writes
    approved=data.model_copy(update={'confirm':True,'fingerprint':review['fingerprint']})
    for invalid in (data,approved.model_copy(update={'title':'Título diferente'}),approved.model_copy(update={'theme':'dark'})):
        with pytest.raises(HTTPException,match='409'):
            await insert(db,await db.load(),invalid,'r2',db.load)
    assert not db.writes and db.project==before
    previous_read=await db.load()
    saved=await insert(db,previous_read,approved,'r2',db.load)
    retry=await insert(db,await db.load(),approved,'r3',db.load)
    raced_retry=await insert(db,previous_read,approved,'r4',db.load)
    slides=db.project['course']['slides']
    assert saved['slide']==retry['slide']==raced_retry['slide']==slides[-1]
    assert retry['alreadyInserted'] and raced_retry['alreadyInserted'] and len(db.writes)==1
    assert saved['position']==retry['position']==3 and slides[:-1]==before['course']['slides']
    assert db.project['course']['metadata']==before['course']['metadata']
    doc=unpack(slides[-1]['elements'][0]['htmlContent'])[0]
    assert doc in [base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',review['html'])]
    with pytest.raises(HTTPException,match='409'):
        await insert(db,await db.load(),approved.model_copy(update={'rightText':'Reutilização inválida'}),'r5',db.load)


@pytest.mark.asyncio
async def test_concurrent_author_write_blocks_append_until_new_review():
    db=DB()
    data=request()
    old=await db.load()
    approved=data.model_copy(update={'confirm':True,'fingerprint':preview(old,data,'')['fingerprint']})
    db.project['course']['slides'][0]['title']='Outro editor salvou'
    db.project['updatedAt']='r-other'
    for possibly_stale in (old,await db.load()):
        with pytest.raises(HTTPException,match='409'):
            await insert(db,possibly_stale,approved,'r3',db.load)
    assert not db.writes and len(db.project['course']['slides'])==2


@pytest.mark.asyncio
@pytest.mark.parametrize('template,fields', [
    ('checklist', {'points':['Observe.', 'Revise.']}),
    ('case', {'caseSituation':'Uma dúvida.', 'caseAction':'Escute.', 'caseLearning':'Confirme.'}),
])
async def test_prior_style_review_must_be_refreshed_before_first_insert(monkeypatch, template, fields):
    from services import editor_astryx_insert as service
    db = DB()
    saved = await db.load()
    data = request(template, **fields)
    comparison = request('comparison')
    with monkeypatch.context() as undo:
        undo.setattr(service, 'CARD_MODELS', CARD_MODELS - {template})
        legacy = service._source_signature(saved, data)
        unaffected = service._source_signature(saved, comparison)
    assert service._source_signature(saved, comparison) == unaffected
    stale = data.model_copy(update={'confirm':True, 'fingerprint':legacy})
    with pytest.raises(HTTPException, match='409'):
        await insert(db, saved, stale, 'r2', db.load)
    assert not db.writes and db.project == saved
    reviewed = preview(saved, data, '')
    approved = stale.model_copy(update={'fingerprint':reviewed['fingerprint']})
    result = await insert(db, saved, approved, 'r2', db.load)
    assert 'data-astryx-card-model="v2"' in result['slide']['elements'][0]['htmlContent']


def routes(db):
    path=Path(__file__).resolve().parents[1]/'routes/projects_slides.py'
    names={'_astryx_insert_source','astryx_slide_preview','astryx_slide_insert'}
    nodes=[n for n in ast.parse(path.read_text(encoding='utf-8')).body if isinstance(n,ast.AsyncFunctionDef) and n.name in names]
    for node in nodes:
        node.decorator_list=[];node.args.defaults=[ast.Constant(None)] if node.name!='_astryx_insert_source' else []
    ns={'db':db,'Request':Request,'HTTPException':HTTPException,'AstryxInsertRequest':AstryxInsertRequest,
        'now_utc':lambda:SimpleNamespace(isoformat=lambda:'r2')}
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),str(path),'exec'),ns)
    return ns['astryx_slide_preview'],ns['astryx_slide_insert']


@pytest.mark.asyncio
async def test_both_routes_enforce_role_and_company_and_preview_is_read_only():
    db=DB()
    view,apply=routes(db)
    data=request('steps')
    for user,status in (({'role':'viewer','companyId':'company-a'},403),({'role':'editor','companyId':'company-b'},404)):
        for handler,args in ((view,(None,user)),(apply,(user,))):
            with pytest.raises(HTTPException) as err:
                await handler('p-local',data,*args)
            assert err.value.status_code==status
    user={'role':'editor','companyId':'company-a'}
    result=await view('p-local',data,None,user)
    assert result['position']==3 and not db.writes
    with pytest.raises(HTTPException,match='409'):
        await apply('p-local',data,user)
    assert not db.writes


@pytest.mark.asyncio
async def test_inserted_slide_in_new_html_and_scorm_without_changes_to_original(tmp_path):
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    db=DB()
    original=copy.deepcopy(db.project['course']['slides'])
    data=request('steps')
    review=preview(await db.load(),data,'')
    await insert(db,await db.load(),data.model_copy(update={'confirm':True,'fingerprint':review['fingerprint']}),'2026-07-29T12:00:00+00:00',db.load)
    ready=db.project
    assets=tmp_path/ready['id']/'assets';assets.mkdir(parents=True)
    markup=await generate_standalone_html(ready,str(assets))
    docs=[base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)',markup)]
    package=export_scorm_package(Project(**ready),str(tmp_path),str(tmp_path))
    assert any('<li>Observe</li>' in d and 'scormify-slide-layout-v1' in d for d in docs)
    with zipfile.ZipFile(package) as archive:
        exported=json.loads(archive.read('course.json'))['slides']
    assert [s['id'] for s in exported[:2]]==[s['id'] for s in original]
    assert exported[0]['elements'][0]['quizConfig']['original']==original[0]['elements'][0]['quizConfig']['original']
    assert exported[-1]['title']=='Feedback claro' and '<li>Combine</li>' in unpack(exported[-1]['elements'][0]['htmlContent'])[0]
    assert ready['course']['slides'][:-1]==original


@pytest.mark.asyncio
async def test_new_models_export_to_html_and_scorm_without_media_or_rewriting_existing_slides(tmp_path):
    from models import Project
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    db = DB()
    original = copy.deepcopy(db.project['course']['slides'])
    for index, (model, fields, _) in enumerate(NEW_MODELS):
        data = request(model, **fields)
        source = await db.load()
        review = preview(source, data, '')
        approved = data.model_copy(update={'confirm':True, 'fingerprint':review['fingerprint']})
        await insert(db, source, approved, f'2026-07-29T12:00:0{index}+00:00', db.load)
    assets = tmp_path/db.project['id']/'assets'
    assets.mkdir(parents=True)
    markup = await generate_standalone_html(db.project, str(assets))
    docs = [base64.b64decode(v).decode() for v in re.findall(r'__B64__:([A-Za-z0-9+/=]+)', markup)]
    package = export_scorm_package(Project(**db.project), str(tmp_path), str(tmp_path))
    with zipfile.ZipFile(package) as archive:
        exported = json.loads(archive.read('course.json'))['slides']
    assert db.project['course']['slides'][:2] == original and len(db.writes) == 4
    assert [s['id'] for s in exported[:2]] == [s['id'] for s in original]
    for slide, (model, _, copy_marker) in zip(exported[2:], NEW_MODELS, strict=True):
        marker = f'data-astryx-insert-template="{model}"'
        html_doc = next(d for d in docs if marker in d and copy_marker in d)
        scorm_doc = unpack(slide['elements'][0]['htmlContent'])[0]
        assert marker in scorm_doc and copy_marker in scorm_doc
        if model in CARD_MODELS:
            for doc in (html_doc, scorm_doc):
                assert 'data-astryx-card-model="v2"' in doc
                assert 'id="astryx-insert-model-v2"' in doc
                assert '/editor-insert-cards.css' not in doc  # CSS is inline and works offline
    for doc in (html_doc, scorm_doc):
        assert 'li:last-child:nth-child(odd)' in doc
        assert 'counter(ax-summary-point, decimal-leading-zero)' in doc


def test_tutor_explains_form_and_preservation():
    from services.creator_guide import search_topics,topics_for
    topics=topics_for({'role':'super_admin','permissions':{'agent':True}})
    found=search_topics('Quero inserir slide Astryx no curso pelo Editor sem editar HTML',topics)
    guide=next(t for t in found if t['id']=='editor-astryx-insert')
    for phrase in ('Preparar prévia — sem inserir','Confirmar e inserir slide','ao final do curso aberto','não usam créditos','HTML e SCORM',
                   'Gerar explicação','Consultar resultado — sem gerar','Usar no texto da explicação','pode consumir créditos',
                   'Linha do tempo','Estudo de caso','Checklist','Resumo do módulo','sem registrar respostas',
                   'textos são maiores','sem acrescentar números','Situação em largura inteira','Slides já salvos não mudam'):
        assert phrase in ' '.join(guide['steps'])
