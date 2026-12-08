"""Recover existing APNG bytes; no rendering jobs, AI or project mutations."""
import io
import copy
from types import SimpleNamespace
from bson import ObjectId
import pytest
from PIL import Image,ImageDraw,ImageFont
from services import whiteboard_store as store


def apng():
    from pathlib import Path
    font_path=Path(__file__).resolve().parents[1]/'assets/whiteboard/fonts/FrederickaTheGreat.ttf'
    font=ImageFont.truetype(str(font_path),48)
    frames=[]
    for text in ['A','Ação','Ação e empatia']:
        frame=Image.new('RGBA',(420,100));ImageDraw.Draw(frame).text((5,10),text,font=font,fill=(255,255,255,255));frames.append(frame)
    output=io.BytesIO();frames[0].save(output,format='PNG',save_all=True,append_images=frames[1:],duration=100,loop=0)
    for frame in frames:frame.close()
    return output.getvalue()


@pytest.mark.asyncio
@pytest.mark.parametrize('as_dict',[True,False])
async def test_restore_existing_chalk_apng_with_both_metadata_shapes(tmp_path,monkeypatch,as_dict):
    payload=apng();file_id=ObjectId();opened=[]
    version={'_id':file_id,'filename':'wb_saved.png'} if as_dict else SimpleNamespace(_id=file_id)
    class Cursor:
        def sort(self,*args):return self
        async def to_list(self,length):return [version]
    class Download:
        def __init__(self):self.stream=io.BytesIO(payload)
        async def read(self,size):return self.stream.read(size)
    class Bucket:
        def find(self,query):assert query=={'filename':'wb_saved.png'};return Cursor()
        async def open_download_stream(self,identifier):assert identifier is file_id;opened.append(identifier);return Download()
        async def upload_from_stream(self,*a,**kw):raise AssertionError('Recovery must not upload or generate anything')
        async def delete(self,*a,**kw):raise AssertionError('Recovery must not delete durable data')
    monkeypatch.setattr(store,'_bucket',lambda db:Bucket())
    project={'course':{'slides':[{'id':'s','elements':[{'id':'w','type':'image','src':'/api/whiteboard/file/wb_saved.png','isWhiteboard':True}]}]}}
    before=copy.deepcopy(project)
    assert await store.ensure_whiteboards_for_export(project,object(),tmp_path)==['wb_saved.png']
    destination=tmp_path/'whiteboard/wb_saved.png'
    assert destination.read_bytes()==payload and store.validate_whiteboard_file(destination)
    with Image.open(destination) as image:assert image.n_frames==3;image.seek(2);image.load()
    assert project==before and opened==[file_id]
    assert await store.restore_whiteboard_file(object(),'wb_saved.png',destination)
    assert opened==[file_id]  # the recovered local cache is reused


@pytest.mark.asyncio
async def test_missing_identifier_does_not_open_a_wrong_file_or_publish_partial_bytes(tmp_path,monkeypatch):
    async def versions(*a,**kw):return [{'filename':'wb_saved.png'}]
    class Bucket:
        async def open_download_stream(self,*a):raise AssertionError('No valid ID')
    monkeypatch.setattr(store,'_bucket',lambda db:Bucket());monkeypatch.setattr(store,'_find_gridfs_versions',versions)
    from services import asset_store
    async def absent(*a):return None,None
    monkeypatch.setattr(asset_store,'retrieve_asset_async',absent)
    target=tmp_path/'wb_saved.png'
    assert not await store.restore_whiteboard_file(object(),'wb_saved.png',target)
    assert not target.exists()
