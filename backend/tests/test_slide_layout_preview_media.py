"""Layout preview media must resolve before nested course JSON is serialized."""
import base64,copy,json,html
import pytest
from services.slide_layouts import LayoutRequest,preview,preview_media,token
from test_slide_layouts import native

BASE='https://backend.example.test'
PATH='/api/projects/p/assets/original.png?astryx_image=v1&quality=original'

@pytest.mark.parametrize('encoded',[False,True])
def test_raw_or_base64_html_resolves_existing_media_without_mutation(encoded):
    raw='<html><body><img src="'+PATH+'"><div style="background:url('+PATH+')"></div><script id="motion">window.keep=true;</script></body></html>'
    value='__B64__:'+base64.b64encode(raw.encode()).decode() if encoded else raw
    source={'elements':[{'htmlContent':value}],'title':'Original'};before=copy.deepcopy(source)
    result=preview_media(source,BASE+'/')['elements'][0]['htmlContent']
    result=base64.b64decode(result[8:]).decode() if encoded else result
    assert result==raw.replace(PATH,BASE+PATH)
    assert source==before

def test_native_and_external_media_queries_and_animation_metadata_are_preserved():
    source=native();source['elements'][1]['src']=PATH
    source['external']='https://customer.example/image.png'
    source['inline']='data:image/png;base64,abc'
    before=copy.deepcopy(source);fixed=preview_media(source,BASE)
    assert fixed['elements'][1]['src']==BASE+PATH
    fixed['elements'][1]['src']=PATH
    assert fixed==source==before
    assert preview_media(source,'javascript:bad')==source

@pytest.mark.parametrize('encoded',[False,True])
def test_nested_export_json_uses_backend_images_and_preserves_fingerprint(encoded,monkeypatch):
    from services.astryx_agent import build_elements,TEMPLATE
    # No image requests, AI calls, or DB writes are needed to prepare a preview.
    import requests
    monkeypatch.setattr(requests,'get',lambda *a,**k:pytest.fail('Unexpected media fetch'))
    elements=build_elements({'title':'Empatia','type':'content','elements':[{'type':'text','content':'<p>Escutar antes de julgar</p>'}]},TEMPLATE['palette'],image_url=PATH)
    content=elements[0]['htmlContent']
    while content.startswith('__B64__:'):content=base64.b64decode(content[8:]).decode()
    elements[0]['htmlContent']='__B64__:'+base64.b64encode(content.encode()).decode() if encoded else content
    project={'id':'p','updatedAt':'v1','course':{'slides':[{'id':'s','elements':elements}]}}
    before=copy.deepcopy(project);data=LayoutRequest(layout='split')
    result=preview(project,data,BASE)
    document=result['html'];marker='var courseData = '
    course,_=json.JSONDecoder().raw_decode(document[document.index(marker)+len(marker):])
    raw=course['slides'][0]['elements'][0]['htmlContent']
    while raw.startswith('__B64__:'):raw=base64.b64decode(raw[8:]).decode()
    assert BASE+PATH in html.unescape(raw)
    assert result['eligible']==1 and result['fingerprint']==token(project,'split',[])
    assert project==before
