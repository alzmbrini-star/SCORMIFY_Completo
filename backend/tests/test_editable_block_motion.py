import copy,json,zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from bs4 import BeautifulSoup
import pytest
from services.lesson_block_motion import changed,plan,MARKER,CONFIG_ID,single_page_document
from services.editor_didactic_chat import handle
from services.single_page_exporter import generate_single_page_html
from services.scorm_single_page_exporter import export_single_page_scorm_package

HTML='''<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;font-family:Arial;background:#fff;color:#172744}.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;padding:18px}.card{background:#eaf2ff;padding:12px;border-radius:12px}h2{font-size:22px;margin:0 0 10px}p{font-size:16px;line-height:1.5}img{width:40px;height:40px}</style></head><body><div class="grid"><section class="card"><h2>Observe os fatos</h2><p>Escute <strong style="color:#b45309">antes de julgar</strong>.</p><p><a href="https://example.com/ajuda" target="_blank">Consultar material</a></p></section><section class="card"><h2>Pergunte e valide</h2><p>Confirme sua compreensão com respeito.</p><img alt="Imagem original" src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=" /></section></div></body></html>'''
def fixture():
    return {'id':'local-editable','name':'QA · textos e HTML','enableVlibras':False,'course':{'slides':[
      {'id':'s','title':'Texto e layout editáveis','width':960,'height':540,'duration':6,'background':'#f4f7fc','elements':[
        {'id':'native','type':'text','x':20,'y':30,'width':260,'height':250,'content':'Observe os fatos\nPergunte antes de julgar\nValide a perspectiva','style':{'fontSize':24,'fontFamily':'Arial','fontColor':'#172744','padding':8,'backgroundColor':'#ffffff'}},
        {'id':'layout','type':'html','x':300,'y':30,'width':640,'height':470,'htmlDisplayMode':'page','htmlContent':HTML}]},
      {'id':'quiz','title':'Questões protegidas','contentType':'quiz','elements':[{'type':'text','content':'Pergunta original\nAlternativa original'},{'type':'quiz','quizConfig':{'questionIds':['q1']}}]},
      {'id':'custom','title':'Efeito personalizado','elements':[{'type':'text','content':'Texto original\nMais conteúdo','timelineMotion':{'version':1,'entrance':'left','emphasis':'pulse','exit':'fade','duration':1}}]}
    ],'questions':[{'id':'q1','prompt':'Pergunta original','options':['Ouvir','Julgar'],'correct':0}]}}

def test_generic_native_and_html_are_preview_only_and_preserve_layout_copy_and_images():
    p=fixture();before=copy.deepcopy(p);s=p['course']['slides'][0]
    planned=plan(p['course']['slides'],direction='right',duration=1.5,stagger=.4)
    assert p==before and len(planned['rows'])==2 and len(planned['patches'])==3
    n=changed(s,s['elements'][0],'right',1.5,.4)
    assert {k:v for k,v in n.items() if k!='lessonBlockMotion'}==s['elements'][0]
    h=changed(s,s['elements'][1],'right',1.5,.4)
    a,b=BeautifulSoup(HTML,'html.parser'),BeautifulSoup(h['htmlContent'],'html.parser')
    assert [x.get_text() for x in a.find_all('style')]==[x.get_text() for x in b.find_all('style')]
    assert [dict(x.attrs) for x in a.find_all('img')]==[dict(x.attrs) for x in b.find_all('img')]
    assert [dict(x.attrs) for x in a.find_all('a')]==[dict(x.attrs) for x in b.find_all('a')]
    assert ' '.join(a.body.get_text(' ',strip=True).split())==' '.join(b.body.get_text(' ',strip=True).split())
    assert b.select('[data-scormify-editable-block]')
    assert {k:v for k,v in h.items() if k not in ('htmlContent','lessonBlockMotion')}=={k:v for k,v in s['elements'][1].items() if k!='htmlContent'}
    assert changed(s,h,'right',1.5,.4) is None
    assert changed(s,h,'left',2,.5)['lessonBlockMotion']['direction']=='left'
    assert single_page_document(h['htmlContent'])[1]

@pytest.mark.parametrize('raw',['<script>doNotTouch()</script><p>Texto</p>','<button>Responder</button><p>Texto</p>','<p onclick="answer()">Texto</p>','<iframe src="/x"></iframe><p>Texto</p>','<p><a href="javascript:answer()">Responder</a></p>','<link rel="stylesheet" href="https://example.com/custom.css"><p>Texto</p>'])
def test_active_or_external_layouts_are_not_rewritten(raw):
    s={'id':'s','elements':[{'id':'h','type':'html','htmlContent':raw}]};before=copy.deepcopy(s)
    assert not plan([s])['patches'] and s==before

def test_native_single_line_captures_and_widgets_are_not_converted():
    s=fixture()['course']['slides'][0]
    assert changed(s,{'type':'text','content':'Somente uma linha'}) is None
    assert changed(s,{'type':'text','content':'<p>Texto HTML legado</p>\nOutro'}) is None
    assert changed(s,{'type':'image','src':'original.png'}) is None
    assert changed(s,{'type':'html','source':'slidekiln','htmlContent':HTML}) is None

@pytest.mark.asyncio
async def test_owner_bound_confirmation_updates_only_previewed_fields_and_never_calls_ai():
    p=fixture();before=copy.deepcopy(p)
    db=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(modified_count=1))))
    ask=AsyncMock(side_effect=AssertionError('No AI'))
    user={'user_id':'u','roles':['editor']}
    result=await handle(db,p,user,{'message':'Prepare animações em pequenos blocos no slide atual','currentSlideId':'s','lessonBlockDuration':1.5,'lessonBlockStagger':.4},ask)
    assert len(result['textPreview']['rows'])==2 and p==before
    p.update(db.projects.update_one.call_args.args[1]['$set'])
    await handle(db,p,user,{'didacticAction':'confirm','confirm':True,'previewId':p['editorDidacticPreview']['id']},ask)
    fields=db.projects.update_one.call_args.args[1]['$set']
    assert fields['course.slides.0.elements.0.lessonBlockMotion']['mode']=='native-lines'
    assert all(not k.startswith('course.questions') and not k.startswith('course.slides.1') and not k.startswith('course.slides.2') for k in fields)
    ask.assert_not_awaited()

def test_single_page_html_scorm_preserve_native_data_and_install_compatible_runtimes(tmp_path):
    p=fixture();s=p['course']['slides'][0]
    s['elements']=[changed(s,e,'right',1.5,.4) for e in s['elements']]
    before=copy.deepcopy(p)
    html=generate_single_page_html(p,str(tmp_path))
    (tmp_path/'exports').mkdir();archive=export_single_page_scorm_package(p,str(tmp_path),str(tmp_path/'exports'))
    with zipfile.ZipFile(archive) as z:scorm=z.read('index.html').decode()
    for raw in (html,scorm):
        assert 'scormify-native-block-runtime' in raw and 'data-native-block-motion' in raw
        assert 'data-lesson-block-clock' in raw and 'Pergunta original' in raw
    assert p==before
    root=Path(__file__).resolve().parents[2]
    assert (root/'backend/services/export_assets/native-block-motion.js').read_text()==(root/'frontend/src/lib/nativeBlockMotion.js').read_text()


def test_tutor_explains_existing_editable_courses_and_limits():
    from services.creator_guide import GUIDE
    topic=next(t for t in GUIDE if t['id']=='lesson-block-motion')
    text=' '.join(topic['steps'])
    for term in ('Não é exclusivo do Astryx','textos nativos','HTML editável','colunas','imagens','links','confirm','sem IA','reexporte','scripts','perguntas'):
        assert term.lower() in text.lower()
    assert 'Nada é aplicado automaticamente' in text
