import base64,copy,io
from PIL import Image
from services.educational_film import normalized_board,revision,media_keys
from services.film_worker import operation_signature
from services.film_video_input import animation_prompt,video_image_input
from test_educational_films import board


def test_default_fields_do_not_invalidate_legacy_revisions_or_signatures():
    b=board();before=copy.deepcopy(b)
    assert normalized_board(b)==before
    assert 'animationPrompt' not in b['scenes'][0] and 'videoCropBottom' not in b['scenes'][0]
    assert animation_prompt(b,b['scenes'][0]).startswith('2d cartoon animation.')


def test_video_only_review_preserves_all_sixteen_ready_assets():
    b=board();b['characters'].append(copy.deepcopy(b['characters'][0]));b['scenes']=[copy.deepcopy(b['scenes'][0]) for _ in range(6)]
    remaining={'video_4','frame_5','voice_5','video_5','music'}
    ready={k:operation_signature(b,k) for k in media_keys(b) if k not in remaining}
    assert len(ready)==16
    edited=copy.deepcopy(b);edited['scenes'][4].update(animationPrompt='The person gently lowers their hands and nods. Locked camera.',videoCropBottom=28)
    edited=normalized_board(edited)
    assert all(operation_signature(edited,k)==sig for k,sig in ready.items())
    assert operation_signature(edited,'video_4')!=operation_signature(b,'video_4')
    assert revision(edited)!=revision(b)


def test_explicit_crop_is_proportional_and_never_overwrites_source(tmp_path):
    path=tmp_path/'source.png';im=Image.new('RGB',(1280,720),'blue');im.paste('gray',(0,520,1280,720));im.save(path)
    before=path.read_bytes();data=video_image_input(path,{'videoCropBottom':28})
    result=Image.open(io.BytesIO(base64.b64decode(data.split(',')[1])))
    assert result.size==(1280,720) and result.getpixel((640,700))[2]>240
    assert path.read_bytes()==before
