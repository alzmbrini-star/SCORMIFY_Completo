import copy,json,asyncio,zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from services.slide_backgrounds import SlideBackgroundRequest,apply_background

def fixture():
    return {'id':'p','course':{'slides':[{'id':f's{i}','background':'#ffffff','backgroundImage':'/original.png','elements':[{'id':f'e{i}','type':'text','content':'Original','style':{'fontSize':20},'quizConfig':{'questions':[{'id':'q','prompt':'Pergunta intacta'}]}}]} for i in range(13)]}}
def request(scope='all',**kw):
    return SlideBackgroundRequest(mode='linear',colors=['#112233','#336699'],angle=135,scope=scope,slideId='s3',expectedSlideIds=[f's{i}' for i in range(13)],confirmAll=scope=='all',**kw)
@pytest.mark.asyncio
@pytest.mark.parametrize('scope,count',[('selected',1),('all',13)])
async def test_atomic_background_patch_never_replaces_content(scope,count):
    p=fixture();before=copy.deepcopy(p)
    db=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1))))
    result=await apply_background(db,p,request(scope),'date')
    query,update=db.projects.update_one.call_args.args
    assert query=={'id':'p','course':p['course']} and p==before
    changes=update['$set'];assert len(changes)==count+1
    assert all(k=='updatedAt' or k.endswith('.background') for k in changes)
    assert len(result['slideIds'])==count
    assert result['background']=='linear-gradient(135deg, #112233 0%, #336699 100%)'
@pytest.mark.asyncio
async def test_stale_course_or_unconfirmed_bulk_is_rejected():
    db=SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=0))))
    with pytest.raises(HTTPException):await apply_background(db,fixture(),request(),'date')
    data=request();data.confirmAll=False;db.projects.update_one.reset_mock()
    with pytest.raises(HTTPException):await apply_background(db,fixture(),data,'date')
    db.projects.update_one.assert_not_awaited()
    data=request();data.expectedSlideIds.reverse()
    with pytest.raises(HTTPException):await apply_background(db,fixture(),data,'date')
    db.projects.update_one.assert_not_awaited()
@pytest.mark.parametrize('changes',[{'colors':['red','blue']},{'colors':['#000000;url(x)','#ffffff']},{'angle':361},{'mode':'url'},{'colors':['#000000']}])
def test_background_input_is_bounded_css(changes):
    values=request().model_dump();values.update(changes)
    with pytest.raises(ValidationError):SlideBackgroundRequest(**values)

def test_gradient_survives_html_scorm_single_page_without_course_changes(tmp_path):
    from services.html_exporter import generate_standalone_html
    from services.single_page_exporter import generate_single_page_html
    from services.scorm_exporter import export_scorm_package
    from models import Project
    gradient=request().css()
    p={'id':'gradient-test','name':'Teste gradiente','enableVlibras':False,'course':{'slides':[{'id':'s','title':'Teste','background':gradient,'elements':[{'id':'t','type':'text','content':'Texto preservado','x':1,'y':2,'width':300,'height':100}]}]}}
    before=copy.deepcopy(p);out=tmp_path/'gradient.html'
    asyncio.run(generate_standalone_html(p,str(tmp_path),output_path=str(out)))
    data=json.JSONDecoder().raw_decode(out.read_text(encoding='utf-8').split('var courseData = ',1)[1])[0]
    assert data['slides'][0]['background']==gradient
    assert f'background:{gradient}' in generate_single_page_html(p,str(tmp_path))
    scorm=export_scorm_package(Project(**p),str(tmp_path/'storage'),str(tmp_path/'scorm'))
    with zipfile.ZipFile(scorm) as z:assert json.loads(z.read('course.json'))['slides'][0]['background']==gradient
    assert p==before

def test_case_v2_skips_generic_fixed_fit_in_all_players():
    from pathlib import Path
    base=Path(__file__).resolve().parents[2]
    html=(base/'backend/services/html_exporter.py').read_text(encoding='utf-8')
    branch=next(line for line in html.splitlines() if 'if (!elem.guidedActivity' in line)
    assert 'data-case-study-version="2"' in branch
    scorm=(base/'backend/services/export_assets/player.js').read_text(encoding='utf-8')
    assert 'wrappedHtml.indexOf(\'data-case-study-version="2"\') === -1' in scorm
    editor=(base/'frontend/src/utils/htmlUtils.js').read_text(encoding='utf-8')
    assert 'data-case-study-version=' in editor

@pytest.mark.asyncio
async def test_background_route_checks_edit_role_and_project_access(monkeypatch):
    import routes.projects_slides as route
    load=AsyncMock(return_value=fixture());monkeypatch.setattr(route,'load_authorized_project',load)
    db=SimpleNamespace(projects=SimpleNamespace(find_one=AsyncMock(return_value=fixture()),update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1))))
    monkeypatch.setattr(route,'db',db)
    monkeypatch.setattr('routes.projects_common.can_access_project',lambda user,p:True)
    with pytest.raises(HTTPException) as denied:await route.update_slide_backgrounds('p',request(),{'user_id':'u','roles':['student']})
    assert denied.value.status_code==403;load.assert_not_awaited()
    await route.update_slide_backgrounds('p',request(),{'user_id':'u','roles':['editor']})
    load.assert_awaited_once_with('p',{'user_id':'u','roles':['editor']})
