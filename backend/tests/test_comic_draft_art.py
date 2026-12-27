import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock

from pymongo.errors import DuplicateKeyError
import pytest

from services import comic_course as comic, comic_draft_art as art


FX = {'available': True, 'rate': 5.6779, 'asOfDate': '2026-12-24', 'source': 'BCB'}


def fixture():
    config = {'visualCourseMode': 'comic_course'}
    cast = comic.options(config).characters
    names = [c.name for c in cast]
    refs = [{'id': f'portrait-{i}', 'character': c.model_dump(), 'digest': str(i)*64} for i,c in enumerate(cast)]
    credits = '<h1>Curso</h1><p>Boas-vindas.</p><p><strong>Autores:</strong> Pessoas por confirmar</p>'
    slides = [{'id': 'cover', 'type': 'title', 'elements': [{'type': 'text', 'content': credits}]}]
    panel = {'scene': 'Duas pessoas observam uma tabela.', 'caption': 'Um cenário de trabalho.',
             'dialogues': [{'speaker': names[0], 'text': 'Vamos avaliar os fatos.'}]}
    question = {'prompt': 'Como avaliar os fatos?',
                'choices': [{'text': 'Procure registros.', 'feedback': 'Os registros ajudam.'},
                            {'text': 'Ignore os registros.', 'feedback': 'Faltam evidências.'}], 'correct': 0}
    original_question = {**question, 'prompt': 'Qual decisão está alinhada à aula?'}
    for i in range(10):
        lesson = {'panels': [copy.deepcopy(panel) for _ in range(3 if i == 9 else 2)],
                  'interaction': copy.deepcopy(original_question), 'takeaway': 'Observar informações antes de tomar decisões.'}
        slides.append({'id': f'content-{i}', 'type': 'content', 'comicLesson': lesson})
    slides.extend({'id': f'other-{i}', 'type': 'flashcard', 'elements': [{'type':'text','content':'Original'}]} for i in range(16))
    return {'id':'draft','userId':'owner','step':'storyboarded','config':config,
            'storyboard':{'slides':slides},'comicPortraits':refs}, {
        'expectedSlides':27,'expectedPanels':21,'coverCredit':'Autores: Pessoas por confirmar',
        'questions':[{'slide':i,'interaction':copy.deepcopy(question)} for i in (4,7,9,10)],
        'references':[{'slide':i,'panel':1,'characters':names.copy()} for i in range(2,11)],
        'ceilingBrl':'19.77',
    }


def test_review_preserves_slide_ids_falas_and_rates(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','test-only')
    session, patch = fixture()
    before = copy.deepcopy(session)
    storyboard, plan, result = art.revise(session,patch,FX)
    assert session==before
    assert (result['slides'],result['panels'],result['referencePanels'],result['estimatedBrl'])==(27,21,9,19.77)
    assert storyboard['slides'][0]['elements'][0]['content']=='<h1>Curso</h1><p>Boas-vindas.</p>'
    assert [r['id'] for r in storyboard['slides']]==[r['id'] for r in before['storyboard']['slides']]
    assert sum(len(job['names'])==2 for job in plan['jobs'])==9
    for i, old in enumerate(before['storyboard']['slides'][1:11],1):
        for p, new in zip(old['comicLesson']['panels'],storyboard['slides'][i]['comicLesson']['panels']):
            assert p['dialogues']==new['dialogues'] and p['scene']==new['scene']
    assert storyboard['slides'][11:]==before['storyboard']['slides'][11:]
    with pytest.raises(ValueError,match='acima do teto'):
        art.revise(session,{**patch,'ceilingBrl':'19.76'},FX)
    with pytest.raises(ValueError,match='sem curso vinculado'):
        art.revise({**session,'projectId':'course'},patch,FX)
    with pytest.raises(ValueError,match='não repetir'):
        comic.check_approval({**session,'comicDraftArt':{'id':'art'}})


@pytest.mark.asyncio
async def test_private_output_only_once_and_runs_do_not_touch_projects(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY','test-only')
    session,patch=fixture()
    current=copy.deepcopy(session)
    frames={}
    async def update_session(query,change):
        assert query['id']==session['id'] and query['userId']==session['userId'] and query['projectId'] is None
        for path,value in change['$set'].items():
            base,_,part=path.partition('.')
            if part:current[base][part]=value
            else:current[base]=value
        return SimpleNamespace(matched_count=1)
    async def insert(row):
        if row['_id'] in frames:raise DuplicateKeyError('dup')
        frames[row['_id']]=copy.deepcopy(row)
    async def update_frame(row,change):
        frames[row['_id']].update(change['$set'])
        return SimpleNamespace(matched_count=1)
    async def provider(prompt,names,references,allowance,operation):
        assert frames[operation]['status']=='reserved'
        allowance.reserve(art.portraits.PANEL_KIND, operation=operation)
        return b'image'
    send=AsyncMock(side_effect=provider)
    monkeypatch.setattr(art.portraits,'render_panel',send)
    monkeypatch.setattr(art.portraits,'load_bindings',AsyncMock(return_value={'Lucas':b'ref','Dani':b'ref'}))
    db=SimpleNamespace(agent_sessions=SimpleNamespace(update_one=update_session,
        find_one=AsyncMock(side_effect=lambda *_:copy.deepcopy(current))),
        agent_comic_draft_frames=SimpleNamespace(insert_one=insert,update_one=update_frame,
           find_one=AsyncMock(side_effect=lambda *_:next(iter(frames.values()),None))),
        agent_comic_portraits=object())
    _,_,view=art.revise(session,patch,FX)
    result=await art.apply(db,session,patch,FX,view['previewId'])
    assert current[art.FIELD]['status']=='prepared' and not frames
    worker_snapshot=copy.deepcopy(current)
    plan,refs=await art.start(db,worker_snapshot,{**FX,'retrievedAt':'other worker'},result['planId'])
    with pytest.raises(ValueError,match='primeiro envio'):
        await art.start(db,current,FX,result['planId'])
    await art.render(db,worker_snapshot,plan,refs)
    assert current[art.FIELD]['status']=='complete'
    assert len(frames)==send.await_count==21 and set(f['status'] for f in frames.values())=={'ready'}
    await art.render(db,worker_snapshot,plan,refs)
    assert send.await_count==21
