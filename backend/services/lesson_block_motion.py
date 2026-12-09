"""Deterministic opt-in block motion; no provider calls or activity rewriting."""
import copy
import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path
from bs4 import BeautifulSoup
from services.didactic_highlights import eligible

MARKER='scormify-lesson-block-motion-v1'
RUNTIME=(Path(__file__).parent/'export_assets/lesson-block-motion.js').read_text(encoding='utf-8')
DIRECTIONS={'up':'Subir suavemente','down':'Descer suavemente','left':'Entrar pela esquerda','right':'Entrar pela direita','fade':'Apenas aparecer (fade)'}
CONFIG_ID='scormify-lesson-block-motion-config-v1'
KNOWN_RUNTIMES={hashlib.sha256(RUNTIME.encode()).hexdigest(),'f5a7a093b35b12bdbc123467f009cd78c87347c4657b59b4d4a453a14b2f2777','d6ccd604e063c81a85b37785ed77aa2294e204e0c605b2b0409cedcab3c1b39b','74142227c2303ce685355fcb9b1395cc080e4527ebeb9de9c8299e6d3b50aff0','d1062dc5dcc2660ddc339fb2d4a09e77025dab5255bdb35d6e2bb41118280264'}

def replaceable_didactic_entry(element):
    """Preview a known simple didactic entrance, never arbitrary custom motion.

    The original stays in the course until the revision-bound confirmation;
    the proposed element keeps a copy and disables only its outer entrance.
    """
    m=element.get('timelineMotion') or {}
    duration=m.get('duration')
    return bool(element.get('astryxDesign')
        and re.search(r'<style\b[^>]*\bid=["\']scormify-didactic-highlights["\']',element.get('htmlContent') or '',re.I)
        and m.get('version')==1 and m.get('entrance') in ('up','left')
        and m.get('emphasis','none')=='none' and m.get('exit','none')=='none'
        and not isinstance(duration,bool) and isinstance(duration,(int,float))
        and math.isfinite(duration) and .2<=duration<=3)

def timing(value, name, low, high):
    if value is None:return None
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high:
        raise ValueError(f'{name}: use um número entre {low} e {high} segundos.')
    return round(value,2)

def requested(message):
    value=''.join(c for c in unicodedata.normalize('NFKD',str(message or '').lower()) if not unicodedata.combining(c))
    return bool(re.search(r'pequenos blocos|blocos pequenos|animacao em blocos|animacoes em blocos',value)) and bool(re.search(r'anim|entrad|movimento',value))

def skip_reasons(slides,scope=None,selected=None):
    """Bounded UI diagnostics, no teaching content or script bodies."""
    from services.editable_block_motion import protected_slide
    from services.didactic_highlights import lesson_markup
    reasons=[]
    for i,s in enumerate(slides):
        if scope and s.get('id')!=scope:continue
        if s.get('type') in ('quiz','assessment','interactive_assessment','scenario','case_study','game','simulator') or s.get('quizQuestions') or s.get('assessmentActivity'):continue
        for e in s.get('elements',[]):
            if selected and e.get('id')!=selected:continue
            if e.get('type')!='html':continue
            raw=e.get('htmlContent') or '';m=e.get('timelineMotion') or {}
            if any(e.get(k) for k in ('quizConfig','assessmentConfig','scenarioData','gameConfig','simulatorConfig')):continue
            prefix=f'Slide {i+1}: '
            if not e.get('astryxDesign') and 'data-astryx-lesson' in raw:
                reason='lição legada sem identificação Astryx no elemento.'
            elif m.get('entrance','none') not in ('none','fade') and not replaceable_didactic_entry(e):
                reason='entrada externa protegida (marcação didática '+('presente' if 'scormify-didactic-highlights' in raw else 'ausente')+', versão '+str(m.get('version','ausente'))[:8]+', duração '+str(m.get('duration','ausente'))[:16]+').'
            else:
                checked=lesson_markup(raw) if e.get('astryxDesign') else raw
                scripts=[n.get('id') or 'sem identificação' for n in BeautifulSoup(checked,'html.parser').find_all('script') if n.get('id') not in (MARKER,CONFIG_ID)]
                if scripts:reason='script não reconhecido: '+', '.join(re.sub(r'[^\w\- ]','',str(n))[:64] for n in scripts[:3])+'.'
                elif protected_slide(s):continue
                else:reason='estrutura HTML ou animação personalizada não compatível.'
            reasons.append(prefix+reason)
            if len(reasons)>=6:return reasons
    return reasons

def single_page_document(raw):
    """Upgrade only a recognized owned runtime in an export copy; never saved HTML."""
    if MARKER not in raw:return raw,False
    soup=BeautifulSoup(raw,'html.parser');script=soup.find('script',id=MARKER)
    if not script or hashlib.sha256(script.get_text().encode()).hexdigest() not in KNOWN_RUNTIMES:return raw,False
    config=soup.find('script',id=CONFIG_ID)
    if config:
        try:
            cfg=json.loads(config.get_text())
            if not isinstance(cfg,dict) or cfg.get('direction') not in DIRECTIONS:return raw,False
            for key in ('duration','titleDuration','imageDuration'):
                if key in cfg:timing(cfg[key],key,.2,3)
            if 'stagger' in cfg:timing(cfg['stagger'],'stagger',0,1.5)
        except (ValueError,TypeError):return raw,False
    script.string=RUNTIME.replace('var initialClock = null;','var initialClock = {time:0,playing:false};',1)
    return str(soup),True

def slides_export_element(element):
    """Synchronize only already-approved owned blocks, in the export copy."""
    if element.get('type')!='html' or (element.get('lessonBlockMotion') or {}).get('version')!=1:return element
    if any(element.get(k) for k in ('quizConfig','assessmentConfig','scenarioData','guidedActivity','gameConfig','simulatorConfig')) or element.get('source')=='slidekiln':return element
    from services.didactic_highlights import lesson_markup
    checked=lesson_markup(element.get('htmlContent') or '') if element.get('astryxDesign') else element.get('htmlContent') or ''
    soup=BeautifulSoup(checked,'html.parser')
    for script in soup.find_all('script',id=[MARKER,CONFIG_ID]):script.decompose()
    if soup.find(['script','iframe','button','form','input','textarea','select','video','audio','canvas']):return element
    raw,ok=single_page_document(element.get('htmlContent') or '')
    if not ok:return element
    result=dict(element,htmlContent=raw,_lessonBlockClock=True)
    # Export-only rendering classification; do not revive dormant legacy effects.
    result['didacticRichText']=True
    if not result.get('timelineMotion'):
        result['timelineMotion']={'version':1,'entrance':'none','emphasis':'none','exit':'none','duration':.6}
    return result


def changed(slide, element, direction=None, duration=None, stagger=None):
    if direction is not None and direction not in DIRECTIONS:raise ValueError('Escolha uma direção válida para os pequenos blocos.')
    duration=timing(duration,'Duração da entrada',.2,3)
    stagger=timing(stagger,'Intervalo entre blocos',0,1.5)
    from services.editable_block_motion import MODE_HTML,MODE_TEXT,ATTRIBUTE,native_eligible,eligible as editable_eligible,mark_blocks,protected_slide
    if protected_slide(slide):return None
    if element.get('visible') is False:return None
    # A supported version-1 timeline already suppresses the legacy array in
    # preview and players. Retain that dormant array verbatim; never delete it.
    owned_blocks=element.get('astryxDesign') and (element.get('lessonBlockMotion') or {}).get('version')==1 and MARKER in (element.get('htmlContent') or '')
    dormant_legacy=element.get('didacticRichText') is True and (replaceable_didactic_entry(element) or owned_blocks)
    if element.get('animations') and not dormant_legacy:return None
    if slide.get('type') in ('quiz','assessment','interactive_assessment','scenario','case_study','game','simulator') or slide.get('quizQuestions') or slide.get('quizQuestionIds') or slide.get('guidedActivity') or slide.get('assessmentActivity'):return None
    old_motion=element.get('timelineMotion') or {}
    if old_motion and (old_motion.get('entrance','none') not in ('none','fade') or old_motion.get('emphasis','none')!='none' or old_motion.get('exit','none')!='none') and not replaceable_didactic_entry(element):return None
    if element.get('type')=='text':
        if not native_eligible(element) or not eligible(slide,element):return None
        previous=element.get('lessonBlockMotion') or {}
        if previous and direction is None and duration is None and stagger is None:return None
        m={**previous,'version':1,'mode':MODE_TEXT,'direction':direction or previous.get('direction','up'),'duration':duration if duration is not None else previous.get('duration',.85),'stagger':stagger if stagger is not None else previous.get('stagger',.22)}
        if m==previous:return None
        return {**copy.deepcopy(element),'lessonBlockMotion':m}
    if element.get('type')!='html':return None
    generic=not element.get('astryxDesign')
    raw=element.get('htmlContent') or ''
    previous=element.get('lessonBlockMotion') or {}
    explicit=direction is not None or duration is not None or stagger is not None
    chosen=direction or previous.get('direction','up')
    entrance=duration if duration is not None else previous.get('duration',.85)
    interval=stagger if stagger is not None else previous.get('stagger',.22)
    title_duration=duration if duration is not None else previous.get('titleDuration',.9)
    image_duration=duration if duration is not None else previous.get('imageDuration',1)
    soup=BeautifulSoup(raw,'html.parser')
    if MARKER in raw:
        if not explicit or previous.get('version')!=1:return None
        owned=soup.find('script',id=MARKER)
        if not owned or hashlib.sha256(owned.get_text().encode()).hexdigest() not in KNOWN_RUNTIMES:return None
        if previous.get('direction','up')==chosen and previous.get('duration',.85)==entrance and previous.get('stagger',.22)==interval and previous.get('titleDuration',.9)==title_duration and previous.get('imageDuration',1)==image_duration:return None
        owned.decompose()
        config=soup.find('script',id=CONFIG_ID)
        if config:
            try:
                cfg=json.loads(config.get_text())
                if not isinstance(cfg,dict) or 'direction' not in cfg or set(cfg)-{'direction','duration','stagger','titleDuration','imageDuration','mode'} or cfg['direction'] not in DIRECTIONS or cfg.get('mode') not in (None,MODE_HTML):return None
                for key in ('duration','titleDuration','imageDuration'):
                    if key in cfg:timing(cfg[key],key,.2,3)
                if 'stagger' in cfg:timing(cfg['stagger'],'stagger',0,1.5)
            except (ValueError,TypeError):return None
            config.decompose()
        style=soup.find('style',id=MARKER+'-style')
        if not generic:
            if not style or style.get_text()!='.scormify-lesson-chunk{display:block}':return None
            style.decompose()
        elif style:return None
    if generic:
        if not editable_eligible(element,soup):return None
        if previous.get('mode')==MODE_HTML:
            for node in soup.find_all(attrs={ATTRIBUTE:True}):del node[ATTRIBUTE]
    elif not eligible(slide,{**element,'htmlContent':str(soup)}):return None
    old_motion=element.get('timelineMotion')
    # Do not silently overwrite author-configured exit/emphasis/custom motion.
    if old_motion and (old_motion.get('entrance') not in ('none','fade') or old_motion.get('emphasis','none')!='none' or old_motion.get('exit','none')!='none') and not replaceable_didactic_entry(element):
        return None
    if not generic and (not soup.head or not soup.body or not soup.select_one('.ax-copy')):return None
    visible=lambda doc:' '.join((doc.body or doc).get_text(' ',strip=True).split())
    original_text=visible(soup)
    original_images=[dict(i.attrs) for i in soup.find_all('img')]
    original_scripts=[s.get_text() for s in soup.find_all('script')]
    for p in ([] if generic else soup.select('.ax-copy>p')):
        if p.find(True) or 'scormify-split-paragraph' in (p.get('class') or []) or len(p.get_text())<110:continue
        parts=re.split(r'(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕ])',p.get_text())
        if len(parts)<2:continue
        p.clear();p['class']=(p.get('class') or [])+['scormify-split-paragraph']
        for index,part in enumerate(parts):
            if index:p.append(' ')
            span=soup.new_tag('span');span['class']='scormify-lesson-chunk';span.string=part;p.append(span)
    assert visible(soup)==original_text
    assert [dict(i.attrs) for i in soup.find_all('img')]==original_images
    assert [s.get_text() for s in soup.find_all('script')]==original_scripts
    if generic:
        if not mark_blocks(soup):return None
    else:
        style=soup.new_tag('style',id=MARKER+'-style');style.string='.scormify-lesson-chunk{display:block}';soup.head.append(style)
    cfg={'direction':chosen,'duration':entrance,'titleDuration':title_duration,'imageDuration':image_duration,'stagger':interval}
    if generic:cfg['mode']=MODE_HTML
    config=soup.new_tag('script',id=CONFIG_ID,type='application/json');config.string=json.dumps(cfg);(soup.head or soup).append(config)
    script=soup.new_tag('script',id=MARKER);script.string=RUNTIME;(soup.body or soup).append(script)
    out=copy.deepcopy(element);out['htmlContent']=str(soup)
    out['lessonBlockMotion']={**previous,'version':1,'duration':entrance,'titleDuration':title_duration,'imageDuration':image_duration,'stagger':interval,'distance':20,
                             'direction':chosen,'previousTimelineMotion':copy.deepcopy(previous.get('previousTimelineMotion',old_motion))}
    if generic:out['lessonBlockMotion']['mode']=MODE_HTML
    if old_motion and not generic:out['timelineMotion']={**old_motion,'entrance':'none'}
    return out

def plan(slides, scope=None, selected=None, direction=None, duration=None, stagger=None):
    if direction is not None and direction not in DIRECTIONS:raise ValueError('Escolha uma direção válida para os pequenos blocos.')
    duration=timing(duration,'Duração da entrada',.2,3);stagger=timing(stagger,'Intervalo entre blocos',0,1.5)
    patches=[];rows=[]
    from services.editable_block_motion import protected_slide
    for i,slide in enumerate(slides):
        if scope and slide.get('id')!=scope:continue
        if protected_slide(slide):continue
        # Protect compositions with any interaction, even if another element is
        # plain teaching copy. No quiz header/alternative will be separated.
        if any(e.get('type') in ('quiz','scenario','game','simulator','video') or any(e.get(k) for k in ('assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig')) for e in slide.get('elements',[])):continue
        for j,element in enumerate(slide.get('elements',[])):
            if selected and element.get('id')!=selected:continue
            out=changed(slide,element,direction,duration,stagger)
            if not out:continue
            for field in ('htmlContent','lessonBlockMotion','timelineMotion'):
                if field in out and out.get(field)!=element.get(field):
                    patches.append({'path':f'course.slides.{i}.elements.{j}.{field}','before':element.get(field),'after':out[field]})
            from services.editable_block_motion import native_preview,MODE_TEXT
            preview_html=native_preview(out,out['lessonBlockMotion']) if out['lessonBlockMotion'].get('mode')==MODE_TEXT else out['htmlContent']
            rows.append({'field':f'Slide {i+1} · pequenos blocos · elemento {j+1}','count':1,'before':slide.get('title',''),
                         'after':DIRECTIONS[out['lessonBlockMotion']['direction']]+f" · mesmo texto e imagem · entrada {out['lessonBlockMotion']['duration']:g} s · intervalo {out['lessonBlockMotion']['stagger']:g} s · ao rolar",
                         'previewHtml':preview_html,'blockMotion':True})
            if replaceable_didactic_entry(element):
                rows[-1]['after']+=' · substitui a entrada externa '+DIRECTIONS[element['timelineMotion']['entrance']]+' somente após confirmar; efeito original guardado'
    return {'patches':patches,'rows':rows,'skipReasons':skip_reasons(slides,scope,selected) if not patches else [],'warnings':[
        'Preparação local sem IA ou créditos. Nada é aplicado antes de Confirmar destaques.',
        'Lições Astryx, textos nativos com quebras e HTML editável sem scripts/controles compatíveis. Mantém estilos, imagens, URLs e geometria. Não divide palavras de imagens, tabelas ou códigos. Perguntas, cenários e efeitos personalizados são protegidos.',
        'Prévia e novas exportações HTML/SCORM em Slides ou Página Única reproduzem a sequência salva. Vídeo grava os blocos visíveis, sem interatividade ou rolagem automática; confira a duração do slide/clipe. Reexporte pacotes antigos. Movimento reduzido é respeitado.']}
