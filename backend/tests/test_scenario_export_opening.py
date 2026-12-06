import asyncio,copy,subprocess,zipfile
from pathlib import Path
from models import Project
from services.html_exporter import generate_standalone_html
from services.scorm_exporter import export_scorm_package
from services.scorm_single_page_exporter import export_single_page_scorm_package
from services.single_page_exporter import generate_single_page_html,_render_scenario_element_inner


def test_actual_exports_open_first_scene_dark_without_mutating_source(tmp_path):
    data={'title':'Cenário preservado','context':'Contexto original','start_node_id':'choice',
          'nodes':[{'id':'unused','title':'Não iniciar aqui','choices':[]},
                   {'id':'choice','title':'Decisão','narrative':'Situação preservada','choices':[
                       {'id':'c','text':'Escolha segura','feedback':'Feedback preservado','next_node_id':'end','is_optimal':True}]},
                   {'id':'end','title':'Conclusão','narrative':'Fim preservado','is_ending':True,'choices':[]}]}
    project={'id':'scenario-opening','name':'Cenário','enableVlibras':False,'course':{'slides':[
        {'id':'s','title':'Original','duration':60,'notes':'Notas preservadas','elements':[
            {'id':'activity','type':'scenario','width':960,'height':540,'scenarioData':data}]}]}}
    before=copy.deepcopy(project)
    standalone=asyncio.run(generate_standalone_html(project,str(tmp_path)))
    sp=generate_single_page_html(project,str(tmp_path),'')
    html=tmp_path/'course.html';html.write_text(standalone,encoding='utf-8')
    single=tmp_path/'single.html';single.write_text(sp,encoding='utf-8')
    package=export_scorm_package(Project(**project),str(tmp_path/'storage'),str(tmp_path/'exports'))
    unpack=tmp_path/'package'
    with zipfile.ZipFile(package) as z:z.extractall(unpack)
    (tmp_path/'sp_exports').mkdir()
    sp_package=export_single_page_scorm_package(project,str(tmp_path/'storage'),str(tmp_path/'sp_exports'))
    sp_unpack=tmp_path/'sp_package'
    with zipfile.ZipFile(sp_package) as z:z.extractall(sp_unpack)
    for output in (standalone,sp):assert 'Iniciar Cenário' not in output
    script=Path(__file__).with_name('check_scenario_exports.cjs')
    result=subprocess.run(['node',str(script),str(html),str(single),str(unpack/'index.html'),str(sp_unpack/'index.html')],capture_output=True,text=True,timeout=40)
    assert result.returncode==0,result.stdout+result.stderr
    assert project==before


def test_empty_scenario_keeps_manual_completion_not_autostart():
    output=_render_scenario_element_inner({'scenarioData':{'title':'Sem cenas','context':'Referência','nodes':[]}},0,0)
    assert 'data-autostart="false"' in output and 'Marcar como concluído' in output
