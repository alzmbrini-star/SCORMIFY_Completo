import asyncio
import copy
import ast
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from services.simulator_diagnostics import (capture_generation, diagnostic_scope,
    record_attempt, generation_key, simulator_request, simulator_sources, VERSION)


class DiagnosticTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_conceptual_completion_revalidates_rules_without_any_provider_or_art(self):
        from test_process_demo import process_demo
        from services.rule_simulators import validate_rules
        from services.agent_pilot_budget import active_pilot_budget
        raw=validate_rules(process_demo());raw['mechanic']='finite-rules-v1'
        prior={'version':VERSION,'status':'accepted','generationKey':generation_key('request','context',['p','m']),
               'result':{'html':'DO NOT EXECUTE OLD HTML','spec':raw},'plan':raw,'attempts':[]}
        before=copy.deepcopy(prior);saved=[]
        generate=AsyncMock(side_effect=AssertionError('No provider'));enrich=AsyncMock(side_effect=AssertionError('No art'));finalize=AsyncMock(side_effect=AssertionError('No media'))
        token=active_pilot_budget.set(SimpleNamespace(conceptual_only=True))
        try:
            with diagnostic_scope(saved.append,[prior]):
                result=await capture_generation(generate,'request','context','session',['p','m'],enrich=enrich,finalize=finalize)
            with diagnostic_scope(saved.append,[]):
                with self.assertRaisesRegex(ValueError,'Não há regras salvas'):
                    await capture_generation(generate,'request','context','session',['p','m'],enrich=enrich,finalize=finalize)
        finally:active_pilot_budget.reset(token)
        generate.assert_not_awaited();enrich.assert_not_awaited();finalize.assert_not_awaited()
        self.assertEqual(prior,before);self.assertNotIn('visual',result['spec'])
        self.assertEqual(result['spec']['actions'],raw['actions']);self.assertEqual(result['spec']['goal'],raw['goal'])
        self.assertEqual(result['spec']['verification']['visualMode'],'conceptual')
        self.assertTrue(result['spec']['verification']['conceptualApproved'])
        self.assertNotIn('DO NOT EXECUTE',result['html'])

    async def test_image_failure_is_not_accepted_and_keeps_proven_logic(self):
        from test_process_demo import process_demo
        from services.rule_simulators import validate_rules
        raw=validate_rules(process_demo());raw['mechanic']='finite-rules-v1'
        generated={'html':'validated rules','spec':raw}
        generate=AsyncMock(return_value=generated);saved=[]
        async def fail_images(*args):
            record_attempt('{"imageStage":"slots"}',{'mechanic':'image-ready-scene-v1'},[],error='Objeto sem espaço válido')
            raise ValueError('Objeto sem espaço válido')
        with diagnostic_scope(saved.append):
            with self.assertRaisesRegex(ValueError,'Objeto sem espaço válido'):
                await capture_generation(generate,'request','context','session',['p','m'],finalize=fail_images)
        self.assertNotIn('accepted',[r['status'] for r in saved])
        self.assertEqual(saved[-1]['status'],'failed')
        self.assertEqual(saved[-1]['result']['spec']['actions'],raw['actions'])
        self.assertEqual(saved[-1]['attempts'][-1]['error'],'Objeto sem espaço válido')
        previous=saved[-1];fresh=AsyncMock(side_effect=AssertionError('Do not regenerate proven rules'))
        finalize=AsyncMock(side_effect=lambda result,*args:result)
        with diagnostic_scope(saved.append,[previous]):
            await capture_generation(fresh,'request','context','session',['p','m'],finalize=finalize)
        fresh.assert_not_awaited();finalize.assert_awaited_once()
        self.assertEqual(saved[-1]['status'],'accepted')

    async def test_accepted_legacy_cache_still_completes_image_stage(self):
        generated={'html':'rules','spec':{'title':'Existing'}}
        prior={'version':VERSION,'status':'accepted','generationKey':generation_key('request','context',['p','m']),
               'result':generated}
        generate=AsyncMock(side_effect=AssertionError('Do not regenerate'))
        async def images(result,*args):
            result['spec']['imagesComplete']=True
            return result
        saved=[]
        with diagnostic_scope(saved.append,[prior]):
            result=await capture_generation(generate,'request','context','session',['p','m'],finalize=images)
        self.assertTrue(result['spec']['imagesComplete']);generate.assert_not_awaited()
        self.assertNotIn('imagesComplete',prior['result']['spec'])
        self.assertTrue(saved[-1]['result']['spec']['imagesComplete'])

    async def test_finalization_without_diagnostics_is_not_skipped(self):
        generate=AsyncMock(return_value={'spec':{},'html':'base'})
        final=AsyncMock(return_value={'spec':{},'html':'illustrated'})
        result=await capture_generation(generate,'p','c','s',[],finalize=final)
        self.assertEqual(result['html'],'illustrated');final.assert_awaited_once()

    async def test_failed_current_guided_art_is_not_promoted_by_structural_recovery(self):
        from test_process_demo import process_demo
        from test_visual_thresholds import threshold_scene
        raw=process_demo();art=threshold_scene();art['nodes'][0]['attrs']['opacity']=0
        prior={'version':VERSION,'status':'failed','generationKey':generation_key('request','context',['p','m']),
               'plan':{'mechanic':'finite-rules-v1'},'result':{'spec':raw},'attempts':[{'document':json.dumps(art)}]}
        generate=AsyncMock(side_effect=AssertionError('Do not regenerate rules'));enrich=AsyncMock(side_effect=lambda result,*args:result)
        with diagnostic_scope(lambda record:None,[prior]):result=await capture_generation(generate,'request','context','session',['p','m'],enrich=enrich)
        self.assertNotIn('visual',result['spec']);enrich.assert_awaited_once();generate.assert_not_awaited()

    async def test_old_guided_art_reuses_rules_but_requests_new_planned_frames(self):
        from test_process_demo import process_demo
        from test_visual_thresholds import threshold_scene
        raw=process_demo();raw['visual']=threshold_scene()
        prior={'version':19,'status':'accepted','generationKey':generation_key('request','context',['p','m'],19),
               'plan':{'mechanic':'finite-rules-v1'},'result':{'spec':raw},'attempts':[{'document':json.dumps(raw['visual'])}]}
        generate=AsyncMock(side_effect=AssertionError('Do not regenerate rules'))
        enrich=AsyncMock(side_effect=lambda result,*args:result)
        with diagnostic_scope(lambda record:None,[prior]):result=await capture_generation(generate,'request','context','session',['p','m'],enrich=enrich)
        generate.assert_not_awaited();enrich.assert_awaited_once()
        self.assertNotIn('visual',result['spec']);self.assertTrue(result['spec']['verification']['guidedVisualRevalidationRequired'])
        self.assertEqual(result['spec']['actions'][0]['id'],raw['actions'][0]['id'])

    async def test_saved_scene_json_is_recompiled_without_another_ai_call(self):
        from test_rule_visuals import sales_visual
        raw=sales_visual();scene=raw.pop('visual');scene['nodes'][10]['attrs']['x']=760;raw['mechanic']='finite-rules-v1'
        prior={'version':14,'status':'accepted','generationKey':generation_key('request','context',['p','m'],14),
               'plan':{'mechanic':'finite-rules-v1'},'result':{'spec':raw},'attempts':[{'document':json.dumps(scene)}]}
        generate=AsyncMock(side_effect=AssertionError('No additional AI call required'))
        saved=[]
        with diagnostic_scope(saved.append,[prior]):result=await capture_generation(generate,'request','context','session',['p','m'],enrich=AsyncMock(side_effect=lambda result,*args:result))
        generate.assert_not_awaited();self.assertEqual(result['spec']['verification']['visualMode'],'illustrated')
        self.assertTrue(result['spec']['verification']['visualRecompiled'])

    async def test_new_visual_checks_preserve_the_previous_rules(self):
        from test_rule_visuals import sales_visual
        raw=sales_visual();raw['visual']['nodes'][10]['attrs'].update(x=170,y=305)
        prior={'version':13,'status':'accepted','generationKey':generation_key('request','context',['p','m'],13),
               'plan':{'mechanic':'finite-rules-v1'},'result':{'spec':raw}}
        generate=AsyncMock(side_effect=AssertionError('Do not regenerate rules for an art error'))
        saved=[]
        with diagnostic_scope(saved.append,[prior]):result=await capture_generation(generate,'request','context','session',['p','m'])
        generate.assert_not_awaited();self.assertNotIn('visual',result['spec'])
        self.assertTrue(result['spec']['verification']['visualRevalidationRequired'])

    async def test_revalidated_logic_can_receive_only_the_missing_visual_layer(self):
        from test_rule_simulators import fixtures
        raw=fixtures()[0]
        prior={'version':12,'status':'accepted','generationKey':generation_key('request','context',['p','m'],12),
               'plan':{'mechanic':'finite-rules-v1'},'result':{'spec':raw}}
        generate=AsyncMock(side_effect=AssertionError('Do not regenerate rules'))
        async def enrich(result,*args):
            result['spec']['visualNotice']='Camada visual tratada separadamente'
            return result
        visual=AsyncMock(side_effect=enrich);saved=[]
        with diagnostic_scope(saved.append,[prior]):
            result=await capture_generation(generate,'request','context','session',['p','m'],enrich=visual)
        generate.assert_not_awaited();visual.assert_awaited_once()
        self.assertEqual(saved[-1]['result']['spec']['visualNotice'],result['spec']['visualNotice'])

    async def test_prior_json_is_recompiled_without_ai_only_for_exact_input_and_current_proof(self):
        from test_rule_simulators import fixtures
        raw=fixtures()[0]
        prior={'version':11,'status':'failed','generationKey':generation_key('request','context',['p','m'],11),
            'plan':{'mechanic':'finite-rules-v1'},'attempts':[{'document':json.dumps(raw),'truncated':False}]}
        saved=[];generate=AsyncMock(side_effect=AssertionError('Revalidation must not call or charge AI'))
        with diagnostic_scope(saved.append,[prior]):
            result=await capture_generation(generate,'request','context','session',['p','m'])
        generate.assert_not_awaited()
        self.assertEqual(saved[-1]['version'],VERSION)
        self.assertEqual(saved[-1]['status'],'accepted')
        self.assertIn('createRuleEngine',result['html'])
        self.assertEqual(result['spec']['verification']['revalidatedFromVersion'],11)
        self.assertTrue(result['spec']['verification']['noSingleActionShortcut'])
        for change in ('context','version','truncated','html','unsafe'):
            record=copy.deepcopy(prior)
            context='context'
            if change=='context':context='changed'
            elif change=='version':record['version']=7
            elif change=='truncated':record['attempts'][0]['truncated']=True
            elif change=='html':record['attempts'][0]['document']='<script>globalThis.executed=true</script>'
            else:
                invalid=copy.deepcopy(raw);invalid['actions'][0]['effects']['confianca']='eval(1)'
                record['attempts'][0]['document']=json.dumps(invalid)
            fresh=AsyncMock(return_value={'html':'fresh','spec':{}})
            with diagnostic_scope(saved.append,[record]):
                await capture_generation(fresh,'request',context,'session',['p','m'])
            fresh.assert_awaited_once()

    async def test_failure_preserves_source_and_structured_issues_without_approval(self):
        saved=[]
        issue={'issue':'O botão não atualiza o estado','context':'Adicionar tarefa > editar duração','action':'Renderizar após a alteração'}
        async def generate(*args):
            record_attempt('<html>reprovado</html>',{'title':'Cronograma'},[issue], 'Falha concreta', 'revisão')
            raise ValueError('Falha concreta')
        with diagnostic_scope(saved.append):
            with self.assertRaisesRegex(ValueError,'Falha concreta'):
                await capture_generation(generate,'{"title":"Montando Seu Cronograma"}','Gestão do Tempo','session_8',['openai','test'])
        self.assertEqual(saved[-1]['status'],'failed')
        self.assertEqual(saved[-1]['attempts'][0]['document'],'<html>reprovado</html>')
        self.assertEqual(saved[-1]['attempts'][0]['issues'],[issue])
        self.assertNotIn('result',saved[-1])
        self.assertEqual(saved[0]['status'],'running')

    async def test_only_exact_reviewed_result_is_reused_and_not_by_another_scope(self):
        result={'html':'<html>aprovado</html>','spec':{'title':'Cronograma'}}
        generate=AsyncMock(return_value=result)
        saved=[]
        with diagnostic_scope(saved.append):
            await capture_generation(generate,'pedido','contexto','session_1',['openai','test'])
        cached=saved[-1]
        self.assertEqual(cached['status'],'accepted')
        with diagnostic_scope(saved.append,[cached]):
            reused=await capture_generation(generate,'pedido','contexto','session_1',['openai','test'])
            reused['spec']['title']='alterado'
            self.assertEqual(cached['result']['spec']['title'],'Cronograma')
            self.assertEqual(generate.await_count,1)
            await capture_generation(generate,'pedido','outro contexto','session_1',['openai','test'])
        self.assertEqual(generate.await_count,2)
        with diagnostic_scope(saved.append):
            await capture_generation(generate,'pedido','contexto','session_1',['openai','test'])
        self.assertEqual(generate.await_count,3)
        for invalid in [dict(cached,status='failed'),dict(cached,truncated=True),dict(cached,version=0)]:
            with diagnostic_scope(saved.append,[invalid]):
                await capture_generation(generate,'pedido','contexto','session_1',['openai','test'])
        self.assertEqual(generate.await_count,6)

    async def test_concurrent_captures_do_not_mix_documents(self):
        saved=[]
        async def generate(prompt,*args):
            await asyncio.sleep(0)
            record_attempt(prompt,{},[],review=prompt)
            return {'html':prompt,'spec':{}}
        with diagnostic_scope(saved.append):
            await asyncio.gather(*(capture_generation(generate,p,'context',p,['provider','model']) for p in ('one','two')))
        final=[record for record in saved if record['status']=='accepted']
        self.assertEqual(len(final),2)
        for record in final:
            self.assertEqual(record['attempts'][0]['document'],record['result']['html'])

    def test_retry_request_matches_storyboard_context_and_slide_index(self):
        session={'structure':{'modules':[{'title':'Planejamento','slides':[{'type':'content'},
            {'title':'Montando Seu Cronograma','type':'simulator','purpose':'Planejar tarefas'}]}]},
            'config':{'title':'Gestão do Tempo','depth':'intermediario'},'contentText':'Prazo, foco e prioridades.'}
        sources=simulator_sources(session)
        self.assertEqual(sources[0][0],1)
        prompt,context=simulator_request(sources[0][1],session['contentText'],session['config'])
        self.assertEqual(json.loads(context)['module'],'Planejamento')
        self.assertEqual(json.loads(prompt)['title'],'Montando Seu Cronograma')
        self.assertNotEqual(generation_key(prompt,context,['a','b']),generation_key(prompt,context,['a','c']))


class DiagnosticRouteTests(unittest.IsolatedAsyncioTestCase):
    def test_isolated_retry_includes_image_scope_and_storyboard_source_excerpt(self):
        source=Path(__file__).resolve().parents[1]/'routes/agent.py'
        tree=ast.parse(source.read_text(encoding='utf-8'))
        route=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='retry_simulator_diagnostic')
        work=next(n for n in route.body if isinstance(n,ast.FunctionDef) and n.name=='work')
        calls=[n for n in ast.walk(work) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)]
        request=next(n for n in calls if n.func.id=='simulator_request')
        self.assertEqual(request.args[1].func.id,'batch_source')
        context=next(n for n in ast.walk(work) if isinstance(n,ast.With))
        names=[item.context_expr.func.id for item in context.items]
        self.assertIn('diagnostic_scope',names);self.assertIn('image_scope',names)
        image=next(item.context_expr for item in context.items if item.context_expr.func.id=='image_scope')
        self.assertTrue(next(k.value.value for k in image.keywords if k.arg=='synchronous'))

    def namespace(self):
        source=Path(__file__).resolve().parents[1]/'routes/agent.py'
        tree=ast.parse(source.read_text(encoding='utf-8'))
        names={'_owned_diagnostic_session','get_simulator_diagnostics','_simulator_diagnostic_sink'}
        nodes=[node for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in names]
        for node in nodes:
            node.decorator_list=[]
        class HttpError(Exception):
            def __init__(self,status,detail):self.status_code=status;super().__init__(detail)
        from datetime import datetime,timezone,timedelta
        ns={'db':SimpleNamespace(agent_sessions=SimpleNamespace(find_one=AsyncMock(return_value=None))),
            'HTTPException':HttpError,'Depends':lambda x:None,'require_agent_access':None,
            'datetime':datetime,'timezone':timezone,'timedelta':timedelta}
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(source),'exec'),ns)
        return ns

    async def test_other_owner_cannot_access_diagnostics(self):
        ns=self.namespace()
        with self.assertRaises(ns['HTTPException']) as caught:
            await ns['_owned_diagnostic_session']('session',{'user_id':'other'})
        self.assertEqual(caught.exception.status_code,404)
        ns['db'].agent_sessions.find_one.assert_awaited_once_with({'id':'session','userId':'other'},{'_id':0})

    async def test_diagnostics_are_bounded_private_and_no_source_in_polling(self):
        ns=self.namespace()
        ns['db'].agent_sessions.find_one.return_value={'id':'session','userId':'owner'}
        cursor=Mock();cursor.sort.return_value=cursor;cursor.limit.return_value=cursor;cursor.to_list=AsyncMock(return_value=[])
        ns['db'].simulator_diagnostics=SimpleNamespace(find=Mock(return_value=cursor))
        ns['db'].simulator_diagnostic_runs=SimpleNamespace(find_one=AsyncMock(return_value=None))
        await ns['get_simulator_diagnostics']('session',False,{'user_id':'owner'})
        query,projection=ns['db'].simulator_diagnostics.find.call_args.args
        self.assertEqual(query['ownerId'],'owner')
        self.assertIn('expiresAt',query)
        self.assertEqual(projection['attempts.document'],0)
        self.assertEqual(projection['result'],0)
        cursor.limit.assert_called_once_with(3)

    async def test_finished_record_recovers_running_status_without_running_again(self):
        ns=self.namespace()
        now=ns['datetime'].now(ns['timezone'].utc)
        ns['db'].agent_sessions.find_one.return_value={'id':'session','userId':'owner'}
        terminal={'status':'failed','generatorSessionId':'session_visual_simulator_8','updatedAt':now,'error':'Indicador constante'}
        cursor=Mock();cursor.sort.return_value=cursor;cursor.limit.return_value=cursor;cursor.to_list=AsyncMock(return_value=[terminal])
        ns['db'].simulator_diagnostics=SimpleNamespace(find=Mock(return_value=cursor))
        ns['db'].simulator_diagnostic_runs=SimpleNamespace(find_one=AsyncMock(return_value={
            'status':'running','slideIndex':8,'runId':'run','updatedAt':now-ns['timedelta'](minutes=1)}),update_one=AsyncMock())
        result=await ns['get_simulator_diagnostics']('session',False,{'user_id':'owner'})
        self.assertEqual(result['run']['status'],'failed')
        self.assertEqual(result['run']['error'],'Indicador constante')
        ns['db'].simulator_diagnostic_runs.update_one.assert_awaited_once()

    def test_private_sink_has_expiry_and_never_modifies_storyboard_or_structure(self):
        ns=self.namespace()
        collection=Mock();database=SimpleNamespace(simulator_diagnostics=collection)
        record={'generationKey':'hash','version':VERSION,'status':'failed','attempts':[]}
        ns['_simulator_diagnostic_sink'](database,{'id':'session','userId':'owner'})(record)
        query,stored=collection.replace_one.call_args.args
        self.assertEqual(query,{'_id':'session:hash'})
        self.assertEqual(stored['ownerId'],'owner')
        self.assertEqual((stored['expiresAt']-stored['updatedAt']).days,7)
        self.assertNotIn('structure',stored)
        self.assertNotIn('storyboard',stored)


if __name__=='__main__':unittest.main()
