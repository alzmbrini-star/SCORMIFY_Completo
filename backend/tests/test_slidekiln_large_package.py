import base64
import hashlib
import os
import re
import tracemalloc
import uuid
import zipfile
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from services import slidekiln as sk
from services.export_media_stream import MediaStream, CURRENT
from services import asset_store


def package(path, entries):
    with zipfile.ZipFile(path,'w',zipfile.ZIP_STORED) as archive:
        for name,data in entries.items():archive.writestr(name,data)


def test_over_24mb_streams_exact_media_animation_links_and_export(tmp_path):
    raw='<html><head><link href="assets/styles.css"></head><body><div id="stage" data-w="1280" data-h="720"><section class="slide"><img src="assets/photo.png"><audio controls src="assets/voice.wav"></audio><video src="assets/movie.mp4"></video><a href="https://example.com/lesson">Link</a></section></div><script src="assets/player.js"></script></body></html>'
    image=os.urandom(25*1024*1024)
    movie=b'original-video';audio=b'original-audio'
    archive=tmp_path/'large.zip'
    package(archive,{'index.html':raw,'assets/styles.css':'.slide{color:red}',
        'assets/player.js':'window.SlideKiln={animation:[1,2,3]};',
        'assets/photo.png':image,'assets/voice.wav':audio,'assets/movie.mp4':movie})
    assert archive.stat().st_size>24*1024*1024
    pid=str(uuid.uuid4());destination=tmp_path/(uuid.uuid4().hex+'.sk.html')
    tracemalloc.start()
    sk.offline_document_file(archive,destination)
    _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    assert peak<16*1024*1024  # media is expanded on disk, not copied into HTML strings
    assert sk.streamed_document(destination)
    stream=MediaStream();context=CURRENT.set(stream)
    try:
        wrapper=sk.inline_module_assets(sk.module_html(pid,destination.name),tmp_path)
        assert len(wrapper)<4000
        output=tmp_path/'export.html';stream.write(output,wrapper)
    finally:
        CURRENT.reset(context);stream.close()
    encoded=re.search(r'data-sk-src="data:text/html;base64,([^"]+)"',output.read_text())[1]
    exported=base64.b64decode(encoded)
    assert exported==destination.read_bytes()
    document=exported.decode()
    for mime,data in [('image/png',image),('audio/x-wav',audio),('video/mp4',movie)]:
        # WAV MIME spelling differs by host registry; compare exact payload.
        assert base64.b64encode(data).decode() in document
    assert 'animation:[1,2,3]' in document and 'href="https://example.com/lesson"' in document
    assert 'sk-media-keyboard-v1' in document and 'id="sk-mobile"' in document


@pytest.mark.parametrize('name',['../escape.png','/absolute','assets/../../escape','C:/escape'])
def test_disk_unpack_rejects_unsafe_paths(tmp_path,name):
    source=tmp_path/'bad.zip';package(source,{name:b'bad'})
    with pytest.raises(ValueError):sk.offline_document_file(source,tmp_path/'out.html')
    assert not (tmp_path/'out.html').exists()


def test_output_cap_is_atomic(tmp_path):
    media=MediaStream();target=tmp_path/'out.html';target.write_text('prior')
    try:
        with pytest.raises(ValueError):media.write(target,'x'*10000,max_bytes=100)
        assert target.read_text()=='prior'
        assert not list(tmp_path.glob('*.partial-*'))
    finally:media.close()


@pytest.mark.asyncio
async def test_stream_download_never_posts_or_forwards_key(tmp_path):
    data=b'existing-result'*100000;calls=[]
    def handler(request):
        calls.append(request)
        assert request.method=='GET' and 'authorization' not in request.headers
        return httpx.Response(200,content=data)
    destination=tmp_path/'saved.zip'
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        assert await sk.download(client,str(uuid.uuid4()),destination)==len(data)
    assert destination.read_bytes()==data and len(calls)==1


@pytest.mark.asyncio
async def test_large_restore_uses_bounded_reads_and_atomic_file(tmp_path,monkeypatch):
    data=b'original-chunk'*10000
    source=Mock(read=AsyncMock(side_effect=[data,b'']),close=Mock(return_value=None))
    bucket=Mock(open_download_stream=AsyncMock(return_value=source))
    db=Mock(project_assets=Mock(find_one=AsyncMock(return_value={'gridfs_id':'saved'})))
    monkeypatch.setattr(asset_store,'AsyncIOMotorGridFSBucket',lambda *_a,**_k:bucket)
    target=tmp_path/'module.sk.html'
    assert await asset_store.restore_asset_to_path(db,'new-project',target.name,target)
    assert hashlib.sha256(target.read_bytes()).digest()==hashlib.sha256(data).digest()
    assert all(call.args==(256*1024,) for call in source.read.call_args_list)
    source.close.assert_called_once()


@pytest.mark.asyncio
async def test_html_and_scorm_export_expand_tokens_without_changing_course(tmp_path,monkeypatch):
    import copy
    import json
    from models import Project, Slide, SlideElement
    from services.html_exporter import generate_standalone_html
    from services.scorm_exporter import export_scorm_package
    monkeypatch.delenv('MONGO_URL',raising=False)
    pid=str(uuid.uuid4());filename=uuid.uuid4().hex+'.sk.html'
    assets=tmp_path/pid/'assets';assets.mkdir(parents=True)
    document='<html><head>'+sk.STREAM_MARKER+'</head><body>Original 🎓</body></html>'
    (assets/filename).write_text(document,encoding='utf-8')
    project=Project(id=pid,name='Sem reconversão')
    project.course.slides=[Slide(elements=[SlideElement(type='html',source='slidekiln',
        htmlContent=sk.module_html(pid,filename),width=1280,height=800)])]
    original=copy.deepcopy(project.model_dump(mode='json'))
    output=tmp_path/'export.html'
    await generate_standalone_html(original,str(assets),output_path=str(output))
    html=output.read_text(encoding='utf-8')
    assert '__SCORMIFY_' not in html
    payload=json.JSONDecoder().raw_decode(html.split('var courseData = ',1)[1])[0]
    wrapper=payload['slides'][0]['elements'][0]['htmlContent']
    if wrapper.startswith('__B64__:'):wrapper=base64.b64decode(wrapper[8:]).decode()
    encoded=re.search(r'data-sk-src="data:text/html;base64,([^"]+)"',wrapper)[1]
    from services.slidekiln_typography import install as typography
    assert base64.b64decode(encoded).decode()==typography(document)
    exported=export_scorm_package(project,str(tmp_path),str(tmp_path/'scorm'))
    with zipfile.ZipFile(exported) as archive:
        course=archive.read('course.json').decode()
        assert '__SCORMIFY_' not in course
        wrapper=json.loads(course)['slides'][0]['elements'][0]['htmlContent']
        if wrapper.startswith('__B64__:'):wrapper=base64.b64decode(wrapper[8:]).decode()
        encoded=re.search(r'data-sk-src="data:text/html;base64,([^"]+)"',wrapper)[1]
        assert base64.b64decode(encoded).decode()==typography(document)
    assert (assets/filename).read_text(encoding='utf-8')==document
    assert project.model_dump(mode='json')==original
