"""Conservative editable block proposals: preserve native data and HTML layout."""
import copy,html,json,re,math
from pathlib import Path
from bs4 import BeautifulSoup

MODE_HTML='editable-html';MODE_TEXT='native-lines';ATTRIBUTE='data-scormify-editable-block'
PROTECTED=('assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig','guidedActivity','simulatorConfig')

def protected_slide(slide):
    if slide.get('type') in ('quiz','assessment','interactive_assessment','scenario','case_study','game','simulator','video') or slide.get('contentType') in ('quiz','assessment','interactive_assessment','scenario','case_study','game','simulator'):return True
    if any(slide.get(k) for k in ('quizQuestions','quizQuestionIds','assessmentActivity','guidedActivity')):return True
    for e in slide.get('elements',[]):
        if e.get('type') in ('quiz','scenario','game','simulator','video') or any(e.get(k) for k in PROTECTED):return True
        if e.get('type')=='html' and not e.get('astryxDesign'):
            raw=e.get('htmlContent') or ''
            raw=re.sub(r'<script\b[^>]*\bid=["\']scormify-lesson-block-motion(?:-config)?-v1["\'][^>]*>[\s\S]*?</script\s*>','',raw,flags=re.I)
            if re.search(r'<(?:script|iframe|button|input|form|canvas|video|audio|select|textarea)\b',raw,re.I):return True
    return False

def native_eligible(element):
    text=element.get('content')
    return element.get('type')=='text' and isinstance(text,str) and '<' not in text and len([line for line in text.splitlines() if line.strip()])>=2

def eligible(element,soup):
    if element.get('source') in ('slidekiln','gamma') or any(element.get(k) for k in PROTECTED):return False
    if soup.find(['script','iframe','button','input','form','canvas','video','audio','select','textarea','object','embed','details','summary']):return False
    if any('stylesheet' in (n.get('rel') or []) and not n.has_attr('data-scormify-editor-fonts') for n in soup.find_all('link')):return False
    for node in soup.find_all(True):
        if any(k.lower().startswith('on') for k in node.attrs) or node.get('role') in ('button','dialog','application','checkbox','slider','tab'):return False
        if node.has_attr('contenteditable') or node.get('tabindex') not in (None,'-1'):return False
        if node.name=='a' and re.match(r'\s*(?:javascript|vbscript|data):',str(node.get('href','')),re.I):return False
    return not re.search(r'assessment-data|scenario-data|data-(?:sim-engine|case-study|game|human-simulator)',str(soup),re.I)

def mark_blocks(soup):
    if soup.find(attrs={ATTRIBUTE:True}):return []
    nodes=[]
    for node in soup.find_all(['h1','h2','h3','h4','h5','h6','p','li','blockquote','div']):
        if not node.get_text(strip=True) or node.find_parent(['table','pre','code','svg']):continue
        if node.find(['h1','h2','h3','h4','h5','h6','p','li','blockquote','div','img','svg','table']):continue
        node[ATTRIBUTE]='1';nodes.append(node)
    return nodes

def native_preview(element,motion):
    font=element.get('style') or {}
    # Literal CSS values only; this is a disposable example, never the saved element.
    def safe(value,fallback):
        value=str(value)
        return value if re.fullmatch(r'[\w\s#.,()%"\'\-]+',value) else fallback
    try:size=float(str(font.get('fontSize') or 16).removesuffix('px'))
    except (ValueError,TypeError):size=16
    if not math.isfinite(size) or size<=0:size=16
    width=element.get('width',500)
    try:width=max(1,min(10000,float(width)))
    except (ValueError,TypeError):width=500
    bg='transparent' if font.get('transparentBackground') else font.get('textBackgroundColor') or font.get('backgroundColor') or '#ffffff'
    pad=font.get('padding',8);pad=str(pad)+'px' if isinstance(pad,(int,float)) else pad
    css=f"box-sizing:border-box;width:min(100%,{width:g}px);font-family:{safe(font.get('fontFamily','Arial'),'Arial')};font-size:{size:g}px;font-weight:{safe(font.get('fontWeight','normal'),'normal')};color:{safe(font.get('fontColor','#000000'),'#000000')};text-align:{safe(font.get('textAlign','left'),'left')};background:{safe(bg,'#ffffff')};white-space:pre-wrap;padding:{safe(pad,'8px')}"
    settings=html.escape(json.dumps({**motion,'startTime':0}),quote=True)
    lines=''.join('<span data-native-block-line style="display:block">'+(html.escape(line) if line else '<br>')+'</span>' for line in element['content'].replace('\r\n','\n').replace('\r','\n').split('\n'))
    runtime=(Path(__file__).parent/'export_assets/native-block-motion.js').read_text(encoding='utf-8')
    return '<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0"><div style="'+html.escape(css,quote=True)+'"><span style="display:block" data-native-block-motion="'+settings+'">'+lines+'</span></div><script>'+runtime+'\nScormifyNativeBlocks.install();</script></body></html>'

def uses_native_blocks(course):
    return any((e.get('lessonBlockMotion') or {}).get('mode')==MODE_TEXT for s in course.get('slides',[]) for e in s.get('elements',[]))

def install_native_runtime(document,course,enabled=None):
    if enabled is None:enabled=uses_native_blocks(course)
    if not enabled:return document
    source=(Path(__file__).parent/'export_assets/native-block-motion.js').read_text(encoding='utf-8')
    return document.replace('</head>','<script id="scormify-native-block-runtime">'+source+'\nScormifyNativeBlocks.install();</script></head>',1)

def native_markup(element):
    motion=element.get('lessonBlockMotion') or {}
    if motion.get('mode')!=MODE_TEXT or not native_eligible(element):return None
    settings=html.escape(json.dumps({**motion,'startTime':element.get('startTime',0)}),quote=True)
    lines=''.join('<span data-native-block-line style="display:block">'+(html.escape(line) if line else '<br>')+'</span>' for line in element['content'].replace('\r\n','\n').replace('\r','\n').split('\n'))
    return '<span style="display:block;white-space:pre-wrap" data-native-block-motion="'+settings+'">'+lines+'</span>'
