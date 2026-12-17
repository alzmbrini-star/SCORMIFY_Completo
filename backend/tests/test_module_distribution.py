import copy,hashlib,json
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException,APIRouter
from services import module_distribution as d
from services.source_coverage import source_sections

def fixture():
    text='\n\n'.join('Unidade '+str(i)+' Tema '+str(i)+'\n\nUma explicação original completa do tema '+str(i)+'.\n\nUm exemplo preservado do mesmo tema.' for i in range(1,9))
    sections=source_sections(text)
    modules=[{'id':'m'+str(i),'title':'Original '+str(i),'description':'Descrição original preservada','slides':[]} for i in range(5)]
    for section in sections:
        refs=[x['id'] for x in section['items']]
        modules[0]['slides'].append({'id':section['id'],'title':section['title'],'type':'content','sourceRefs':refs,'purpose':'Texto integral sem mudanças','extra':{'image':'original.png'}})
    modules[0]['slides'].insert(0,{'id':'cover','type':'title','title':'Capa original'})
    for i,kind in enumerate(['scenario','simulator','quiz','game']):
        modules[i]['slides'].append({'id':'a'+str(i),'title':'Atividade original','type':kind,'options':['A','B'],'score':7})
    modules[-1]['slides'].append({'id':'end','type':'summary','title':'Síntese original'})
    session={'id':'draft','userId':'owner','companyId':'company','step':'structured','contentText':text,'fileName':'original.docx',
        'updatedAt':'v1','config':{'modules':5,'visualCourseMode':'comic_course','narrationEnabled':False},
        'structure':{'courseTitle':'Original','modules':modules},'storyboard':None,'mediaConfig':{},'chatHistory':['original']}
    plan={'version':1,'draftId':'draft','sourceTextSha256':hashlib.sha256(text.encode()).hexdigest(),
        'modules':[{'title':'Aprovado '+str(i+1),'sourceRefs':[x['id'] for x in s['items']]} for i,s in enumerate(sections)],
        'fallbackByOriginalModule':{'1':1,'2':3,'3':3,'4':4,'5':8}}
    return session,plan

def flat(s):return {x['id']:x for m in s['modules'] for x in m['slides']}

def test_preview_is_pure_preserves_every_slide_and_source_ref_and_activity():
    s,p=fixture();before=copy.deepcopy(s);structure,view=d.preview(s,p)
    assert s==before and flat(structure)==flat(s['structure'])
    assert view['previewId']==d.digest([d.fingerprint(s),p,structure])
    assert len(structure['modules'])==8 and view['totalSlides']==len(flat(s['structure']))
    assert view['activities']==4 and view['aiCalls']==0 and not view['generated']
    assert structure['modules'][0]['slides'][0]['id']=='cover'
    assert structure['modules'][-1]['slides'][-1]['id']=='end'
    assert [x['id'] for x in structure['modules'][2]['slides'] if x.get('type') in d.ACTIVITIES]==['a1','a2']

def test_legacy_activity_references_cannot_override_explicit_topic_destination():
    s,p=fixture();intro=p['modules'][0]['sourceRefs']
    for module in s['structure']['modules']:
        for slide in module['slides']:
            if slide.get('type') in d.ACTIVITIES:slide['sourceRefs']=intro[:]
    structure,_=d.preview(s,p)
    assert flat(structure)==flat(s['structure'])
    assert [x['id'] for x in structure['modules'][2]['slides'] if x.get('type') in d.ACTIVITIES]==['a1','a2']

@pytest.mark.parametrize('mutation',[
    lambda p:p.update(draftId='another'),lambda p:p.update(sourceTextSha256='wrong'),
    lambda p:p['modules'][0]['sourceRefs'].pop(),
    lambda p:p['modules'][0]['sourceRefs'].append(p['modules'][1]['sourceRefs'][0]),
    lambda p:p['fallbackByOriginalModule'].update({'2':99}),lambda p:p.update(extra='not allowed')])
def test_incorrect_or_incomplete_map_fails_closed(mutation):
    s,p=fixture();before=copy.deepcopy(s);mutation(p)
    with pytest.raises(ValueError):d.preview(s,p)
    assert s==before

@pytest.mark.parametrize('update',[{'step':'storyboarding'},{'projectId':'course'},{'pilot':{'version':1}},
 {'storyboard':{'slides':[{'id':'saved'}]}},{'mediaConfig':{'0':{'type':'none'}}},
 {'generationPaidOperations':[{'sent':True}]},{'storyboardSpendApproval':{'consumedAt':'before'}}])
def test_generated_or_busy_or_paid_sources_are_never_reset(update):
    s,p=fixture();s.update(update)
    with pytest.raises(ValueError):d.preview(s,p)

def test_cross_module_slide_is_not_split_or_duplicated():
    s,p=fixture();slides=s['structure']['modules'][0]['slides']
    a,b=slides[1:3];a['sourceRefs']+=b['sourceRefs'];slides.remove(b)
    # Keep a second existing source slide in module 2, as in the real draft.
    s['structure']['modules'][1]['slides'].append({'id':'unreferenced','type':'content','title':'Preservado'})
    p['fallbackByOriginalModule']['2']=2
    structure,view=d.preview(s,p)
    assert flat(structure)==flat(s['structure']) and len(view['crossReferences'])==1

class DB:
    def __init__(self,s):self.doc=copy.deepcopy(s);self.agent_sessions=self;self.writes=[]
    async def update_one(self,q,patch):
        for k,v in q.items():
            if k==d.SNAPSHOT:
                if d.SNAPSHOT in self.doc:return SimpleNamespace(matched_count=0)
            elif self.doc.get(k)!=v:return SimpleNamespace(matched_count=0)
        self.writes.append((copy.deepcopy(q),copy.deepcopy(patch)));self.doc.update(copy.deepcopy(patch['$set']))
        return SimpleNamespace(matched_count=1)

@pytest.mark.asyncio
async def test_atomic_backup_apply_and_retry_are_single_write_and_preserve_original():
    s,p=fixture();before=copy.deepcopy(s);_,v=d.preview(s,p);db=DB(s)
    result=await d.apply(db,s,p,v['previewId'],True)
    assert result['applied'] and not result['generated'] and len(db.writes)==1
    assert db.doc[d.SNAPSHOT]['original']==before and flat(db.doc['structure'])==flat(before['structure'])
    assert db.doc['config']=={**before['config'],'modules':8}
    assert d.backup(db.doc)['draft']==before
    downloaded=json.loads(json.dumps(d.backup(db.doc)))
    assert d.digest(downloaded['draft'])==downloaded['sha256']
    assert (await d.apply(db,db.doc,p,v['previewId'],True))['alreadyApplied']
    assert len(db.writes)==1

@pytest.mark.asyncio
async def test_no_consent_stale_preview_and_concurrent_change_never_write():
    s,p=fixture();_,v=d.preview(s,p);db=DB(s)
    for ident,confirm in [(v['previewId'],False),('stale',True)]:
        with pytest.raises(HTTPException):await d.apply(db,s,p,ident,confirm)
    db.doc['config']['title']='Concurrent edit'
    with pytest.raises(HTTPException):await d.apply(db,s,p,v['previewId'],True)
    assert not db.writes and d.SNAPSHOT not in db.doc

def test_corrupt_backup_is_not_returned():
    s,_=fixture();s[d.SNAPSHOT]={'original':{},'originalHash':'wrong'}
    with pytest.raises(HTTPException):d.backup(s)

def endpoint(router,suffix):return next(r.endpoint for r in router.routes if r.path.endswith(suffix))

@pytest.mark.asyncio
async def test_distribution_routes_require_owner_before_reading_backup_or_writing(monkeypatch):
    from routes import agent_pilot as routes
    router=APIRouter();routes.register(router)
    async def denied(*args):raise HTTPException(404,'Não encontrado')
    monkeypatch.setattr(routes,'owned',denied)
    for suffix in ['module-distribution-status','module-distribution-backup']:
        with pytest.raises(HTTPException) as exc:await endpoint(router,suffix)('draft',{'user_id':'stranger'})
        assert exc.value.status_code==404

@pytest.mark.asyncio
async def test_preview_endpoint_is_provider_free_and_never_writes(monkeypatch):
    from routes import agent_pilot as routes
    s,p=fixture();router=APIRouter();routes.register(router)
    monkeypatch.setattr(routes,'owned',AsyncMock(return_value=s))
    monkeypatch.setattr(routes,'body',AsyncMock(return_value={'plan':p}))
    write=AsyncMock();monkeypatch.setattr(routes,'db',SimpleNamespace(agent_sessions=SimpleNamespace(update_one=write)))
    result=await endpoint(router,'module-distribution-preview')('draft',None,{'user_id':'owner'})
    assert result['aiCalls']==0;write.assert_not_awaited()
    with pytest.raises(HTTPException) as exc:await endpoint(router,'module-distribution-apply')('draft',None,{'user_id':'owner','role':'aprovador'})
    assert exc.value.status_code==403;write.assert_not_awaited()

def test_backup_is_excluded_from_general_draft_responses():
    from pathlib import Path
    source=(Path(__file__).parents[1]/'routes/agent.py').read_text(encoding='utf-8')
    assert '"moduleDistributionSnapshot": 0' in source
    assert "'moduleDistributionSnapshot': 0" in source
