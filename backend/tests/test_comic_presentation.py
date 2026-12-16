import pytest
from services.comic_presentation import upgrade_html, STYLE, SCRIPT
from services.comic_course import render


def sample():
    return {'panels':[{'scene':'A < B','caption':'Legenda preservada','dialogues':[{'kind':'speech','speaker':'Lucas','text':'Preciso às 16h.'}]}]*3,
            'takeaway':'Converse com clareza','interaction':{'prompt':'Qual atitude?','correct':1,'choices':[{'text':'A','feedback':'Reveja'},{'text':'B','feedback':'Boa observação'}]}}


def test_visual_upgrade_preserves_all_data_and_existing_handlers():
    page=render(sample(),'Título',['https://example.com/1.png','https://example.com/2.png','https://example.com/3.png'],'Explicação salva')
    assert 'data-comic-course="v2"' in page
    assert page.count('Legenda preservada')==3
    assert page.count('Preciso às 16h.')==3
    assert all('https://example.com/'+str(i)+'.png' in page for i in (1,2,3))
    assert 'Explicação salva' in page and '"correct": 1' in page
    assert 'check.addEventListener' in page and 'feedback.hidden=false' in page
    assert 'Já li a história · Conferir entendimento' in page
    assert upgrade_html(page)==page
    assert page.count('id="comic-presentation-v2"')==1
    assert 'object-fit:cover' in STYLE and 'inset:0' in STYLE
    assert '.comic-practice' in SCRIPT and "contains('bubble')" in SCRIPT
    assert 'localStorage' not in page and 'postMessage' not in page and 'fetch(' not in page


@pytest.mark.parametrize('source',['',None,'<html><body>Outro curso</body></html>','<body data-comic-course="v1"></body>'])
def test_reject_unknown_or_incomplete_html(source):
    with pytest.raises(ValueError):upgrade_html(source)
