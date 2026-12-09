import asyncio,copy,json
import pytest
from services.html_exporter import generate_standalone_html
from services.lesson_block_motion import changed
from services.streaming_html import JsonArraySpool

@pytest.mark.parametrize('native',[False,True])
def test_thirteen_slide_stream_never_iterates_spool_and_retains_blocks_activities(tmp_path,monkeypatch,native):
    from services.astryx_agent import build_elements
    from services.didactic_highlights import changed_element
    s={'id':'s0','type':'content','title':'IA Vibe Coding','content':'<h2>Objetivo</h2><p>Defina o contexto.</p><p>Teste com cuidado.</p>'}
    element=changed_element(build_elements(s,{})[0],entrance='up')
    element['animations']=[{'effect':'fade','duration':.5}]
    s['elements']=[element];s['elements'][0]=changed(s,element,duration=1.2,stagger=.3)
    if native:s['elements'].append({'id':'text','type':'text','content':'Uma linha\nOutra linha','lessonBlockMotion':{'version':1,'mode':'native-lines','direction':'left','duration':1.2,'stagger':.3}})
    other=[{'id':f's{i}','title':f'Slide {i+1}','elements':[{'id':f'e{i}','type':'text','content':f'Original {i}','timelineMotion':{'version':1,'entrance':'right','duration':.5}}]} for i in range(1,13)]
    other[5]['elements']=[{'id':'quiz','type':'quiz','quizConfig':{'questions':[{'id':'q','prompt':'Pergunta original','options':['A','B'],'correctAnswer':1}]}}]
    other[10]['elements']=[{'id':'scenario','type':'html','htmlContent':'<p>Cenário</p><button>Decidir</button>','scenarioData':{'original':True}}]
    p={'id':'p','enableVlibras':False,'course':{'slides':[s,*other]}};before=copy.deepcopy(p)
    def forbidden_iteration(self):raise AssertionError('Never iterate or materialize a disk spool')
    monkeypatch.setattr(JsonArraySpool,'__iter__',forbidden_iteration,raising=False)
    target=tmp_path/'stream.html'
    asyncio.run(generate_standalone_html(p,str(tmp_path),output_path=str(target)))
    document=target.read_text(encoding='utf-8');data=json.JSONDecoder().raw_decode(document.split('var courseData = ',1)[1])[0]
    assert p==before and len(data['slides'])==13
    exported=data['slides'][0]['elements'][0]
    assert exported['lessonBlockMotion']['duration']==1.2 and exported['lessonBlockMotion']['stagger']==.3
    assert exported['animations']==element['animations']
    for i in range(1,13):
        assert data['slides'][i]['id']==p['course']['slides'][i]['id']
        for key in ('content','timelineMotion','quizConfig','scenarioData'):
            assert data['slides'][i]['elements'][0].get(key)==p['course']['slides'][i]['elements'][0].get(key)
    assert ('id="scormify-native-block-runtime"' in document)==native
    assert 'scormify-lesson-block-motion-v1' in exported['htmlContent']

def test_tutor_explains_recovery_without_media_or_course_mutation():
    from services.creator_guide import GUIDE
    text=' '.join(next(t for t in GUIDE if t['id']=='export')['steps'])
    for phrase in ('inventário mínimo','JsonArraySpool','Recuperar HTML','não altera o curso','não usa IA'):
        assert phrase in text
