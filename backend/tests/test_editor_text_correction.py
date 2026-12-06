import copy,json
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
import pytest
from fastapi import HTTPException
from services.editor_text_correction import parse_request,make_plan,handle

USER={'user_id':'u','roles':['editor'],'companyId':'c'}
REQ=parse_request('Substitua SCPRMIFY e SCOPRMIFY por SCORMIFY em todo o curso')

def fixture():
    config={'title':'SCPRMIFY','questions':[{'id':'SCPRMIFY-id','category':'SCPRMIFY','prompt':'Use SCOPRMIFY',
        'options':[{'id':'o1','text':'SCPRMIFY','isCorrect':True},{'id':'o2','text':'Não','isCorrect':False}],
        'media':{'url':'/SCPRMIFY.png','name':'SCPRMIFY'},'points':3,'difficulty':2}]}
    doc='<html><style>.SCPRMIFY{color:red}</style><body><h1>SCPRMIFY</h1><a href="/SCPRMIFY">SCPRMIFY</a><script id="assessment-data">'+json.dumps(config)+'</script><script>var SCPRMIFY=1;</script></body></html>'
    return {'id':'p','name':'SCPRMIFY','companyId':'c','course':{'metadata':{'title':'SCOPRMIFY','theme':{'id':'SCPRMIFY'}},'slides':[
        {'id':'s1','title':'SCPRMIFY','notes':'Use SCPRMIFY','elements':[
            {'id':'img','type':'image','src':'/SCPRMIFY.png','x':4,'width':500},
            {'id':'html','type':'html','htmlContent':doc,'assessmentConfig':config,'x':2,'width':1920,'height':820},
            {'id':'q','type':'quiz','quizConfig':{'title':'SCPRMIFY','questions':[{'id':'SCPRMIFY-q','prompt':'SCPRMIFY','correctAnswer':'SCPRMIFY-id'}]}},
            {'id':'sc','type':'scenario','scenarioData':{'start_node_id':'SCPRMIFY','nodes':[{'id':'SCPRMIFY','narrative':'SCPRMIFY','choices':[{'id':'c','text':'SCPRMIFY','next_node_id':'SCPRMIFY','points':10}]}]}}
        ]}]}}

def apply(project,patches):
    result=copy.deepcopy(project)
    for patch in patches:
        keys=patch['path'].split('.');node=result
        for key in keys[:-1]:node=node[int(key)] if isinstance(node,list) else node[key]
        key=keys[-1];node[int(key) if isinstance(node,list) else key]=patch['after']
    return result

def test_parse_literals_multiword_scope_and_ambiguous_no_generation():
    assert REQ=={'terms':['SCPRMIFY','SCOPRMIFY'],'replacement':'SCORMIFY','slide':None}
    assert parse_request('Substitua "texto antigo" por "texto correto" no slide atual')['slide']=='current'
    assert parse_request('Troque "A" por "B" no slide 3')['slide']==2
    assert parse_request('Substitua "A" por "B".')['replacement']=='B'
    assert parse_request('Corrija todos os textos')['clarify']
    assert parse_request('Por favor, substitua SCPRMIFY por SCORMIFY em todo o curso')=={'terms':['SCPRMIFY'],'replacement':'SCORMIFY','slide':None}
    assert parse_request('Preciso que seja corrigida a palavra SCOPRMIFY em todo o conteúdo')['clarify']
    assert parse_request('Aplique sombra nas imagens') is None

def test_preserves_structure_answers_links_styles_and_original_source():
    project=fixture();before=copy.deepcopy(project);plan=make_plan(project,REQ);new=apply(project,plan['patches'])
    assert project==before and len(new['course']['slides'])==1
    original=before['course']['slides'][0]['elements'];elements=new['course']['slides'][0]['elements']
    assert elements[0]==original[0]
    assert [e['id'] for e in elements]==[e['id'] for e in original]
    assert elements[1]['assessmentConfig']['questions'][0]['prompt']=='Use SCORMIFY'
    assert elements[1]['assessmentConfig']['questions'][0]['id']=='SCPRMIFY-id'
    assert elements[1]['assessmentConfig']['questions'][0]['media']['url']=='/SCPRMIFY.png'
    assert elements[1]['width']==1920 and elements[1]['height']==820
    assert elements[1]['assessmentConfig']['questions'][0]['options'][0]['isCorrect'] is True
    assert '.SCPRMIFY{color:red}' in elements[1]['htmlContent'] and 'var SCPRMIFY=1;' in elements[1]['htmlContent']
    assert 'href="/SCPRMIFY"' in elements[1]['htmlContent'] and '<h1>SCORMIFY</h1>' in elements[1]['htmlContent']
    assert '"prompt": "Use SCORMIFY"' in elements[1]['htmlContent']
    assert elements[2]['quizConfig']['questions'][0]['correctAnswer']=='SCPRMIFY-id'
    assert elements[3]['scenarioData']['start_node_id']=='SCPRMIFY'
    assert elements[3]['scenarioData']['nodes'][0]['choices'][0]['next_node_id']=='SCPRMIFY'
    assert any('imagens' in warning for warning in plan['warnings'])
    assert all('SCPRMIFY' in row['before'] or 'SCOPRMIFY' in row['before'] for row in plan['rows'])
    assert all('SCPRMIFY-id' not in row['before'] and 'assessment-data' not in row['before'] for row in plan['rows'])

def test_literal_boundaries_and_slide_scope():
    p=fixture();p['course']['slides'].append({'id':'s2','title':'SCPRMIFY','elements':[]})
    plan=make_plan(p,{**REQ,'slide':'current'},'s2')
    assert len(plan['patches'])==1 and plan['patches'][0]['path']=='course.slides.1.title'
    with pytest.raises(HTTPException):make_plan(p,{**REQ,'slide':'current'},'missing')

@pytest.mark.asyncio
async def test_preview_confirmation_cas_and_idempotency():
    p=fixture();db=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1))))
    out=await handle(db,p,USER,{},REQ)
    assert out['ops']==[] and out['textPreview']['id']
    update=db.projects.update_one.call_args.args[1]
    assert set(update['$set'])=={'editorTextPreview'}
    p['editorTextPreview']=update['$set']['editorTextPreview'];pid=p['editorTextPreview']['id']
    action={'textEditAction':'confirm','previewId':pid,'confirm':True}
    out=await handle(db,p,USER,action)
    assert out['ops'][0]['type']=='correct_text'
    query,write=db.projects.update_one.call_args.args
    assert query['course']==p['course'] and query['editorTextPreview.state']=='pending'
    assert '$push' not in write and 'course.slides' not in write['$set']
    assert 'editorTextUndo' in write['$set']
    p['editorTextPreview']['state']='applied';db.projects.update_one.reset_mock()
    out=await handle(db,p,USER,action)
    assert out['ops']==[] and out['refreshRequired'];db.projects.update_one.assert_not_awaited()

@pytest.mark.asyncio
async def test_rejects_stale_foreign_expired_and_missing_confirm():
    p=fixture();db=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1))))
    await handle(db,p,USER,{},REQ);p['editorTextPreview']=db.projects.update_one.call_args.args[1]['$set']['editorTextPreview']
    action={'textEditAction':'confirm','previewId':p['editorTextPreview']['id'],'confirm':True}
    for actor,change in [(dict(USER,user_id='other'),{}),(USER,{'confirm':'true'}),(USER,{'previewId':'forged'})]:
        with pytest.raises(HTTPException):await handle(db,p,actor,{**action,**change})
    p['course']['slides'][0]['title']='Edição recente'
    with pytest.raises(HTTPException,match='curso mudou'):await handle(db,p,USER,action)
    p['editorTextPreview']['expiresAt']='2000-01-01'
    with pytest.raises(HTTPException):await handle(db,p,USER,action)
    with pytest.raises(HTTPException):await handle(db,p,{'user_id':'u','roles':['viewer']},{},REQ)

@pytest.mark.asyncio
async def test_route_intercepts_without_llm_or_paid_media():
    from routes import editor_chat as route
    p=fixture();db=SimpleNamespace(projects=SimpleNamespace(find_one=AsyncMock(return_value=p),update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1))))
    shown=copy.deepcopy(p);shown['course']['slides'][0]['elements'][1]['htmlContent']='presentation upgrade only'
    with patch.object(route,'db',db),patch('routes.projects_common.load_authorized_project',AsyncMock(return_value=shown)),patch.object(route,'_call_llm',AsyncMock()) as llm:
        result=await route.editor_chat('p',{'message':'Substitua SCPRMIFY por SCORMIFY em todo o curso'},USER)
    assert result['textPreview']['id'];llm.assert_not_awaited()
