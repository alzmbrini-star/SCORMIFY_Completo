"""Bounded, reversible presentation proposals. Never edits teaching copy or activities."""
import copy,hashlib,html,json,re,math
from services.didactic_visuals import profile

BLOCK=re.compile(r'<style id="scormify-didactic-highlights">[\s\S]*?</style>',re.I)
PROTECTED={'quiz','scenario','game','simulator','interactive_assessment','assessment','avatar_scene'}
IMAGE_RESIZE_HELPER="(function(){function mount(){document.querySelectorAll('img').forEach(function(img){img.addEventListener('load',function(){window.dispatchEvent(new Event('resize'));});});}if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();})();"

def lesson_markup(raw):
    """Ignore only Astryx presentation plumbing when checking eligibility.

    This is a scan copy: the proposal must retain every original script byte.
    Unknown executable scripts still make the lesson ineligible.
    """
    from html.parser import HTMLParser
    class Attributes(HTMLParser):
        def handle_starttag(self,tag,attrs):self.attrs=dict(attrs)
    def known(match):
        parser=Attributes();parser.attrs={};parser.feed(match[1])
        attrs=parser.attrs;body=match[2].strip()
        if attrs=={'id':'astryx-appearance-data','type':'application/json'}:
            try:
                value=json.loads(body)
                if isinstance(value,dict):return ''
            except (ValueError,TypeError):pass
        if not attrs and body==IMAGE_RESIZE_HELPER:return ''
        # Existing responsive runtime. No other script ID is exempted.
        if attrs=={'id':'astryx-viewport-v2'}:return ''
        return match[0]
    return re.sub(r'(<script\b[^>]*>)([\s\S]*?)</script\s*>',known,raw,flags=re.I)

def revision(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()

def config_revision(config):
    # Media/narration settings have separate approvals and must not invalidate
    # a reviewed text presentation merely when the author advances the wizard.
    from services.astryx_appearance import Appearance
    return revision({'enabled':config.get('didacticHighlights') is True,'title':config.get('title',''),
        **({'visualProfile':'expressive'} if profile(config)=='expressive' else {}),
        'design':config.get('designTemplateId',''),'appearance':Appearance.model_validate(config.get('astryxAppearance') or {}).model_dump()})

def eligible(slide,element):
    if element.get('visible') is False or slide.get('quizQuestions') or slide.get('quizQuestionIds'):return False
    if slide.get('type') in PROTECTED or slide.get('contentType') in PROTECTED or slide.get('guidedActivity') or slide.get('assessmentActivity'):return False
    if any(element.get(k) for k in ('assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig','guidedActivity')):return False
    if element.get('type')=='text':return bool(str(element.get('content') or '').strip()) and '<' not in str(element.get('content'))
    if element.get('type')!='html':return False
    raw=str(element.get('htmlContent') or '')
    # Allow only the known responsive lesson helper; never change apps/players.
    checked=lesson_markup(raw) if element.get('astryxDesign') else raw
    return bool(re.search(r'<(?:h[1-6]|p|li)\b',checked,re.I)) and not re.search(r'<(?:script|iframe|button|input|form|canvas|video|audio)\b|assessment-data|scenario-data|data-sim-engine',checked,re.I)

def text_of(element):
    raw=str(element.get('htmlContent') or element.get('content') or '')
    raw=re.sub(r'<(?:head|script|style)\b[^>]*>[\s\S]*?</(?:head|script|style)>',' ',raw,flags=re.I)
    return re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>',' ',raw))).strip()

def changed_element(element,role='body',entrance='fade',visual='classic'):
    result=copy.deepcopy(element)
    if element.get('type')=='text':
        style=copy.deepcopy(element.get('style') or {})
        # Fit inside the original box; never move or resize authored objects.
        length=max(1,len(str(element.get('content') or '')))
        def dimension(value,fallback):
            try:return max(16,float(value)) if math.isfinite(float(value)) else fallback
            except (TypeError,ValueError):return fallback
        width=dimension(element.get('width'),500);height=dimension(element.get('height'),120)
        desired={'title':34,'callout':25,'body':21}.get(role,21)
        fit=min(height/1.4,(width*max(1,int(height/(desired*1.5))))/(length*.53))
        current=style.get('fontSize',desired)
        try:current=float(str(current).removesuffix('px'))
        except (ValueError,TypeError):current=desired
        if not math.isfinite(current) or current<=0:current=desired
        style['fontSize']=round(desired if fit>=desired else min(current,desired),1)
        # A badge highlight inherits the existing ink: no unreadable color swap.
        if role in ('title','callout'):style['fontWeight']='700'
        if role=='callout':style['backgroundColor']='#fff3cd';style['fontColor']='#342600';style['transparentBackground']=False
        if visual=='expressive':
            from services.didactic_visuals import native_style
            style.update(native_style(role))
        result['style']=style
    else:
        raw=BLOCK.sub('',str(element.get('htmlContent') or ''))
        css='''<style id="scormify-didactic-highlights">
body :is(h1,h2){font-size:clamp(24px,3vw,36px)!important;line-height:1.25!important}
body :is(h3,h4){font-size:clamp(21px,2.4vw,28px)!important;line-height:1.4!important}
body :is(p,li){font-size:clamp(17px,1.8vw,21px)!important;line-height:1.65!important}
body :is(h1,h2,h3,h4,p,li) :is(span,strong,b,em){font-size:inherit!important;line-height:inherit!important}
body :is(strong,b){font-weight:700;text-decoration:underline;text-decoration-color:#d69e2e;text-underline-offset:.18em}
@media(max-width:600px){body :is(h1,h2){font-size:26px!important}body :is(p,li){font-size:18px!important}}
</style>'''
        if visual=='expressive':
            from services.didactic_visuals import CSS
            css=css.replace('</style>',CSS+'</style>')
        result['htmlContent']=re.sub(r'</head\s*>',lambda m:css+m[0],raw,count=1,flags=re.I) if re.search(r'</head\s*>',raw,re.I) else css+raw
        result['didacticRichText']=True
    result['timelineMotion']={'version':1,'entrance':entrance if entrance in ('none','fade','left','up') else 'fade','emphasis':'none','exit':'none','duration':.45}
    return result

def default_role(element):
    return 'title' if element.get('type')=='text' and len(text_of(element))<85 else 'body'

def candidates(slides,scope=None,selected=None):
    values=[]
    for i,slide in enumerate(slides):
        if scope is not None and slide.get('id')!=scope:continue
        for j,element in enumerate(slide.get('elements') or []):
            if selected and element.get('id')!=selected:continue
            if eligible(slide,element):values.append({'key':f'{i}:{j}','slide':i,'element':j,'text':text_of(element)[:800],'title':str(slide.get('title') or '')[:160]})
    return values

def patch_plan(slides,items,roles,visual='classic'):
    patches=[];rows=[]
    mapped={str(p.get('key')):p for p in roles if isinstance(p,dict)}
    callouts=set()
    for item in items:
        i,j=item['slide'],item['element'];element=slides[i]['elements'][j]
        proposal=mapped.get(item['key'],{});role=proposal.get('role',default_role(element))
        if role not in ('title','body','callout'):role='body'
        if role=='callout':
            if i in callouts:role='body'
            else:callouts.add(i)
        changed=changed_element(element,role,proposal.get('entrance','fade'),visual=visual)
        for field in ('style','htmlContent','didacticRichText','timelineMotion'):
            if field in changed and changed.get(field)!=element.get(field):patches.append({'path':f'course.slides.{i}.elements.{j}.{field}','before':element.get(field),'after':changed[field]})
        row={'field':f'Slide {i+1} · {role}','count':1,'before':item['text'],'after':'Mesmo conteúdo · '+('tipografia responsiva e destaques em negrito' if element['type']=='html' else f'fonte {changed["style"]["fontSize"]}px')+' · entrada '+changed['timelineMotion']['entrance']}
        if element['type']=='html':row['previewHtml']=changed['htmlContent']
        else:row.update({'sampleText':element.get('content'),'sampleStyle':changed.get('style',{}),'previewBackground':slides[i].get('background') if re.fullmatch(r'#[0-9a-fA-F]{3,8}',str(slides[i].get('background') or '')) else '#ffffff'})
        rows.append(row)
        if visual=='expressive':row['after']+=' · fontes Georgia/Arial e cores/fundos de destaque nos títulos e termos importantes'
        row['motion']=changed['timelineMotion']
    return {'patches':patches,'rows':rows,'warnings':['Nenhuma palavra, imagem, posição, dimensão, questão ou interação será recriada. Salve edições pendentes antes de confirmar.','PPT/Gamma em imagem única não permite destacar letras separadamente. HTML interativo, Banco, simuladores e perguntas são preservados.','HTML didático anima como um bloco; não anima palavras individualmente. Página Única mantém leitura estática.']}

def prepare_storyboard(storyboard,config):
    if config.get('didacticHighlights') is not True:return storyboard
    visual=profile(config)
    result=copy.deepcopy(storyboard)
    for slide in result.get('slides',[]):
        for j,e in enumerate(slide.get('elements',[])):
            e.pop('didacticPreviewHtml',None)  # Derived, never trust a submitted preview.
            if eligible(slide,e):slide['elements'][j]=changed_element(e,default_role(e),visual=visual)
            elif visual=='expressive' and e.get('type')=='text' and '<' in str(e.get('content') or ''):
                # Storyboards commonly store rich lesson fragments in `content`.
                # Preview them without changing their type/source for the builder.
                proxy={**e,'type':'html','htmlContent':e['content']}
                if eligible(slide,proxy):e['didacticPreviewHtml']=changed_element(proxy,visual=visual)['htmlContent']
            if visual!='expressive':e.pop('didacticPreviewHtml',None)
    result['didacticPlan']={'version':1,'summary':'Hierarquia responsiva, destaques discretos e entrada suave. Conteúdos e atividades preservados.','revision':revision({k:v for k,v in result.items() if k!='didacticPlan'})}
    if visual=='expressive':result['didacticPlan'].update(version=2,visualProfile=visual,summary='Fontes Georgia/Arial, títulos com fundo azul-claro, termos importantes em destaque âmbar e entrada suave. Revise contraste, leitura e todas as telas antes de confirmar.')
    return result


def storyboard_review_plan(storyboard,config):
    slides=copy.deepcopy(storyboard['slides'])
    for slide in slides:
        for element in slide.get('elements',[]):
            if profile(config)=='expressive' and element.get('didacticPreviewHtml'):
                element.update(type='html',htmlContent=element['didacticPreviewHtml'])
    items=candidates(slides)
    return items,patch_plan(slides,items,[],visual=profile(config))

def approved(storyboard,approval):
    return approval and approval.get('revision')==revision({k:v for k,v in storyboard.items() if k!='didacticPlan'})
