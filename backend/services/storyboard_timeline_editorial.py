"""Five explicit author-reviewed steps, never a reconstruction of the provider reply."""
import re

from services.comic_course import digest, enabled
from services.storyboard_timeline_diagnosis import diagnose_timeline


def editorial_view(receipt, source, config, stages, context):
    report = diagnose_timeline(receipt, source)
    if not enabled(config) or report['recoverable'] or report['format'] not in {
        'texto ou Markdown fora do JSON', 'resposta vazia',
    } or report['length'] > 120:
        raise ValueError('A substituição exige uma resposta curta ou vazia, sem etapas recuperáveis.')
    if not isinstance(stages, list) or len(stages) != 5:
        raise ValueError('São necessárias exatamente cinco etapas editoriais completas.')
    clean = []
    for stage in stages:
        if not isinstance(stage, dict) or set(stage) != {'label', 'text', 'example'}:
            raise ValueError('Informe só o título, o texto e o exemplo de cada etapa.')
        step = {}
        for key, low, high in (('label', 5, 90), ('text', 30, 600), ('example', 30, 600)):
            value = stage[key]
            if (not isinstance(value, str) or not low <= len(value) <= high or value != value.strip()
                    or any(ord(c) < 32 for c in value) or re.search(r'[<>]|https?://|\[IMG:|lorem ipsum', value, re.I)):
                raise ValueError('Cada etapa precisa conter somente texto completo, sem HTML, links ou instruções de mídia.')
            step[key] = value
        clean.append(step)
    if len({step['label'].casefold() for step in clean}) != 5 or len({step['text'].casefold() for step in clean}) != 5:
        raise ValueError('Os cinco títulos e textos precisam ser distintos.')
    preview = {'title': source['title'], 'format': 'substituição editorial', 'timeline': clean,
               'notRecovered': True, 'originalPreserved': True, 'readOnly': True, 'aiCalls': 0}
    return {**preview, 'previewId': digest({'editorial': 1, 'original': digest(receipt), 'sourceId': source['id'],
                                          'context': context, 'preview': preview})}
