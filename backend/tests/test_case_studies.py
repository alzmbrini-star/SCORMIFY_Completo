import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from services.case_studies import validate_case, render_case, generate_case_study, storyboard_case_reference

REFERENCE = 'O feedback deve descrever comportamentos observáveis e seus impactos. O acordo de acompanhamento deve definir responsabilidades e prazos claros.'


def fixture():
    return dict(title='Feedback corretivo com evidências', context='Uma líder precisa tratar atrasos recorrentes sem desmotivar a equipe.',
        mission='Investigue os fatos e conduza a conversa até um acordo verificável.',
        metrics=['Clareza', 'Confiança', 'Compromisso'], debrief='Compare suas decisões com os fatos e planeje o acompanhamento.',
        evidence=[dict(id=f'e{i}', title=f'Registro {i}', text=f'Situação fictícia {i}: o prazo foi perdido após uma mudança de prioridade.',
                       sourceEvidence='O feedback deve descrever comportamentos observáveis e seus impactos.') for i in range(3)],
        decisions=[dict(title=f'Etapa {i}', question='Qual ação é mais fundamentada pelos fatos do caso?', evidenceIds=['e0','e1'],
            choices=[dict(label=f'Ação {i}.{j}', feedback=f'Consequência {j}: compare o impacto com os registros.',
                          quality=j, effects=[j*5,-j*2,j*3]) for j in range(3)]) for i in range(3)])


class CaseStudyTests(unittest.IsolatedAsyncioTestCase):
    def test_protected_case_fallback_uses_only_saved_teaching_from_exact_module(self):
        lesson={'id':'lesson','type':'content','elements':[{'type':'text','content':f'<p>{REFERENCE}</p><script>não usar</script>'}]}
        case={'id':'case','type':'case_study','moduleName':'Unidade'}
        other={'id':'other','type':'content','moduleName':'Unidade','elements':[{'type':'text','content':'Conteúdo de outro módulo. '*12}]}
        image={'id':'image','type':'content','sourceImageOnly':True,'elements':[{'type':'text','content':'Captura antiga. '*12}]}
        activity={'id':'activity','type':'quiz','elements':[{'type':'text','content':'Perguntas e gabarito. '*12}]}
        modules=[{'title':'Unidade','slides':[other]},{'title':'Unidade','slides':[lesson,image,activity,case]}]
        previous=[other,lesson,image,activity]
        baseline=copy.deepcopy((case,previous,modules))
        chosen=storyboard_case_reference('Técnicas eficazes',case,previous,modules)
        self.assertEqual(chosen,REFERENCE+'\n\nTécnicas eficazes')
        self.assertEqual((case,previous,modules),baseline)
        self.assertEqual(storyboard_case_reference(REFERENCE,case,[],modules),REFERENCE)
        self.assertEqual(storyboard_case_reference('Técnicas eficazes',case,[other,image,activity],modules),'Técnicas eficazes')
        duplicated=[*modules,{'title':'Outro','slides':[{'id':'lesson','type':'content'}]}]
        self.assertEqual(storyboard_case_reference('',case,previous,duplicated),'')

    async def test_too_short_reference_still_blocks_before_any_send(self):
        async def send(*args):
            self.fail('A fonte insuficiente não deve iniciar envio')
        with self.assertRaisesRegex(ValueError,'precisa de conteúdo didático'):
            await generate_case_study('Caso', 'Somente um título', send, 'local')

    async def test_storyboard_uses_the_checkpoint_before_the_case_without_regenerating_it(self):
        from services import ai_agent
        from services.agent_pilot_budget import active_pilot_budget
        teaching={'id':'7','title':'Abordagens Comuns','type':'content','sourceExcerpt':'Título breve'}
        case={'id':'8','title':'Técnicas Eficazes','type':'case_study','sourceExcerpt':'Técnicas eficazes'}
        structure={'totalSlides':2,'modules':[{'title':'Abordagens e técnicas','slides':[teaching,case]}]}
        saved={**teaching,'moduleName':'Abordagens e técnicas','elements':[{'type':'text','content':f'<p>{REFERENCE}</p>'}]}
        baseline=copy.deepcopy((structure,saved))
        cache=SimpleNamespace(load=AsyncMock(side_effect=[[copy.deepcopy(saved)],None]),
                              load_candidate=AsyncMock(return_value=None),save=AsyncMock())
        budget=SimpleNamespace(preserve_declared_types=True,check=Mock(),enter_batch=Mock())
        run_case=AsyncMock(return_value={'spec':{'context':'Caso de teste','mission':'Avalie as evidências'},'html':'<section>Estudo de caso</section>'})
        token=active_pilot_budget.set(budget)
        try:
            with patch.object(ai_agent,'ensure_coverage',side_effect=lambda planned,_:planned), \
                 patch.object(ai_agent,'_new_chat',side_effect=AssertionError('Nenhum provedor no teste')), \
                 patch('services.case_studies.generate_case_study',run_case):
                result=await ai_agent.generate_storyboard('local','Original breve',structure,{},checkpoint_store=cache)
        finally:
            active_pilot_budget.reset(token)
        self.assertIn(REFERENCE,run_case.await_args.args[1])
        self.assertEqual(run_case.await_count,1)
        self.assertEqual([s['id'] for s in result['slides']],['7','8'])
        self.assertEqual((structure,saved),baseline)
        self.assertEqual(budget.enter_batch.call_args.args[0],2)
        self.assertEqual(budget.enter_batch.call_count,1)

    def test_editorial_overruns_are_preserved_with_bounded_hard_limits(self):
        raw=fixture()
        raw.update(context='Contexto detalhado. '*100, mission='Uma missão contextualizada. '*20,
            debrief='Uma reflexão com consequências. '*35)
        raw['evidence'][0]['text']='Uma evidência fictícia contextualizada. '*30
        raw['decisions'][0]['choices'][0]['feedback']='Consequência explicada. '*35
        validated=validate_case(raw,REFERENCE)
        self.assertEqual(validated['context'],raw['context'].strip())
        self.assertEqual(validated['evidence'][0]['text'],raw['evidence'][0]['text'].strip())
        self.assertGreater(len(validated['debrief']),650)

    async def test_missing_text_and_excess_text_identify_the_exact_field_for_repair(self):
        for value, expected in [('', 'Campo obrigatório ausente'),(None,'Campo obrigatório ausente'),('x'*5001,'5001 caracteres; máximo 5000')]:
            bad=fixture();bad['context']=value
            with self.subTest(value=str(value)[:10]),self.assertRaisesRegex(ValueError,expected) as caught:
                validate_case(bad,REFERENCE)
            self.assertIn('context',str(caught.exception))
        bad=fixture();bad['decisions'][1]['choices'][2]['feedback']=''
        with self.assertRaisesRegex(ValueError,r'decisions\[1\].choices\[2\].feedback'):
            validate_case(bad,REFERENCE)
        requests=[]
        async def send(session,system,request):
            requests.append(json.loads(request))
            return json.dumps(bad if len(requests)==1 else fixture())
        await generate_case_study('Estrutura aplicada',REFERENCE,send,'test')
        self.assertIn('decisions[1].choices[2].feedback',requests[1]['repairError'])
        self.assertIn('previousResponse',requests[1])

    def test_generation_prompt_has_one_unambiguous_contract(self):
        from services.case_studies import PROMPT
        from services.human_simulators import HUMAN_PROMPT
        self.assertNotIn('"sourceEvidence":"trecho LITERAL',PROMPT)
        self.assertNotIn('"decisions":[',PROMPT)
        self.assertNotIn('"choices":[',HUMAN_PROMPT)
        self.assertIn('"sourceId"',PROMPT)
        self.assertIn('"risky":ACAO',HUMAN_PROMPT)

    async def test_fixed_decision_keys_and_server_selected_literal_sources(self):
        from services.case_studies import source_catalog
        original = fixture()
        evidence = {f'e{i+1}':dict(item,sourceId='source_1') for i,item in enumerate(original['evidence'])}
        for item in evidence.values(): item.pop('sourceEvidence'); item.pop('id')
        decisions = {}
        for key, item in zip(('investigate','decide','follow_up'),original['decisions']):
            decisions[key] = dict(item,evidenceIds=['e1','e2'],choices={
                strategy:dict(choice,quality=99) for strategy,choice in zip(('risky','partial','grounded'),item['choices'])})
        generated = dict(original,evidence=evidence,decisions=decisions)
        calls=[]
        async def send(session,system,request): calls.append(json.loads(request)); return json.dumps(generated)
        result=await generate_case_study('Caso de feedback',REFERENCE,send,'test')
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0]['requiredDecisionKeys'],['investigate','decide','follow_up'])
        self.assertEqual(result['spec']['evidence'][0]['sourceEvidence'],source_catalog(REFERENCE)[0]['text'])
        self.assertTrue(all({c['quality'] for c in d['choices']}=={0,1,2} for d in result['spec']['decisions']))

    def test_source_catalog_is_grounded_and_unknown_ids_still_rejected(self):
        from services.case_studies import source_catalog,compile_case_content
        reference=('Texto do curso com espaços e conceitos reais para fundamentar as decisões.\n' * 70)
        catalog=source_catalog(reference)
        self.assertTrue(catalog)
        for item in catalog:
            self.assertGreaterEqual(len(item['text']),24)
            self.assertLessEqual(len(item['text']),400)
            self.assertIn(item['text'], ' '.join(reference.split()))
        bad=fixture();bad['evidence'][0]['sourceId']='not-existing'
        with self.assertRaisesRegex(ValueError,'sourceCatalog'): compile_case_content(bad,catalog)
        bad=fixture();bad['decisions']={'investigate':bad['decisions'][0]}
        with self.assertRaisesRegex(ValueError,'follow_up'): compile_case_content(bad,catalog)

    async def test_repair_contains_failed_content_not_just_generic_error(self):
        calls=[]
        async def send(session,system,request):
            calls.append(json.loads(request))
            bad=fixture();bad['decisions']=bad['decisions'][:2]
            return json.dumps(bad if len(calls)==1 else fixture())
        await generate_case_study('Feedback',REFERENCE,send,'test')
        self.assertIn('três decisões',calls[1]['repairError'])
        self.assertEqual(len(json.loads(calls[1]['previousResponse'])['decisions']),2)
        self.assertEqual(calls[1]['sourceCatalog'],calls[0]['sourceCatalog'])

    def test_grounding_and_decision_validation(self):
        self.assertEqual(len(validate_case(fixture(), REFERENCE)['decisions']), 3)
        for field in ('source', 'answer', 'link'):
            bad = fixture()
            if field == 'source': bad['evidence'][0]['sourceEvidence'] = 'Este texto foi inventado fora do conteúdo do curso.'
            if field == 'answer': bad['decisions'][0]['choices'][0]['quality'] = 2
            if field == 'link': bad['decisions'][0]['evidenceIds'] = ['inexistente']
            with self.assertRaises(ValueError): validate_case(bad, REFERENCE)

    def test_offline_and_safe_data_rendering(self):
        spec = validate_case(fixture(), REFERENCE)
        spec['context'] = '</script><img src="https://invalid.example/image.png">'
        rendered = render_case(spec)
        self.assertNotIn(spec['context'], rendered)
        self.assertNotIn('<img ', rendered)
        self.assertNotIn('<script src=', rendered)
        self.assertNotIn('__CASE_DATA__', rendered)
        self.assertIn('data-case-study-version="2"', rendered)
        self.assertIn('createElementNS', rendered)

    async def test_repair_and_context_are_required(self):
        calls = []
        async def send(session, system, request):
            calls.append(request)
            return '{}' if len(calls) == 1 else json.dumps(fixture())
        result = await generate_case_study('Feedback corretivo', REFERENCE, send, 'test')
        self.assertEqual(len(calls), 2)
        self.assertIn(REFERENCE, calls[0])
        self.assertIn('case-data', result['html'])
        with self.assertRaises(ValueError):
            await generate_case_study('Caso', '', send, 'test')

    async def test_agent_replaces_broken_images_and_storyboard_uses_structured_case(self):
        from services import ai_agent
        from unittest.mock import patch
        async def send(*args): return json.dumps(fixture())
        case = {'type': 'case_study', 'title': 'Feedback corretivo', 'moduleName': 'Liderança',
                'elements': [{'type': 'html', 'htmlContent': '<html><body><img src="imagem-inexistente.jpg"></body></html>'}]}
        content = {'type': 'content', 'title': 'Princípios de feedback', 'moduleName': 'Liderança',
                   'elements': [{'content': '<p>' + REFERENCE + '</p>'}]}
        with patch.object(ai_agent, '_resilient_send', send):
            result = await ai_agent.generate_course_from_storyboard('test', {'slides': [content, case]},
                {'title': 'Liderança'}, media_config={'0': {'type': 'none'}})
            document = result['slides'][1]['elements'][0]['htmlContent']
            self.assertIn('data-case-study-version="2"', document)
            self.assertNotIn('imagem-inexistente.jpg', document)
            self.assertNotIn('__scormify_fit_v3', document)
            storyboard = await ai_agent.generate_storyboard('test', REFERENCE,
                {'modules': [{'title': 'Liderança', 'slides': [case]}]}, {'title': 'Liderança'})
            self.assertIn('data-case-study-version="2"', storyboard['slides'][0]['elements'][0]['htmlContent'])


if __name__ == '__main__': unittest.main()
