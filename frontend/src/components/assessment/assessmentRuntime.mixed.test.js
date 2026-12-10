import {assessmentRuntime} from './assessmentRuntime';
const media={kind:'image',url:'https://example.com/support.png',name:'Apoio'};
const questions=[
 {id:'s',title:'Escolha',type:'single_choice',options:[{id:'a',text:'Verificar',isCorrect:true},{id:'b',text:'Ignorar'}]},
 {id:'m',title:'Múltipla',type:'multiple_choice',options:[{id:'a',text:'Verificar',isCorrect:true},{id:'b',text:'Registrar',isCorrect:true},{id:'c',text:'Ignorar'}]},
 {id:'o',title:'Ordene',type:'ordering',items:[{id:'a',text:'Preparar'},{id:'b',text:'Executar'},{id:'c',text:'Conferir'}],correctOrder:['a','b','c']},
 {id:'c',title:'Classifique',type:'categorization',targets:[{id:'t1',label:'Antes'},{id:'t2',label:'Depois'}],items:[{id:'a',text:'Preparar',correctTarget:'t1'},{id:'b',text:'Registrar',correctTarget:'t2'}]},
].map(q=>({...q,points:1,media,prompt:'Questão baseada na fonte.'}));
const click=text=>{const b=[...document.querySelectorAll('button')].find(b=>b.textContent===text);expect(b).toBeDefined();expect(b.disabled).toBe(false);b.click();};
const confirm=()=>click('✓ Confirmar resposta');
afterEach(()=>{document.body.replaceChildren();jest.restoreAllMocks();});
test.each([true,false])('mixed assessment keeps support images and grades all answer types (all correct: %s)',all=>{
 document.body.innerHTML='<script id="assessment-data" type="application/json"></script><main id="app"></main>';
 document.getElementById('assessment-data').textContent=JSON.stringify({title:'Mista',allowSkip:false,questions});
 const send=jest.spyOn(window.parent,'postMessage');assessmentRuntime();
 expect(document.querySelector('.stage img')).not.toBeNull();click('A. Verificar');confirm();
 expect(document.querySelector('.tag').textContent).toBe('Múltipla seleção');
 click('A. Verificar');if(all)click('B. Registrar');confirm();
 expect(document.querySelector('.tag').textContent).toBe('Ordenar etapas');
 const up=text=>{const row=[...document.querySelectorAll('.order')].find(r=>r.textContent.includes(text));[...row.querySelectorAll('button')].find(b=>b.textContent==='↑').click();};
 up('Preparar');up('Preparar');up('Executar');confirm();
 expect(document.querySelector('.assessment-support img')).not.toBeNull();
 click('Preparar');click('Antes');click('Registrar');click('Depois');confirm();
 expect(document.querySelector('.score').textContent).toBe(all?'100%':'75%');
 const report=send.mock.calls.find(([data])=>data.type==='scormify-assessment-gamification')[0];
 expect(report.totalQuestions).toBe(4);expect(report.correctAnswers).toBe(all?4:3);
});
