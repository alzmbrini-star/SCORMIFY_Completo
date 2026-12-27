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


def inspect_flashcard_envelope(response, source, config):
    """Read a complete deck from a single-slide reply in an alternate JSON shape.

    The caller must first prove that this response is bound to the exact, paid
    single-slide request. This does not salvage truncated JSON or fill cards.
    """
    if (not enabled(config) or source.get('type') != 'flashcard' or not source.get('id')
            or not source.get('title') or not isinstance(response, str) or len(response) > 200000):
        raise ValueError('A prévia de formato exige uma resposta curta de um slide de flashcards identificado.')

    def unique_object(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):
            raise ValueError('Há campos duplicados na resposta salva.')
        return value

    text = response.strip()
    if text.startswith('```') and text.endswith('```') and '\n' in text:
        text = text.split('\n', 1)[1][:-3].strip()
    try:
        raw = json.loads(text, object_pairs_hook=unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError('A resposta não contém um objeto JSON íntegro que possa ser aberto sem completar conteúdo.') from exc

    if isinstance(raw, list):
        item = raw[0] if len(raw) == 1 else None
        kind = 'lista com um único slide'
    elif isinstance(raw, dict) and 'slides' in raw:
        if isinstance(raw['slides'], list) and len(raw['slides']) == 1:
            item = raw['slides'][0]
        else:
            item = raw['slides'] if isinstance(raw['slides'], dict) else None
        kind = 'campo slides'
    elif isinstance(raw, dict) and 'slide' in raw:
        item, kind = raw['slide'], 'campo slide'
    else:
        item, kind = raw, 'objeto direto'
    if not isinstance(item, dict):
        raise ValueError('Não há um único slide identificável na resposta recebida.')

    title = source['title']
    card_keys = {'kind', 'title', 'intro', 'items'}
    if set(item) <= card_keys and item.get('kind') == 'cards':
        layout, kind = item, 'cartões enviados diretamente'
    elif set(item) == {'resourceLayout'}:
        layout, kind = item['resourceLayout'], 'cartões no campo resourceLayout'
    else:
        if (item.get('id'), item.get('title'), item.get('type')) != (source['id'], title, 'flashcard'):
            raise ValueError('O ID, o título ou o tipo da resposta não corresponde ao slide solicitado.')
        layout = item.get('resourceLayout')
    if not isinstance(layout, dict) or layout.get('title') != title or layout.get('kind') != 'cards':
        raise ValueError('Não há uma composição de flashcards com o título exato do slide solicitado.')
    slide = {'id': source['id'], 'title': title, 'type': 'flashcard', 'resourceLayout': layout}
    checked = normalize_response([slide], [source], config, allow_panel_split=False)[0]['resourceLayout']
    return {'title': title, 'format': kind, 'deck': checked, 'readOnly': True, 'generated': False, 'applied': False}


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
