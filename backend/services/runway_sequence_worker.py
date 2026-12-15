"""Compose ordered script scenes using the film worker's claimed operations."""
from services import runway_ai, runway_narration


async def sequence_clips(film_id, board, folder, operation, write):
    clips, subtitles, cursor = [], [], 0
    ffmpeg,_ = runway_narration.media_tools()
    for i,scene in enumerate(board['scenes']):
        await write({'progress':f'Cena {i+1} de {len(board["scenes"])}'})
        audio,spoken = None,0
        if board.get('narrationEnabled'):
            audio = await operation(f'voice_{i}', lambda s=scene:runway_narration.speech({
                'text':s['narration'],'voiceId':board['narratorVoice'],'allowOtherVoices':board['allowOtherVoices']}), 'voice')
            spoken = await runway_narration.duration(audio)
            if spoken+.15>scene['duration']:
                from services.film_worker import KnownFailure
                raise KnownFailure(f'Cena {i+1}: a fala excede a duração. Áudio preservado; reduza a fala e aprove novamente antes de solicitar o vídeo.')
        endpoint,payload=runway_ai.build_payload({'model':'gen4.5','duration':scene['duration'],
            'aspectRatio':'16:9','prompt':scene['visual']})
        video=await operation(f'video_{i}',lambda e=endpoint,p=payload:runway_ai.request('POST',e,p),'video')
        clip=folder/f'film_{film_id}_scene_{i}.mp4'
        audio_input=['-i',str(audio)] if audio else ['-f','lavfi','-i','anullsrc=channel_layout=stereo:sample_rate=44100']
        await runway_narration.run_media([ffmpeg,'-y','-v','error','-i',str(video),*audio_input,
            '-map','0:v:0','-map','1:a:0','-vf','scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24',
            '-af','apad','-t',str(scene['duration']),'-c:v','libx264','-preset','veryfast','-crf','22','-pix_fmt','yuv420p',
            '-threads','1','-filter_threads','1','-c:a','aac','-ar','44100','-ac','2','-movflags','+faststart',str(clip)])
        clips.append(clip)
        if audio:
            def stamp(sec):
                ms=round(sec*1000);return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'
            subtitles.append(f'{i+1}\n{stamp(cursor)} --> {stamp(cursor+spoken)}\n{scene["narration"]}\n')
        cursor+=scene['duration']
    return clips,subtitles,cursor
