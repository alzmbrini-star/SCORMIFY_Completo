"""Offline HTML/SCORM navigation fixtures; never contacts AI or saved projects."""
import base64,copy,json,sys
from pathlib import Path
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.html_exporter import generate_html_template
from services.scorm_exporter import export_scorm_package
from models import Project

def image(label,color):
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720"><rect width="1280" height="720" fill="{color}"/><rect x="8" y="8" width="1264" height="704" fill="none" stroke="#183b44" stroke-width="14"/><text x="60" y="130" font-size="60" font-family="Arial">{label}</text><text x="60" y="650" font-size="32">Teste local · sem conversão ou IA</text></svg>'
    return 'data:image/svg+xml;base64,'+base64.b64encode(svg.encode()).decode()

def build(destination):
    destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
    course={'metadata':{'title':'Navegação ampliada · teste'},'slides':[
      {'id':'image-a','title':'Imagem A','order':0,'width':1280,'height':720,'backgroundImage':image('Imagem A','#cae8df'),'elements':[]},
      {'id':'image-b','title':'Imagem B','order':1,'width':1280,'height':720,'backgroundImage':image('Imagem B','#b5d7f3'),'elements':[]},
      {'id':'activity','title':'Atividade preservada','order':2,'width':1280,'height':720,'backgroundImage':image('Fundo da atividade · não pular perguntas','#e9e1f2'),'elements':[{'id':'quiz','type':'quiz','x':40,'y':80,'width':1200,'height':580,'quizConfig':{'title':'Atividade preservada','questionIds':['q1'],'passingScore':70}}]},
      {'id':'image-c','title':'Imagem C','order':3,'width':1280,'height':720,'backgroundImage':image('Imagem C · último slide','#efcf9c'),'elements':[]}
    ]}
    questions=[{'id':'q1','text':'A atividade continua disponível?','alternatives':[{'id':'yes','text':'Sim','isCorrect':True},{'id':'no','text':'Não','isCorrect':False}],'explanation':'A ampliação não responde nem pula esta atividade.'}]
    project={'id':'enlarged-nav-offline','name':'Navegação ampliada · teste','enableVlibras':False,'course':course}
    before=copy.deepcopy(project);html_course=copy.deepcopy(course);html_course['questions']=questions
    (destination/'traditional.html').write_text(generate_html_template(project['name'],html_course,1280,720,False),encoding='utf-8')
    archive=export_scorm_package(Project(**project),str(destination/'scorm'),str(destination),questions=questions)
    target=destination/'scorm-open';target.mkdir(exist_ok=True)
    with ZipFile(archive) as z:
        for name in z.namelist():
            if not (target/name).resolve().is_relative_to(target.resolve()):raise ValueError('Unsafe fixture path')
        z.extractall(target)
    assert project==before
    print(json.dumps({'directory':str(destination),'sourcePreserved':True,'slides':4}))

if __name__=='__main__':build(sys.argv[1])
