import copy
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image

from services import comic_course as comic, comic_draft_art as art, comic_draft_assembly as assembly
from test_comic_draft_art import fixture, FX


@pytest.fixture
def saved(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'test-only')
    session, patch = fixture()
    storyboard, _, _ = art.revise(session, patch, FX)
    session.update(storyboard=storyboard, step='media_configured',
                   comicDraftArt={'id': 'a' * 32, 'status': 'complete', 'panels': 21})
    markup = ('<!doctype html><html><body><h1>Revisão dos conceitos com atividade de aplicação</h1>'
              '<button>Clique para ver a resposta</button><script>const cards = ['
              '{"question":"Quando avaliar?","answer":"Depois de ensinar o conceito."}];'
              'document.querySelector("button").onclick=function(){this.classList.toggle("flipped");'
              'this.textContent=cards[0].answer;};</script>' + ('<!-- original -->' * 20) + '</body></html>')
    sources = storyboard['slides']
    for s in sources[11:]:
        s['elements'] = [{'type': 'html', 'htmlContent': markup}]
    specs = comic.specifications(storyboard, session['config'])
    image = BytesIO()
    Image.new('RGB', (12, 8), 'blue').save(image, 'PNG')
    scope = {'sessionId': session['id'], 'ownerId': session['userId'], 'planId': 'a' * 32}
    rows = {key: {'_id': key, 'slide': i, 'panel': j, 'status': 'ready', 'data': image.getvalue(), **scope}
            for key, (i, j) in assembly.frame_manifest(session, specs).items()}
    course = {}

    async def find_frame(query, projection):
        row = rows[query['_id']]
        return {'data': row['data']} if all(row.get(k) == v for k,v in query.items()) else None

    async def find_existing(query, projection):
        return course if course and query['userId'] == course['userId'] else None

    async def insert(document):
        course.update(document)

    frames = SimpleNamespace(find=Mock(return_value=SimpleNamespace(to_list=AsyncMock(
        side_effect=lambda _: [{k:v for k,v in row.items() if k != 'data'} for row in rows.values()]))),
        find_one=AsyncMock(side_effect=find_frame))
    db = SimpleNamespace(agent_comic_draft_frames=frames, project_assets=SimpleNamespace(bulk_write=AsyncMock()),
                         agent_sessions=SimpleNamespace(find_one=AsyncMock(return_value={'_id': 1})),
                         projects=SimpleNamespace(find_one=AsyncMock(side_effect=find_existing),
                                                 insert_one=AsyncMock(side_effect=insert)))
    send = AsyncMock(side_effect=AssertionError('No provider may be called during saved assembly'))
    monkeypatch.setattr(art.portraits, 'render_panel', send)
    return db, session, rows, course, markup, send


@pytest.mark.asyncio
async def test_assemble_keeps_27_slides_21_frames_exact_interaction_and_no_provider(saved):
    db, session, rows, course, markup, send = saved
    snapshot = copy.deepcopy(session)
    output = await assembly.assemble(db, session, 'a' * 32, 27, 21)
    assert output == {'projectId': course['id'], 'slides': 27, 'frames': 21, 'aiCalls': 0, 'alreadyAssembled': False}
    target = course['course']['slides']
    assert [s['id'] for s in target] == [s['id'] for s in snapshot['storyboard']['slides']]
    assert [s['elements'][0]['htmlContent'] for s in target[11:]] == [markup] * 16
    html = target[3]['elements'][0]['htmlContent']
    for copy_text in ('Como avaliar os fatos?', 'Os registros ajudam.', 'Vamos avaliar os fatos.'):
        assert copy_text in html
    writes = [item for call in db.project_assets.bulk_write.await_args_list for item in call.args[0]]
    assert len(writes) == len(rows) == 21
    for item in writes:
        f = item._filter
        assert f'/api/projects/{course["id"]}/assets/{f["filename"]}' in ''.join(
            s['elements'][0]['htmlContent'] for s in target)
        assert f['project_id'] == course['id']
        assert item._doc['$setOnInsert']['content_type'] == 'image/png'
    assert 'Autores:' not in target[0]['elements'][0]['htmlContent']
    assert not any(s['autoAdvance'] for s in target)
    assert session == snapshot
    assert (await assembly.assemble(db, session, 'a' * 32, 27, 21))['alreadyAssembled']
    assert db.projects.insert_one.await_count == 1
    send.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('issue', ['missing', 'wrong_panel', 'png', 'existing_project', 'draft_changed', 'empty_activity'])
async def test_assemble_fails_without_writing_any_project(saved, issue):
    db, session, rows, course, _, send = saved
    key = next(iter(rows))
    if issue == 'missing':
        del rows[key]
    elif issue == 'wrong_panel':
        rows[key]['panel'] = 8
    elif issue == 'png':
        rows[key]['data'] = b'invalid'
    elif issue == 'existing_project':
        session['projectId'] = 'other'
    elif issue == 'draft_changed':
        db.agent_sessions.find_one.return_value = None
    elif issue == 'empty_activity':
        session['storyboard']['slides'][-1]['elements'] = []
    with pytest.raises(ValueError):
        await assembly.assemble(db, session, 'a' * 32, 27, 21)
    assert not course
    db.projects.insert_one.assert_not_awaited()
    send.assert_not_awaited()
