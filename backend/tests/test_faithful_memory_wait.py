import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import fitz
import pytest
from services import faithful_memory as memory, pdf_extractor


def cgroup(current=400,stats='',version=2):
    def read(path):
        if version==1 and str(path.parent).replace('\\','/')=='/sys/fs/cgroup':raise OSError('v2 unavailable')
        if path.name=='memory.stat':return stats
        return str((512 if path.name in ('memory.max','memory.limit_in_bytes') else current)*memory.MIB)
    return read


def test_credits_only_half_clean_inactive_disk_cache_and_keeps_child_and_headroom_caps():
    stats=f'file {180*memory.MIB}\ninactive_file {180*memory.MIB}\nshmem 0\nfile_dirty 0\nfile_writeback 0'
    with patch.object(Path,'read_text',cgroup(400,stats)):
        assert memory.worker_memory_mb()==112  # 512-400 +64 cache credit -64 reserve.
    with patch.object(Path,'read_text',cgroup(280,stats)):
        assert memory.worker_memory_mb()==160


@pytest.mark.parametrize('stats',[
 '', 'malformed', f'file {200*memory.MIB}\ninactive_file 0',
 f'file {200*memory.MIB}\ninactive_file {200*memory.MIB}\nshmem {200*memory.MIB}',
 f'file {200*memory.MIB}\ninactive_file {200*memory.MIB}\nfile_dirty {200*memory.MIB}',
 f'file {200*memory.MIB}\ninactive_file {200*memory.MIB}\nfile_writeback {200*memory.MIB}',
])
def test_never_credits_active_shmem_dirty_or_unreadable_cache(stats):
    with patch.object(Path,'read_text',cgroup(400,stats)):
        with pytest.raises(memory.FaithfulMemoryBusy):memory.worker_memory_mb()


def test_v1_uses_total_cache_counters_not_unrelated_local_or_anon():
    stats=f'total_cache {120*memory.MIB}\ntotal_inactive_file {120*memory.MIB}\ntotal_shmem 0\ntotal_dirty 0\ntotal_writeback 0\ninactive_anon {900*memory.MIB}'
    with patch.object(Path,'read_text',cgroup(400,stats,1)):
        assert memory.worker_memory_mb()==108


def test_pressure_never_starts_a_child():
    with patch('services.faithful_memory.worker_memory_mb',side_effect=memory.FaithfulMemoryBusy('busy')),patch.object(pdf_extractor.subprocess,'run') as run:
        with pytest.raises(memory.FaithfulMemoryBusy):pdf_extractor._faithful_isolated_page('original.pdf',0,'page.png')
    run.assert_not_called()


def test_memory_failure_then_pressure_does_not_restart_expensive_render_repeatedly():
    with patch('services.faithful_memory.worker_memory_mb',side_effect=[160,memory.FaithfulMemoryBusy('busy')]),patch.object(pdf_extractor.subprocess,'run',return_value=type('Result',(),{'returncode':2})()) as run:
        with pytest.raises(ValueError,match='tentativa compacta'):pdf_extractor._faithful_isolated_page('original.pdf',0,'page.png')
    assert run.call_count==1


def source(tmp_path):
    path=tmp_path/'original.pdf'
    with fitz.open() as d:
        d.new_page().insert_text((30,40),'Original preserved')
        d.save(path)
    return path


@pytest.mark.asyncio
async def test_wait_then_render_only_once_and_preserve_original_and_page_checkpoint(tmp_path):
    path=source(tmp_path);before=path.read_bytes();calls=[];messages=[];persist=AsyncMock()
    original=pdf_extractor._faithful_isolated_page
    def render(*args):
        calls.append(args[1])
        if len(calls)==1:raise memory.FaithfulMemoryBusy('busy')
        return original(*args)
    with patch.object(pdf_extractor,'_faithful_isolated_page',render),patch.object(pdf_extractor.asyncio,'sleep',AsyncMock()):
        result=await pdf_extractor.extract_pdf_faithful(path,tmp_path/'images',progress_cb=lambda p,m:messages.append((p,m)),page_cb=persist)
    assert len(result['pages'])==1 and persist.await_count==1 and calls==[0,0]
    assert any('Aguardando memória' in m for _,m in messages)
    assert path.read_bytes()==before


@pytest.mark.asyncio
async def test_bounded_wait_preserves_completed_pages_without_rendering_or_silent_skips(tmp_path):
    path=source(tmp_path);completed={};persist=AsyncMock()
    with patch.object(pdf_extractor,'_faithful_isolated_page',side_effect=memory.FaithfulMemoryBusy('busy')),patch.object(pdf_extractor,'_faithful_clock',side_effect=[0,1,181]),patch.object(pdf_extractor.asyncio,'sleep',AsyncMock()):
        with pytest.raises(ValueError,match='3 minutos'):
            await pdf_extractor.extract_pdf_faithful(path,tmp_path/'images',page_cb=persist,completed_pages=completed)
    persist.assert_not_awaited()
    assert path.exists() and completed=={}


def test_own_file_cache_advice_keeps_file_contents(tmp_path,monkeypatch):
    import os
    path=tmp_path/'original.pdf';path.write_bytes(b'unchanged')
    calls=[]
    monkeypatch.setattr(os,'POSIX_FADV_DONTNEED',4,raising=False)
    monkeypatch.setattr(os,'posix_fadvise',lambda *args:calls.append(args),raising=False)
    memory.release_file_cache(path)
    assert path.read_bytes()==b'unchanged' and len(calls)==1
    assert calls[0][1:]==(0,0,4)


def test_tutor_documents_bounded_wait_resume_and_no_ai():
    from services.creator_guide import GUIDE
    content=' '.join(next(t['steps'] for t in GUIDE if t['id']=='agent-faithful'))
    for text in ('Aguardando memória','três minutos','64 MiB','160 MiB','Retomar Modo Fiel','não usa créditos de IA'):
        assert text in content
