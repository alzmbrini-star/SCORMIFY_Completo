import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from fastapi import BackgroundTasks,HTTPException
from services.agent_pilot import scoped,catalog,storyboard_revision


def selected():
    from test_didactic_structuring import session
    original=session();original.update(step='structured',storyboard=None)
    child,_=scoped(original,[catalog(original)[0]['key']]);child['id']='pilot'
    child['pilotStoryboardApproval']={'id':'approved','revision':storyboard_revision(child)}
    return original,child


@pytest.mark.asyncio
async def test_saved_permission_snapshot_generates_once_and_preserves_parent(monkeypatch):
    from routes import agent
    from services import ai_agent
    original,child=selected();before=copy.deepcopy(original);writes=[]
    async def owned(*args):return copy.deepcopy(child)
    async def update(query,changes):
        assert query['id']=='pilot';writes.append((query,changes))
        for key,value in changes['$set'].items():
            if key=='pilotStoryboardApproval.consumedAt':child['pilotStoryboardApproval']['consumedAt']=value
            else:child[key]=value
        return SimpleNamespace(matched_count=1)
    monkeypatch.setattr(agent,'_owned_diagnostic_session',owned)
    monkeypatch.setattr(agent,'db',SimpleNamespace(agent_sessions=SimpleNamespace(update_one=update)))
    provider=AsyncMock();monkeypatch.setattr(ai_agent,'generate_storyboard',provider)
    user={'user_id':'u','role':'super_admin'}
    assert (await agent.agent_generate_storyboard('pilot',BackgroundTasks(),user=user))['status']=='done'
    assert child['storyboard'] and child['pilotStoryboardApproval']['consumedAt']
    assert 'simulatorsAllowed' not in child['config']
    assert original==before
    assert len(writes)==2
    assert (await agent.agent_generate_storyboard('pilot',BackgroundTasks(),user=user))['status']=='already_done'
    assert len(writes)==2;provider.assert_not_awaited()


@pytest.mark.asyncio
async def test_real_config_change_keeps_approval_unconsumed(monkeypatch):
    from routes import agent
    _,child=selected();child['config']['title']='Alterado depois da aprovação'
    monkeypatch.setattr(agent,'_owned_diagnostic_session',AsyncMock(return_value=child))
    update=AsyncMock();monkeypatch.setattr(agent,'db',SimpleNamespace(agent_sessions=SimpleNamespace(update_one=update)))
    with pytest.raises(HTTPException) as error:
        await agent.agent_generate_storyboard('pilot',BackgroundTasks(),user={'user_id':'u'})
    assert error.value.status_code==409
    update.assert_not_awaited();assert not child['pilotStoryboardApproval'].get('consumedAt')


@pytest.mark.asyncio
async def test_revoked_simulator_permission_blocks_before_reservation(monkeypatch):
    from routes import agent
    from services.didactic_structuring import digest
    _,child=selected();child['structure']['modules'][0]['slides'][0]['type']='simulator'
    child['pilot']['structureHash']=digest(child['structure'])
    child['pilotStoryboardApproval']['revision']=storyboard_revision(child)
    monkeypatch.setattr(agent,'_owned_diagnostic_session',AsyncMock(return_value=child))
    update=AsyncMock();monkeypatch.setattr(agent,'db',SimpleNamespace(agent_sessions=SimpleNamespace(update_one=update)))
    with pytest.raises(HTTPException) as error:
        await agent.agent_generate_storyboard('pilot',BackgroundTasks(),user={'user_id':'u','permissions':{'createSimulators':False}})
    assert error.value.status_code==403
    update.assert_not_awaited();assert not child['pilotStoryboardApproval'].get('consumedAt')
