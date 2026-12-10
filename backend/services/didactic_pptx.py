"""Bounded native PPTX composition for source-backed didactic lessons.

No Office execution, conversion service, external download or provider call.
Only known geometry is rendered; unsupported content remains blocking.
"""
import html
import re
import math
from pathlib import Path
from pptx.oxml.ns import qn

ASSET='__DIDACTIC_ASSET__/'
FIT_JS=Path(__file__).with_name('export_assets').joinpath('didactic-pptx-fit.js').read_text(encoding='utf-8')

def child(node,name):
    return node.find(qn('a:'+name)) if node is not None else None

def color(node,default='transparent'):
    if node is None:return default
    rgb=child(node,'srgbClr')
    if rgb is None:
        system=child(node,'sysClr')
        value=system.get('lastClr','') if system is not None else ''
    else:value=rgb.get('val','')
    if not re.fullmatch('[a-fA-F0-9]{6}',value):
        # Do not silently guess unresolved theme colors.
        if child(node,'schemeClr') is not None:raise ValueError('cor de tema não resolvida')
        return default
    alpha=child(rgb,'alpha') if rgb is not None else None
    if alpha is not None:
        return 'rgba('+','.join(str(int(value[i:i+2],16)) for i in (0,2,4))+','+str(max(0,min(1,int(alpha.get('val','100000'))/100000)))+')'
    return '#'+value

def fill(node,default='transparent'):
    if child(node,'noFill') is not None:return 'transparent'
    if child(node,'gradFill') is not None or child(node,'pattFill') is not None or child(node,'blipFill') is not None:
        raise ValueError('preenchimento avançado não suportado')
    return color(child(node,'solidFill'),default)

class Canvas:
    def __init__(self,width,height):
        self.width=float(width);self.height=float(height)
    def unit(self,emu):return f'{float(emu)/self.width*100:.7f}cqw'
    def box(self,shape):
        return f'position:absolute;box-sizing:border-box;left:{shape.left/self.width*100:.7f}%;top:{shape.top/self.height*100:.7f}%;width:{shape.width/self.width*100:.7f}%;height:{shape.height/self.height*100:.7f}%;'
    def radius(self,shape,geom):
        guide=child(geom,'avLst');adj=guide.find(qn('a:gd')) if guide is not None else None
        match=re.fullmatch(r'val (\d+)',adj.get('fmla','')) if adj is not None else None
        return self.unit(min(shape.width,shape.height)*(min(int(match[1]),50000)/100000 if match else 1/6))
    def text(self,body,cell_props=None):
        props=body.find(qn('a:bodyPr'))
        if props is not None and props.get('vert','horz') not in ('horz',):raise ValueError('texto vertical não suportado')
        margins=cell_props if cell_props is not None else props
        def margin(key,default):
            return self.unit(int(margins.get(key,default))) if margins is not None else self.unit(default)
        anchor=margins.get('anchor','t') if margins is not None else 't'
        wrapping='pre' if props is not None and props.get('wrap')=='none' else 'pre-wrap'
        css='box-sizing:border-box;width:100%;height:100%;overflow:visible;display:flex;flex-direction:column;justify-content:'+{'ctr':'center','b':'end'}.get(anchor,'start')+';'
        css+='padding:'+ ' '.join(margin(k,d) for k,d in [('tIns' if cell_props is None else 'marT',45720),('rIns' if cell_props is None else 'marR',91440),('bIns' if cell_props is None else 'marB',45720),('lIns' if cell_props is None else 'marL',91440)])+';'
        paragraphs=[]
        for paragraph in body.findall(qn('a:p')):
            ppr=child(paragraph,'pPr');default=child(ppr,'defRPr')
            def font(rpr):
                def attr(key,fallback):return rpr.get(key,default.get(key,fallback) if default is not None else fallback) if rpr is not None else default.get(key,fallback) if default is not None else fallback
                size=int(attr('sz','1800'))*127 # hundredths of pt -> EMU
                latin=child(rpr,'latin');latin=latin if latin is not None else child(default,'latin')
                family=latin.get('typeface','Arial') if latin is not None else 'Arial'
                family=re.sub(r'[^\w \-]','',family)[:100] or 'Arial'
                weight='700' if attr('b','0')=='1' or 'SemiBold' in family or 'Bold' in family else '500' if 'Medium' in family else '300' if 'Light' in family else '400'
                family=family.replace(' SemiBold','').replace(' Medium','').replace(' Light','').replace(' Bold','')
                fg=fill(rpr,fill(default,'#172744'))
                return 'font-family:'+html.escape(family,quote=True)+',Arial,sans-serif;font-size:'+self.unit(size)+';font-weight:'+weight+';color:'+fg+';letter-spacing:'+self.unit(int(attr('spc','0'))*127)+';font-style:'+('italic' if attr('i','0')=='1' else 'normal')+';text-decoration:'+('underline' if attr('u','none') not in ('none','0') else 'none')+';'
            pieces=[]
            for run in paragraph:
                tag=run.tag.rsplit('}',1)[-1]
                if tag=='br':pieces.append('<br>')
                elif tag in ('r','fld'):
                    text=child(run,'t');rpr=child(run,'rPr')
                    if child(rpr,'hlinkClick') is not None:raise ValueError('hiperlink requer revisão manual')
                    pieces.append('<span style="'+font(rpr)+'">'+html.escape(text.text or '' if text is not None else '')+'</span>')
            align={'ctr':'center','r':'right','just':'justify'}.get(ppr.get('algn','l') if ppr is not None else 'l','left')
            line=child(child(ppr,'lnSpc'),'spcPct');line_height=str(int(line.get('val'))/100000) if line is not None else '1.2'
            before=child(child(ppr,'spcBef'),'spcPts');after=child(child(ppr,'spcAft'),'spcPts')
            spacing='margin:'+self.unit(int(before.get('val'))*127 if before is not None else 0)+' 0 '+self.unit(int(after.get('val'))*127 if after is not None else 0)+';'
            bullet=child(ppr,'buChar')
            if bullet is not None:pieces.insert(0,'<span style="'+font(default)+'">'+html.escape(bullet.get('char','•'))+' </span>')
            paragraphs.append('<p style="'+font(default if default is not None else child(paragraph,'endParaRPr'))+spacing+'flex:none;padding:0;white-space:'+wrapping+';text-align:'+align+';line-height:'+line_height+';">'+(''.join(pieces) or '<br>')+'</p>')
        return '<div data-pptx-text="true" style="'+css+'">'+''.join(paragraphs)+'</div>'
    def shape(self,shape):
        sp=shape._element.find(qn('p:spPr'))
        geom=child(sp,'prstGeom');preset=geom.get('prst','rect') if geom is not None else 'rect'
        if child(sp,'custGeom') is not None or preset not in ('rect','roundRect','ellipse'):
            raise ValueError('geometria '+preset+' não suportada')
        effects=child(sp,'effectLst');shadow=''
        if effects is not None:
            for effect in effects:
                if effect.tag!=qn('a:outerShdw') or any(effect.get(k,'100000')!='100000' for k in ('sx','sy')):raise ValueError('efeito visual avançado não suportado')
                distance=int(effect.get('dist','0'));angle=math.radians(int(effect.get('dir','0'))/60000)
                shadow='box-shadow:'+self.unit(distance*math.cos(angle))+' '+self.unit(distance*math.sin(angle))+' '+self.unit(int(effect.get('blurRad','0')))+' '+color(effect)+';'
        bg=fill(sp);line=child(sp,'ln');stroke=fill(line)
        style=self.box(shape)+'background:'+bg+';'+shadow
        if stroke!='transparent':style+='border:'+self.unit(int(line.get('w','12700')))+' solid '+stroke+';'
        if preset=='ellipse':style+='border-radius:50%;'
        if preset=='roundRect':
            style+='border-radius:'+self.radius(shape,geom)+';'
        xfrm=child(sp,'xfrm');transforms=[]
        if shape.rotation:transforms.append(f'rotate({shape.rotation}deg)')
        if xfrm is not None and xfrm.get('flipH')=='1':transforms.append('scaleX(-1)')
        if xfrm is not None and xfrm.get('flipV')=='1':transforms.append('scaleY(-1)')
        if transforms:style+='transform:'+' '.join(transforms)+';'
        body=shape._element.find(qn('p:txBody'))
        text=self.text(body) if body is not None else ''
        return '<div data-pptx-shape="'+preset+'" style="'+style+'">'+text+'</div>'
    def picture(self,shape,filename):
        sp=shape._element.find(qn('p:spPr'));geom=child(sp,'prstGeom')
        preset=geom.get('prst','rect') if geom is not None else 'rect'
        if preset not in ('rect','roundRect','ellipse'):raise ValueError('recorte de imagem não suportado')
        crop=[float(shape.crop_left),float(shape.crop_right),float(shape.crop_top),float(shape.crop_bottom)]
        sx=1-crop[0]-crop[1];sy=1-crop[2]-crop[3]
        if sx<=0 or sy<=0:raise ValueError('recorte de imagem inválido')
        style=self.box(shape)+'overflow:hidden;'
        if preset=='roundRect':style+='border-radius:'+self.radius(shape,geom)+';'
        if preset=='ellipse':style+='border-radius:50%;'
        if shape.rotation:style+=f'transform:rotate({shape.rotation}deg);'
        return '<div style="'+style+'"><img alt="Imagem original do slide" src="'+ASSET+filename+'" style="position:absolute;max-width:none;max-height:none;width:'+str(100/sx)+'%;height:'+str(100/sy)+'%;left:'+str(-crop[0]/sx*100)+'%;top:'+str(-crop[2]/sy*100)+'%;"></div>'
    def table(self,shape):
        table=shape.table;rows=[]
        for row in table.rows:
            cells=[]
            for cell in row.cells:
                if cell.is_spanned:continue
                props=cell._tc.find(qn('a:tcPr'));bg=fill(props)
                css='box-sizing:border-box;padding:0;vertical-align:top;background:'+bg+';'
                for side,suffix in [('Top','T'),('Bottom','B'),('Left','L'),('Right','R')]:
                    line=child(props,'ln'+suffix);stroke=fill(line)
                    css+='border-'+side.lower()+':'+self.unit(int(line.get('w','12700')) if line is not None else 0)+' solid '+stroke+';'
                attrs=' colspan="'+str(cell.span_width)+'" rowspan="'+str(cell.span_height)+'"' if cell.is_merge_origin else ''
                cells.append('<td'+attrs+' style="'+css+'">'+self.text(cell._tc.find(qn('a:txBody')),props)+'</td>')
            rows.append('<tr style="height:'+str(row.height/shape.height*100)+'%;">'+''.join(cells)+'</tr>')
        cols=''.join('<col style="width:'+str(c.width/shape.width*100)+'%;">' for c in table.columns)
        return '<div style="'+self.box(shape)+'"><table style="width:100%;height:100%;border-collapse:collapse;table-layout:fixed;margin:0;"><colgroup>'+cols+'</colgroup>'+''.join(rows)+'</table></div>'

def wrap(blocks,asset_project):
    """Compose one source slide, never one learner screen per text box."""
    first=blocks[0];size=first['pptxCanvas'];parts=''.join(b['html'] for b in blocks)
    parts=parts.replace(ASSET,'/api/projects/'+asset_project+'/assets/')
    return '<div data-didactic-pptx="'+str(first['origin']['slide'])+'" style="container-type:inline-size;position:relative;width:100%;aspect-ratio:'+str(size['width'])+'/'+str(size['height'])+';overflow:hidden;background:'+size['background']+';">'+parts+'</div>'

def extract_native(presentation,result,add,image):
    canvas=Canvas(presentation.slide_width,presentation.slide_height)
    result['pptxLayoutVersion']=2
    for number,slide in enumerate(presentation.slides,1):
        start=len(result['blocks']);titles=[]
        bg=slide._element.find(qn('p:cSld')).find(qn('p:bg'));bgpr=bg.find(qn('p:bgPr')) if bg is not None else None
        try:background=fill(bgpr,'#ffffff')
        except ValueError:background='#ffffff';result['blocking'].append(f'Slide {number}: fundo não suportado. Forneça PDF renderizado.')
        for shape in slide.shapes:
            before=len(result['blocks'])
            try:
                kind=int(shape.shape_type)
                if getattr(shape,'has_table',False):
                    markup=canvas.table(shape);text='\n'.join('\t'.join(c.text for c in row.cells) for row in shape.table.rows)
                    block=add('table',text,markup,slide=number,atomic=True)
                elif kind==13:
                    image(shape.image.blob,slide=number)
                    if len(result['blocks'])==before:continue
                    block=result['blocks'][-1];block['html']=canvas.picture(shape,block['asset'])
                elif kind in (1,9,14,17):
                    markup=canvas.shape(shape);text=shape.text if getattr(shape,'has_text_frame',False) else ''
                    # Preserve a shape and its text as one original object.
                    block=add('text' if text else 'shape',text,markup,slide=number,atomic=True)
                    if text:
                        sizes=[r.font.size.pt for p in shape.text_frame.paragraphs for r in p.runs if r.font.size]
                        titles.append((max(sizes or [0]),-shape.top,text))
                else:raise ValueError('tipo de objeto '+str(kind)+' não suportado')
                block['pptxCanvas']={'width':int(canvas.width),'height':int(canvas.height),'background':background}
            except (ValueError,AttributeError,TypeError,KeyError,ZeroDivisionError) as exc:
                result['blocking'].append(f'Slide {number}: {exc}. O original foi mantido; forneça PDF renderizado para este recurso.')
        title=max(titles)[2].replace('\n',' ') if titles else f'Slide {number}'
        for b in result['blocks'][start:]:b['pptxTitle']=title
        if slide.has_notes_slide:
            text=slide.notes_slide.notes_text_frame.text
            if text.strip():
                b=add('notes',text,slide=number);b['pptxTitle']=title
        if slide._element.find(qn('p:timing')) is not None:
            result['warnings'].append(f'Slide {number}: a composição é estática; animações do PPTX não são reproduzidas neste modo.')
    result['warnings'].append('PPTX organizado por slide de origem, com formas simples e tabelas nativas. Confira fontes e quebras na prévia: fontes não instaladas podem ser substituídas. Grupos, gráficos, SmartArt, efeitos avançados e mídias não suportadas continuam bloqueados; não são descartados para gerar.')
