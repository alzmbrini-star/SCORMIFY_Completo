"""Revision-bound, local Astryx recommendations for a saved Agent storyboard."""
import base64
import hashlib
import json
import re

from pydantic import BaseModel, ConfigDict, Field

from services.astryx_compositions import LessonBlocks, normalized
from services.astryx_gradients import CATALOG as GRADIENTS, DARK_MODEL, INTENSITIES, Gradient, GradientIntensity, suggested
from services.course_cover import build_journey, journey_modules, needs_journey
from services.slide_layouts import CATALOG, Layout, agent_token, apply_agent_gradient, eligible, preview_media, transform

_LAYOUTS=('astryx-editorial','astryx-journey','astryx-diagram','astryx-comparison','astryx-example',
          'split','visual','reading')
_ILLUSTRATED={'ai_image','leonardo','gallery_image','brand_library_image'}
_ROADMAP=re.compile(r'\b(?:jornada de aprendizagem|trilha de aprendizagem|percurso de aprendizagem|mapa (?:do curso|dos modulos)|modulos do curso|roteiro do curso|learning journey|course roadmap)\b')
_CONTRAST=re.compile(r'\b(?:vs|versus|compar\w+|diferenc\w+|contrast\w+|dilema|antes e depois)\b|\b(?:observacao|fato) x (?:julgamento|interpretacao)\b')
_OPENING=re.compile(r'^\s*(?:abertura\b|boas[- ]vindas\b|bem[- ]vind[oa]\b|welcome\b|module overview\b)')
_PLACEHOLDER='data:image/svg+xml;base64,'+base64.b64encode(
    '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540"><rect width="960" height="540" fill="#e0e7ff"/><text x="480" y="275" text-anchor="middle" fill="#283763" font-size="30">Espaço de imagem · prévia sem gerar mídia</text></svg>'.encode()
).decode()


class SuggestionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:str=Field(default='',max_length=64)
    fingerprint:str=Field(default='',max_length=64)
    slideId:str|None=Field(default=None,max_length=8)
    choices:dict[str,Layout|None]|None=Field(default=None,max_length=501)
    gradients:dict[str,Gradient|None]|None=Field(default=None,max_length=501)
    intensities:dict[str,GradientIntensity]|None=Field(default=None,max_length=501)
    confirm:bool=Field(default=False,strict=True)


class StaleReview(ValueError):
    pass


def _digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()


def snapshot_guard(session):
    """Pin everything that can change eligibility, plus the owning step."""
    return {key:session.get(key) for key in ('storyboard','config','mediaConfig','step','projectId')}


def _row(slide,kind,has_media):
    ok,reason=eligible(slide)
    elements=slide.get('elements') or []
    raw=elements[0].get('htmlContent','') if len(elements)==1 and elements[0].get('type')=='html' else ''
    if not ok or not raw or 'data-astryx-lesson=' not in raw:
        return [],None,reason if not ok else 'Não é uma lição Astryx editável.'
    blocks=LessonBlocks(raw)
    ordered=blocks.lists(('ol',))
    quote_pair=any([node[0] for node in c[3]]==['blockquote','blockquote'] for c in blocks.copies)
    choices=[key for key in _LAYOUTS if (
        key in ('reading','astryx-editorial')
        or key in ('split','visual') and (has_media or '<img ' in raw)
        or key not in ('split','visual') and blocks.matches(key))]
    title=normalized(slide.get('title',''))
    if kind in ('title','cover') or _OPENING.search(title):
        return choices,'astryx-editorial','Abertura: dá destaque ao título e ao contexto existentes.'
    if 'astryx-journey' in choices and (_ROADMAP.search(title) or any(4<=n<=24 for n in ordered)):
        return choices,'astryx-journey','Mapa de módulos ou sequência identificada: mantém a ordem e distribui as etapas.'
    if 'astryx-comparison' in choices and (_CONTRAST.search(title) or quote_pair):
        return choices,'astryx-comparison','O conteúdo apresenta dois pontos de vista ou itens para comparar.'
    if 'astryx-example' in choices:
        return choices,'astryx-example','Há uma explicação e um exemplo identificado no texto.'
    if 'astryx-diagram' in choices:
        return choices,'astryx-diagram','Há três passos numerados no texto.'
    if 'split' in choices:
        return choices,'split','O texto tem imagem de apoio ou espaço de imagem já previsto.'
    return choices,'reading','Texto de leitura, sem estrutura clara de etapas ou comparação.'


def _inventory(session):
    from services.astryx_agent import TEMPLATE, build_elements

    config=session.get('config') or {}
    storyboard=(session.get('storyboard') or {}).get('slides') or []
    if config.get('designTemplateId')!='astryx':
        raise ValueError('Escolha Astryx em Configurar → Tema Visual e use o Storyboard salvo.')
    if not storyboard or len(storyboard)>500:
        raise ValueError('É necessário um Storyboard salvo com até 500 slides.')
    if config.get('visualCourseMode')=='comic_course':
        raise ValueError('O curso em quadrinhos preserva a própria composição.')
    palette={**TEMPLATE['palette'],'astryxAppearance':config.get('astryxAppearance')}
    module_names=journey_modules(storyboard)
    media=session.get('mediaConfig') or {}
    saved=config.get('slideLayouts') or {}
    rows=[]; sources={}
    for i, source in enumerate(storyboard):
        slide_id=str(i)
        kind=source.get('type','content')
        slide={**source,'id':slide_id,'contentType':kind,'width':1920,'height':820,'elements':[]}
        media_kind=(media.get(slide_id) or {}).get('type')
        if media_kind and media_kind not in _ILLUSTRATED|{'none'}:
            options,pick,reason=[],None,'Mídia ou interação com apresentação própria, preservada.'
        elif kind not in ('title','cover','content','summary','conclusion') or any(source.get(k) for k in (
                'annotations','sourceImageOnly','didacticSourceBlocks','sourceImage','guidedActivity',
                'assessmentActivity','derivedActivity','quizQuestions','scenarioData','practicePause')):
            options,pick,reason=[],None,'Atividade ou fonte original protegida.'
        elif any(e.get('type') not in (None,'text','html') or e.get('locked') or e.get('hyperlink')
                 for e in source.get('elements') or []):
            options,pick,reason=[],None,'Elemento com mídia, bloqueio ou interação preservado.'
        else:
            hint=any(source.get(k) for k in ('imageKeywords','imageKeyword','imagePrompt','imageDescription'))
            has_media=media_kind in _ILLUSTRATED or media_kind is None and hint
            cover=kind in ('title','cover')
            title=(config.get('title') or source.get('title') or 'Curso') if cover else None
            slide['title']=title or source.get('title') or 'Aprendizagem'
            slide['elements']=build_elements(source,palette,source.get('moduleName',''),
                                             _PLACEHOLDER if has_media else None,title,module_names if cover else None) or []
            options,pick,reason=_row(slide,kind,has_media)
        choice=saved.get(slide_id) if saved.get(slide_id) in options else pick
        rows.append({'id':slide_id,'order':i+1,'title':slide.get('title') or f'Slide {i+1}',
                     'recommended':pick,'choice':choice,'reason':reason,'options':options})
        if options:
            sources[slide_id]=slide
    if needs_journey(storyboard,module_names):
        journey=build_journey(module_names,{**palette,'astryxDesign':True})
        journey['id']='journey'
        options,pick,reason=_row(journey,'content',False)
        rows.insert(1,{'id':'journey','order':2,'title':journey['title'],
                       'recommended':pick,'choice':saved.get('journey') if saved.get('journey') in options else pick,
                       'reason':reason,'options':options,'automatic':True})
        if options:
            sources['journey']=journey
        for row in rows[2:]:
            row['order']+=1
    return rows,sources


def review(session,data,backend_url='',*,render=True):
    revision=_digest(snapshot_guard(session))
    if data.revision and data.revision!=revision:
        raise StaleReview('O Storyboard, a mídia ou a configuração mudou. Prepare novas sugestões.')
    if any(value is not None for value in (data.choices,data.gradients,data.intensities)) and not data.revision:
        raise StaleReview('Prepare as sugestões antes de editar ou confirmar.')
    rows,sources=_inventory(session)
    editable=[r for r in rows if r['options']]
    permitted={r['id'] for r in editable}
    if data.choices is not None:
        if set(data.choices)!=permitted:
            raise StaleReview('A seleção não corresponde aos slides revisados. Prepare novas sugestões.')
        for row in editable:
            choice=data.choices[row['id']]
            if choice is not None and choice not in row['options']:
                raise ValueError(f'Layout incompatível no slide {row["order"]}. Nenhuma escolha foi salva.')
            row['choice']=choice
    choices={r['id']:r['choice'] for r in editable}
    config=session.get('config') or {}
    saved=config.get('slideLayouts') or {}
    saved_gradients=config.get('astryxLayoutGradients') or {}
    saved_intensities=config.get('astryxGradientIntensities') or {}
    if data.gradients is not None and set(data.gradients)!=permitted:
        raise StaleReview('Os fundos não correspondem aos slides revisados. Prepare novas sugestões.')
    if data.intensities is not None and set(data.intensities)!=permitted:
        raise StaleReview('As intensidades não correspondem aos slides revisados. Prepare novas sugestões.')
    gradients={r['id']:(saved_gradients.get(r['id']) if data.gradients is None else data.gradients[r['id']]) for r in editable}
    supplied_intensities=saved_intensities if data.intensities is None else data.intensities
    intensities={slide_id:('visible' if gradient and supplied_intensities.get(slide_id)=='visible' else 'soft')
                 for slide_id,gradient in gradients.items()}
    for row in editable:
        row['gradient']=gradients[row['id']]
        row['intensity']=intensities[row['id']]
        row['suggestedGradient']=suggested(row['choice'] or row['recommended'])
    plan=dict(saved)
    gradient_plan=dict(saved_gradients)
    intensity_plan=dict(saved_intensities)
    for slide_id,choice in choices.items():
        if choice:
            plan[slide_id]=choice
        else:
            plan.pop(slide_id,None)
        gradient=gradients[slide_id]
        if gradient:
            gradient_plan[slide_id]=gradient
        else:
            gradient_plan.pop(slide_id,None)
        if intensities[slide_id]=='visible':
            intensity_plan[slide_id]='visible'
        else:
            intensity_plan.pop(slide_id,None)
    active=data.slideId if data.slideId in permitted else next(iter(sources),None)
    html=''
    if active is not None and render:
        from services.html_exporter import generate_html_template
        base=preview_media(sources[active],backend_url)
        choice=choices[active]
        if choice is not None:
            base,ok,reason=transform(base,choice,1 if active=='journey' else int(active))
            if not ok:
                raise ValueError(reason)
        if gradients[active]:
            base=apply_agent_gradient(base,gradients[active],intensities[active])
        base['order']=0
        html=generate_html_template('Prévia Astryx do Storyboard',{'slides':[base]},1920,820,enable_vlibras=False)
    fingerprint=_digest({'version':'astryx-suggest-v4','gradientModel':DARK_MODEL,'revision':revision,'choices':choices,
                         'gradients':gradients,'intensities':intensities})
    return {
        'revision':revision,'fingerprint':fingerprint,'rows':rows,'choices':choices,'slideId':active,
        'layoutCount':len([v for v in choices.values() if v is not None]),
        'gradients':gradients,'gradientCatalog':GRADIENTS,
        'intensities':intensities,'intensityCatalog':INTENSITIES,
        'canConfirm':bool(editable) and (any(choices.values()) or plan!=saved or gradient_plan!=saved_gradients or any(gradients.values())),
        'catalog':[c for c in CATALOG if c['id'] in _LAYOUTS],'html':html,
    },(plan,gradient_plan,intensity_plan)


def approved_config(session,plan,gradients,intensities):
    config={**(session.get('config') or {}),'slideLayouts':plan,'astryxLayoutGradients':gradients,
            'astryxGradientIntensities':intensities,'astryxGradientModel':DARK_MODEL if gradients else None}
    return config,{'revision':agent_token({**session,'config':config})}
