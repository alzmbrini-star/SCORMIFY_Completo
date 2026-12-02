"""Bounded image evidence for approved PPT assessment generation only."""
import asyncio
import base64
import io
import re
from routes import deps

async def image_data(url,project_id):
    from PIL import Image
    from services.asset_store import restore_asset_to_path
    prefix='/api/projects/'+project_id+'/assets/'
    if not url.startswith(prefix) or not re.fullmatch(r'[A-Za-z0-9_.-]+',url[len(prefix):]) or '..' in url[len(prefix):]:
        raise ValueError('Imagem não pertence ao projeto.')
    path=deps.PROJECTS_DIR/project_id/'assets'/url[len(prefix):]
    if not path.is_file() and not await restore_asset_to_path(deps.db,project_id,path.name,path):raise ValueError('Imagem não disponível.')
    def shrink():
        if path.stat().st_size>20*1024*1024:raise ValueError('Imagem excede o limite seguro.')
        with Image.open(path) as image:
            if image.width*image.height>24_000_000:raise ValueError('Imagem excede o limite seguro de pixels.')
            image.thumbnail((768,768));output=io.BytesIO();image.convert('RGB').save(output,'JPEG',quality=80)
        return 'data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode()
    return await asyncio.to_thread(shrink)
