import pytest
from services.comic_presentation import upgrade_html, STYLE, SCRIPT
from services.comic_course import _render_original


def render(*args, **kwargs):
    # Regression coverage of the legacy upgrade remains unchanged. New Agent
    # reader and migration are independently tested in test_comic_reader.py.
    return upgrade_html(_render_original(*args, **kwargs))


def sample():
    return {'panels':[{'scene':'A < B','caption':'Legenda preservada','dialogues':[{'kind':'speech','speaker':'Lucas','text':'Preciso às 16h.'}]} for _ in range(3)],
            'takeaway':'Converse com clareza','interaction':{'prompt':'Qual atitude?','correct':1,'choices':[{'text':'A','feedback':'Reveja'},{'text':'B','feedback':'Boa observação'}]}}


def test_visual_upgrade_preserves_all_data_and_existing_handlers():
    page=render(sample(),'Título',['https://example.com/1.png','https://example.com/2.png','https://example.com/3.png'],'Explicação salva')
    assert 'data-comic-course="v3"' in page
    assert page.count('Legenda preservada')==3
    assert page.count('Preciso às 16h.')==3
    assert all('https://example.com/'+str(i)+'.png' in page for i in (1,2,3))
    assert 'Explicação salva' in page and '"correct": 1' in page
    assert 'check.addEventListener' in page and 'feedback.hidden=false' in page
    assert 'Já li a história · Conferir entendimento' in page
    assert upgrade_html(page)==page
    assert page.count('id="comic-presentation-v3"')==1
    assert 'object-fit:contain' in STYLE and 'font-weight:700' in STYLE
    assert 'grid-auto-rows:auto' in STYLE and 'reserved-band' in SCRIPT
    assert '.comic-practice' in SCRIPT and "contains('bubble')" in SCRIPT
    assert 'localStorage' not in page and 'postMessage' not in page and 'fetch(' not in page


@pytest.mark.parametrize('source',['',None,'<html><body>Outro curso</body></html>','<body data-comic-course="v1"></body>'])
def test_reject_unknown_or_incomplete_html(source):
    with pytest.raises(ValueError):upgrade_html(source)


def test_existing_saved_hq_is_not_migrated():
    old='<html><body data-comic-course="v2"><p>Curso já editado</p></body></html>'
    assert upgrade_html(old)==old


def test_long_dialogue_stays_whole_without_narrative_or_paid_changes():
    lesson=sample()
    long='PalavraMuitoLongaSemEspaços'*40
    lesson['panels'][0]['dialogues']=[{'kind':'thought','speaker':'Lucas','text':long}]*3
    page=render(lesson,'Teste longo')
    assert page.count(long)==3
    assert 'overflow-wrap:anywhere' in page and 'height:auto' in STYLE
    assert 'line-clamp' not in page and 'text-overflow:ellipsis' not in page
    assert 'canvas' not in SCRIPT and 'FaceDetector' not in SCRIPT


def test_guide_describes_real_layout_safety_without_face_detection_or_migration():
    from services.creator_guide import GUIDE
    topic=next(t for t in GUIDE if t['id']=='agent-comic-course')
    text=' '.join(topic['steps'])
    for phrase in ['negrito por padrão','altura automática','balões dentro dos cenários','detecção de rostos','não reescreve nem migra','não há item extra']:
        assert phrase in text.casefold()


def test_generated_hq_omits_administrative_footer_but_keeps_teaching_and_interaction():
    page=render(sample(),'Lição',explanation='Explicação original preservada')
    for notice in ['Prática sem nota formal.','Não substitui quizzes, avaliações ou cenários.','Avance quando estiver pronto.']:
        assert notice not in page
    for preserved in ['Converse com clareza','Conceitos e explicação','Explicação original preservada',
                      'Já li a história · Conferir entendimento','id="check"','id="reset"','id="feedback"']:
        assert preserved in page
