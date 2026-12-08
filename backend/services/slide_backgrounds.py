"""Validated slide backgrounds; one fenced write, never replace slide content."""
import re
from typing import Literal
from pydantic import BaseModel,Field,model_validator
from fastapi import HTTPException

class SlideBackgroundRequest(BaseModel):
    mode: Literal['solid','linear']='solid'
    colors: list[str]=Field(min_length=1,max_length=2)
    angle: int=Field(default=135,ge=0,le=360,strict=True)
    scope: Literal['selected','all']='selected'
    slideId: str
    expectedSlideIds: list[str]=Field(min_length=1,max_length=1000)
    confirmAll: bool=Field(default=False,strict=True)

    @model_validator(mode='after')
    def validate_colors(self):
        if len(self.colors)!=(2 if self.mode=='linear' else 1) or any(not re.fullmatch(r'#[0-9a-fA-F]{6}',c) for c in self.colors):
            raise ValueError('Informe cores hexadecimais válidas; o gradiente usa duas cores.')
        return self

    def css(self):
        return self.colors[0] if self.mode=='solid' else f'linear-gradient({self.angle}deg, {self.colors[0]} 0%, {self.colors[1]} 100%)'

async def apply_background(database,project,data,stamp):
    course=project.get('course') or {};slides=course.get('slides') or []
    if [s.get('id') for s in slides]!=data.expectedSlideIds:
        raise HTTPException(409,'A lista de slides mudou. Atualize o curso e revise o fundo novamente.')
    if data.slideId not in data.expectedSlideIds:raise HTTPException(404,'Slide não encontrado.')
    if data.scope=='all' and not data.confirmAll:raise HTTPException(400,'Confirme a aplicação em todos os slides.')
    indices=[i for i,s in enumerate(slides) if data.scope=='all' or s.get('id')==data.slideId]
    background=data.css()
    updates={f'course.slides.{i}.background':background for i in indices}
    updates['updatedAt']=stamp
    result=await database.projects.update_one({'id':project['id'],'course':course},{'$set':updates})
    if not result.matched_count:raise HTTPException(409,'O curso mudou durante a aplicação. Revise e tente novamente.')
    return {'background':background,'slideIds':[slides[i]['id'] for i in indices]}
