"""Explicit video-only input adjustments; original images are never overwritten."""
import base64
import io
from PIL import Image,ImageOps


def animation_prompt(board,scene):
    # Existing films keep their exact default request unless explicitly edited.
    return scene.get('animationPrompt') or (f"{board['style']} cartoon animation. "+scene['visual']+'. Natural character movements, consistent faces and clothes, stable camera. No text.')[:1000]


def video_image_input(path,scene):
    percent=scene.get('videoCropBottom',0)
    if type(percent) is not int or not 0<=percent<=50:raise ValueError('Recorte inferior inválido.')
    out=io.BytesIO()
    with Image.open(path) as image:
        image=image.convert('RGB')
        if percent:
            # Remove only the explicitly reviewed lower band; fill 16:9 by a
            # proportional centre crop, not by stretching the remaining image.
            image=image.crop((0,0,image.width,max(1,round(image.height*(1-percent/100)))))
            image=ImageOps.fit(image,(1280,720),method=Image.Resampling.LANCZOS)
        image.save(out,'JPEG',quality=88)
    return 'data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode()
