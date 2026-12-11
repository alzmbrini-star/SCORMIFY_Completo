import copy
import pytest
from services.slide_layouts import transform,layout_css
from test_slide_layouts import native

@pytest.mark.parametrize('layout',['banner','reading'])
def test_image_region_is_larger_without_changing_media_or_motion(layout):
    source=native();before=copy.deepcopy(source)
    result,ok,_=transform(source,layout)
    assert ok and source==before
    image=result['elements'][1]
    assert image['height']>=.39*source['height']
    assert image['width']>=.76*source['width']
    assert image['src']==before['elements'][1]['src']
    assert image['animations']==before['elements'][1]['animations']
    text=result['elements'][0]
    assert text['timelineMotion']==before['elements'][0]['timelineMotion']
    assert text['y']+text['height']<=source['height']
    assert image['y']+image['height']<=source['height']
    css=layout_css(layout)
    assert 'minmax(0,.8fr)' in css
    assert 'object-fit:cover' not in css
    mobile=css[css.rfind('@media'):]
    assert 'minmax(0,.8fr)' in mobile
    assert '.ax-viewport-text{order:'+('1' if layout=='banner' else '0')+'}' in mobile
