import base64
import io
import re
import zipfile

import pytest
from PIL import Image
from services.ppt_image_quality import inspect_images, xml, NS
from services import slidekiln as sk


def png(width=222, height=58):
    out = io.BytesIO()
    Image.new('RGBA', (width, height), (255, 255, 255, 127)).save(out, 'PNG')
    return out.getvalue()


def fixture(*, w=222, h=58, picture=None, crop='', group=False):
    pic = f'''<p:pic><p:nvPicPr><p:cNvPr name="Logo ITA"/></p:nvPicPr>
      <p:blipFill><a:blip r:embed="rId1"/>{crop}</p:blipFill>
      <p:spPr><a:xfrm><a:ext cx="{w}" cy="{h}"/></a:xfrm></p:spPr></p:pic>'''
    if group:
        pic = '<p:grpSp><p:grpSpPr><a:xfrm><a:ext cx="200" cy="200"/><a:chExt cx="100" cy="100"/></a:xfrm></p:grpSpPr>'+pic+'</p:grpSp>'
    namespaces = ' '.join(f'xmlns:{k}="{v}"' for k, v in NS.items())
    return {'[Content_Types].xml': b'x',
            'ppt/presentation.xml': f'<p:presentation {namespaces}><p:sldSz cx="1280" cy="720"/></p:presentation>'.encode(),
            'ppt/slides/slide1.xml': f'<p:sld {namespaces}><p:cSld><p:spTree>{pic}</p:spTree></p:cSld></p:sld>'.encode(),
            'ppt/slides/_rels/slide1.xml.rels': b'<Relationships><Relationship Id="rId1" Target="../media/logo.png"/></Relationships>',
            'ppt/media/logo.png': png() if picture is None else picture}


def test_logo_at_authored_size_warns_about_zoom_without_fake_upscaling():
    files = fixture()
    before = dict(files)
    result = inspect_images(files)
    assert result['checked'] == 1 and result['limitedZoom'] == 1
    assert result['lowResolution'] == 0
    assert result['items'][0]['pixels'] == [222, 58]
    assert result['items'][0]['recommendedPixels'] == [444, 116]
    assert files == before


def test_larger_original_is_accepted_without_downsampling():
    files = fixture(picture=png(888, 232))
    result = inspect_images(files)
    assert result['checked'] == 1 and not result['items']
    assert Image.open(io.BytesIO(files['ppt/media/logo.png'])).size == (888, 232)


def test_expansion_crop_and_group_scale_are_checked():
    assert inspect_images(fixture(w=444, h=116))['lowResolution'] == 1
    assert inspect_images(fixture(group=True))['lowResolution'] == 1
    result = inspect_images(fixture(crop='<a:srcRect l="25000" r="25000"/>'))
    assert result['lowResolution'] == 1
    assert result['items'][0]['recommendedPixels'] == [888, 116]


@pytest.mark.parametrize('change', ['external', 'vector', 'invalid', 'missing', 'entity'])
def test_incomplete_analysis_is_not_a_quality_guarantee(change):
    files = fixture()
    if change == 'external':
        files['ppt/slides/_rels/slide1.xml.rels'] = b'<Relationships><Relationship Id="rId1" TargetMode="External" Target="https://example.com/logo.png"/></Relationships>'
    elif change == 'vector': files['ppt/media/logo.png'] = b'<svg/>'
    elif change == 'invalid': files['ppt/slides/slide1.xml'] = b'bad'
    elif change == 'missing': del files['ppt/media/logo.png']
    else: files['ppt/presentation.xml'] = b'<!DOCTYPE x [<!ENTITY a "x">]><x>&a;</x>'
    result = inspect_images(files)
    assert result['unverified'] >= 1 and result['checked'] == 0
    assert result['scope'] == 'pictures-only'


def test_items_are_capped_and_xml_is_bounded():
    files = fixture()
    for i in range(2, 26):
        files[f'ppt/slides/slide{i}.xml'] = files['ppt/slides/slide1.xml']
        files[f'ppt/slides/_rels/slide{i}.xml.rels'] = files['ppt/slides/_rels/slide1.xml.rels']
    result = inspect_images(files)
    assert result['checked'] == 25 and len(result['items']) == 20
    with pytest.raises(ValueError): xml(b'x' * (4*1024*1024+1))


def test_validation_includes_preflight_and_original_images_export_byte_exact(tmp_path):
    files = fixture(picture=png(888, 232))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, content in files.items(): z.writestr(name, content)
    assert sk.pptx_info(out.getvalue(), 'original.pptx')['imageQuality']['checked'] == 1
    media = files['ppt/media/logo.png']
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, content in {'index.html': '<html><head><link rel="stylesheet" href="assets/styles.css"></head><body><img src="media/logo.png"><script src="assets/player.js"></script></body></html>',
                              'assets/player.js': '', 'assets/styles.css': '', 'media/logo.png': media}.items():
            z.writestr(name, content)
    encoded = base64.b64encode(media).decode()
    compact = sk.offline_document(out.getvalue())
    assert 'data:image/png;base64,'+encoded in compact
    package = tmp_path/'package.zip'; package.write_bytes(out.getvalue())
    output = tmp_path/'document.html'
    sk.offline_document_file(package, output)
    assert encoded in output.read_text(encoding='utf-8')


def test_tutor_states_limits_source_quality_and_no_automatic_reconversion():
    from services.creator_guide import topics_for
    topic = next(t for t in topics_for({'roles':['super_admin']}) if t['id'] == 'import')
    text = ' '.join(topic['steps'])
    for word in ('Alta fidelidade', '2×', 'não garante perfeição', 'Não há reconversão automática', 'única opção de conversão visual'):
        assert word in text
