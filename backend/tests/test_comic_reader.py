import copy
import json
import re

from bs4 import BeautifulSoup
from services.comic_course import _render_original, render as agent_render
from services.comic_reader import extract, plan, render, fingerprint, _reading_sections


def lesson():
    return {'panels':[{'scene':'Cena '+str(i),'caption':'Legenda '+str(i),
                      'dialogues':[{'kind':'speech','speaker':'Lucas','text':'Fala completa '+str(i)}]} for i in range(2)],
            'takeaway':'Síntese original','interaction':{'prompt':'Qual atitude?', 'correct':1,
                'choices':[{'text':'A','feedback':'Reveja.'},{'text':'B','feedback':'Correto.'}]}}


def slide(ident):
    return {'id':ident,'title':ident,'autoAdvance':False,'elements':[{'id':'e'+ident,'type':'html','width':1920,'height':820,
        'htmlContent':_render_original(lesson(),ident,['/api/projects/p/assets/ai_img_123456789abc.png']*2,'Explicação original '*100)}]}


def test_migration_conserves_all_questions_prose_images_and_protected_slides():
    protected={'id':'assessment','elements':[{'id':'a','type':'assessment','assessmentConfig':{'points':7,'questions':['q']}}]}
    course={'slides':[slide('s1'),slide('s2'),protected,slide('s3')],'quizQuestions':[{'points':5}]}
    before=copy.deepcopy(course)
    updated,rows=plan(course)
    assert course==before and len(updated['slides'])==3 and len(rows)==2
    assert updated['slides'][1]==protected and updated['quizQuestions']==course['quizQuestions']
    assert rows[0]['sources']==[1,2] and rows[1]['sources']==[4]
    assert (updated['slides'][0]['width'],updated['slides'][0]['height'])==(1920,1080)
    assert updated['slides'][0]['elements'][0]['height']==1080
    for row in rows:
        doc=row['html'];soup=BeautifulSoup(doc,'html.parser')
        assert soup.select('.practice') and all(not s.select('img') for s in soup.select('.practice,.reading'))
        assert all(s.has_attr('hidden') for s in soup.select('.screen')[1:])
        assert 'Quadro ' not in soup.get_text() and 'Já li a história' not in soup.get_text()
        assert 'Explicação original' in doc and 'Síntese original' in doc and 'Fala completa' in doc
        assert 'data-comic-image-profile="light-v1"' in doc
        assert 'setInterval' not in doc and 'localStorage' not in doc
        payload=json.JSONDecoder().raw_decode(doc.split('const questions=',1)[1])[0]
        assert all(q==lesson()['interaction'] for q in payload)
    assert plan(updated)[1]==[] and fingerprint(updated)!=fingerprint(course)


def test_native_resources_and_references_are_protected():
    a=slide('s1');a['audioUrl']='/saved.mp3'
    b=slide('s2');b['elements'].append({'id':'link','type':'button','targetSlideId':'s3'})
    course={'slides':[a,b,slide('s3'),slide('s4')],'guidedPath':{'next':'s4'}}
    updated,rows=plan(course)
    assert updated['slides'][:2]==course['slides'][:2]
    assert len(updated['slides'])==4 and all(len(row['sources'])==1 for row in rows)


def test_new_agent_uses_reader_but_legacy_pages_are_not_automigrated():
    page=agent_render(lesson(),'Tema')
    assert 'comic-reader-v4' in page and 'data-comic-image-profile="light-v1"' in page
    assert 'object-fit:contain' in page and 'font-weight:800' in page
    assert 'position:absolute' not in page.split('.bubble{',1)[1].split('}',1)[0]
    source=_render_original(lesson(),'Tema')
    assert 'data-comic-reader' not in source


def test_reused_art_has_one_panel_with_all_original_dialogue_and_no_separate_band():
    original=extract(_render_original(lesson(),'Tema',['/api/projects/p/assets/a.png']*2))
    before=copy.deepcopy(original)
    page=render([original],'lateral')
    soup=BeautifulSoup(page,'html.parser')
    assert len(soup.select('.scene'))==1 and len(soup.select('.scene .bubble'))==2
    assert all(d['text'] in page for p in original['panels'] for d in p['dialogues'])
    assert 'position:absolute' in page.split('.scene>.dialogues{',1)[1].split('}',1)[0]
    assert original==before and 'scene.style.minHeight' in page


def test_long_text_and_malicious_copy_are_not_cut_or_executable():
    value=extract(_render_original(lesson(),'T'))
    value['panels'][0]['dialogues'][0]['text']='Longa '*500+'<script>alert(1)</script>'
    value['question']['choices'][0]['feedback']='</script><script>bad()</script>'
    page=render([value])
    assert 'Longa '*500 in page and '<script>alert(1)' not in page and '<script>bad()' not in page
    assert '\\u003c/script\\u003e' in page and 'line-clamp' not in page


def test_names_are_centered_with_padding_and_dialogue_is_modestly_smaller():
    page=agent_render(lesson(),'Tema')
    assert 'clamp(16px,1.25vw,26px)' in page and 'font-weight:800' in page
    assert 'padding:17px 22px;border-radius:24px' in page
    assert 'text-align:center' in page.split('.scene .bubble small{',1)[1].split('}',1)[0]
    assert 'Fala completa' in page and '<small>Lucas</small>' in page


def test_light_profile_is_opt_in_and_does_not_touch_original(tmp_path):
    from PIL import Image
    from services.comic_export_images import light_image,prepare_comic_export_images
    root=tmp_path/'assets';root.mkdir();name='ai_img_123456789abc.png'
    source=root/name;Image.new('RGB',(2000,1600),'teal').save(source,compress_level=0)
    before=source.read_bytes();light=light_image(source)
    with Image.open(light) as image: assert image.size==(1440,1152)
    assert source.read_bytes()==before and light.stat().st_size<len(before)*.1
    doc=agent_render(lesson(),'Tema',['/api/projects/p/assets/'+name]*2)
    exported=prepare_comic_export_images(doc,root)
    assert exported.count('data:image/webp;base64,')==1
    assert '/api/projects/' not in exported and source.read_bytes()==before


def test_agent_reads_explanation_headings_and_lists_without_image_instructions():
    source = lesson()
    doc = agent_render(source, 'Título genérico', ['/api/projects/p/assets/same.png']*2,
                       explanation_html='<h2>Papel do RH</h2><p>Dani propõe <strong>um novo currículo</strong>.</p>'
                       '<p>Como medir a aplicação?</p><ul><li>Observe a prática.</li><li>Compare resultados.</li></ul>'
                       '<p>[IMG:Pessoa numa reunião]</p><script>não renderizar</script>')
    soup = BeautifulSoup(doc, 'html.parser')
    reading = soup.select_one('.reading')
    assert reading.h2.get_text() == 'Papel do RH'
    assert 'Dani propõe um novo currículo.' in reading.get_text(' ', strip=True)
    assert [li.get_text() for li in reading.select('li')] == ['Observe a prática.', 'Compare resultados.']
    assert reading.select_one('.reading-insight').get_text(' ', strip=True) == 'Ideia-chave: Síntese original'
    assert 'Legenda 0' not in reading.get_text() and 'Legenda 0' in soup.select_one('.scene img')['aria-label']
    assert 'Pessoa numa reunião' not in doc and 'não renderizar' not in doc
    assert soup.select_one('.practice legend').get_text() == source['interaction']['prompt']


def test_reading_pages_never_split_a_sentence_or_repeat_an_exact_takeaway():
    long = 'Esta é uma frase completa ' + 'com mais palavras ' * 42 + 'sem cortes.'
    pages = list(_reading_sections({'title': 'Tema', 'explanationBlocks': [
        ('p', long), ('p', 'Verifique as evidências. Confira o resultado.')],
        'takeaway': 'Verifique as evidências.'}))
    assert len(pages) == 2
    assert long.strip() in pages[0]
    assert 'Verifique as evidências. Confira o resultado.' in pages[1] and 'Ideia-chave' not in pages[1]


def test_reader_uses_complete_heading_instead_of_truncated_slide_title():
    truncated = 'A KT-Didaxis conecta planejamento e acompanhamento da...'
    structured = list(_reading_sections({'title':truncated,'explanationBlocks':[
        ('heading','Como os recursos da KT-Didaxis se conectam'), ('p','Veja a lógica do percurso.')]}))
    assert '<h2>Como os recursos da KT-Didaxis se conectam</h2>' in structured[0]
    assert truncated not in structured[0]
    assert '<h2>Entenda o conceito</h2>' in next(_reading_sections({'title':truncated,'explanation':'Conheça o percurso.'}))
