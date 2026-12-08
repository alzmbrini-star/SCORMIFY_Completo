"""Render opted-in drawing shapes in a logical-coordinate SVG, without edits."""
import html
import json
import math
import re

SHAPE_STYLES = '''
.sp-has-drawing-shapes .sp-bg-element > *{width:100%;height:100%;max-width:100%;box-sizing:border-box}
.sp-has-drawing-shapes .sp-bg-element .sp-html-block,.sp-has-drawing-shapes .sp-bg-element .sp-text-block{padding:0}
.sp-replay-shapes{background:#102035;color:#fff;border:1px solid #67e8f9;border-radius:6px;padding:6px 10px;font:inherit;font-size:12px;cursor:pointer}
.sp-replay-shapes:focus-visible{outline:3px solid #0891b2;outline-offset:2px}
'''

def _number(value, fallback=0):
    try:
        value=float(value)
        return value if math.isfinite(value) else fallback
    except (ValueError,TypeError):
        return fallback

def single_page_shapes(slide):
    groups=[]
    for annotation in slide.get('annotations') or []:
        points=annotation.get('points') or []
        if annotation.get('includeInExport') is not True or annotation.get('visible') is False or annotation.get('type') not in ('circle','rectangle') or len(points)<2:
            continue
        if not all(isinstance(p,dict) and all(math.isfinite(_number(p.get(k),math.nan)) for k in ('x','y')) for p in points[:2]):
            continue
        x,y=_number(points[0]['x']),_number(points[0]['y'])
        bx,by=_number(points[1]['x']),_number(points[1]['y'])
        fill=annotation.get('fillColor') or 'none'
        if not isinstance(fill,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',fill):fill='none'
        stroke=annotation.get('color') or '#EF4444'
        if not isinstance(stroke,str) or not re.fullmatch(r'#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?|[a-zA-Z]{1,20}|(?:rgba?|hsla?)\([0-9.,%+\-\sdeg]+\)',stroke):stroke='#EF4444'
        attrs=f'fill="{fill}" stroke="{stroke}" stroke-width="{max(0,_number(annotation.get("strokeWidth"),3))}"'
        if annotation['type']=='circle':
            shape=f'<ellipse cx="{(x+bx)/2}" cy="{(y+by)/2}" rx="{abs(bx-x)/2}" ry="{abs(by-y)/2}" {attrs}/>'
        else:
            shape=f'<rect x="{min(x,bx)}" y="{min(y,by)}" width="{abs(bx-x)}" height="{abs(by-y)}" {attrs}/>'
        # Store only playback fields, not unrelated course content or URLs.
        config={k:annotation[k] for k in ('type','points','startTime','endTime','timelineMotion','rotation','style') if k in annotation}
        try:
            encoded=html.escape(json.dumps(config,ensure_ascii=False,allow_nan=False),quote=True)
        except (TypeError,ValueError):
            continue
        settings=annotation.get('timelineMotion') or {}
        hidden=' style="opacity:0"' if _number(annotation.get('startTime'))>0 or (isinstance(settings,dict) and settings.get('version')==1) else ''
        groups.append(f'<g data-sp-annotation="{encoded}"{hidden}>{shape}</g>')
    if not groups:return ''
    width=max(1,_number(slide.get('width'),1920))
    height=max(1,_number(slide.get('height'),1080))
    duration=max(.1,_number(slide.get('duration'),10))
    return (f'<svg class="sp-drawing-shapes" aria-hidden="true" viewBox="0 0 {width} {height}" '
            f'data-sp-shapes data-duration="{duration}" style="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4">'
            +''.join(groups)+'</svg><button type="button" class="sp-replay-shapes" style="position:absolute;right:8px;bottom:8px;z-index:5">Reproduzir formas</button>')
