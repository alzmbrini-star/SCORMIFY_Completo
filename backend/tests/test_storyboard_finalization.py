import asyncio,threading,time
from unittest.mock import Mock
import pytest
from services.storyboard_finalization import finalize_before_cleanup


@pytest.mark.parametrize('fails',[True,False])
def test_terminal_state_and_heartbeat_stop_before_executor_cleanup(fails):
    release=threading.Event();entered=threading.Event();terminal=threading.Event();stopped=threading.Event();events=[]
    async def work():
        def pending():entered.set();assert release.wait(2)
        asyncio.get_running_loop().run_in_executor(None,pending)
        await asyncio.to_thread(entered.wait,1)
        if fails:raise ValueError('quality failure')
        return {'saved':True}
    def succeeded(value):events.append(('completed',value));terminal.set()
    def failed(exc):events.append(('failed',str(exc)));terminal.set()
    thread=threading.Thread(target=lambda:asyncio.run(finalize_before_cleanup(work,succeeded,failed,stopped.set)))
    thread.start()
    try:
        assert terminal.wait(1) and stopped.wait(1)
        assert thread.is_alive()  # Loop cleanup waits; persisted state does not.
        assert events[0][0]==('failed' if fails else 'completed')
    finally:release.set();thread.join(2)
    assert not thread.is_alive() and len(events)==1


@pytest.mark.asyncio
async def test_cancellation_is_terminal_and_persistence_failure_stops_heartbeat():
    async def cancelled():raise asyncio.CancelledError()
    succeeded=Mock();failed=Mock();stop=Mock()
    await finalize_before_cleanup(cancelled,succeeded,failed,stop)
    succeeded.assert_not_called();assert isinstance(failed.call_args.args[0],asyncio.CancelledError);stop.assert_called_once()
    failed.side_effect=RuntimeError('DB unavailable');stop.reset_mock()
    with pytest.raises(RuntimeError):await finalize_before_cleanup(cancelled,succeeded,failed,stop)
    stop.assert_called_once()


def test_tutor_describes_free_local_confirmation_and_no_resume():
    from services.creator_guide import GUIDE
    text=' '.join(next(g for g in GUIDE if g['id']=='saved-flashcards-safe-finalization')['steps'])
    assert 'Não inicia IA' in text and 'Não cancela trabalho ativo' in text and 'antes da limpeza' in text


def test_terminal_phase_is_guarded_by_run_id_and_cannot_demote_a_new_run():
    import copy
    from test_storyboard_recovery import Database
    from services.storyboard_jobs import acquire_run,BatchStore
    db=Database();run=acquire_run(db,'pilot','fingerprint');store=BatchStore(db,'pilot',run)
    store.finish('failed',phase='failed_before_loop_cleanup')
    assert db.agent_storyboard_runs.docs['pilot']['finalizedBeforeCleanup'] is True
    assert db.agent_storyboard_runs.docs['pilot']['phase']=='failed_before_loop_cleanup'
    acquire_run(db,'pilot','fingerprint');before=copy.deepcopy(db.agent_storyboard_runs.docs)
    store.finish('completed',phase='old_worker')
    assert db.agent_storyboard_runs.docs==before
