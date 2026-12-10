import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import FastAPI,APIRouter,HTTPException
from fastapi.testclient import TestClient
from routes.auth import require_agent_access
from routes import didactic_structuring as routes
from services.didactic_structuring import review_revision,digest
from test_didactic_structuring import session

@pytest.fixture
def setup(monkeypatch):
    current=session();current['step']='storyboarded'
    update=AsyncMock(return_value=SimpleNamespace(modified_count=1,matched_count=1))
    monkeypatch.setattr(routes,'owned',AsyncMock(return_value=current))
    monkeypatch.setattr(routes,'db',SimpleNamespace(agent_sessions=SimpleNamespace(update_one=update)))
    app=FastAPI();router=APIRouter();routes.register(router);app.include_router(router)
    app.dependency_overrides[require_agent_access]=lambda:{'user_id':'u'}
    return TestClient(app),current,update

def test_every_route_requires_agent_access_and_owned_session(setup,monkeypatch):
    client,s,update=setup
    monkeypatch.setattr(routes,'owned',AsyncMock(side_effect=HTTPException(403,'Denied')))
    for method,url,body in [('get','didactic-audit',None),('get','didactic-original/foreign',None),('get','didactic-structure-revision',None),('post','didactic-source-approval',{}),('post','didactic-organize',{}),('post','didactic-media-preview',{})]:
        response=getattr(client,method)('/agent/sessions/foreign/'+url,**({'json':body} if body is not None else {}))
        assert response.status_code==403
    update.assert_not_awaited()

def test_preview_choices_save_without_generation_or_cost_approval(setup):
    client,s,update=setup;before=copy.deepcopy(s)
    ids=[sl['id'] for sl in s['storyboard']['slides']]
    assert client.post('/agent/sessions/draft/didactic-media-preview',json={'slideIds':ids[::-1],'mediaConfig':{}}).status_code==422
    update.assert_not_awaited()
    result=client.post('/agent/sessions/draft/didactic-media-preview',json={'slideIds':ids,'mediaConfig':{'0':{'type':'none'}}})
    assert result.status_code==200 and result.json()=={'saved':True,'generated':False,'approved':False} and s==before
    assert update.call_args.args[1]['$set']=={'mediaConfig':{'0':{'type':'none'}},'generationBudgetApproval':None}
    s['projectId']='existing';update.reset_mock()
    assert client.post('/agent/sessions/draft/didactic-media-preview',json={'slideIds':ids,'mediaConfig':{}}).status_code==409
    update.assert_not_awaited()

def test_revision_approval_never_generates_or_updates_projects(setup):
    client,s,update=setup
    response=client.post('/agent/sessions/draft/didactic-source-approval',json={'confirm':True,'revision':'old'})
    assert response.status_code==409;update.assert_not_awaited()
    before=copy.deepcopy(s)
    response=client.post('/agent/sessions/draft/didactic-source-approval',json={'confirm':True,'revision':review_revision(s)})
    assert response.status_code==200 and s==before
    payload=update.call_args.args[1]['$set']
    assert set(payload)=={'didacticSourceApproval'}
    assert payload['didacticSourceApproval']['userId']=='u'

def test_module_renaming_reordering_keeps_all_slides_and_invalidates_approvals(setup):
    client,s,update=setup
    modules=[{'id':m['id'],'title':'Título organizacional revisado'} for m in reversed(s['structure']['modules'])]
    response=client.post('/agent/sessions/draft/didactic-organize',json={'revision':digest(s['structure']),'modules':modules})
    assert response.status_code==200
    revised=response.json()['structure']
    assert sorted(sl['id'] for m in revised['modules'] for sl in m['slides'])==sorted(sl['id'] for m in s['structure']['modules'] for sl in m['slides'])
    assert update.call_args.args[1]['$set']['generationBudgetApproval'] is None
    assert update.call_args.args[1]['$set']['storyboard'] is None
    response=client.post('/agent/sessions/draft/didactic-organize',json={'revision':digest(s['structure']),'modules':[]})
    assert response.status_code==400

def test_existing_project_rejects_import_before_any_file_or_db_write(setup):
    client,s,update=setup;s['projectId']='existing-course'
    response=client.post('/agent/sessions/draft/didactic-import',files={'files':('test.docx',b'invalid test data')})
    assert response.status_code==409;update.assert_not_awaited()

def test_client_upload_preserves_exact_bytes_and_does_not_modify_original_sources(setup):
    from test_didactic_structuring import png
    client,s,update=setup;before=copy.deepcopy(s['didacticSources'])
    from routes import didactic_structuring as route
    asset=AsyncMock();route.db.project_assets=SimpleNamespace(update_one=asset)
    response=client.post('/agent/sessions/draft/didactic-image-upload',files={'file':('cliente.png',png(),'image/png')})
    assert response.status_code==200 and response.json()['origin']=='client_upload'
    import base64
    assert base64.b64decode(asset.call_args.args[1]['$set']['data'])==png()
    assert s['didacticSources']==before
    changes=update.call_args.args[1]
    assert 'didacticSources' not in changes.get('$set',{}) and changes['$set']['generationBudgetApproval'] is None
    assert changes['$addToSet']['documentExtraction.images']['additionalIllustration'] is True

def test_foreign_upload_and_unapproved_media_are_rejected_before_quote(setup):
    from services.didactic_structuring import validate_media
    _,s,_=setup
    with pytest.raises(ValueError,match='não pertence'):validate_media(s,{'0':{'type':'didactic_upload','didacticImageUrl':'/foreign.png'}})
    with pytest.raises(ValueError,match='blocos originais'):validate_media(s,{'0':{'interactiveAssessment':{'enabled':True}}})

@pytest.mark.asyncio
async def test_generate_route_requires_source_confirmation_and_budget_before_provider(monkeypatch):
    from routes import agent
    s=session();s['step']='storyboarded'
    monkeypatch.setattr(agent,'_owned_diagnostic_session',AsyncMock(return_value=s))
    request=SimpleNamespace(json=AsyncMock(return_value={}))
    with pytest.raises(HTTPException,match='confirme'):await agent.agent_generate_course('draft',request,{'user_id':'u'})
    s['didacticSourceApproval']={'revision':review_revision(s)}
    with pytest.raises(HTTPException,match='orçamento'):await agent.agent_generate_course('draft',request,{'user_id':'u'})
    request.json.assert_not_awaited()
