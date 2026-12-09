"""Deterministic opt-in block motion; no provider calls or activity rewriting."""
import copy
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from bs4 import BeautifulSoup
from services.didactic_highlights import eligible

MARKER='scormify-lesson-block-motion-v1'
RUNTIME=(Path(__file__).parent/'export_assets/lesson-block-motion.js').read_text(encoding='utf-8')
DIRECTIONS={'up':'Subir suavemente','down':'Descer suavemente','left':'Entrar pela esquerda','right':'Entrar pela direita','fade':'Apenas aparecer (fade)'}
CONFIG_ID='scormify-lesson-block-motion-config-v1'
KNOWN_RUNTIMES={hashlib.sha256(RUNTIME.encode()).hexdigest(),'d1062dc5dcc2660ddc339fb2d4a09e77025dab5255bdb35d6e2bb41118280264'}

def requested(message):
    value=''.join(c for c in unicodedata.normalize('NFKD',str(message or '').lower()) if not unicodedata.combining(c))
    return bool(re.search(r'pequenos blocos|blocos pequenos|animacao em blocos|animacoes em blocos',value)) and bool(re.search(r'anim|entrad|movimento',value))

def changed(slide, element, direction=None):
    if direction is not None and direction not in DIRECTIONS:raise ValueError('Escolha uma direção válida para os pequenos blocos.')
    if element.get('type')!='html' or not element.get('astryxDesign'):return None
    raw=element.get('htmlContent') or ''
    previous=element.get('lessonBlockMotion') or {}
    soup=BeautifulSoup(raw,'html.parser')
    if MARKER in raw:
        if direction is None or previous.get('version')!=1:return None
        owned=soup.find('script',id=MARKER)
        if not owned or hashlib.sha256(owned.get_text().encode()).hexdigest() not in KNOWN_RUNTIMES:return None
        if previous.get('direction','up')==direction:return None
        owned.decompose()
        config=soup.find('script',id=CONFIG_ID)
        if config:
            try:
                cfg=json.loads(config.get_text())
                if not isinstance(cfg,dict) or set(cfg)!={'direction'} or cfg['direction'] not in DIRECTIONS:return None
            except (ValueError,TypeError):return None
            config.decompose()
        style=soup.find('style',id=MARKER+'-style')
        if not style or style.get_text()!='.scormify-lesson-chunk{display:block}':return None
        style.decompose()
    if not eligible(slide,{**element,'htmlContent':str(soup)}):return None
    old_motion=element.get('timelineMotion')
    # Do not silently overwrite author-configured exit/emphasis/custom motion.
    if old_motion and (old_motion.get('entrance') not in ('none','fade') or old_motion.get('emphasis','none')!='none' or old_motion.get('exit','none')!='none'):
        return None
    if not soup.head or not soup.body or not soup.select_one('.ax-copy'):return None
    visible=lambda doc:' '.join(doc.body.get_text(' ',strip=True).split())
    original_text=visible(soup)
    original_images=[dict(i.attrs) for i in soup.find_all('img')]
    original_scripts=[s.get_text() for s in soup.find_all('script')]
    for p in soup.select('.ax-copy>p'):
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
    style=soup.new_tag('style',id=MARKER+'-style');style.string='.scormify-lesson-chunk{display:block}';soup.head.append(style)
    config=soup.new_tag('script',id=CONFIG_ID,type='application/json');config.string=json.dumps({'direction':direction or 'up'});soup.head.append(config)
    script=soup.new_tag('script',id=MARKER);script.string=RUNTIME;soup.body.append(script)
    out=copy.deepcopy(element);out['htmlContent']=str(soup)
    out['lessonBlockMotion']={**previous,'version':1,'duration':.85,'titleDuration':.9,'imageDuration':1,'stagger':.22,'distance':20,
                             'direction':direction or 'up','previousTimelineMotion':copy.deepcopy(previous.get('previousTimelineMotion',old_motion))}
    if old_motion:out['timelineMotion']={**old_motion,'entrance':'none'}
    return out

def plan(slides, scope=None, selected=None, direction=None):
    if direction is not None and direction not in DIRECTIONS:raise ValueError('Escolha uma direção válida para os pequenos blocos.')
    patches=[];rows=[]
    for i,slide in enumerate(slides):
        if scope and slide.get('id')!=scope:continue
        # Protect compositions with any interaction, even if another element is
        # plain teaching copy. No quiz header/alternative will be separated.
        if any(e.get('type') in ('quiz','scenario','game','simulator','video') or any(e.get(k) for k in ('assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig')) for e in slide.get('elements',[])):continue
        for j,element in enumerate(slide.get('elements',[])):
            if selected and element.get('id')!=selected:continue
            out=changed(slide,element,direction)
            if not out:continue
            for field in ('htmlContent','lessonBlockMotion','timelineMotion'):
                if field in out and out.get(field)!=element.get(field):
                    patches.append({'path':f'course.slides.{i}.elements.{j}.{field}','before':element.get(field),'after':out[field]})
            rows.append({'field':f'Slide {i+1} · pequenos blocos','count':1,'before':slide.get('title',''),
                         'after':DIRECTIONS[out['lessonBlockMotion']['direction']]+' · mesmo texto e imagem · entradas 0,85–1 s · intervalo 0,22 s · ao rolar',
                         'previewHtml':out['htmlContent'],'blockMotion':True})
    return {'patches':patches,'rows':rows,'warnings':[
        'Preparação local sem IA ou créditos. Nada é aplicado antes de Confirmar destaques.',
        'Somente lições HTML Astryx compatíveis; preserva quizzes, avaliações, cenários, imagens, URLs, geometria e efeitos personalizados.',
        'Prévia e novas exportações HTML/SCORM em Slides reproduzem a sequência. Reexporte pacotes antigos. Página Única e vídeo não fazem parte desta alteração. Movimento reduzido é respeitado.']}
