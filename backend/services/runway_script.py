"""Local DOCX script parsing. No provider calls and no authored code execution."""
import re
from services.gamma_documents import extract_document, DocumentError

HEADER = re.compile(r'^\s*(?:cena|scene)\s+(\d+)\s*(?:[.:\-–—]\s*)?(.*)$', re.I)


def parse_script(text):
    scenes, current, preamble = [], None, []
    for line in text.splitlines():
        header = HEADER.fullmatch(line)
        if header:
            current = {'title': header[2].strip() or 'Cena '+header[1], 'visual': '', 'narration': '', 'duration': 10}
            scenes.append(current)
            current['_field'] = 'visual'
            continue
        if current is None:
            if line.strip(): preamble.append(line)
            continue
        field = re.match(r'^\s*(visual|descrição|descricao|ação|acao|narração|narracao|fala|duração|duracao)\s*:\s*(.*)$', line, re.I)
        if field:
            key, value = field.groups()
            if key.lower() in ('duração', 'duracao'):
                seconds = re.fullmatch(r'(5|10)\s*(?:s|segundos?)?', value.strip(), re.I)
                if not seconds: raise DocumentError('Use duração de 5 ou 10 segundos por cena. Nenhum texto foi cortado.')
                current['duration'] = int(seconds[1]); continue
            current['_field'] = 'narration' if key.lower() in ('narração', 'narracao', 'fala') else 'visual'
            line = value
        key = current['_field']
        current[key] = (current[key]+'\n'+line).strip()
    if not scenes:
        scenes = [{'title':'Cena 1', 'visual':text, 'narration':'', 'duration':10}]
        warning = 'Não encontramos marcadores Cena 1, Cena 2. Divida o texto em pelo menos duas cenas antes de salvar.'
    else:
        warning = 'Confira ordem, títulos, descrição visual e fala. Texto sem rótulo foi mantido como descrição visual, não como narração.'
    if len(scenes)>30: raise DocumentError('O roteiro excede 30 cenas. Divida o documento; nenhuma cena foi descartada.')
    for scene in scenes: scene.pop('_field', None)
    return {'scenes':scenes, 'preamble':'\n'.join(preamble), 'warning':warning}


def import_docx(name, raw):
    if not name.lower().endswith('.docx'): raise DocumentError('Envie roteiro Word .docx; arquivos .doc e .docm não são aceitos.')
    source = extract_document(name, raw)
    return {**source, **parse_script(source['text']), 'sourceName':name, 'generated':False}


def validate_sequence(board, complete=False):
    if board['model']!='gen4.5': raise ValueError('Roteiro sequencial usa Runway Gen-4.5, sem geração adicional de imagens.')
    if board['characters']: raise ValueError('Este fluxo não gera referências de personagens; descreva-os em cada cena.')
    if not 2<=len(board['scenes'])<=30: raise ValueError('Defina de 2 a 30 cenas em sequência.')
    if sum(s['duration'] for s in board['scenes'])>300: raise ValueError('O vídeo deve ter até 5 minutos.')
    for i,scene in enumerate(board['scenes']):
        if complete and len(scene['visual'].strip())<15: raise ValueError(f'Complete a descrição visual da cena {i+1}, com pelo menos 15 caracteres.')
        if scene['speaker']!='narrator': raise ValueError('Este fluxo usa uma voz de narrador, sem elenco de vozes.')
        if board.get('narrationEnabled') and complete and not scene['narration'].strip(): raise ValueError(f'Complete a narração da cena {i+1} ou desative a narração.')
        if board.get('narrationEnabled') and len(scene['narration'])>(55 if scene['duration']==5 else 110):
            raise ValueError(f'Cena {i+1}: divida ou reduza a fala para caber em {scene["duration"]} segundos; nada será cortado automaticamente.')
    return board
