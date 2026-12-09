"""Read-only PPTX preflight. Never resample, substitute, or render source media."""
import io
import posixpath
import re
import warnings
from xml.etree import ElementTree as ET

from PIL import Image

NS = {'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}


def xml(data):
    if len(data) > 4 * 1024 * 1024 or re.search(br'<!\s*(DOCTYPE|ENTITY)', data, re.I):
        raise ValueError('XML não analisável com segurança')
    return ET.fromstring(data)


def inspect_images(files):
    """Evaluate direct raster pictures at 1280 logical px and optional 2x density.

    Master/layout inheritance, SmartArt, textures, vectors and linked images are
    deliberately not declared verified. Findings are advice, not a quality seal.
    """
    report = {'version': 1, 'referenceWidth': 1280, 'targetDensity': 2,
              'checked': 0, 'lowResolution': 0, 'limitedZoom': 0,
              'unverified': 0, 'items': [], 'scope': 'pictures-only'}
    sizes = {}
    try:
        dimensions = xml(files['ppt/presentation.xml']).find('p:sldSz', NS)
        width = int(dimensions.get('cx', 0))
        if width <= 0:
            raise ValueError('Dimensão ausente')
    except (ET.ParseError, ValueError, KeyError, AttributeError, TypeError):
        report['unverified'] = 1
        return report

    def pixels(path):
        if path not in sizes:
            # Read image headers only: no decode, resize, or recompression.
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('error', Image.DecompressionBombWarning)
                    with Image.open(io.BytesIO(files[path])) as image:
                        sizes[path] = image.size
            except (OSError, ValueError, KeyError, Image.DecompressionBombWarning, Image.DecompressionBombError):
                sizes[path] = None
        return sizes[path]

    def visit(parent, rels, slide, sx=1., sy=1.):
        for node in parent:
            if node.tag == '{'+NS['p']+'}grpSp':
                try:
                    transform = node.find('p:grpSpPr/a:xfrm', NS)
                    ext, child = transform.find('a:ext', NS), transform.find('a:chExt', NS)
                    gx, gy = int(ext.get('cx'))/int(child.get('cx')), int(ext.get('cy'))/int(child.get('cy'))
                    visit(node, rels, slide, sx*abs(gx), sy*abs(gy))
                except (AttributeError, TypeError, ValueError, ZeroDivisionError):
                    report['unverified'] += len(node.findall('.//p:pic', NS))
            elif node.tag == '{'+NS['p']+'}pic':
                try:
                    if report['checked'] + report['unverified'] >= 5000:
                        report['unverified'] += 1
                        continue
                    blip = node.find('p:blipFill/a:blip', NS)
                    path = rels[blip.get('{'+NS['r']+'}embed')]
                    size = pixels(path)
                    if not size:
                        raise ValueError('Vetor ou formato não analisável')
                    ext = node.find('p:spPr/a:xfrm/a:ext', NS)
                    w, h = int(ext.get('cx')) * sx * 1280/width, int(ext.get('cy')) * sy * 1280/width
                    crop = node.find('p:blipFill/a:srcRect', NS)
                    fractions = [1., 1.]
                    if crop is not None:
                        fractions = [1-(int(crop.get('l', 0))+int(crop.get('r', 0)))/100000,
                                     1-(int(crop.get('t', 0))+int(crop.get('b', 0)))/100000]
                    if min(w, h, *fractions) <= 0:
                        raise ValueError('Geometria não analisável')
                    density = min(size[0]*fractions[0]/w, size[1]*fractions[1]/h)
                    report['checked'] += 1
                    category = 'lowResolution' if density < .95 else 'limitedZoom' if density < 1.9 else None
                    if category:
                        report[category] += 1
                        if len(report['items']) < 20:
                            name = node.find('p:nvPicPr/p:cNvPr', NS)
                            report['items'].append({'slide': slide, 'name': (name.get('name', 'Imagem') if name is not None else 'Imagem')[:100],
                                'pixels': list(size), 'displayPixels': [round(w), round(h)],
                                'recommendedPixels': [round(2*w/fractions[0]), round(2*h/fractions[1])],
                                'category': category})
                except (KeyError, AttributeError, TypeError, ValueError):
                    report['unverified'] += 1

    for path in sorted(files):
        match = re.fullmatch(r'ppt/slides/slide(\d+)\.xml', path)
        if not match:
            continue
        try:
            relpath = 'ppt/slides/_rels/' + posixpath.basename(path) + '.rels'
            rels = {n.get('Id'): posixpath.normpath(posixpath.join('ppt/slides', n.get('Target', '')))
                    for n in xml(files.get(relpath, b'<Relationships/>')) if n.get('TargetMode') != 'External'}
            root = xml(files[path])
            tree = root.find('p:cSld/p:spTree', NS)
            if tree is None:
                raise ValueError('Slide não analisável')
            visit(tree, rels, int(match[1]))
        except (ET.ParseError, ValueError, TypeError):
            report['unverified'] += 1
    return report
