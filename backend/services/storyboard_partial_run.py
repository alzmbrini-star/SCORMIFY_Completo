"""Explicit missing-ID-only text execution; original responses/parent stay immutable."""
import asyncio
import copy
import hashlib
import json
from services.storyboard_jobs import BatchStore,input_fingerprint
from services.storyboard_partial import confirmed_recovery
from services.storyboard_inventory import planned_batches,validate_saved
from services.storyboard_spend import StoryboardSpendBudget,callbacks,lookup_callback


def normalized(session):
    from services.agent_language import normalize_structure_language
    from services.storytelling import plan_storytelling
    return plan_storytelling(normalize_structure_language(session['structure'],session['config']),session['config'])


def execution_plan(report):
    if not report['quote']['complete'] or not report.get('partialBatches'):
        raise ValueError('Recupere e revise os lotes antes de aprovar a retomada parcial.')
    result=[]
    for row in report['rows']:
        if row['status']=='partial_saved':
            if row['partialReview']['reviewSlides']:raise ValueError('Há slides recebidos para revisão; não serão reenviados.')
            ids=[s['id'] for s in row['partialReview']['rows'] if s['status']=='missing']
            result.append({'batch':row['batch'],'missingIds':ids,'recoveryDigest':row['partialResponseDigest']})
        elif row['status']=='missing':result.append({'batch':row['batch'],'missingIds':None})
        elif row['status']!='reusable':raise ValueError('Resposta existente exige revisão, sem substituição paga.')
    return result


def fragment_structure(structure,source):
    result=copy.deepcopy(structure);result['modules']=[];result['totalSlides']=len(source)
    for item in source:
        name=item.get('moduleName','')
        if not result['modules'] or result['modules'][-1]['title']!=name:result['modules'].append({'title':name,'slides':[]})
        result['modules'][-1]['slides'].append(copy.deepcopy(item))
    return result


class FragmentStore:
    """Separate candidate key prevents overwriting/replaying the original paid batch."""
    def __init__(self,store,index,source):
        self.store=store;self.source=source
        suffix=hashlib.sha256(json.dumps([s['id'] for s in source]).encode()).hexdigest()
        self.key=store._key(index)+':remaining:'+suffix
    async def load(self,index,source):
        self.store.check();return None
    async def load_candidate(self,index,source):
        self.store.check()
        value=self.store.db.agent_storyboard_batches.find_one({'_id':self.key,'sessionId':self.store.session_id})
        if value:
            if value.get('sourceIds')!=[s['id'] for s in source]:raise ValueError('Resposta faltante de outra versão.')
            return value['response']
    async def save_candidate(self,index,source,response):
        self.store.check()
        if not isinstance(response,str) or len(response.encode())>8*1024*1024:raise ValueError('Resposta fora do limite; sem repetição.')
        self.store.db.agent_storyboard_batches.update_one({'_id':self.key},{'$setOnInsert':{
            'sessionId':self.store.session_id,'sourceIds':[s['id'] for s in source],'response':response}},upsert=True)
    async def save(self,index,source,slides):
        self.store.check()  # Only the full merged batch may enter the completed cache.


class RemainingBudget(StoryboardSpendBudget):
    def enter_batch(self,index,source):
        ids=[s['id'] for s in source]
        if ids!=self.expected_ids:
            self.failed=True;raise ValueError('O gerador tentou enviar slides fora do recorte faltante.')
        return super().enter_batch(self.outer_index,source)


async def assemble(database,session,run,approval,generate,progress):
    """One attempt per missing original batch, strict final ID/order/preservation."""
    config=session['config'];structure=normalized(session)
    flat,batches=planned_batches(structure)
    store=BatchStore(database,session['id'],run)
    if approval['fingerprint']!=input_fingerprint(session['contentText'],session['structure'],config):raise ValueError('Entradas alteradas.')
    record,received=callbacks(database,session['id'],approval,run['runId'],session['structure'],field='partialStoryboardApproval',config=config)
    budget=RemainingBudget(approval,record,received,lookup_callback(database,session['id'],approval))
    from services.agent_pilot_budget import active_pilot_budget
    token=active_pilot_budget.set(budget)
    result=[];preserved={}
    plans={p['batch']:p for p in approval['remainingPlan']}
    try:
        for index,source in enumerate(batches,1):
            store.check()
            candidate=database.agent_storyboard_batches.find_one({'_id':store._key(index)+':candidate','sessionId':session['id']})
            recovered=None
            if candidate:
                if candidate.get('sourceIds')!=[s['id'] for s in source]:raise ValueError('Resposta original incompatível.')
                recovered=confirmed_recovery(candidate,source,config,approval['fingerprint'])
                if not recovered:raise ValueError('Resposta existente sem recuperação confirmada; reenvio bloqueado.')
                if recovered['reviewSlides']:raise ValueError('Resposta recebida inválida; reenvio bloqueado.')
                preserved.update({s['id']:copy.deepcopy(s) for s in recovered['slides']})
            saved=await store.load(index,source)
            if saved is not None:
                validate_saved(saved,source,config.get('adaptiveAssessments') is True,config)
                preserved.update({s['id']:copy.deepcopy(s) for s in saved})
                result.extend(saved)
                await progress(index,len(batches),f'{len(result)} de {len(flat)} slides salvos; lote {index} reaproveitado.')
                continue
            plan=plans.get(index)
            if not plan:raise ValueError('Lote não autorizado; nenhuma nova chamada.')
            valid={s['id']:s for s in (recovered or {}).get('slides',[])}
            missing=[s for s in source if s['id'] not in valid]
            if plan['missingIds'] is not None and [s['id'] for s in missing]!=plan['missingIds']:raise ValueError('IDs faltantes mudaram.')
            if recovered and plan.get('recoveryDigest')!=recovered['sourceDigest']:raise ValueError('Resposta original mudou.')
            if missing:
                budget.outer_index=index;budget.expected_ids=[s['id'] for s in missing]
                fragment=fragment_structure(structure,missing)
                from services.didactic_structuring import digest
                scope={'structureHash':digest(fragment),'slideIds':budget.expected_ids}
                fragment_store=FragmentStore(store,index,missing)
                value=await generate(session['id']+':remaining:'+str(index),session['contentText'],fragment,config,
                    checkpoint_store=fragment_store,pilot_scope=scope,partial_fragment=True)
                slides=value.get('slides',[])
                if len(slides)!=len(missing) or any(a.get('id')!=b['id'] or a.get('type')!=b['type'] for a,b in zip(slides,missing)):
                    raise ValueError('Resposta não preservou IDs, tipos e quantidade dos slides faltantes.')
                validate_saved(slides,missing,config.get('adaptiveAssessments') is True,config)
                valid.update({s['id']:s for s in slides})
            merged=[copy.deepcopy(valid[s['id']]) for s in source]
            await store.save(index,source,merged)
            result.extend(merged)
            await progress(index,len(batches),f'{len(result)} de {len(flat)} slides salvos; somente faltantes enviados, sem mídias.')
        if len(result)!=len(flat) or any(a.get('id')!=b['id'] or a.get('type')!=b['type'] for a,b in zip(result,flat)):
            raise ValueError('Resultado fora do escopo aprovado.')
        if any(next(s for s in result if s['id']==ident)!=value for ident,value in preserved.items()):
            raise ValueError('Um slide recuperado foi modificado; resultado não será aplicado.')
        storyboard={'slides':result,'qualityProfile':'premium'}
        for key in ('storytellingPlan','sourceCoverage','learningComplements','guidedPath','visualStoryBible'):
            if key in structure:storyboard[key]=copy.deepcopy(structure[key])
        if config.get('visualCourseMode')=='comic_course':
            from services.comic_course import specifications
            specifications(storyboard,config)
        return storyboard
    finally:active_pilot_budget.reset(token)
