import asyncio,copy,subprocess,zipfile
from pathlib import Path
from models import Project
from services.html_exporter import generate_standalone_html,generate_html_template
from services.scorm_exporter import export_scorm_package

def fixture():
    questions=[{'id':f'q{i}','text':f'Pergunta {word} preservada','type':'multiple_choice','difficulty':'medium','explanation':'Explicação original',
                'alternatives':[{'id':f'yes{i}','text':'Sim','isCorrect':True},{'id':f'no{i}','text':'Não','isCorrect':False}]} for i,word in [(1,'um'),(2,'dois')]]
    cfg={'title':'Quiz preservado','questionIds':['q1','q2'],'shuffleQuestions':False,'shuffleAlternatives':False,'showFeedback':True,'fontSize':20,'maxAttempts':3,'passingScore':60}
    return {'id':'quiz-opening-qa','name':'Quiz sem capa','enableVlibras':False,'course':{'questions':questions,'slides':[
        {'id':'first','duration':600,'width':960,'height':540,'elements':[{'id':'quiz','type':'quiz','x':30,'y':30,'width':900,'height':480,'quizConfig':cfg}]},
        {'id':'reading','duration':600,'elements':[{'id':'text','type':'text','content':'Leitura preservada'}]},
        {'id':'later','duration':600,'width':960,'height':540,'elements':[{'id':'adaptive','type':'quiz','width':900,'height':480,'quizConfig':{**cfg,'adaptiveMode':True,'transparentBackground':True}}]}
    ]}}

def test_quiz_actual_html_streamed_legacy_and_scorm_open_without_cover(tmp_path):
    project=fixture();before=copy.deepcopy(project)
    legacy=generate_html_template('Quiz',project['course'],960,540,enable_vlibras=False)
    (tmp_path/'legacy.html').write_text(legacy,encoding='utf-8')
    asyncio.run(generate_standalone_html(project,str(tmp_path),questions=project['course']['questions'],output_path=str(tmp_path/'streamed.html')))
    archive=export_scorm_package(Project(**project),str(tmp_path/'storage'),str(tmp_path/'exports'))
    with zipfile.ZipFile(archive) as z:z.extractall(tmp_path/'scorm')
    for filename in ['legacy.html','streamed.html','scorm/scripts/player.js']:
        assert 'Iniciar Quiz' not in (tmp_path/filename).read_text(encoding='utf-8')
    script=Path(__file__).with_name('check_quiz_export_opening.cjs')
    result=subprocess.run(['node',str(script),str(tmp_path/'legacy.html'),str(tmp_path/'streamed.html'),str(tmp_path/'scorm/index.html')],capture_output=True,text=True,timeout=40)
    assert result.returncode==0,result.stdout+result.stderr
    assert project==before
