"""Static, inert navigation previews shared by HTML and SCORM."""
from pathlib import Path


def install_sidebar_thumbnails(html):
    if 'id="scormify-sidebar-thumbnails"' in html:
        return html
    assets = Path(__file__).parent / 'export_assets'
    css = (assets / 'sidebar-thumbnails.css').read_text(encoding='utf-8')
    js = (assets / 'sidebar-thumbnails.js').read_text(encoding='utf-8')
    return html.replace('</head>', '<style id="scormify-sidebar-thumbnails">'+css+
                        '</style><script>'+js+'</script>\n</head>', 1)
