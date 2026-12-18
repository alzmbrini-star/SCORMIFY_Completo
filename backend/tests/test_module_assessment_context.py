import copy,json,math
from decimal import Decimal
from unittest.mock import AsyncMock
import pytest
from services.module_assessment_context import prepare,plans
from services.agent_remaining_cost import quote,configured_rates
from services.agent_generation_budget import PaidPlan,revision,active_budget
from services.agent_assessments import apply_media_assessments
from tests.test_generated_assessment_types import raw_questions


def test_dedicated_plan_protocol_is_readonly_and_reports_saved_revision():
    from services.module_assessment_context import prepare_quote,binding_revision,PROTOCOL
    s,media=fixture();before=copy.deepcopy(s);nonce='00000000-0000-4000-8000-000000000001'
    result=prepare_quote(s,media,{'available':True,'rate':5.7258},configured_rates({'OPENAI_API_KEY':'test-only'}),nonce)
    assert result['protocol']==PROTOCOL and result['requestId']==nonce
    assert result['generated'] is False and result['aiCalls']==0 and result['savedBindingRevision'] is None
    assert len(result['estimate']['assessmentBindings'])==2 and s==before
    s['moduleAssessmentBindings']={'revision':binding_revision(s['storyboard']['slides'],media)}
    result=prepare_quote(s,media,{'available':True,'rate':5.7258},configured_rates({'OPENAI_API_KEY':'test-only'}),nonce)
    assert result['savedBindingRevision']==result['estimate']['assessmentBindingRevision']
    with pytest.raises(ValueError):prepare_quote(s,{}, {},{},nonce)
    with pytest.raises(ValueError):prepare_quote(s,media,{}, {},None)


def test_dedicated_plan_rejects_old_calculator_payload(monkeypatch):
    from services.module_assessment_context import prepare_quote
    import services.agent_remaining_cost as pricing
    s,media=fixture();before=copy.deepcopy(s)
    monkeypatch.setattr(pricing,'quote',lambda *a,**kw:{'estimatedBrl':23.84,'complete':True})
    with pytest.raises(ValueError,match='sem os vínculos'):
        prepare_quote(s,media,{}, {},'00000000-0000-4000-8000-000000000001')
    assert s==before


@pytest.mark.asyncio
async def test_dedicated_route_is_authenticated_owner_only_and_no_store():
    import ast
    from pathlib import Path
    from types import SimpleNamespace
    from fastapi import HTTPException
    tree=ast.parse(Path('routes/agent.py').read_text(encoding='utf-8'))
    node=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='module_assessment_plan')
    assert any('/module-assessment-plan' in ast.unparse(d) for d in node.decorator_list)
    assert 'Depends(require_agent_access)' in ast.unparse(node.args.defaults[-1])
    node.decorator_list=[];node.args.defaults=[]
    s,media=fixture();owned=AsyncMock(return_value=s)
    import services.film_exchange as fx
    fx_original=fx.usd_brl_reference;fx.usd_brl_reference=AsyncMock(return_value={'available':True,'rate':5.7258})
    env={'Request':object,'HTTPException':HTTPException,'json':json,'os':SimpleNamespace(environ={'OPENAI_API_KEY':'test-only'}),'_owned_diagnostic_session':owned}
    try:
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'readonly-route','exec'),env)
        request=SimpleNamespace(body=AsyncMock(return_value=json.dumps({'mediaConfig':media,'requestId':'00000000-0000-4000-8000-000000000001'}).encode()))
        result=await env['module_assessment_plan']('draft',request,{'id':'owner'})
        assert result.headers['cache-control']=='no-store' and len(json.loads(result.body)['estimate']['assessmentBindings'])==2
        owned.assert_awaited_once_with('draft',{'id':'owner'})
        owned.return_value=None
        with pytest.raises(HTTPException) as exc:await env['module_assessment_plan']('other',request,{'id':'owner'})
        assert exc.value.status_code==404
    finally:fx.usd_brl_reference=fx_original


def fixture():
    rows=[{'id':f's{i+1}','type':'content','title':f'Tema {i+1}',
        'moduleName':'Posicionamento' if i<20 else 'Portal e jornadas',
        'sourceExcerpt':f'Conceito exclusivo {i+1}: verifique a necessidade e registre a evidência.',
        'elements':[{'type':'text','content':f'<p>Explicação integral {i+1}.</p><script>SEGREDO_EXECUTAVEL</script>'}]} for i in range(38)]
    rows[0]['type']='title';rows[2].update(type='scenario',sourceExcerpt='CENARIO_NAO_CONCLUIDO')
    rows[19].update(type='flashcard',resourceLayout={'kind':'cards','title':'Revisão','items':[
        {'front':f'Conceito {i}','back':f'Resposta didática {i}.'} for i in range(6)]})
    media={str(i):{'interactiveAssessment':{'enabled':True,'questionCount':3,'images':True,'adaptiveMode':True,'contextScope':'module'}} for i in (18,37)}
    s={'id':'offline','config':{},'storyboard':{'slides':rows},'mediaConfig':media}
    return s,media


def test_complete_text_is_bound_to_exact_module_ids_without_changes_or_scripts():
    s,media=fixture();before=copy.deepcopy(s)
    _,text,b=prepare(s['storyboard']['slides'],18)
    assert b['sourceSlideNumbers']==list(range(1,21)) and len(b['textSlideIds'])==19
    assert 'Conceito exclusivo 2:' in text and 'Conceito exclusivo 19:' in text
    assert 'Resposta didática 5.' in text and 'SEGREDO_EXECUTAVEL' not in text
    assert 'CENARIO_NAO_CONCLUIDO' not in text and 'Conceito exclusivo 21:' not in text
    _,second,b2=prepare(s['storyboard']['slides'],37)
    assert b2['sourceSlideNumbers']==list(range(21,39)) and 'Conceito exclusivo 38:' in second
    assert 'Conceito exclusivo 2:' not in second
    assert plans(s['storyboard']['slides'],media)==[b,b2] and s==before


@pytest.mark.parametrize('bad',['name','duplicate_id','empty','noncontiguous','protected'])
def test_ambiguous_or_missing_module_text_is_not_silently_omitted(bad):
    s,_=fixture();rows=s['storyboard']['slides']
    if bad=='name':rows[18].pop('moduleName')
    if bad=='duplicate_id':rows[4]['id']=rows[5]['id']
    if bad=='empty':rows[4].update(sourceExcerpt='',elements=[])
    if bad=='noncontiguous':rows[25]['moduleName']='Posicionamento'
    if bad=='protected':rows[18]['assessmentActivity']={'questions':[{}]}
    with pytest.raises(ValueError):prepare(rows,18)


def test_quote_accounts_for_input_cap_and_invalidates_on_any_source_edit():
    s,media=fixture();s['storyboard']['slides'][4]['sourceExcerpt']+=' Preservar integralmente a informação. '*1500
    before=copy.deepcopy(s);rates=configured_rates({'OPENAI_API_KEY':'test-only'});rates_before=copy.deepcopy(rates)
    q=quote(s,{'available':True,'rate':5.7258},rates,media)
    cap=math.ceil((max(b['contextTokens'] for b in q['assessmentBindings'])+4000)/1000)*1000
    assert q['complete'] and q['totalSlides']==38 and len(q['assessmentBindings'])==2
    assert cap>4000 and q['pricing']['assessment_text']['inputTokenCap']==cap
    assert Decimal(str(q['pricing']['assessment_text']['unitUsd']))==(Decimal(cap)*Decimal('2.5')+60000)/1000000
    assert next(i['quantity'] for i in q['items'] if i['kind']=='assessment_image')==6
    assert next(i['quantity'] for i in q['items'] if i['kind']=='assessment_text')==2
    assert s==before and rates==rates_before
    prior_revision=revision(s,media);s['storyboard']['slides'][0]['sourceExcerpt']+=' Um novo conceito.'
    assert revision(s,media)!=prior_revision
    assert quote(s,{'available':True,'rate':5.7258},rates,media)['id']!=q['id']


@pytest.mark.asyncio
async def test_two_module_assessments_append_without_changing_38_source_slides():
    s,media=fixture();rows=s['storyboard']['slides'];before=copy.deepcopy(rows);prompts=[]
    questions=raw_questions()[:3]
    for level,q in enumerate(questions,1):q['difficulty']=level
    async def ask(attempt,prompt):
        prompts.append(prompt)
        return {'title':'Avaliação do módulo','instructions':'Aplique os conceitos estudados.','questions':copy.deepcopy(questions)}
    originals=[{'id':r['id'],'title':r['title'],'elements':copy.deepcopy(r['elements'])} for r in rows]
    projects=copy.deepcopy(originals)
    result=await apply_media_assessments(projects,rows,media,ask)
    assert len(prompts)==2 and len(result)==40 and rows==before
    assert 'Conceito exclusivo 1:' in prompts[0] and 'Conceito exclusivo 38:' not in prompts[0]
    assert 'Conceito exclusivo 21:' in prompts[1] and 'Conceito exclusivo 2:' not in prompts[1]
    assert {r['id'] for r in result if not r.get('contentType')}=={r['id'] for r in originals}
    for old in originals:
        found=copy.deepcopy(next(r for r in result if r['id']==old['id']));found.pop('order',None);assert found==old
    assessments=[r['elements'][0] for r in result if r.get('contentType')=='interactive_assessment']
    assert all(len(e['assessmentConfig']['questions'])==3 for e in assessments)
    assert [len(e['agentAssessment']['moduleSourceBinding']['sourceSlideIds']) for e in assessments]==[20,18]


@pytest.mark.asyncio
async def test_token_overflow_or_forged_cap_is_blocked_before_reserve_or_http(monkeypatch):
    import httpx
    s,media=fixture();q=quote(s,{'available':True,'rate':5.7258},configured_rates({'OPENAI_API_KEY':'test-only'}),media)
    record=[];plan=PaidPlan({'quote':q,'ceilingBrl':100},record.append)
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:pytest.fail('Overflow must not initialize a provider'))
    monkeypatch.setenv('OPENAI_TEXT_MODEL','gpt-4o')
    with pytest.raises(ValueError,match='excede'):await plan.chat('assessment_text','JSON only','Mensagem '*150000)
    assert record==[]
    q['pricing']['assessment_text']['inputTokenCap']=120000
    with pytest.raises(ValueError):PaidPlan({'quote':q,'ceilingBrl':100},record.append)


@pytest.mark.asyncio
async def test_quoted_expanded_input_cap_used_by_one_mocked_send_only(monkeypatch):
    import httpx
    s,media=fixture();s['storyboard']['slides'][4]['sourceExcerpt']+=' Informação de ensino. '*900
    q=quote(s,{'available':True,'rate':5.7258},configured_rates({'OPENAI_API_KEY':'test-only'}),media)
    sent=[];record=[]
    class Client:
        def __init__(self,**kw):pass
        async def __aenter__(self):return self
        async def __aexit__(self,*args):pass
        async def post(self,url,**kw):
            sent.append(kw['json']);return httpx.Response(200,request=httpx.Request('POST',url),json={'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}]})
    monkeypatch.setattr(httpx,'AsyncClient',Client);monkeypatch.setenv('OPENAI_API_KEY','test-only');monkeypatch.setenv('OPENAI_TEXT_MODEL','gpt-4o')
    plan=PaidPlan({'quote':q,'ceilingBrl':100},record.append)
    _,context,_=prepare(s['storyboard']['slides'],18)
    assert await plan.chat('assessment_text','JSON only',context)=='{"ok":true}'
    assert len(sent)==len(record)==1 and sent[0]['max_tokens']==6000
    assert record[0]['reservedUsd']==q['pricing']['assessment_text']['unitUsd']


@pytest.mark.asyncio
@pytest.mark.parametrize('change',['none','stale','started','conflict','null_media'])
async def test_save_only_bindings_keeps_slides_parent_step_and_budgets_untouched(change):
    from types import SimpleNamespace
    from services.module_assessment_context import save_bindings,binding_revision
    s,media=fixture();s.update(userId='owner',step='storyboarded')
    s['mediaConfig']={'0':{'type':'youtube','url':'preserved-local-fixture'}}
    if change=='null_media':s['mediaConfig']=None
    rev=binding_revision(s['storyboard']['slides'],media)
    if change=='stale':rev='0'*64
    if change=='started':s['projectId']='existing'
    before=copy.deepcopy(s)
    update=AsyncMock(return_value=SimpleNamespace(matched_count=0 if change=='conflict' else 1))
    db=SimpleNamespace(agent_sessions=SimpleNamespace(update_one=update))
    if change in ('stale','started','conflict'):
        with pytest.raises(ValueError):await save_bindings(db,s,media,rev)
        if change!='conflict':update.assert_not_awaited()
    else:
        result=await save_bindings(db,s,media,rev)
        assert result=={'saved':True,'boundAssessments':2,'preservedSlides':38,'generated':False,'aiCalls':0}
        match,patch=update.call_args.args
        assert match['userId']=='owner' and match['storyboard']==s['storyboard']
        assert 'storyboard' not in patch['$set'] and 'step' not in patch['$set']
        assert all(k.startswith('mediaConfig') or k=='moduleAssessmentBindings' for k in patch['$set'])
        assert patch['$set']['moduleAssessmentBindings']['revision']==rev
    assert s==before
