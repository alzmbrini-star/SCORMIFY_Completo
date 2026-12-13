"""Provider-free presentation of recovered source slides; immutable source draft."""
import copy
import html
import re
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
    for word in value.split():
        if words and size + len(word) + 1 > limit:
            result.append(' '.join(words)); words, size = [], 0
        words.append(word); size += len(word) + 1
    if words: result.append(' '.join(words))
    return result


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
    result = '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'+asset('composition.css')+'</style></head><body><main class="sv-stage" data-source-visual="'+VERSION+'"><header><div class="sv-kicker">SCORMIFY · material de origem</div><div class="sv-heading"><h1>'+html.escape(title)+'</h1><span>'+str(index+1)+' / '+str(count)+'</span></div></header><div class="sv-content '+('sv-cover' if cover else '')+'"><div class="sv-panels">'+body+'</div>'+cover+'</div><nav aria-label="Leitura do slide"><button type="button" data-prev>Trecho anterior</button><span data-progress role="status" aria-live="polite"></span><button type="button" data-next>Próximo trecho</button><button type="button" data-enlarge>Ampliar imagem</button></nav></main><dialog aria-label="Imagem original ampliada"><button type="button" data-close>Fechar imagem</button><img alt="Imagem original ampliada"></dialog><script>'+asset('composition.js')+'</script></body></html>'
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
        lines = [line.strip() for line in context.splitlines() if line.strip()]
        if lines and lines[0].startswith('GUIA DE CRIAÇÃO DE CONTEÚDOS'):
            lines = lines[2:]
        heading = lines[0] if lines and len(lines[0]) < 85 and not lines[0].endswith(('.', ';', ',')) else None
        if not heading:
            page = blocks[0].get('origin',{}).get('page')
            heading = ('Referência visual' if article.find('img') else 'Leitura do material') + (' · página '+str(page) if page else '')
        element['htmlContent'], panels = compose(raw, index, len(slides), cover_image, heading)
        rows.append({'id':slide['id'],'slide':index+1,'title':slide['title'],'panels':panels})
    return changed, {'fingerprint':token(project,session),'sourceCount':len(slides),
        'pendingCount':len(session['storyboard']['slides'])-len(originals), 'rows':rows,
        'aiCalls':0,'newMedia':0,'cost':0}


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
        'pendingCount':review['pendingCount'],'backupId':backup_id,'createdAt':stamp}
    result = await db.projects.update_one(guard,{'$set':{'course.slides':transformed,'course.updatedAt':stamp,
        'updatedAt':stamp,'sourceVisualComposition':marker}})
    if result.matched_count != 1: raise HTTPException(409,'O curso mudou. Nenhuma edição foi sobrescrita.')
    return {**review,'backupId':backup_id,'alreadyApplied':False}
