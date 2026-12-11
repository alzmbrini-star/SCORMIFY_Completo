import ast
import asyncio
import hashlib
import io
import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace
import tracemalloc
import uuid
import zipfile

import pytest
from services.export_integrity import InvalidExport, JsonProbe, validate_export


def html(data=None):
    return ('<html><body><script>var courseData = '+json.dumps(data or {'slides':[{}]})+';</script></body></html>').encode()


@pytest.mark.parametrize('text', ['{"slides":[{}],}', '{"slides":[{},]}', '{"slides":[]}',
    '{"slides":[1]}', '{"slides":[{}],"x":"unterminated}', '{"slides":[{}],"x":NaN}',
    '{"slides":[{}],"x":"\\q"}', '{"slides":[{}]}garbage'])
def test_strict_json(text):
    with pytest.raises(InvalidExport):JsonProbe(io.StringIO(text)).course()


def test_html_and_truncation(tmp_path):
    path=tmp_path/'course.html';path.write_bytes(html())
    receipt=validate_export(path,1)
    assert receipt['slides']==1 and receipt['sha256']==hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(InvalidExport):validate_export(path,2)
    path.write_bytes(html()[:-8])
    with pytest.raises(InvalidExport):validate_export(path)
    path.write_bytes(b'<html><body><script>var courseData = {"slides":[{"src":"AAAA</script></body></html>')
    with pytest.raises(InvalidExport):validate_export(path)


def test_large_embedded_strings_bounded_memory(tmp_path):
    path=tmp_path/'large.html'
    with path.open('wb') as stream:
        stream.write(b'<html><body><script>var courseData = {"slides":[{"src":"data:image/png;base64,')
        for _ in range(384):stream.write(b'A'*65536)
        stream.write(b'"}]};</script></body></html>')
    tracemalloc.start()
    try:
        assert validate_export(path,1)['bytes']>24*1024*1024
        assert tracemalloc.get_traced_memory()[1]<3*1024*1024
    finally:tracemalloc.stop()


def package(path,course=None,omit=(),extra=None):
    files={'index.html':b'<html><body><script src="scripts/player.js"></script></body></html>',
       'scripts/player.js':b'/*player*/','imsmanifest.xml':b'<manifest><resource href="index.html"/></manifest>',
       'course.json':json.dumps(course or {'slides':[{}]}).encode()}
    files.update(extra or {})
    with zipfile.ZipFile(path,'w') as archive:
        for name,value in files.items():
            if name not in omit:archive.writestr(name,value)


def test_scorm_structure_data_and_assets(tmp_path):
    path=tmp_path/'course.zip';package(path)
    assert validate_export(path,1)['slides']==1
    for omitted in ['course.json','imsmanifest.xml','index.html']:
        package(path,omit=[omitted])
        with pytest.raises(InvalidExport):validate_export(path)
    package(path,extra={'course.json':b'{"slides":[{]}'})
    with pytest.raises(InvalidExport):validate_export(path)
    package(path,course={'slides':[{'src':'assets/missing.png'}]})
    with pytest.raises(InvalidExport):validate_export(path)
    package(path,course={'slides':[{'src':'assets/image.png'}]},extra={'assets/image.png':b'image'})
    assert validate_export(path,1)['slides']==1
    package(path,extra={'imsmanifest.xml':b'<manifest><file href="absent.js"/></manifest>'})
    with pytest.raises(InvalidExport):validate_export(path)
    path.write_bytes(path.read_bytes()[:-30])
    with pytest.raises(InvalidExport):validate_export(path)


def route_helpers(bucket,directory):
    from fastapi import HTTPException
    from fastapi.responses import FileResponse
    source=Path(__file__).resolve().parents[1]/'routes/export.py'
    tree=ast.parse(source.read_text(encoding='utf-8'))
    functions=[node for node in tree.body if isinstance(node,ast.AsyncFunctionDef) and node.name in
        ('get_export_from_gridfs','save_export_to_gridfs','serve_export')]
    for node in functions:node.decorator_list=[]
    namespace=dict(asyncio=asyncio,exports_bucket=bucket,Path=Path,os=os,uuid=uuid,
        logger=logging.getLogger('test'),EXPORTS_DIR=directory,HTTPException=HTTPException,FileResponse=FileResponse)
    exec(compile(ast.Module(body=functions,type_ignores=[]),str(source),'exec'),namespace)
    return namespace


class Bucket:
    def __init__(self,data,fail=False,metadata=None,length=None):
        self.data=data;self.fail=fail;self.metadata=metadata;self.length=length;self.deleted=[]
    def find(self,*args,**kwargs):return self
    def sort(self,*args):return self
    async def next(self):return SimpleNamespace(_id='id',length=len(self.data) if self.length is None else self.length,metadata=self.metadata)
    async def open_download_stream(self,ident):
        bucket=self
        class Stream:
            def __init__(self):self.reads=0
            async def read(self,size):
                self.reads+=1
                await asyncio.sleep(0)
                if self.reads==1:return bucket.data
                if bucket.fail:raise OSError('interrupted')
                return b''
            def close(self):pass
        return Stream()


@pytest.mark.parametrize('failure',['network','length','checksum','format'])
def test_restore_never_exposes_partial_or_overwrites_previous(tmp_path,failure):
    path=tmp_path/'course.html';path.write_bytes(b'previous original')
    bucket=Bucket(html(),fail=failure=='network',length=999 if failure=='length' else None,
        metadata={'integrity':{'bytes':len(html()),'sha256':'bad'}} if failure=='checksum' else None)
    if failure=='format':bucket.data=html()[:-9]
    helpers=route_helpers(bucket,tmp_path)
    assert not asyncio.run(helpers['get_export_from_gridfs']('course.html',str(path)))
    assert path.read_bytes()==b'previous original'
    assert not list(tmp_path.glob('*.part'))


def test_concurrent_atomic_restore_and_download_headers(tmp_path):
    bucket=Bucket(html());helpers=route_helpers(bucket,tmp_path);path=tmp_path/'course.html'
    async def run():
        assert all(await asyncio.gather(*(helpers['get_export_from_gridfs']('course.html',str(path)) for _ in range(3))))
        response=await helpers['serve_export']('course.html')
        assert response.headers['X-Export-Bytes']==str(len(html()))
        assert response.headers['X-Export-SHA256']==hashlib.sha256(html()).hexdigest()
    asyncio.run(run())
    assert path.read_bytes()==html() and not list(tmp_path.glob('*.part'))


def test_invalid_download_blocked(tmp_path):
    from fastapi import HTTPException
    path=tmp_path/'course.html';path.write_bytes(b'incomplete')
    helpers=route_helpers(Bucket(b'incomplete'),tmp_path)
    with pytest.raises(HTTPException) as error:asyncio.run(helpers['serve_export']('course.html'))
    assert error.value.status_code==409


def test_persistence_failure_propagates_without_deleting_old(tmp_path):
    path=tmp_path/'course.html';path.write_bytes(html())
    class FailedUpload:
        async def upload_from_stream(self,*args,**kwargs):raise OSError('storage full')
        def find(self,*args):raise AssertionError('must not delete old copy')
    helpers=route_helpers(FailedUpload(),tmp_path)
    with pytest.raises(OSError):asyncio.run(helpers['save_export_to_gridfs'](str(path),'course.html'))
