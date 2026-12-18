"""Pure contracts for future HQ responses. No IO, providers or draft migration."""
import copy
import json
from services.comic_course import enabled, options, validate, digest
from services.resource_layouts import validate_layout, prepare_resource_slide


def preflight(slides, config, partial_fragment=False):
    if not enabled(config):
        return
    options(config)  # Invalid cast must fail before spending anything.
    if config.get('contentMode', 'create') != 'create':
        raise ValueError('HQ: use criação de curso novo; Modo Fiel e Estruturação Didática permanecem protegidos.')
    if config.get('slideLayouts') or config.get('lessonBlockSuggestions'):
        raise ValueError('HQ: desative layouts alternativos e pequenos blocos antes de gerar o Storyboard.')
    ids = [s.get('id') for s in slides]
    if not ids or not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('HQ: a estrutura precisa de IDs únicos antes da geração.')
    if not partial_fragment and not any(s.get('type') == 'content' for s in slides):
        raise ValueError('HQ: falta ao menos uma tela de conteúdo na estrutura.')
    for slide in slides:
        if slide.get('type') == 'content' and any(slide.get(k) for k in ('sourceImageOnly', 'guidedActivity', 'assessmentActivity')):
            raise ValueError('HQ: uma atividade ou imagem original protegida não pode ser convertida em quadrinho.')


def flashcard_prompt(batch, config, source):
    if not enabled(config) or len(batch) != 1 or batch[0].get('type') != 'flashcard':
        return None
    item = batch[0]
    return f'''REVISÃO POR FLASHCARDS — contrato exclusivo, sem desenhar HTML ou HQ.
Curso: {config.get('title', '')}. Fonte de ensino a revisar:
{source}
Retorne somente um objeto JSON com slides e exatamente este slide:
{json.dumps({k: item.get(k, '') for k in ('id', 'title', 'type', 'moduleName', 'purpose')}, ensure_ascii=False)}
Inclua resourceLayout={{"kind":"cards","title":{json.dumps(item.get('title', ''), ensure_ascii=False)},
"intro":"orientação curta","items":[{{"front":"pergunta específica","back":"resposta completa fundamentada no material"}}]}}.
Use pelo menos SEIS cartões distintos e significativos. O exemplo mostra só a forma de um item,
não a quantidade do conjunto. Cubra o ensino anterior; preserve ressalvas e números da fonte.
Não invente regras, exemplos de empresas reais ou afirmações para completar a quantidade.
Não repita a mesma pergunta/definição. Se a fonte for insuficiente, explicite a lacuna para revisão.
Não inclua comicLesson, falas, quadros, imagens, CSS ou JavaScript. elements: [] e quizQuestions: [].
O servidor monta os cartões coloridos, a virada, paginação, contagem real e revisão dos marcados.
Antes de responder, conte os itens: nenhum cartão anunciado pode estar ausente.'''


def normalize_response(slides, requested, config, allow_panel_split=True):
    """Copy only. Received candidate text stays immutable in its existing store."""
    if not enabled(config):
        return slides
    result = copy.deepcopy(slides)
    for item, source in zip(result, requested):
        if item.get('id') != source.get('id') or item.get('type') != source.get('type'):
            raise ValueError('HQ: a resposta precisa manter IDs e tipos da estrutura, inclusive atividades independentes.')
        if source.get('type') == 'content':
            original = item.get('comicLesson')
            spec = copy.deepcopy(original)
            panels = spec.get('panels') if isinstance(spec, dict) else None
            if allow_panel_split and isinstance(panels, list) and len(panels) == 1:
                panel = panels[0]
                lines = panel.get('dialogues') if isinstance(panel, dict) else None
                if isinstance(lines, list) and 2 <= len(lines) <= 3:
                    spec['panels'] = [dict(copy.deepcopy(panel), dialogues=[copy.deepcopy(line)]) for line in lines]
                    # Full original validation still applies: known cast, complete
                    # interaction, meaningful teaching and 2–3 legitimate panels.
                    spec = validate(spec, config)
                    item['comicLesson'] = spec
                    item['comicNormalization'] = {'version': 1, 'kind': 'split-existing-dialogues',
                        'sourceDigest': digest(original), 'resultDigest': digest(spec), 'aiCalls': 0}
            validate(item.get('comicLesson'), config)
        elif source.get('type') == 'flashcard':
            candidate = item.get('resourceLayout')
            if candidate is None:
                # Recover only genuine inert front/back data from known legacy
                # shapes; no JS execution, invented cards or placeholder deck.
                try:candidate = prepare_resource_slide(item)['resourceLayout']
                except (ValueError,TypeError,KeyError) as exc:
                    raise ValueError('Flashcards HQ: faltam os dados completos de resourceLayout; resposta preservada para revisão sem reenvio.') from exc
            layout = validate_layout(candidate)
            if layout['kind'] != 'cards' or layout['title'] != source.get('title') or len(layout['items']) < 6:
                raise ValueError('Flashcards HQ: informe ao menos seis cartões completos com o título solicitado; não será feita outra chamada.')
            fronts = [' '.join(v['front'].casefold().split()) for v in layout['items']]
            backs = [' '.join(v['back'].casefold().split()) for v in layout['items']]
            if len(set(fronts)) != len(fronts) or len(set(backs)) != len(backs):
                raise ValueError('Flashcards HQ: perguntas e respostas repetidas não completam um conjunto; revise a resposta salva sem reenvio.')
            item['resourceLayout'] = layout
    return result
