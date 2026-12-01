"""PowerPoint shape flips must not mirror their independently laid-out text.

Keep shape geometry and the vendor player's animation transforms untouched.
Counter explicit shape flips along the entire ancestor chain, including groups.
Two flips cancel. Individual CSS scale leaves animation transforms untouched.
"""
from html.parser import HTMLParser
import re

TEXT_FLIP_ID = 'sk-readable-text-flips-v2'
TEXT_FLIP_CSS = '''<style id="sk-readable-text-flips-v2">
.txt-l[data-sk-text-flip="x"]{scale:-1 1!important}
.txt-l[data-sk-text-flip="y"]{scale:1 -1!important}
.txt-l[data-sk-text-flip="xy"]{scale:-1 -1!important}
</style>'''


class _TextFlips(HTMLParser):
    """Locate insertions without serializing or changing vendor markup/scripts."""
    VOID = frozenset('area base br col embed hr img input link meta param source track wbr'.split())

    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.lines = [0]
        self.lines.extend(m.end() for m in re.finditer('\n', source))
        self.stack = []
        self.insertions = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get('class', '').split()
        x, y = self.stack[-1][1:] if self.stack else (False, False)
        if 'shp' in classes:
            # Only explicit vendor shape flips, not animation matrices/rotations.
            transform = re.search(r'(?:^|;)\s*transform\s*:\s*([^;]+)', attrs.get('style', ''), re.I)
            if transform:
                value = transform[1]
                x ^= bool(re.search(r'scaleX\(\s*-1(?:\.0+)?\s*\)', value, re.I))
                y ^= bool(re.search(r'scaleY\(\s*-1(?:\.0+)?\s*\)', value, re.I))
        if 'txt-l' in classes and (x or y) and 'data-sk-text-flip' not in attrs:
            line, column = self.getpos()
            raw = self.get_starttag_text()
            end = len(raw) - (2 if raw.endswith('/>') else 1)
            self.insertions.append((self.lines[line-1] + column + end,
                                    ' data-sk-text-flip="' + ('x' if x else '') + ('y' if y else '') + '"'))
        if tag not in self.VOID:
            self.stack.append((tag, x, y))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break


def readable_text_markup(source):
    """Annotate only text orientation, preserving all original bytes otherwise."""
    parser = _TextFlips(source)
    parser.feed(source)
    parser.close()
    parts = []
    previous = 0
    for offset, attribute in parser.insertions:
        parts.extend((source[previous:offset], attribute))
        previous = offset
    parts.append(source[previous:])
    return ''.join(parts)


def remove_legacy_text_css(source):
    return re.sub(r'<style\b[^>]*\bid=[\"\']sk-readable-text-flips-v1[\"\'][^>]*>.*?</style\s*>',
                  '', source, flags=re.I | re.S)
