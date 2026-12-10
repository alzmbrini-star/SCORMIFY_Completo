"""Validate new generated question data without converting saved assessments."""
TYPES = ('single_choice', 'multiple_choice', 'ordering', 'categorization')


def instructions():
    return ('[VARIED_ASSESSMENT_TYPES] Inclua type em cada questão: single_choice (escolha simples), '
        'multiple_choice (múltipla seleção), ordering (ordenar etapas) ou categorization (classificar). '
        'Com duas ou mais questões use ao menos dois tipos diferentes adequados à fonte; com três ou mais prefira três tipos. '
        'Não invente uma sequência quando a fonte não ensinar ordem: use classificação ou múltipla seleção. '
        'single_choice: options:[textos], correct:índice inteiro de uma única alternativa correta. '
        'multiple_choice: options:[textos], correctIndices:[índices de pelo menos duas corretas], com ao menos uma incorreta. '
        'ordering: items:[textos das etapas], correctOrder:[todos os índices das etapas na ordem correta, uma vez cada]. '
        'categorization: targets:[nomes das categorias], items:[textos dos cartões], itemTargets:[índice da categoria correta de cada cartão]. '
        'Os índices começam em zero. Inclua title,prompt,explanation,difficulty,learningObjective,reinforcement em todos os tipos. '
        'Não inclua mídia ou URLs; será uma imagem de apoio por questão, se aprovada, não uma imagem por alternativa. '
        'Se o esquema estruturado exigir campos dos outros tipos, retorne listas vazias e correct:0 nesses campos não aplicáveis.')


def normalise_question(raw, ident, text):
    kind = raw.get('type') or 'single_choice'  # Legacy generated JSON remains readable.
    if kind not in TYPES:
        raise ValueError('Tipo de questão não suportado: use single_choice, multiple_choice, ordering ou categorization.')

    def entries(name, maximum):
        values = raw.get(name)
        if not isinstance(values, list) or not 2 <= len(values) <= maximum:
            raise ValueError(f'{name}: inclua de dois a {maximum} textos.')
        return [text(v, 600) for v in values]

    def indices(values, size):
        if not isinstance(values, list) or any(type(v) is not int or not 0 <= v < size for v in values):
            raise ValueError('Gabarito contém índices inválidos.')
        if len(set(values)) != len(values):
            raise ValueError('O gabarito não pode repetir índices.')
        return values

    out = {'id': ident, 'type': kind, 'media': None, 'points': 1}
    if kind in ('single_choice', 'multiple_choice'):
        options = entries('options', 6)
        correct = indices([raw.get('correct')], len(options)) if kind == 'single_choice' else indices(raw.get('correctIndices'), len(options))
        if kind == 'multiple_choice' and not 2 <= len(correct) < len(options):
            raise ValueError('Múltipla seleção precisa de pelo menos duas corretas e uma incorreta.')
        out.update(options=[{'id': 'op_'+str(i), 'text': value, 'isCorrect': i in correct} for i, value in enumerate(options)],
                   instructions='Selecione a alternativa correta.' if kind == 'single_choice' else 'Selecione todas as alternativas corretas.')
    elif kind == 'ordering':
        items = entries('items', 8)
        correct = indices(raw.get('correctOrder'), len(items))
        if len(correct) != len(items):
            raise ValueError('A ordem correta deve conter todas as etapas uma única vez.')
        out.update(items=[{'id': 'item_'+str(i), 'text': value} for i, value in enumerate(items)],
                   correctOrder=['item_'+str(i) for i in correct], instructions='Organize as etapas na ordem correta.')
    else:
        items, targets = entries('items', 8), entries('targets', 6)
        if len(set(targets)) != len(targets):
            raise ValueError('Use categorias distintas.')
        answers = raw.get('itemTargets')
        if not isinstance(answers, list) or len(answers) != len(items) or any(type(v) is not int or not 0 <= v < len(targets) for v in answers) or len(set(answers)) < 2:
            raise ValueError('Cada cartão precisa de uma categoria correta; use pelo menos duas categorias.')
        out.update(targets=[{'id': 'target_'+str(i), 'label': value} for i, value in enumerate(targets)],
                   items=[{'id': 'item_'+str(i), 'text': value, 'correctTarget': 'target_'+str(answers[i])} for i, value in enumerate(items)],
                   instructions='Associe cada cartão à categoria correta.')
    return out


def validate_variety(questions, enabled):
    if enabled and len(questions) >= 2 and len({q['type'] for q in questions}) < 2:
        raise ValueError('A avaliação com imagens precisa de pelo menos dois tipos de questão adequados à fonte. Não converta respostas: desenvolva questões distintas.')
