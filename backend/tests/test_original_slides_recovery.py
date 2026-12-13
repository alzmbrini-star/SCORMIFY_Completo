import asyncio
import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from services.original_slides_recovery import preview, restored_slides, recover
from services.didactic_structuring import source_html, digest


def fixture():
    blocks = [{'id': str(i), 'kind': 'text', 'html': '<p>Original '+str(i)+'</p>', 'text': 'Original '+str(i)} for i in range(67)]
    originals = [{'id': 's'+b['id'], 'title': 'Slide '+b['id'], 'didacticSourceBlocks': [b['id']],
        'elements': [{'content': source_html([b], 'assets')}]} for b in blocks]
    proposals = [{'id': 'p'+str(i), 'title': 'Proposta', 'derivedActivity': 'quiz',
        'sourceRefs': ['0'], 'sourceExcerpt': 'Original 0'} for i in range(36)]
    session = {'id': 'session', 'projectId': 'target', 'config': {'contentMode': 'didactic_structuring'},
        'didacticSources': [{'filename': 'original.pdf', 'blocks': blocks}],
        'documentExtraction': {'assetProjectId': 'assets', 'images': []},
        'storyboard': {'slides': originals + proposals}}
    project = {'id': 'target', 'course': {'title': 'Curso', 'slides': []}, 'updatedAt': 'before'}
    return project, session


def test_exact_67_sources_and_36_proposals_preserved():
    p, s = fixture(); before = copy.deepcopy(s)
    plan = preview(p, s); slides = restored_slides(p, s)
    assert (plan['sourceCount'], plan['pendingCount'], plan['cost']) == (67, 36, 0)
    assert len(slides) == 67 and s == before
    assert slides == restored_slides(p, s)
    assert all('<p>Original '+str(i)+'</p>' in slide['elements'][0]['htmlContent'] for i, slide in enumerate(slides))
    assert [v['id'] for v in slides] == ['s'+str(i) for i in range(67)]


@pytest.mark.parametrize('mutation', ['nonempty', 'busy', 'wrong_project', 'missing_block', 'changed_text'])
def test_refuses_unsafe_recovery(mutation):
    p, s = fixture()
    if mutation == 'nonempty': p['course']['slides'] = [{'id': 'existing'}]
    if mutation == 'busy': s['step'] = 'generating_course'
    if mutation == 'wrong_project': s['projectId'] = 'other'
    if mutation == 'missing_block': s['storyboard']['slides'].pop(0)
    if mutation == 'changed_text': s['storyboard']['slides'][0]['elements'][0]['content'] = 'changed'
    with pytest.raises(ValueError): preview(p, s)


def execute(p, s, *, backup=None, matched=1, fresh=None, token=None, assets=None):
    db = SimpleNamespace(projects=SimpleNamespace(update_one=AsyncMock(return_value=SimpleNamespace(matched_count=matched))),
        project_assets=SimpleNamespace(find_one=AsyncMock(side_effect=assets or []), update_one=AsyncMock()))
    backup = backup or AsyncMock(return_value='backup')
    reload = AsyncMock(return_value=fresh or s)
    result = asyncio.run(recover(db, p, s, token or preview(p, s)['fingerprint'], 'u', reload, backup))
    return result, db, backup


def test_only_target_course_written_and_idempotent_retry():
    p, s = fixture(); result, db, backup = execute(p, s)
    guard, update = db.projects.update_one.call_args.args
    assert guard == {'id': 'target', 'course': p['course'], 'updatedAt': 'before'}
    assert set(update['$set']) == {'course.slides', 'course.updatedAt', 'updatedAt', 'originalSlidesRecovery'}
    p['course']['slides'] = update['$set']['course.slides']; p['originalSlidesRecovery'] = update['$set']['originalSlidesRecovery']
    retry, db2, backup2 = execute(p, s, token=result['fingerprint'])
    assert retry['alreadyRecovered'] and retry['sourceCount'] == 67
    backup2.assert_not_awaited(); db2.projects.update_one.assert_not_awaited()


def test_stale_preview_and_concurrent_course_edit():
    p, s = fixture(); token = preview(p, s)['fingerprint']; p['updatedAt'] = 'edited'
    with pytest.raises(HTTPException) as exc: execute(p, s, token=token)
    assert exc.value.status_code == 409
    with pytest.raises(HTTPException): execute(p, s, matched=0)


def test_changed_source_backup_failure_and_missing_asset_abort():
    p, s = fixture(); fresh = copy.deepcopy(s); fresh['config']['title'] = 'changed'
    with pytest.raises(HTTPException): execute(p, s, fresh=fresh)
    with pytest.raises(RuntimeError): execute(p, s, backup=AsyncMock(side_effect=RuntimeError('backup failed')))
    s['documentExtraction']['images'] = [{'filename': 'x.png'}]
    with pytest.raises(ValueError, match='indisponível'): execute(p, s, assets=[None])


def test_asset_collision_does_not_overwrite():
    p, s = fixture(); s['documentExtraction']['images'] = [{'filename': 'x.png'}]
    with pytest.raises(ValueError, match='mesmo nome'):
        execute(p, s, assets=[{'data': 'original'}, {'data': 'other'}])
