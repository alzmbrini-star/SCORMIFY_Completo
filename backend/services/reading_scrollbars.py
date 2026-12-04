"""Display-only scrollbars; no geometry, input handlers or authored data changes."""
SCROLLBAR_ID = 'scormify-reading-scrollbars-v1'
SCROLLBAR_RULES = '''
SELECTOR{scrollbar-width:thin;scrollbar-color:#788797 transparent}
SELECTOR::-webkit-scrollbar{width:6px;height:6px}
SELECTOR::-webkit-scrollbar-track{background:transparent}
SELECTOR::-webkit-scrollbar-thumb{background:#788797;border-radius:999px}
SELECTOR::-webkit-scrollbar-thumb:hover{background:#546879}
SELECTOR::-webkit-scrollbar-button{display:none;width:0;height:0}
@media(forced-colors:active){SELECTOR{scrollbar-color:auto}}
'''

def scrollbar_style(selector):
    return '<style id="'+SCROLLBAR_ID+'">'+SCROLLBAR_RULES.replace('SELECTOR',selector)+'</style>'
