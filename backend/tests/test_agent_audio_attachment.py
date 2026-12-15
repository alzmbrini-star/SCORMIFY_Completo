import base64,copy,hashlib
import pytest
from services.agent_audio_attachment import prepare,attached

def fixture():
    text='Roteiro completo salvo';url='/api/audio/narration_p_0.mp3';data=b'ID3'+b'a'*4000
    project={'id':'p','narrationPlanVersion':1,'course':{'slides':[{'id':'s','title':'Lição','narrationScript':text,'audio':[],
              'elements':[{'type':'image','src':'original.png'}],'duration':5}]},
              'narrationPending':[{'status':'completed','slideId':'s','slideTitle':'Lição','text':text,'scriptHash':hashlib.sha256(text.encode()).hexdigest(),'audioUrl':url}]}
    records=[{'filename':'narration_p_0.mp3','project_id':'p','type':'narration','file_size':len(data),'audio_data':base64.b64encode(data).decode()}]
    return project,records

def test_prepare_is_read_only_and_idempotent_and_only_restores_audio_field():
    p,records=fixture();before=copy.deepcopy(p);review,updates=prepare(p,records)
    assert p==before and review['missing']==1 and review['generated'] is False
    assert set(updates)=={'course.slides.0.audio'}
    p['course']['slides'][0]['audio']=updates['course.slides.0.audio']
    assert attached(p['course']['slides'][0],p['narrationPending'][0]['audioUrl'])
    again,changes=prepare(p,records);assert again['missing']==0 and changes=={}
    assert p['course']['slides'][0]['duration']==5
    p['course']['slides'][0]['audio'][0]['volume']=.2
    assert prepare(p,records)[1]=={}

@pytest.mark.parametrize('fault',['file','owner','bytes','text','target','ambiguous','other_audio'])
def test_unproven_recovery_is_blocked_without_generating(fault):
    p,r=fixture()
    if fault=='file':r=[]
    if fault=='owner':r[0]['project_id']='other'
    if fault=='bytes':r[0]['audio_data']=''
    if fault=='text':p['course']['slides'][0]['narrationScript']='Changed'
    if fault=='target':p['course']['slides']=[]
    if fault=='ambiguous':p['course']['slides'].append(copy.deepcopy(p['course']['slides'][0]))
    if fault=='other_audio':p['course']['slides'][0]['audio']=[{'id':'manual','type':'narration','src':'manual.mp3'}]
    with pytest.raises(ValueError):prepare(p,r)

def test_reordered_slide_can_only_be_proven_by_identity_not_old_index():
    p,r=fixture();p['course']['slides'].insert(0,{'id':'protected','elements':[{'type':'quiz','questions':['same']} ]})
    review,updates=prepare(p,r);assert review['rows'][0]['slide']==2 and set(updates)=={'course.slides.1.audio'}
    old=review['id'];p['course']['slides'][0]['notes']='User changed'
    assert prepare(p,r)[0]['id']!=old
