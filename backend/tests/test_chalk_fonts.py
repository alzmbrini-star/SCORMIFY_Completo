import base64
import copy
import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path
from services.timeline_effects import html_font_families, inline_font_document, install_fonts
from services.html_exporter import generate_html_template


def sample():
    return {'slides':[{'id':'s','width':960,'height':540,'duration':5,'elements':[
        {'id':'h','type':'html','timelineMotion':{'version':1,'entrance':'left','duration':1},'htmlContent':'<link data-scormify-editor-fonts rel="stylesheet" href="/api/editor-fonts.css?v=chalk-v1"><p style="font-family:&quot;Cabin Sketch&quot;,cursive;font-size:48px"><strong>Ação 🤝</strong> <a href="https://example.com">link</a></p>'},
        {'id':'q','type':'quiz','quizConfig':{'questions':[{'id':'q1','prompt':'Intacta?','options':['Sim','Não'],'correctAnswer':0}]}}
    ]}]}


def test_font_provenance_and_open_license():
    folder=Path(__file__).resolve().parents[1]/'assets/whiteboard/fonts'
    for filename,record in json.loads((folder/'chalk-sources.json').read_text()).items():
        data=(folder/filename).read_bytes()
        assert data[:4]==b'\x00\x01\x00\x00'
        assert hashlib.sha256(data).hexdigest()==record['sha256']
        assert 'SIL OPEN FONT LICENSE' in (folder/record['license']).read_text()


def test_declarations_entities_b64_and_no_font_for_plain_mentions():
    text=sample()['slides'][0]['elements'][0]['htmlContent']
    assert html_font_families(text)==('Cabin Sketch',)
    assert html_font_families('__B64__:'+base64.b64encode(text.encode()).decode())==('Cabin Sketch',)
    assert html_font_families('<p>Cabin Sketch</p>')==()
    doc=inline_font_document('<html><head></head><body>'+text+'</body></html>')
    assert doc.count('@font-face')==1 and 'data:font/ttf;base64,' in doc
    assert inline_font_document(doc)==doc


def test_html_scorm_and_single_page_keep_content_and_embed_chalk(tmp_path):
    from models import Project
    from services.scorm_exporter import export_scorm_package
    from services.single_page_exporter import generate_single_page_html
    data=sample(); before=copy.deepcopy(data)
    html=generate_html_template('Chalk',data,960,540,enable_vlibras=False)
    output=export_scorm_package(Project(id='chalk',name='Chalk',course=data,enableVlibras=False),str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(output) as archive:
        scorm=archive.read('index.html').decode()
        saved=json.loads(archive.read('course.json'))
    page=generate_single_page_html({'id':'chalk','name':'Chalk','course':data},str(tmp_path))
    for doc in (html,scorm,page):
        assert '@font-face{font-family:"Cabin Sketch"' in doc
        assert '@font-face{font-family:"Fredericka the Great"' not in doc
        assert 'data:font/ttf;base64,' in doc
    assert saved['slides'][0]['elements'][0]['htmlContent']==before['slides'][0]['elements'][0]['htmlContent']
    assert saved['slides'][0]['elements'][0]['timelineMotion']==before['slides'][0]['elements'][0]['timelineMotion']
    assert saved['slides'][0]['elements'][1]['quizConfig']==before['slides'][0]['elements'][1]['quizConfig']
    assert data==before
    # Parse every generated inline script; head insertion must not corrupt JS.
    for index,doc in enumerate((html,scorm)):
        scripts=re.findall(r'<script\b[^>]*>(.*?)</script>',doc,re.S|re.I)
        path=tmp_path/f'syntax{index}.js'
        path.write_text('\n'.join(scripts),encoding='utf-8')
        checked=subprocess.run(['node','--check'],input=path.read_text(encoding='utf-8'),capture_output=True,text=True,encoding='utf-8')
        assert checked.returncode==0,checked.stderr


def test_frame_helper_injects_before_mount_and_skips_unrelated_apps(tmp_path):
    doc=install_fonts('<html><head></head><body></body></html>',sample())
    helper=re.findall(r'<script>(.*?)</script>',doc,re.S)[0]
    path=tmp_path/'wrap.cjs'
    path.write_text('global.window={};global.document={getElementById:()=>({textContent:"FONT-CSS"})};'+helper+'''
const assert=require('assert');
const wrap=window.ScormifyBundledFonts.wrap;
const app='<html><head></head><body style="font-family:Arial">quiz</body></html>';
assert.equal(wrap(app),app);
const rich='<html><head></head><body style="font-family:Cabin Sketch">ação 🤝</body></html>';
assert(wrap(rich).includes('FONT-CSS</style></head>'));
assert.equal(wrap(wrap(rich)),wrap(rich));
''',encoding='utf-8')
    checked=subprocess.run(['node'],input=path.read_text(encoding='utf-8'),capture_output=True,text=True,encoding='utf-8')
    assert checked.returncode==0,checked.stderr


def test_actual_html_renderer_preserves_nested_entities_inside_iframe_srcdoc():
    from html.parser import HTMLParser
    class Frame(HTMLParser):
        srcdoc=None
        def handle_starttag(self,tag,attrs):
            if tag=='iframe':self.srcdoc=dict(attrs).get('srcdoc')
    markup='<html><head></head><body><p style="font-family:&quot;Fredericka the Great&quot;,serif;color:#ffffff;font-size:48px"><strong>Ação &amp; cooperação 🤝</strong><a href="https://example.com/?a=1&amp;b=2">link</a></p></body></html>'
    html=generate_html_template('Entities',sample(),960,540,enable_vlibras=False)
    expression=next(line for line in html.splitlines() if "html += '<iframe '" in line and 'wrappedHtml.replace' in line)
    # Execute the real emitted renderer statement, then let the HTML parser
    # decode its attribute exactly once, as a browser does for srcdoc.
    script='const vm=require("vm");const s='+json.dumps({'elem':{},'isFullscreen':False,'html':'','wrappedHtml':markup})+';vm.runInNewContext('+json.dumps(expression)+',s);process.stdout.write(s.html);'
    rendered=subprocess.run(['node'],input=script,capture_output=True,text=True,encoding='utf-8',timeout=20)
    assert rendered.returncode==0,rendered.stderr
    parser=Frame();parser.feed(rendered.stdout)
    assert parser.srcdoc==markup
