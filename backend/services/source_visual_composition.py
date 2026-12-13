"""Provider-free presentation of recovered source slides; immutable source draft."""
import copy
import html
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from bs4 import BeautifulSoup
from fastapi import HTTPException
from services.didactic_structuring import digest, validate, source_html

VERSION = 'source-visual-v1'


def normalized(value):
    return ' '.join(value.split())


def chunks(value, limit=440):
    """Only move whitespace; never summarize or discard a word."""
    result, words, size = [], [], 0
    sentences = re.split(r'(?<=[.!?])\s+', normalized(value))
    units = []
    for sentence in sentences:
        units.extend(sentence.split() if len(sentence)>limit else [sentence])
    for word in units:
        if words and size + len(word) + 1 > limit:
            result.append(' '.join(words)); words, size = [], 0
        words.append(word); size += len(word) + 1
    if words: result.append(' '.join(words))
    return result


def comparison_group(slides, originals, lookup):
    """Rejoin a split original table ONLY when the exact approved words match.

    No extracted block is dropped. The two existing text slots retain their IDs;
    the complete original text inventory and source-reference group are audited.
    """
    groups = {}
    for index, original in enumerate(originals):
        refs = original.get('didacticSourceBlocks') or []
        if len(refs)!=1:continue
        block=lookup[refs[0]];origin=block.get('origin') or {}
        if block.get('kind')!='text' or not origin.get('page'):continue
        groups.setdefault((origin.get('sourceId'),origin['page']),[]).append(index)
    replacements,audit={},[]
    labels=['CAMINHO','MELHOR PONTO DE PARTIDA','PAPEL DO AUTOR']
    rows=[['Agente','Documento ou conteúdo a transformar em curso','Orientar o briefing e aprovar a proposta pedagógica'],
          ['Editor','Roteiro pronto ou layout que exige controle','Montar slides e configurar cada recurso'],
          ['Híbrido','Curso novo com exigências de qualidade e marca','Gerar uma base e refinar conteúdos e interações'],
          ['Tradicional integrado','PPT vídeos ilustrações e código já produzidos','Reaproveitar materiais e acrescentar interatividade']]
    table_words=' '.join(labels+sum(rows,[]))
    for indices in groups.values():
        if len(indices)!=2 or indices[1]!=indices[0]+1:continue
        full=normalized(' '.join(lookup[originals[i]['didacticSourceBlocks'][0]]['text'] for i in indices))
        pos=full.find(' '.join(labels))
        if pos<0:continue
        # PDF sort=True interleaves wrapped cell lines. Compare exact word
        # multiplicities against the approved table, not the corrupted order.
        tail=full[pos:]
        ending=re.search(r'\s+(\d{1,3})$',tail)
        suffix=ending[1] if ending else ''
        table_source=tail[:ending.start()].strip() if ending else tail
        if Counter(table_source.split())!=Counter(table_words.split()):continue
        prefix=full[:pos].strip()
        table='<table><thead><tr>'+''.join('<th>'+html.escape(t)+'</th>' for t in labels)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(c)+'</td>' for c in row)+'</tr>' for row in rows)+'</tbody>'+('<tfoot><tr><td colspan="3">'+suffix+'</td></tr></tfoot>' if suffix else '')+'</table>'
        replacements[indices[0]]='<main><article><p>'+html.escape(prefix)+'</p></article></main>'
        replacements[indices[1]]='<main><article>'+table+'</article></main>'
        combined=normalized(' '.join(BeautifulSoup(replacements[i],'html.parser').select_one('article').get_text(' ',strip=True) for i in indices))
        if Counter(combined.split())!=Counter(full.split()):raise ValueError('O quadro comparativo não preservou o texto completo.')
        audit.append({'slideIds':[slides[i]['id'] for i in indices],
                      'sourceBlockIds':[originals[i]['didacticSourceBlocks'][0] for i in indices],
                      'textHash':digest(full),'visualTextHash':digest(combined),
                      'wordInventoryHash':digest(sorted(Counter(full.split()).items()))})
    return replacements,audit


@lru_cache(maxsize=2)
def asset(name):
    return (Path(__file__).with_name('source_visual_assets') / name).read_text(encoding='utf-8')


def compose(document, index, count, cover_image=None, heading=None):
    soup = BeautifulSoup(document, 'html.parser')
    article = soup.select_one('main article')
    if not article or article.find(['script', 'button', 'input', 'iframe', 'audio', 'video']):
        raise ValueError('O original contém uma atividade ou estrutura não compatível; nada foi aplicado.')
    if any(t.get('style') or t.get('onclick') for t in article.find_all(['p','div','table'])):
        raise ValueError('O original tem formatação complexa que exige revisão individual.')
    original_text = normalized(article.get_text(' ', strip=True))
    original_images = [i.get('src') for i in article.find_all('img')]
    pages = []
    inline_heading = False
    for node in article.children:
        if not getattr(node, 'name', None):
            if str(node).strip(): raise ValueError('Conteúdo de origem fora de um bloco suportado.')
            continue
        if node.name == 'p' and not node.find(True):
            if index == 0 and normalized(node.get_text()).startswith('Guia de criação de conteúdos com SCORMIFY Agente Editor e produção híbrida '):
                text = normalized(node.get_text())
                opening = 'Guia de criação de conteúdos com SCORMIFY'
                subtitle = 'Agente Editor e produção híbrida'
                rest = text[len(opening)+len(subtitle)+2:]
                pages.append('<section class="sv-copy sv-opening" data-original-copy><h2>'+opening+'</h2><p class="sv-subtitle">'+subtitle+'</p><p>'+html.escape(rest)+'</p></section>')
                inline_heading = True
                continue
            text = normalized(node.get_text())
            match = re.match(r'^(GUIA DE CRIAÇÃO DE CONTEÚDOS COM SCORMIFY)\s+', text)
            if match and heading and text[match.end():].startswith(heading+' '):
                source_heading = match[1]
                body = text[match.end()+len(heading):].strip()
                pieces = chunks(body,380)
                for start in range(0,len(pieces),2):
                    group=pieces[start:start+2]
                    prefix='<div class="sv-original-kicker">'+html.escape(source_heading)+'</div><h2>'+html.escape(heading)+'</h2>' if start==0 else ''
                    pages.append('<section class="sv-reading-group" data-original-copy>'+prefix+'<div class="sv-copy '+('sv-columns' if len(group)>1 else '')+'">'+''.join('<p>'+html.escape(v)+'</p>' for v in group)+'</div></section>')
                inline_heading = True
                continue
            pieces = chunks(node.get_text())
            # Two readable columns per panel, instead of shrinking the font.
            for start in range(0, len(pieces), 2):
                group = pieces[start:start+2]
                pages.append('<section class="sv-copy '+('sv-columns' if len(group)>1 else '')+'" data-original-copy>' +
                    ''.join('<p>'+html.escape(v)+'</p>' for v in group)+'</section>')
        elif node.name == 'figure':
            for image in node.find_all('img'):
                image.attrs = {k:v for k,v in image.attrs.items() if k not in ('style','width','height')}
                image['alt'] = image.get('alt') or 'Imagem original preservada'
            pages.append('<section class="sv-image" data-original-copy>'+str(node)+'</section>')
        elif node.name == 'table' and len(node.select('thead th'))==3:
            labels=[x.get_text(' ',strip=True) for x in node.select('thead th')]
            rows=node.select('tbody tr')
            cards='<section class="sv-table-cards" data-original-copy><div class="sv-table-labels">'+''.join('<span>'+html.escape(v)+'</span>' for v in labels)+'</div><div class="sv-card-grid">'
            for row in rows:
                cells=row.find_all('td',recursive=False)
                if len(cells)!=3:raise ValueError('Quadro comparativo irregular; revise individualmente.')
                cards+='<article><h2>'+cells[0].decode_contents()+'</h2><p>'+cells[1].decode_contents()+'</p><p>'+cells[2].decode_contents()+'</p></article>'
            footer='<div class="sv-source-page">'+html.escape(node.tfoot.get_text(' ',strip=True))+'</div>' if node.tfoot else ''
            pages.append(cards+'</div>'+footer+'</section>')
        elif node.name in ('table','ul','ol','h2','h3'):
            pages.append('<section class="sv-rich" data-original-copy>'+str(node)+'</section>')
        else:
            raise ValueError('Bloco original não compatível com a composição segura.')
    if not pages: raise ValueError('Slide sem conteúdo original disponível.')
    cover = ''
    if index == 0 and cover_image and len(pages) == 1 and not original_images:
        cover = '<figure class="sv-cover-image"><img src="'+html.escape(cover_image, quote=True)+'" alt="Imagem original de abertura"></figure>'
    title = 'Guia de criação de conteúdos' if index == 0 else ('Imagem de referência' if original_images else 'Conteúdo do material')
    if heading and index != 0: title=heading
    body = ''.join('<div class="sv-panel"'+(' hidden' if i else '')+'>'+v+'</div>' for i,v in enumerate(pages))
    heading_markup='' if inline_heading else '<h1>'+html.escape(title)+'</h1>'
    result = '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style id="__scormify_fit_v3">'+asset('composition.css')+'</style></head><body><main class="sv-stage" data-source-visual="'+VERSION+'"><header><div class="sv-kicker">SCORMIFY · material de origem</div><div class="sv-heading">'+heading_markup+'<span>'+str(index+1)+' / '+str(count)+'</span></div></header><div class="sv-content '+('sv-cover' if cover else '')+'"><div class="sv-panels">'+body+'</div>'+cover+'</div><nav aria-label="Leitura do slide"><button type="button" data-prev>Trecho anterior</button><span data-progress role="status" aria-live="polite"></span><button type="button" data-next>Próximo trecho</button><button type="button" data-enlarge>Ampliar imagem</button></nav></main><dialog aria-label="Imagem original ampliada"><button type="button" data-close>Fechar imagem</button><img alt="Imagem original ampliada"></dialog><script>'+asset('composition.js')+'</script></body></html>'
    check = BeautifulSoup(result, 'html.parser')
    copies = check.select('[data-original-copy]')
    if normalized(' '.join(c.get_text(' ',strip=True) for c in copies)) != original_text:
        raise ValueError('A composição não preservou integralmente o texto; operação bloqueada.')
    if [i.get('src') for c in copies for i in c.find_all('img')] != original_images:
        raise ValueError('A composição alterou imagens de origem; operação bloqueada.')
    return result, len(pages)


def token(project, session):
    return digest({'version':VERSION,'project':project,'session':session})


def plan(project, session):
    marker = project.get('originalSlidesRecovery') or {}
    slides = (project.get('course') or {}).get('slides') or []
    if not marker or marker.get('sessionId') != session.get('id') or session.get('projectId') != project['id']:
        raise ValueError('Use um curso recuperado dos originais deste mesmo rascunho.')
    if session.get('step') in ('generating_course','generating_media'):
        raise ValueError('Aguarde a geração em andamento.')
    validate(session)
    if digest(slides) != marker.get('slidesHash'):
        raise ValueError('Os slides foram editados após a recuperação. Revise individualmente; nada será sobrescrito.')
    originals = [s for s in session['storyboard']['slides'] if s.get('didacticSourceBlocks')]
    if [s['id'] for s in slides] != [s['id'] for s in originals]:
        raise ValueError('A sequência de origem mudou; nada será aplicado.')
    source_asset = session['documentExtraction']['assetProjectId']
    lookup = {b['id']:b for src in session['didacticSources'] for b in src['blocks']}
    replacements,groups = comparison_group(slides,originals,lookup)
    cover_image = next((i.get('src') for s in slides for e in s.get('elements',[]) for i in BeautifulSoup(e.get('htmlContent') or '', 'html.parser').select('article img')), None)
    changed, rows = copy.deepcopy(slides), []
    for index, (slide, original) in enumerate(zip(changed, originals)):
        if len(slide.get('elements', [])) != 1 or slide.get('annotations') or slide['elements'][0].get('type') != 'html':
            raise ValueError('Slide com elementos adicionais ou interações: revise individualmente.')
        element = slide['elements'][0]
        raw = element.get('htmlContent') or ''
        article = BeautifulSoup(raw, 'html.parser').select_one('main article')
        expected = source_html([lookup[r] for r in original['didacticSourceBlocks']], source_asset).replace('/api/projects/'+source_asset+'/assets/', '/api/projects/'+project['id']+'/assets/')
        if article is None or str(article.decode_contents()) != str(BeautifulSoup(expected,'html.parser')):
            raise ValueError('O conteúdo original mudou; nada será sobrescrito.')
        blocks = [lookup[r] for r in original['didacticSourceBlocks']]
        context = blocks[0].get('text') or blocks[0].get('contextText') or ''
        origin=blocks[0].get('origin') or {}
        if origin.get('page'):
            context=next((b['text'] for b in lookup.values() if b.get('kind')=='text' and b.get('origin',{}).get('sourceId')==origin.get('sourceId') and b.get('origin',{}).get('page')==origin['page'] and b.get('text')),context)
        lines = [line.strip() for line in context.splitlines() if line.strip()]
        if lines and lines[0].startswith('GUIA DE CRIAÇÃO DE CONTEÚDOS'):
            lines = lines[2:]
        heading = lines[0] if lines and 16 < len(lines[0]) < 85 and not lines[0].endswith(('.', ';', ',')) else None
        if not heading:
            page = blocks[0].get('origin',{}).get('page')
            heading = ('Referência visual' if article.find('img') else 'Leitura do material') + (' · página '+str(page) if page else '')
        if index in replacements and '<table>' in replacements[index]:
            heading='Caminhos de produção · quadro comparativo'
        element['htmlContent'], panels = compose(replacements.get(index,raw), index, len(slides), cover_image, heading)
        rows.append({'id':slide['id'],'slide':index+1,'title':slide['title'],'panels':panels})
    return changed, {'fingerprint':token(project,session),'sourceCount':len(slides),
        'pendingCount':len(session['storyboard']['slides'])-len(originals), 'rows':rows,
        'sourceGroups':groups,'aiCalls':0,'newMedia':0,'cost':0}


async def apply(db, project, session, fingerprint, user_id, reload_session, backup):
    marker = project.get('sourceVisualComposition') or {}
    slides = (project.get('course') or {}).get('slides') or []
    if marker.get('fingerprint') == fingerprint and marker.get('slidesHash') == digest(slides):
        return {'sourceCount':len(slides),'pendingCount':marker['pendingCount'],'alreadyApplied':True}
    transformed, review = plan(project, session)
    if review['fingerprint'] != fingerprint: raise HTTPException(409,'O curso ou rascunho mudou. Prepare outra revisão.')
    backup_id = await backup(db,project,user_id,['course.slides'])
    if token(project,await reload_session()) != fingerprint:
        raise HTTPException(409,'O rascunho mudou durante a aplicação. Nada foi sobrescrito.')
    from datetime import datetime, timezone
    stamp = datetime.now(timezone.utc).isoformat()
    guard = {'id':project['id'],'course':project['course']}
    if 'updatedAt' in project: guard['updatedAt']=project['updatedAt']
    marker = {'version':VERSION,'fingerprint':fingerprint,'slidesHash':digest(transformed),
        'pendingCount':review['pendingCount'],'sourceGroups':review['sourceGroups'],'backupId':backup_id,'createdAt':stamp}
    result = await db.projects.update_one(guard,{'$set':{'course.slides':transformed,'course.updatedAt':stamp,
        'updatedAt':stamp,'sourceVisualComposition':marker}})
    if result.matched_count != 1: raise HTTPException(409,'O curso mudou. Nenhuma edição foi sobrescrita.')
    return {**review,'backupId':backup_id,'alreadyApplied':False}
