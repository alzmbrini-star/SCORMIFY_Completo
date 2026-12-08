"""Offline font/glyph checks only: no provider calls, job creation or course writes."""
import asyncio
import copy
import pytest
from PIL import Image,ImageFont

@pytest.fixture
def renderer(monkeypatch,tmp_path):
    monkeypatch.setenv('STORAGE_DIR',str(tmp_path))
    from services import whiteboard_renderer
    return whiteboard_renderer

@pytest.mark.parametrize('family,filename',[('cabin_sketch','CabinSketch.ttf'),('fredericka_the_great','FrederickaTheGreat.ttf')])
def test_chalk_font_catalog_and_real_progressive_glyphs(family,filename,renderer):
    from services.whiteboard_plan_renderer import _prepare_op,_draw_plan_text,_commit_op
    font_path=renderer._resolve_font_path(family)
    assert font_path.name==filename and font_path.exists()
    assert next(f for f in renderer.list_available_fonts() if f['id']==family)['style']=='chalk'
    font=ImageFont.truetype(str(font_path),72)
    assert font.getlength('Ação, empatia e cooperação')>0
    op={'type':'text','text':'Ação','x':100,'y':100,'font_size':72,'color':'#2563eb'};before=copy.deepcopy(op)
    spec=_prepare_op(op,font_path,6)
    assert spec['font'].path==str(font_path)
    canvas=Image.new('RGBA',(960,540))
    partial=canvas.copy();_draw_plan_text(partial,spec,.5)
    assert partial.getbbox() is not None
    _commit_op(canvas,spec)
    assert canvas.getbbox() is not None and canvas.getpixel((0,0))[3]==0
    assert op==before
    partial.close();canvas.close()

def test_old_font_default_and_api_catalog_remain_available(renderer):
    from routes.whiteboard import whiteboard_fonts
    available=asyncio.run(whiteboard_fonts())['fonts']
    ids={f['id'] for f in available}
    assert {'caveat','kalam','cabin_sketch','fredericka_the_great'}<=ids
    assert renderer._resolve_font_path(None).name=='Caveat.ttf'
    assert len(renderer.FONT_CATALOG)==9
