import copy
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock
import uuid
import pytest
from docx import Document
from fastapi import UploadFile,HTTPException
from services.runway_script import import_docx,parse_script,DocumentError
from services.educational_film import normalized_board,revision,quote,require_ready,media_keys,Board
from services.film_worker import operation_signature
from test_educational_films import scope,film as old_film


def board(voice=False):
 return normalized_board({'workflow':'runway_script','title':'Roteiro de treinamento','topic':'Roteiro revisado de duas cenas em sequência.',
  'model':'gen4.5','characters':[],'narrationEnabled':voice,'narratorVoice':'voice' if voice else '', 'music':False,
  'scenes':[{'title':'Cena 1','visual':'Uma pessoa acolhe um colega ao chegar ao escritório.','narration':'Bem-vindo à equipe.','duration':5},
            {'title':'Cena 2','visual':'Os colegas organizam as tarefas em um painel colorido.','narration':'Vamos planejar juntos.','duration':10}]})


def film(voice=False):
 b=board(voice);f={'id':'script','projectId':'independent','slideId':'independent-slide','sourceProjectId':'original',
 'board':b,'revision':revision(b),'ownerId':'u','companyId':'c','operations':{},'status':'draft'}
 f['storyboardApproval']=f['revision'];return f


def test_docx_import_keeps_order_text_and_marks_source_without_providers():
 doc=Document();doc.add_paragraph('Orientações originais que devem permanecer na referência.')
 for line in ['Cena 8 — Chegada','Visual: Uma pessoa chega ao escritório.','Narração: Bom dia.','Duração: 5s','Cena 2: Plano','Visual: A equipe planeja o trabalho.','Duração: 10 segundos']:doc.add_paragraph(line)
 stream=io.BytesIO();doc.save(stream);result=import_docx('roteiro.DOCX',stream.getvalue())
 assert [s['title'] for s in result['scenes']]==['Chegada','Plano']
 assert result['scenes'][0]['narration']=='Bom dia.' and result['scenes'][0]['duration']==5
 assert result['preamble'].startswith('Orientações') and 'Cena 8' in result['text'] and not result['generated']


def test_no_markers_does_not_guess_or_truncate_and_invalid_inputs_fail():
 text='Um roteiro contínuo sem marcadores. '*100
 result=parse_script(text);assert result['scenes'][0]['visual']==text and len(result['scenes'])==1
 with pytest.raises(DocumentError):import_docx('x.docm',b'bad')
 with pytest.raises(DocumentError):import_docx('x.docx',b'bad')
 with pytest.raises(DocumentError):parse_script('Cena 1\nVisual: Um local.\nDuração: 30s')
 with pytest.raises(DocumentError):parse_script('\n'.join('Cena '+str(i)+'\nVisual: Uma cena.' for i in range(31)))


def test_quote_and_keys_exclude_image_and_disabled_voice_costs():
 f=film();before=copy.deepcopy(f);q=quote(f)
 assert q['estimatedUsd']==1.8 and q['imageCount']==0 and q['duration']==15
 assert media_keys(f['board'])==['video_0','video_1'] and f==before
 assert quote(film(True))['items'][2]['usd']>0
 f['operations']['video_0']={'status':'ready'};assert quote(f)['estimatedUsd']==1.2
 f['operations']['video_1']={'status':'unknown'}
 with pytest.raises(ValueError):quote(f)


def test_both_approvals_revision_limits_and_signature_safety():
 f=film();q=quote(f)
 with pytest.raises(ValueError):require_ready(f,f['revision'])
 f['budgetApproval']={'quoteId':q['id'],'revision':f['revision'],'ceilingUsd':q['estimatedUsd']}
 assert require_ready(f,f['revision'])==f['board']
 changed=copy.deepcopy(f['board']);changed['scenes'].reverse()
 assert revision(changed)!=f['revision'] and operation_signature(changed,'video_0')!=operation_signature(f['board'],'video_0')
 changed=copy.deepcopy(f['board']);changed['scenes'][0]['visual']='x'*1001
 with pytest.raises(ValueError):normalized_board(changed)
 changed=board(True);changed['scenes'][0]['narration']='x'*56
 with pytest.raises(ValueError):normalized_board(changed,True)
 assert 'workflow' not in old_film()['board'] and 'narrationEnabled' not in old_film()['board']


@pytest.mark.asyncio
async def test_preview_route_is_read_only_closes_input_and_creation_is_independent():
 s=scope(old_film());bad=UploadFile(filename='bad.docx',file=io.BytesIO(b'bad'))
 with pytest.raises(HTTPException):await s.runway_script_preview(bad,{'id':'u','companyId':'c'})
 assert bad.file.closed;s.run.assert_not_awaited();s.db.projects.update_one.assert_not_awaited()
 s.db.educational_films.find_one=AsyncMock(return_value=None)
 result=await s.runway_script_draft(s.ScriptDraft(board=Board(**board()),sourceProjectId='original',requestId=uuid.uuid4(),sourceText='Texto original do roteiro.'),{'id':'u','companyId':'c'})
 assert result['projectId']!='original' and not result.get('budgetApproval') and not result.get('storyboardApproval')
 query,update=s.db.projects.update_one.call_args.args
 assert query['_id'].startswith('film-workspace:') and list(update)==['$setOnInsert'];s.run.assert_not_awaited()


@pytest.mark.asyncio
async def test_sequence_worker_order_silent_audio_and_no_image_calls(tmp_path,monkeypatch):
 from services import runway_sequence_worker as w
 calls=[]
 async def op(key,submit,kind):calls.append((key,kind));return tmp_path/(key+'.mp4')
 monkeypatch.setattr(w.runway_narration,'media_tools',lambda:('ffmpeg','ffprobe'))
 media=AsyncMock();monkeypatch.setattr(w.runway_narration,'run_media',media)
 clips,srt,duration=await w.sequence_clips('id',board(),tmp_path,op,AsyncMock())
 assert calls==[('video_0','video'),('video_1','video')] and duration==15 and not srt
 assert [p.name for p in clips]==['film_id_scene_0.mp4','film_id_scene_1.mp4']
 assert all('anullsrc=channel_layout=stereo:sample_rate=44100' in c.args[0] for c in media.await_args_list)


@pytest.mark.asyncio
async def test_full_sequence_uses_claimed_tasks_and_one_ordered_final_workspace_only(tmp_path,monkeypatch):
 from services import film_worker as w
 f=film();q=quote(f);f.update(status='generating',runId='run',budgetApproval={'token':'approved','quoteId':q['id']})
 updates=[];paid=[];commands=[]
 async def update(query,change,**kw):
  updates.append((query,change))
  for key,value in change['$set'].items():
   if key.startswith('operations.'):f['operations'][key.split('.')[1]]=copy.deepcopy(value)
   else:f[key]=value
  return SimpleNamespace(matched_count=1)
 db=SimpleNamespace(educational_films=SimpleNamespace(find_one=AsyncMock(return_value=f),update_one=update),projects=SimpleNamespace(update_one=AsyncMock()))
 async def submit(method,path,payload):paid.append((path,payload));return {'id':str(uuid.uuid4())}
 async def download(url,path,kind):path.write_bytes(b'existing provider result')
 async def media(command):commands.append(command);__import__('pathlib').Path(command[-1]).write_bytes(b'composed test file')
 monkeypatch.setattr(w.runway_ai,'request',submit);monkeypatch.setattr(w.runway_ai,'get_task',AsyncMock(return_value={'status':'SUCCEEDED','output':['https://provider.test/file.mp4']}));monkeypatch.setattr(w.runway_ai,'download',download)
 monkeypatch.setattr(w,'store_asset_async',AsyncMock(return_value=True));monkeypatch.setattr(w.runway_narration,'media_tools',lambda:('ffmpeg','ffprobe'));monkeypatch.setattr(w.runway_narration,'run_media',media)
 await w.run(f['id'],'run',db,tmp_path)
 assert [p[0] for p in paid]==['text_to_video','text_to_video']
 assert f['status']=='completed' and f['duration']==15 and f['videoUrl'].endswith('.mp4')
 listing=(tmp_path/'independent/assets/film_script_concat.txt').read_text()
 assert listing=="file 'film_script_scene_0.mp4'\nfile 'film_script_scene_1.mp4'\n"
 query,change=db.projects.update_one.call_args.args
 assert query['id']=='independent' and query['id']!='original' and query['course.slides.0.elements']==[]
 assert len(change['$set']['course.slides.0.elements'])==1
 assert any('-safe' in command and 'concat' in command for command in commands)
