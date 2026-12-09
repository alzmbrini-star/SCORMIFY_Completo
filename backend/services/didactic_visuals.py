"""Opt-in visual language for newly generated lessons. No remote fonts or media."""
TITLE_FONT = "Georgia, 'Times New Roman', serif"
BODY_FONT = 'Arial, Helvetica, sans-serif'
CSS = '''
body :is(h1,h2){font-family:Georgia,'Times New Roman',serif!important;color:#153b63!important;background:#eaf2ff!important;border-inline-start:4px solid #2864a0;border-radius:8px;padding:.22em .4em;box-sizing:border-box;overflow-wrap:anywhere}
body :is(h3,h4){font-family:Arial,Helvetica,sans-serif!important;color:#153b63!important;background:#eaf2ff!important;border-radius:6px;padding:.18em .35em;box-sizing:border-box;overflow-wrap:anywhere}
body :is(p,li){font-family:Arial,Helvetica,sans-serif!important}
body :is(h1,h2,h3,h4,p,li) :is(span,strong,b,em){font-family:inherit!important}
body :is(h1,h2,h3,h4) :is(span,strong,b,em){color:inherit!important;background:transparent!important}
body :is(p,li) :is(strong,b){color:#553600!important;background:#fff0c2!important;border-radius:.15em;padding:0 .12em;box-decoration-break:clone;-webkit-box-decoration-break:clone;text-decoration:none!important}
body :is(p,li) :is(strong,b) :is(span,em){color:inherit!important;background:transparent!important}
'''


def profile(config):
    return 'expressive' if config.get('didacticVisualStyle') == 'expressive' else 'classic'


def native_style(role):
    style = {'fontFamily': TITLE_FONT if role == 'title' else BODY_FONT}
    if role == 'title':
        style.update(fontColor='#153b63', backgroundColor='#eaf2ff', transparentBackground=False)
    elif role == 'callout':
        style.update(fontColor='#553600', backgroundColor='#fff0c2', transparentBackground=False)
    return style
