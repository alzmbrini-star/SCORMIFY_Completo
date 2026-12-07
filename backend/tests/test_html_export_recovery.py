import asyncio,copy
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
import pytest
from fastapi import HTTPException
from services.html_export_recovery import ACTIVE,REPORT,attempt_fields,hydrate_assets,public_status,source_revision


def sample():
    return {'id':'p','updatedAt':'r1','course':{'slides':[{'id':'s','elements':[{'id':'image','type':'image',
       'src':'https://old.example/api/projects/p/assets/gamma.webp?astryx_image=v1'},
       {'type':'html','htmlContent':'<script id="assessment-data">{"questions":[{"id":"q1","media":{"url":"/api/projects/p/assets/support.png?astryx_image=v1"}}]}</script>'}]}]}}


@pytest.mark.asyncio
async def test_hydration_reuses_cache_deduplicates_queries_and_preserves_source(tmp_path):
    project=sample();before=copy.deepcopy(project);(tmp_path/'gamma.webp').write_bytes(b'cached original')
    async def restore(db,pid,name,path):path.write_bytes(b'original PNG');return True
    callback=AsyncMock();token=REPORT.set(callback)
    try:
        with patch('services.asset_store.restore_asset_to_path',side_effect=restore) as lookup:
            result=await hydrate_assets(project,object(),tmp_path)
    finally:REPORT.reset(token)
    assert project==before
    assert result['course']['slides'][0]['elements'][0]['src']=='/api/projects/p/assets/gamma.webp'
    assert lookup.call_count==1 and lookup.call_args.args[2]=='support.png'
    assert callback.await_count==2


@pytest.mark.asyncio
async def test_missing_file_stops_export_without_network_or_generation(tmp_path):
    with patch('services.asset_store.restore_asset_to_path',new_callable=AsyncMock,return_value=False):
        with pytest.raises(ValueError,match='gamma.webp'):await hydrate_assets(sample(),object(),tmp_path)


@pytest.mark.asyncio
async def test_asset_timeout_is_actionable_and_never_repeats_automatically(tmp_path):
    with patch('services.asset_store.restore_asset_to_path',new_callable=AsyncMock,side_effect=asyncio.TimeoutError) as restore:
        with pytest.raises(ValueError,match='Tempo esgotado.*gamma.webp'):await hydrate_assets(sample(),object(),tmp_path)
    assert restore.await_count==1


@pytest.mark.asyncio
async def test_legacy_recovery_requires_current_saved_version_and_duplicate_claim_does_not_launch():
    from routes import export as route
    p=sample();job={'id':'j','status':'processing','progress':35}
    current={**job,**attempt_fields()}
    db=SimpleNamespace(projects=SimpleNamespace(find_one=AsyncMock(return_value=p)),
       jobs=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=0)),find_one=AsyncMock(return_value=current)))
    req=SimpleNamespace(json=AsyncMock(return_value={'confirm':True}))
    with patch.object(route,'db',db),patch.object(route,'_owned_html_job',new_callable=AsyncMock,return_value=(p,job)),patch.object(route,'_launch_html_export') as launch:
        with pytest.raises(HTTPException) as caught:await route.recover_html_export('p','j',req,{})
        assert caught.value.status_code==422
        req.json.return_value={'confirm':True,'useCurrentSavedVersion':True}
        result=await route.recover_html_export('p','j',req,{})
        assert result['status']=='processing' and not result['recoverable']
        launch.assert_not_called()


def test_completed_active_expired_and_legacy_status():
    legacy={'id':'j','status':'processing','progress':35}
    assert public_status(legacy)['recoverable']
    assert public_status(legacy)['status']=='interrupted'
    future=(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat()
    assert not public_status({**legacy,'leaseUntil':future})['recoverable']
    ACTIVE['j']=SimpleNamespace(done=lambda:False)
    try:assert not public_status(legacy)['recoverable']
    finally:ACTIVE.pop('j')
    assert not public_status({**legacy,'status':'completed'})['recoverable']
    assert len({attempt_fields()['htmlAttempt'] for _ in range(3)})==3


@pytest.mark.asyncio
async def test_recovery_requires_confirm_preserves_options_and_claims_once():
    from routes import export as route
    p=sample();job={'id':'j','type':'html_export','status':'failed','htmlAttempt':'old',
        'sourceRevision':source_revision(p),'exportOptions':{'singlePage':False,'enableVlibras':False}}
    collection=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)))
    database=SimpleNamespace(jobs=collection,projects=SimpleNamespace(find_one=AsyncMock(return_value=p)))
    req=SimpleNamespace(json=AsyncMock(return_value={'confirm':True}))
    with patch.object(route,'db',database),patch.object(route,'_owned_html_job',new_callable=AsyncMock,return_value=(p,job)),patch.object(route,'_launch_html_export') as launch,patch.object(route,'_get_external_url',return_value='https://example'):
        result=await route.recover_html_export('p','j',req,{})
        assert result['status']=='processing' and not result['recoverable']
        assert launch.call_count==1
        assert collection.update_one.call_args.args[0]['htmlAttempt']=='old'
        assert launch.call_args.args[3] is False
        req.json.return_value={'confirm':False}
        with pytest.raises(HTTPException):await route.recover_html_export('p','j',req,{})
        p['course']['slides'][0]['notes']='edited'
        req.json.return_value={'confirm':True}
        with pytest.raises(HTTPException) as caught:await route.recover_html_export('p','j',req,{})
        assert caught.value.status_code==409
        assert launch.call_count==1


@pytest.mark.asyncio
async def test_old_attempt_cannot_publish_after_recovery():
    from routes import export as route
    db=SimpleNamespace(jobs=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=0))))
    with patch.object(route,'db',db):
        with pytest.raises(RuntimeError):await route._html_notify('j','old',{'status':'completed'})
    assert db.jobs.update_one.call_args.args[0]=={'id':'j','htmlAttempt':'old'}


@pytest.mark.asyncio
async def test_project_and_task_authorization_precedes_recovery():
    from routes import export as route
    with patch.object(route,'load_authorized_project',new_callable=AsyncMock,side_effect=HTTPException(404,'not found')),patch.object(route,'db') as db:
        with pytest.raises(HTTPException):await route._owned_html_job('other','j',{})
        db.jobs.find_one.assert_not_called()


@pytest.mark.asyncio
async def test_real_31_slide_html_inlines_all_five_images_and_reports_slides(tmp_path):
    import json,re
    from PIL import Image
    from services.assessment_renderer import assessment_element
    from services.html_exporter import generate_standalone_html
    for i in range(5):Image.new('RGB',(80,60),(i*40,60,100)).save(tmp_path/f'question{i}.png')
    Image.new('RGB',(160,90),'navy').save(tmp_path/'gamma.webp')
    questions=[{'id':f'q{i}','type':'single_choice','prompt':f'Questão {i}',
       'media':{'kind':'image','url':f'/api/projects/p/assets/question{i}.png'},
       'options':[{'id':'a','text':'Sim','isCorrect':True},{'id':'b','text':'Não','isCorrect':False}]} for i in range(5)]
    slides=[{'id':f's{i}','elements':[{'id':f'e{i}','type':'image','src':'/api/projects/p/assets/gamma.webp'}]} for i in range(30)]
    slides.append({'id':'evaluation','elements':[assessment_element(questions)]})
    project={'id':'p','name':'Preservado','enableVlibras':False,'course':{'slides':slides}}
    before=copy.deepcopy(project);events=[]
    async def callback(update):events.append(update)
    token=REPORT.set(callback)
    path=tmp_path/'output.html'
    try:await generate_standalone_html(project,str(tmp_path),output_path=str(path))
    finally:REPORT.reset(token)
    raw=path.read_text(encoding='utf-8');_,offset=raw.split('var courseData = ',1)
    data,_=json.JSONDecoder().raw_decode(offset)
    assert len(data['slides'])==31
    document=data['slides'][-1]['elements'][0]['htmlContent']
    snapshot=json.loads(re.search(r'<script[^>]*id="assessment-data"[^>]*>([\s\S]*?)</script>',document)[1])
    assert len(snapshot['questions'])==5
    assert all(q['media']['url'].startswith('data:image/png;base64,') for q in snapshot['questions'])
    assert [q['id'] for q in snapshot['questions']]==[q['id'] for q in questions]
    assert all(q['options'][0]['isCorrect'] for q in snapshot['questions'])
    assert any('31 de 31' in e['message'] for e in events)
    assert events[-1]['progress']==78
    assert project==before
    assert '__SCORMIFY_' not in raw
