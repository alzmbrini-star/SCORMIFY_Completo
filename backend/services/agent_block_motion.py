"""Opt-in local suggestions for NEW Agent courses. No AI, media or course writes."""
import copy,json,re,uuid
from datetime import datetime,timedelta,timezone
from fastapi import HTTPException
from services.didactic_highlights import revision,config_revision,changed_element,default_role
from services.lesson_block_motion import changed,DIRECTIONS
from services.astryx_agent import build_elements
from services.teaching_copy import lesson_html,visible_teaching_text

def fingerprint(storyboard,config):
    return revision({'storyboard':storyboard,'presentation':config_revision(config),'enabled':config.get('lessonBlockSuggestions') is True,'mode':config.get('visualCourseMode','standard')})

def compatible(slide):
    if slide.get('type','content') not in ('content','title','summary','conclusion'):return False
    if any(slide.get(k) for k in ('sourceImageOnly','guidedActivity','assessmentActivity','quizQuestions','quizQuestionIds')):return False
    for e in slide.get('elements',[]):
        if e.get('animations'):return False
        if e.get('type') not in ('text','html','image'):return False
        if any(e.get(k) for k in ('assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig')):return False
        m=e.get('timelineMotion') or {}
        if m and (m.get('entrance','none') not in ('none','fade') or m.get('emphasis','none')!='none' or m.get('exit','none')!='none'):return False
    raw=lesson_html(slide)
    return bool(visible_teaching_text(raw)) and not re.search(r'<(?:script|iframe|button|input|form|canvas|video|audio|select|textarea)\b|\son\w+\s*=|assessment-data|scenario-data|data-sim-engine',raw,re.I)

def settings_for(slide,index):
    words=len(visible_teaching_text(lesson_html(slide)).split())
    kind=slide.get('type','content')
    direction='fade' if kind=='title' or words>130 else 'up' if re.search(r'passos|etapas|processo',str(slide.get('title','')),re.I) else ('left','right','up')[index%3]
    duration=round(min(1.9,1.1+words/250)*20)/20
    stagger=round(min(.7,.35+words/400),2)
    return {'index':index,'direction':direction,'duration':duration,'stagger':stagger}

def make_plan(storyboard,config,overrides=None):
    if config.get('designTemplateId')!='astryx':raise ValueError('Selecione o tema Astryx para sugerir pequenos blocos.')
    if overrides is not None and (not isinstance(overrides,list) or len(overrides)>40):raise ValueError('Configurações de movimento inválidas.')
    by_index={}
    for row in overrides or []:
        if not isinstance(row,dict) or set(row)!={'index','direction','duration','stagger'} or type(row['index']) is not int or row['index'] in by_index:raise ValueError('Revise as configurações de cada slide.')
        by_index[row['index']]=row
    rows=[];settings=[]
    for i,slide in enumerate(storyboard.get('slides',[])):
        if not compatible(slide):continue
        choice=copy.deepcopy(by_index.pop(i,settings_for(slide,i)))
        el=build_elements(slide,{'astryxAppearance':config.get('astryxAppearance') or {}},module=slide.get('moduleName',''),course_title=config.get('title') if slide.get('type')=='title' else None)[0]
        if config.get('didacticHighlights') is True:el=changed_element(el,default_role(el),visual=config.get('didacticVisualStyle','classic'))
        out=changed(slide,el,choice['direction'],choice['duration'],choice['stagger'])
        if not out:continue
        settings.append(choice)
        rows.append({'field':f'Slide {i+1} · '+str(slide.get('title') or 'Lição'),'after':f"{DIRECTIONS[choice['direction']]} · entrada {choice['duration']:g} s · intervalo {choice['stagger']:g} s",'previewHtml':out['htmlContent'],'blockMotion':True})
    if by_index:raise ValueError('A proposta contém slides protegidos ou inexistentes.')
    if not rows:raise ValueError('Nenhuma lição Astryx compatível. Atividades e efeitos personalizados foram preservados.')
    if len(rows)>40 or len(json.dumps(rows).encode())>2_000_000:raise ValueError('A prévia excede o limite seguro de 40 lições ou 2 MB; mantenha esta opção desativada neste curso.')
    return {'settings':settings,'rows':rows,'revision':fingerprint(storyboard,config)}

def approved_settings(session):
    config=session.get('config') or {}
    if config.get('lessonBlockSuggestions') is not True:return None
    p=session.get('lessonBlockProposal') or {};a=session.get('lessonBlockApproval') or {}
    if not p.get('id') or a.get('proposalId')!=p['id'] or a.get('revision')!=fingerprint(session.get('storyboard') or {},config) or p.get('revision')!=a.get('revision'):
        raise ValueError('Revise e confirme as animações em pequenos blocos no Storyboard antes de gerar o curso.')
    return copy.deepcopy(p['settings'])

async def review(database,session,user,data):
    from routes.auth import has_any_role
    if not has_any_role(user,'editor','company_admin','super_admin'):raise HTTPException(403,'É necessária permissão de edição.')
    if session.get('projectId') or session.get('step')=='generating_course':raise HTTPException(409,'Esta opção prepara somente novos cursos ainda não gerados. Nenhum curso existente foi alterado.')
    config=session.get('config') or {};storyboard=session.get('storyboard') or {}
    if config.get('lessonBlockSuggestions') is not True or not storyboard.get('slides'):raise HTTPException(400,'Habilite a sugestão de pequenos blocos e prepare o Storyboard.')
    owner=user.get('user_id') or user.get('id')
    if not owner:raise HTTPException(403,'Usuário indisponível.')
    match={'id':session['id'],'projectId':None,'step':session.get('step'),'storyboard':storyboard,'config':config}
    action=data.get('action');now=datetime.now(timezone.utc)
    if action=='prepare':
        try:plan=make_plan(storyboard,config,data.get('settings'))
        except (ValueError,TypeError) as exc:raise HTTPException(400,str(exc))
        proposal={k:plan[k] for k in ('settings','revision')};proposal.update(id=str(uuid.uuid4()),userId=owner,expiresAt=(now+timedelta(minutes=30)).isoformat())
        updates={'lessonBlockProposal':proposal,'lessonBlockApproval':None}
        result={**plan,'id':proposal['id'],'message':'Sugestão local pronta, sem IA extra ou mídias. Revise cada slide e confirme antes de gerar.'}
    elif action=='confirm' and data.get('confirm') is True:
        p=session.get('lessonBlockProposal') or {}
        if p.get('id')!=data.get('proposalId') or p.get('userId')!=owner or p.get('expiresAt','')<now.isoformat() or p.get('revision')!=fingerprint(storyboard,config):raise HTTPException(409,'A prévia mudou ou expirou. Prepare e revise novamente.')
        match['lessonBlockProposal.id']=p['id']
        updates={'lessonBlockApproval':{'proposalId':p['id'],'revision':p['revision'],'userId':owner}}
        result={'message':'Animações confirmadas somente para o novo curso. Gerar Curso e aprovar custos continuam sendo ações separadas.'}
    elif action=='cancel':
        p=session.get('lessonBlockProposal') or {}
        if p.get('id')!=data.get('proposalId') or p.get('userId')!=owner:raise HTTPException(409,'Prévia indisponível.')
        match['lessonBlockProposal.id']=p['id'];updates={'lessonBlockProposal':None,'lessonBlockApproval':None}
        result={'message':'Sugestões descartadas. Nenhum curso ou conteúdo foi alterado.'}
    else:raise HTTPException(400,'Prepare uma prévia ou confirme explicitamente a proposta.')
    saved=await database.agent_sessions.update_one(match,{'$set':updates})
    if not saved.matched_count:raise HTTPException(409,'A sessão mudou. Atualize a prévia, sem aplicar automaticamente.')
    return result

def apply_to_course(slides,source_indices,settings):
    """Called only by the new-course builder after approval validation."""
    if not settings:return slides
    mapped={r['index']:r for r in settings}
    result=copy.deepcopy(slides)
    for slide in result:
        choice=mapped.get(source_indices.get(slide.get('id')))
        if not choice:continue
        if any(e.get('type') in ('quiz','scenario','game','simulator','video') or any(e.get(k) for k in ('assessmentConfig','agentAssessment','quizConfig','scenarioData','gameConfig','videoQuizConfig')) for e in slide.get('elements',[])):continue
        for j,el in enumerate(slide.get('elements',[])):
            out=changed(slide,el,choice['direction'],choice['duration'],choice['stagger'])
            if out:slide['elements'][j]=out
    return result
