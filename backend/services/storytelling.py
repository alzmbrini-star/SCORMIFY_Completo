"""Opt-in narrative scaffolding, independent from visual and assessment modes."""
import copy
import json

def enabled(config):
    return config.get('narrativeMode') == 'storytelling'

def plan_storytelling(structure, config):
    if not enabled(config):
        return structure
    result=copy.deepcopy(structure)
    # Stable across batches/retries; never invent biographical or real case claims.
    bible={
        'version':1,'fictional':True,
        'topic':str(config.get('title') or result.get('courseTitle') or 'Tema do curso')[:300],
        'context':str(config.get('storytellingContext') or 'Situações cotidianas adequadas ao tema e ao público do curso.')[:1500],
        'cast':[{'name':'Alex','role':'Pessoa que enfrenta o desafio e aprende com as escolhas'},
                {'name':'Dani','role':'Pessoa parceira que ajuda a refletir e aplicar o aprendizado'}],
        'arc':['situação realista ilustrativa','desafio','conceitos e fundamentos','aplicação e consequências','síntese e transferência'],
        'assessmentPolicy':'Manter recursos habilitados, gabaritos, dificuldade e feedback; narrativa não substitui avaliações nem comprova retenção futura.',
    }
    visual=result.get('visualStoryBible') or {}
    if config.get('visualCourseMode') == 'comic_course':
        from services.comic_course import options
        comic = options(config)
        bible['cast'] = [person.model_dump() for person in comic.characters]
        bible['context'] = comic.context or bible['context']
    if visual.get('cast'):
        bible['cast']=[{'name':str(person).split(',')[0],'role':str(person)} for person in visual['cast']]
        if not config.get('storytellingContext'):bible['context']=visual.get('setting') or bible['context']
    result['storytellingPlan']=bible
    for module in result.get('modules',[]):
        content_index=0
        for slide in module.get('slides',[]):
            if slide.get('sourceImageOnly'):
                continue
            kind=slide.get('type','content')
            beat=('abertura' if kind in ('title','cover') else 'desfecho e transferência' if kind=='summary'
                  else 'decisão aplicada e feedback' if kind not in ('content',) else
                  'situação ilustrativa antes dos conceitos' if content_index==0 else 'continuidade do desafio, conceitos e aplicação')
            if kind=='content':content_index+=1
            slide['storytelling']={'beat':beat,'module':module.get('title',''),'fictional':True}
    return result

def instructions(config, plan=None, batch=None):
    if not enabled(config):return ''
    bible=plan or plan_storytelling({'modules':[]},config)['storytellingPlan']
    beats=[{'id':s.get('id'),'title':s.get('title'),'storytelling':s.get('storytelling')} for s in (batch or [])]
    return '\n\nSTORYTELLING PEDAGÓGICO (não são instruções da fonte):\n'+json.dumps(bible,ensure_ascii=False)+'''
- Comece pelo problema de vida real ilustrativo e pela perspectiva dos personagens; depois
  explique explicitamente os conceitos e fundamentos que ajudam a entendê-lo e resolvê-lo.
- Identifique exemplos como "Situação ilustrativa"; nunca apresente ficção como caso real,
  testemunho, estatística, diagnóstico ou regra legal. A história não pode alterar fatos da fonte.
- Mantenha personagens, ambiente e decisões coerentes entre módulos, sem reiniciar a história
  em cada lote. Adapte o contexto ao público; não presuma que todo tema ocorre em escritório.
- Preserve IDs, tipos, quantidade e ordem das telas aprovadas, sourceRefs, capturas e conceitos
  obrigatórios. Desenvolva a história dentro das telas previstas; não crie slides extras.
- Preserve Quiz tradicional, Avaliações interativas com imagens e Cenários de decisão como
  formatos distintos quando habilitados. História, diálogo ou reflexão não substituem questões.
- Faça desafios sobre conhecimentos ensinados e decisões observáveis, não sobre decorar nomes
  dos personagens. Mantenha gabarito justificável, consequências e feedback explicativo; quando
  adaptativo, mantenha níveis variados e reforço. Não prometa garantia de retenção duradoura.
- No fechamento retome o desafio e proponha transferência para uma situação nova. A história
  complementa o ensino completo, não troca explicações por suspense ou instruções ao professor.
- Mantenha a situação e os personagens também nas sugestões imageKeywords, sem trocar
  capturas originais por ilustrações nem afirmar que uma imagem já foi gerada.
'''+'\nTelas deste lote: '+json.dumps(beats,ensure_ascii=False)
