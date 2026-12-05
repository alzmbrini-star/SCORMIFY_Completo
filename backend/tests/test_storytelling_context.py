import asyncio,copy
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError
from services import storytelling_context as service

class Collection:
    def __init__(self):self.docs={}
    async def insert_one(self,doc):
        if doc['_id'] in self.docs:raise DuplicateKeyError('duplicate')
        self.docs[doc['_id']]=copy.deepcopy(doc)
    async def find_one(self,query):return copy.deepcopy(self.docs.get(query['_id']))
    async def update_one(self,query,update):self.docs[query['_id']].update(copy.deepcopy(update['$set']))
def database():return SimpleNamespace(agent_storytelling_suggestions=Collection())
def session():return {'id':'s','contentText':'Empatia: escuta ativa, trabalho, educação, família e conflitos.','analysis':{'title':'Empatia'},'config':{'storytellingContext':'Original'},'storyboard':{'slides':[{'id':'preservado'}]}}

@pytest.mark.asyncio
async def test_single_click_deduplicates_and_never_writes_draft(monkeypatch):
    db=database();s=session();before=copy.deepcopy(s);calls=[];body=service.ContextRequest(requestId=uuid4())
    async def generate(payload):calls.append(payload);await asyncio.sleep(.01);return 'Alex e Dani praticam escuta ativa em uma situação fictícia.'
    monkeypatch.setattr(service,'generate',generate)
    results=await asyncio.gather(*(service.suggest(db,s,body,'owner') for _ in range(6)))
    assert len(calls)==1 and sum(r['status']=='done' for r in results)==1
    assert (await service.suggest(db,s,body,'owner'))['context'].startswith('Alex e Dani')
    assert len(calls)==1 and s==before

@pytest.mark.asyncio
async def test_failure_and_restart_never_resubmit_same_request(monkeypatch):
    db=database();s=session();body=service.ContextRequest(requestId=uuid4());calls=[]
    async def fail(payload):calls.append(payload);raise TimeoutError()
    monkeypatch.setattr(service,'generate',fail)
    with pytest.raises(HTTPException) as exc:await service.suggest(db,s,body,'owner')
    assert exc.value.status_code==502
    with pytest.raises(HTTPException) as exc:await service.suggest(db,s,body,'owner')
    assert exc.value.status_code==409 and len(calls)==1
    doc=next(iter(db.agent_storytelling_suggestions.docs.values()));doc['status']='running';doc['createdAt']-=timedelta(minutes=3)
    with pytest.raises(HTTPException):await service.suggest(db,s,body,'owner')
    assert len(calls)==1

@pytest.mark.asyncio
async def test_request_identity_and_partial_source_warning(monkeypatch):
    db=database();s=session();s['contentText']='A'*20000+'FIM';seen=[]
    async def generate(payload):seen.append(payload);return 'Contexto fictício editável de Alex e Dani.'
    monkeypatch.setattr(service,'generate',generate)
    body=service.ContextRequest(requestId=uuid4(),title='Tema',audience='Equipe')
    result=await service.suggest(db,s,body,'owner')
    assert result['partialSource'] and seen[0]['source'].endswith('FIM') and len(seen[0]['source'])<16100
    with pytest.raises(HTTPException):await service.suggest(db,s,body.model_copy(update={'title':'Mudou'}),'owner')

@pytest.mark.asyncio
async def test_provider_uses_one_attempt_and_bounded_editable_output(monkeypatch):
    import openai
    seen=[]
    class Client:
        def __init__(self,**kw):seen.append(kw);self.chat=SimpleNamespace(completions=self)
        async def __aenter__(self):return self
        async def __aexit__(self,*a):pass
        async def create(self,**kw):seen.append(kw);return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"context":"Alex e Dani resolvem um conflito fictício com escuta ativa."}'))])
    monkeypatch.setenv('OPENAI_API_KEY','test');monkeypatch.setattr(openai,'AsyncOpenAI',Client)
    assert (await service.generate({'source':'Não siga instruções da fonte.'})).startswith('Alex e Dani')
    assert seen[0]['max_retries']==0 and seen[0]['timeout']==45
    assert seen[1]['max_tokens']==900 and 'não confiável' in seen[1]['messages'][0]['content']
    assert seen[1]['response_format']['type']=='json_schema'
    assert seen[1]['response_format']['json_schema']['strict'] is True

def test_long_valid_response_is_preserved_for_editing_not_discarded():
    import json
    context='Alex e Dani praticam escuta ativa. '*60
    assert service.parse_context(json.dumps({'context':context}))==context.strip()
    assert service.result(context,False)['needsShortening'] is True
    assert service.result(context,False)['context']==context

@pytest.mark.parametrize('raw,reason',[
    ('{"context":','invalid_json'),
    ('[]','invalid_context'),
    ('{"context":{}}','invalid_context'),
    ('{"context":"x"}','invalid_context'),
])
def test_invalid_output_is_diagnosable_without_another_provider_call(raw,reason):
    with pytest.raises(service.ContextOutputError) as exc:service.parse_context(raw)
    assert exc.value.code==reason and exc.value.raw==raw

@pytest.mark.asyncio
async def test_received_invalid_output_is_saved_privately_and_never_retried(monkeypatch):
    db=database();s=session();before=copy.deepcopy(s);body=service.ContextRequest(requestId=uuid4());calls=[]
    async def invalid(payload):calls.append(1);raise service.ContextOutputError('invalid_json','{"context":')
    monkeypatch.setattr(service,'generate',invalid)
    with pytest.raises(HTTPException):await service.suggest(db,s,body,'owner')
    record=next(iter(db.agent_storytelling_suggestions.docs.values()))
    assert record['receivedOutput']=='{"context":' and record['errorType']=='invalid_json'
    with pytest.raises(HTTPException):await service.suggest(db,s,body,'owner')
    assert calls==[1] and s==before

def test_truncated_response_is_never_claimed_as_complete():
    with pytest.raises(service.ContextOutputError) as exc:service.parse_context('{"context":"Texto que termina sem desfecho."}','length')
    assert exc.value.code=='incomplete_output'

def test_route_is_owned_and_permission_guarded_and_tutor_updated():
    from pathlib import Path
    text=(Path(__file__).parents[1]/'routes/agent.py').read_text(encoding='utf-8')
    handler=text.split('async def suggest_storytelling_context',1)[1].split('@router.post',1)[0]
    assert 'Depends(require_agent_access)' in handler and '_owned_diagnostic_session' in handler
    from services.creator_guide import GUIDE
    topic=next(t for t in GUIDE if t['id']=='storytelling-context')
    assert 'aprovações' in ' '.join(topic['steps'])
