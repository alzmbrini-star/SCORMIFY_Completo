"""Read-time compatibility for the HQ reader and legacy interactions."""
import re

from bs4 import BeautifulSoup
from services.problem_map_display import upgrade_problem_map


# Two panels on a banner must not inherit the three tracks used by four panels.
TWO_PANEL_RULE = '.comic.banner.count-2{grid-template-columns:repeat(2,minmax(0,1fr))}'
_READER = re.compile(r'<style id="comic-reader-v4">([\s\S]*?)</style>')
_HEAD_END = re.compile(r'</head\s*>', re.I)
_TIMELINE_GRID = re.compile(r'(?<![\w.-])\.timeline\s*\{[^}]*\bdisplay\s*:\s*flex\b', re.I)
_TIMELINE_ID = 'scormify-timeline-cards-v1'
_TIMELINE_CSS = """
body:has(>.timeline){box-sizing:border-box;margin:0;min-height:100vh;display:grid;align-items:center;
 background:#fbf9ee;color:#173a3d}
#__stage:has(>.timeline){display:grid;align-items:center;min-height:540px;background:#fbf9ee}
:is(body,#__stage)>.timeline{box-sizing:border-box;margin-inline:auto;width:min(100%,1840px);
 padding:clamp(22px,4vw,82px);display:grid;grid-template-columns:repeat(6,minmax(0,1fr));
 gap:clamp(14px,1.4vw,29px);counter-reset:timeline-step}
:is(body,#__stage)>.timeline>.timeline-item{box-sizing:border-box;grid-column:span 2;min-width:0;
 margin:0;padding:clamp(18px,1.7vw,34px);border-radius:16px;
 border:2px solid #c9ded7;background:#fffdf7;color:#173a3d;overflow-wrap:anywhere;
 counter-increment:timeline-step}
:is(body,#__stage)>.timeline:has(>.timeline-item:nth-child(5):last-child)>.timeline-item:nth-last-child(-n+2),
:is(body,#__stage)>.timeline:has(>.timeline-item:nth-child(2):last-child)>.timeline-item{grid-column:span 3}
:is(body,#__stage)>.timeline>.timeline-item::before{content:counter(timeline-step,decimal-leading-zero);
 position:static;transform:none;display:inline-grid;place-items:center;width:auto;min-width:2.1em;
 height:2.1em;margin:0 0 .55em;padding:0 .24em;border-radius:8px;
 color:#14685e;background:#e5f1ec;font:bold clamp(15px,1.2vw,24px)/1 Arial,sans-serif}
:is(body,#__stage)>.timeline>.timeline-item h3{margin:0 0 .4em;font-size:clamp(21px,1.9vw,38px);line-height:1.15}
:is(body,#__stage)>.timeline>.timeline-item p{margin:0;font-size:clamp(17px,1.42vw,29px);line-height:1.45}
:is(body,#__stage)>.timeline>.timeline-item:hover{transform:none;box-shadow:0 5px 18px #183f4026}
:is(body,#__stage)>.timeline>.timeline-item.active{background:#d8eee6;color:#113d36;border-color:#18766a}
@media(max-width:960px){
 :is(body,#__stage)>.timeline{grid-template-columns:repeat(2,minmax(0,1fr))}
 :is(body,#__stage)>.timeline>.timeline-item,
 :is(body,#__stage)>.timeline:has(>.timeline-item:nth-child(5):last-child)>.timeline-item:nth-last-child(-n+2),
 :is(body,#__stage)>.timeline:has(>.timeline-item:nth-child(2):last-child)>.timeline-item{grid-column:span 1}
}
@media(max-width:520px){:is(body,#__stage)>.timeline{grid-template-columns:minmax(0,1fr)}}
"""


def upgrade_display_html(document):
    """Adapt legacy display content without writing to stored projects."""
    if not isinstance(document, str):
        return document
    if 'data-comic-reader="v4"' in document and 'id="comic-reader-v4"' in document:
        def fix_reader(match):
            css = match[1]
            if '.count-2{grid-template-rows:1fr}' not in css or TWO_PANEL_RULE in css:
                return match[0]
            return '<style id="comic-reader-v4">' + css + '\n' + TWO_PANEL_RULE + '</style>'

        return _READER.sub(fix_reader, document, count=1)
    fixed_map = upgrade_problem_map(document)
    if fixed_map != document:
        return fixed_map
    # Scope to the old one-row template, not structured resources, vendor HTML,
    # or custom documents that merely mention a timeline in text or a script.
    if (_TIMELINE_ID in document or 'timeline-item' not in document or
            'data-resource-layout=' in document or 'data-astryx-' in document or
            not _TIMELINE_GRID.search(document)):
        return document
    end = _HEAD_END.search(document)
    if not end:
        return document
    soup = BeautifulSoup(document, 'html.parser')
    if not soup.body or not soup.head or not any(
            _TIMELINE_GRID.search(style.get_text()) for style in soup.head.find_all('style')):
        return document
    roots = [node for node in soup.body.find_all(recursive=False) if node.name not in {'script', 'style'}]
    if len(roots) != 1 or 'timeline' not in roots[0].get('class', []):
        return document
    cards = roots[0].find_all(recursive=False)
    if not 2 <= len(cards) <= 12 or any(
            'timeline-item' not in card.get('class', []) or not card.find('h3') or not card.find('p')
            for card in cards):
        return document
    return document[:end.start()] + f'<style id="{_TIMELINE_ID}">{_TIMELINE_CSS}</style>' + document[end.start():]


def upgrade_course_display(course):
    """Copy only display data at the API boundary; leave the stored snapshot intact."""
    if not isinstance(course, dict) or not course.get('slides'):
        return course
    slides = []
    changed = False
    for slide in course['slides']:
        elements = []
        slide_changed = False
        for element in slide.get('elements', []):
            original = element.get('htmlContent')
            html = upgrade_display_html(original) if element.get('type') == 'html' else original
            if html != original:
                element = {**element, 'htmlContent': html}
                slide_changed = True
            elements.append(element)
        slides.append({**slide, 'elements': elements} if slide_changed else slide)
        changed |= slide_changed
    return {**course, 'slides': slides} if changed else course
