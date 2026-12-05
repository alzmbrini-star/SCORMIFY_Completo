import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import FilmStudioDialog from './FilmStudioDialog';
jest.mock('./ui/button',()=>({Button:({variant,size,...p})=><button {...p}/>}));
jest.mock('./ui/dialog',()=>({Dialog:({open,children})=>open?<div>{children}</div>:null,DialogContent:props=><div {...props}/>,DialogHeader:props=><header {...props}/>,DialogTitle:props=><h2 {...props}/>,DialogDescription:props=><p {...props}/>}));
jest.mock('../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../utils/apiUrl',()=>({getApiUrl:()=>''}));
let host,root,current;
function draft(){return {id:'film',projectId:'independent',revision:'rev1',status:'draft',operations:{},board:{title:'História de teste',topic:'Conteúdo didático suficientemente detalhado para o teste.',style:'2d',model:'gen4_turbo',
 characters:[{name:'Ana',description:'Mulher adulta de roupa azul.',voiceId:''}],narratorVoice:'voice',allowOtherVoices:false,music:true,musicPrompt:'Música original suave',musicVolume:15,
 scenes:[0,1,2].map(i=>({title:'Cena '+i,visual:'Ana conversa com a equipe em uma mesa.',narration:'Vamos colaborar.',speaker:'narrator',duration:10}))}};}
function priced(){return{id:'quote1',duration:30,ratesVersion:'2026-11-18-v1',estimatedUsd:2,suggestedCeilingUsd:2.4,items:[{label:'Vídeos',quantity:30,unit:'segundos',usd:1.5}],disclaimer:'Estimativa sem impostos.'};}
beforeEach(()=>{
 global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.appendChild(host);root=createRoot(host);current=draft();
 if(!global.crypto)global.crypto={};
 Object.defineProperty(global.crypto,'randomUUID',{configurable:true,value:()=> '00000000-0000-4000-8000-000000000001'});
 global.fetch=jest.fn(async(path,options={})=>{
  const body=options.body?JSON.parse(options.body):{};
  if(!path.startsWith('/api/'))throw new Error('API prefix missing');
  if(path==='/api/films/config')return{ok:true,json:async()=>({runway:true,narration:true,mediaTools:true})};
  if(path==='/api/films/exchange-rate')return{ok:true,json:async()=>({available:true,rate:5.8102,asOfDate:'2026-11-18',stale:false})};
  if(path==='/api/films' || path.startsWith('/api/films?'))return{ok:true,json:async()=>({films:[{id:'film',board:{title:'História de teste'},status:'draft'}]})};
  if(path.includes('/approve-storyboard'))current={...current,status:'storyboard_approved',storyboardApproval:current.revision,quote:priced()};
  if(path.includes('/approve-budget'))current={...current,status:'budget_approved',budgetApproval:{quoteId:body.quoteId}};
  if(path.includes('/generate'))current={...current,status:'generating'};
  return{ok:true,json:async()=>JSON.parse(JSON.stringify(current))};
 });
});
afterEach(()=>{act(()=>root.unmount());host.remove();jest.restoreAllMocks();});
async function openFilm(){await act(async()=>root.render(<FilmStudioDialog open onOpenChange={()=>{}}/>));await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.includes('História de teste')).click());}

test('video-only correction controls are explicit and opening them does not submit or alter the board',async()=>{
 const before=JSON.stringify(current);
 await openFilm();await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Modo avançado').click());
 expect(host.querySelector('[aria-label="Animação da cena 1"]').value).toBe('');
 expect(host.querySelector('[aria-label="Recorte inferior do vídeo da cena 1"]').value).toBe('0');
 expect(host.textContent).toContain('Não altera o arquivo original');
 expect(JSON.stringify(current)).toBe(before);
 expect(fetch.mock.calls.every(([,o])=>o.method==='GET')).toBe(true);
});

test('saved diagnosis remains visible after recovery preparation, without any paid request',async()=>{
 current={...draft(),status:'storyboard_approved',recoveryPlan:{revision:'rev1',readyCount:16,remainingKeys:['video_1'],notice:'Novo orçamento obrigatório'},operations:{video_1:{status:'failed',diagnostic:{status:'FAILED',reason:'INTERNAL.BAD_OUTPUT.CODE01',checkedAt:'2026-12-05T12:00:00Z'}}}};
 await openFilm();expect(host.textContent).toContain('INTERNAL.BAD_OUTPUT.CODE01');expect(host.textContent).toContain('16 mídias prontas');
 expect(fetch.mock.calls.every(([,o])=>o.method==='GET')).toBe(true);
 expect(host.querySelector('[data-testid="film-generate"]').disabled).toBe(true);
});
test('failure diagnosis and preparation cannot generate media or approve budget',async()=>{
 current={...draft(),status:'failed',operations:{video_1:{status:'failed',taskId:'existing-task',diagnostic:{status:'FAILED',code:'INTERNAL.BAD_OUTPUT',reason:'Código retornado: INTERNAL.BAD_OUTPUT',checkedAt:'2026-12-05T12:00:00Z'}}}};
 await openFilm();expect(host.textContent).toContain('Vídeo da cena 2');
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Consultar motivo da falha — sem gerar').click());
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Preparar recuperação e novo orçamento — sem gerar').click());
 expect(fetch.mock.calls.some(([p])=>p.endsWith('/diagnose-failure'))).toBe(true);
 expect(fetch.mock.calls.some(([p])=>p.endsWith('/prepare-recovery'))).toBe(true);
 expect(fetch.mock.calls.some(([p])=>/\/(generate|approve-budget|approve-storyboard)$/.test(p))).toBe(false);
 expect(host.querySelector('[data-testid="film-generate"]').disabled).toBe(true);
});
test('Storytelling prefill is editable and performs only reads, without approvals or creation',async()=>{
 const seed={title:'Empatia',audience:'Equipe',goal:'Praticar escuta ativa',context:'Alex e Dani aprendem a ouvir antes de julgar.'};
 await act(async()=>root.render(<FilmStudioDialog open onOpenChange={()=>{}} storytellingSeed={seed}/>));
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Preencher com contexto do Storytelling').click());
 expect(host.querySelector('[aria-label="Tema do filme guiado"]').value).toBe('Empatia');
 expect(host.querySelector('[aria-label="Roteiro do filme guiado"]').value).toBe(seed.context);
 expect(host.querySelector('[aria-label="Objetivo do filme"]').value).toBe(seed.goal);
 expect(fetch.mock.calls.every(([,o])=>o.method==='GET')).toBe(true);
 expect(host.textContent).toContain('não transfere aprovações');
});

test('reuse with existing film never mutates its board or approvals',async()=>{
 const original=JSON.stringify(current);
 await act(async()=>root.render(<FilmStudioDialog open onOpenChange={()=>{}} storytellingSeed={{title:'Empatia',context:'Uma história fictícia de escuta ativa.'}}/>));
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.includes('História de teste')).click());
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Preparar outro filme com o contexto').click());
 expect(JSON.stringify(current)).toBe(original);
 expect(fetch.mock.calls.every(([,o])=>o.method==='GET')).toBe(true);
 expect(host.querySelector('[data-testid="film-approve-storyboard"]')).toBeNull();
});

test('opening the studio only reads history/configuration and does not generate anything',async()=>{
 await act(async()=>root.render(<FilmStudioDialog open onOpenChange={()=>{}} sourceProjectId="original"/>));
 expect(host.textContent).toContain('projeto separado');
 expect(fetch.mock.calls.every(([,options])=>options.method==='GET')).toBe(true);
 expect(fetch.mock.calls.map(([url])=>url)).toEqual(['/api/films/config','/api/films?sourceProjectId=original']);
 expect(host.querySelector('[data-testid="film-create-draft"]').disabled).toBe(true);
});
test('two explicit approvals are required before the media button is enabled',async()=>{
 await openFilm();const generate=()=>host.querySelector('[data-testid="film-generate"]');expect(generate().disabled).toBe(true);
 expect(host.querySelector('[data-testid="film-approve-storyboard"]').disabled).toBe(true);
 act(()=>host.querySelector('[aria-label="Confirmar revisão do storyboard"]').click());
 await act(async()=>host.querySelector('[data-testid="film-approve-storyboard"]').click());
 expect(generate().disabled).toBe(true);expect(host.textContent).toContain('Estimativa restante');
 expect(host.querySelector('[data-testid="film-approve-budget"]').disabled).toBe(true);
 act(()=>host.querySelector('[aria-label="Confirmar orçamento do filme"]').click());
 await act(async()=>host.querySelector('[data-testid="film-approve-budget"]').click());
 expect(generate().disabled).toBe(false);
 expect(fetch.mock.calls.some(([url])=>url.endsWith('/generate'))).toBe(false);
 await act(async()=>generate().click());expect(fetch.mock.calls.filter(([url])=>url.endsWith('/generate'))).toHaveLength(1);
 expect(host.textContent).toContain('Produzindo mídias');
});
test('a local storyboard edit disables approvals and production immediately',async()=>{
 await openFilm();const select=host.querySelector('[aria-label="Estilo do filme"]');
 act(()=>{select.value='3d';select.dispatchEvent(new Event('change',{bubbles:true}));});
 expect(host.querySelector('[data-testid="film-generate"]').disabled).toBe(true);
 expect(host.querySelector('[aria-label="Confirmar revisão do storyboard"]').disabled).toBe(true);
 expect(host.textContent).toContain('Alterações locais ainda não salvas');
 expect(fetch.mock.calls.some(([url])=>/approve|generate/.test(url))).toBe(false);
});
test('alternative voice catalog notice does not change or save the storyboard',async()=>{
 await openFilm();const original=fetch.getMockImplementation();
 fetch.mockImplementation(async(url,options)=>url==='/api/runway/voices'?{ok:true,json:async()=>({voices:[{id:'br1',name:'Voz brasileira',brazilian:true}],fallback:true,notice:'Vozes carregadas pela consulta alternativa da ElevenLabs.'})}:original(url,options));
 const prior=JSON.stringify(current);
 await act(async()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.includes('Carregar vozes ElevenLabs')).click());
 expect(host.textContent).toContain('consulta alternativa');
 expect(host.textContent).toContain('1 vozes carregadas');
 expect(JSON.stringify(current)).toBe(prior);
 expect(host.querySelector('[aria-label="ID da voz do narrador"]').value).toBe('voice');
 expect(fetch.mock.calls.some(([,o])=>o.method!=='GET')).toBe(false);
 expect(host.querySelector('[data-testid="film-generate"]').disabled).toBe(true);
});
function field(label,value){act(()=>{const el=host.querySelector('[aria-label="'+label+'"]');Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set.call(el,value);el.dispatchEvent(new Event('input',{bubbles:true}));});}
async function upload(file){await act(async()=>{const el=host.querySelector('[aria-label="Documento do filme"]');Object.defineProperty(el,'files',{configurable:true,value:[file]});el.dispatchEvent(new Event('change',{bubbles:true}));});}
function guidedMock(){
 const original=fetch.getMockImplementation();
 fetch.mockImplementation(async(url,options={})=>{
  if(url==='/api/films/extract-document')return{ok:true,json:async()=>({text:'[Página 1] Conteúdo completo sobre trabalho em equipe.',units:1,warning:'Extração de texto, sem imagens originais.'})};
  if(url==='/api/films'&&options.method==='POST'){
   const data=JSON.parse(options.body);current={...draft(),sourceName:data.sourceName,sourceText:data.sourceText,sourceWarning:data.sourceWarning,board:{...draft().board,title:data.title,topic:data.topic,style:data.style,scenes:Array.from({length:data.scenes},(_,i)=>({title:'Cena '+i,visual:'',narration:'',speaker:'narrator',duration:10}))}};
   return{ok:true,json:async()=>current};
  }
  if(url.endsWith('/suggest-storyboard')){current={...current,board:{...current.board,scenes:current.board.scenes.map(s=>({...s,visual:'Ana e Bruno dividem tarefas na mesa.',narration:'Vamos combinar as tarefas.'}))},planningReview:{summary:'Uma história sobre colaboração.',coveredTopics:['Divisão de tarefas'],notCoveredTopics:['Avaliação de desempenho'],warnings:[],revision:current.revision}};return{ok:true,json:async()=>current};}
  return original(url,options);
 });
}
test('guided theme prepares text only and keeps advanced mode and both approval gates',async()=>{
 guidedMock();await act(async()=>root.render(<FilmStudioDialog open onOpenChange={()=>{}} sourceProjectId="original"/>));
 expect(host.querySelector('[data-testid="film-guided-prepare"]').disabled).toBe(true);
 field('Tema do filme guiado','Trabalho em Equipe');field('Objetivo do filme','Dividir tarefas e pedir ajuda');
 await act(async()=>host.querySelector('[data-testid="film-guided-prepare"]').click());
 expect(host.textContent).toContain('Ficou fora deste filme:');expect(host.textContent).toContain('Avaliação de desempenho');
 expect(fetch.mock.calls.filter(([u,o])=>u==='/api/films'&&o.method==='POST')).toHaveLength(1);
 const body=JSON.parse(fetch.mock.calls.find(([u,o])=>u==='/api/films'&&o.method==='POST')[1].body);
 expect(body).toMatchObject({scenes:6,style:'3d',sourceProjectId:'original'});
 expect(fetch.mock.calls.some(([u])=>u.endsWith('/generate')||u.includes('/approve-'))).toBe(false);
 const before=JSON.stringify(current);act(()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Modo avançado').click());
 expect(host.querySelector('fieldset[hidden]')).toBeNull();expect(JSON.stringify(current)).toBe(before);
 expect(host.querySelector('[data-testid="film-generate"]').disabled).toBe(true);
});
test('document extraction must be reviewed before the full source is sent for storyboard planning',async()=>{
 guidedMock();await act(async()=>root.render(<FilmStudioDialog open onOpenChange={()=>{}}/>));
 act(()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Por documento').click());
 await upload(new File(['pdf'],'Equipe.pdf',{type:'application/pdf'}));
 field('Objetivo do filme','Colaborar em equipe');
 expect(host.querySelector('[data-testid="film-guided-prepare"]').disabled).toBe(true);
 expect(fetch.mock.calls.some(([u])=>u.endsWith('/suggest-storyboard'))).toBe(false);
 act(()=>host.querySelector('[aria-label="Confirmar revisão do documento"]').click());
 await act(async()=>host.querySelector('[data-testid="film-guided-prepare"]').click());
 const body=JSON.parse(fetch.mock.calls.find(([u,o])=>u==='/api/films'&&o.method==='POST')[1].body);
 expect(body.sourceText).toBe('[Página 1] Conteúdo completo sobre trabalho em equipe.');
 expect(body.sourceName).toBe('Equipe.pdf');expect(fetch.mock.calls.some(([u])=>u.endsWith('/generate'))).toBe(false);
});
test('legacy and oversize uploads are refused without a network or paid call',async()=>{
 await act(async()=>root.render(<FilmStudioDialog open onOpenChange={()=>{}}/>));
 act(()=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Por documento').click());
 const count=fetch.mock.calls.length;
 await upload({name:'antigo.ppt',size:20});
 expect(host.textContent).toContain('PPT/DOC antigos');
 await upload({name:'grande.pdf',size:21*1024*1024});
 expect(host.textContent).toContain('limite é 20 MB');expect(fetch.mock.calls.length).toBe(count);
});

test('five-minute guided film sends the full script and six-character cast without approving media',async()=>{
 guidedMock();await act(async()=>root.render(<FilmStudioDialog open onOpenChange={()=>{}}/>));
 field('Tema do filme guiado','NR-01: Ambientes saudáveis');field('Objetivo do filme','Identificar e prevenir riscos no trabalho');
 const script='João, Ana, Carlos e Mariana recebem apoio da gestora e da psicóloga. '+('Texto completo da cena. '.repeat(250))+'FIM DO ROTEIRO';
 field('Roteiro do filme guiado',script);
 act(()=>{for(const [label,value] of [['Duração do filme guiado','300'],['Quantidade de personagens do filme','6']]){const el=host.querySelector('[aria-label="'+label+'"]');el.value=value;el.dispatchEvent(new Event('change',{bubbles:true}));}});
 await act(async()=>host.querySelector('[data-testid="film-guided-prepare"]').click());
 const body=JSON.parse(fetch.mock.calls.find(([u,o])=>u==='/api/films'&&o.method==='POST')[1].body);
 expect(body).toMatchObject({scenes:30,characterCount:6,style:'3d'});
 expect(body.topic).toContain(script);expect(body.topic).toContain('300 segundos');
 expect(fetch.mock.calls.some(([u])=>u.endsWith('/generate')||u.includes('/approve-'))).toBe(false);
 expect(host.querySelector('[data-testid="film-generate"]').disabled).toBe(true);
});

test('completed film can create an editable revision without editing or approving the original',async()=>{
 current={...draft(),status:'completed',videoUrl:'/old.mp4',subtitlesUrl:'/old.srt',storyboardApproval:'rev1',budgetApproval:{quoteId:'old'}};
 const original=JSON.stringify(current),baseFetch=fetch.getMockImplementation();
 const copied={...draft(),id:'copy',projectId:'copy-project',revision:'copy-rev',revisionOfFilmId:'film',revisionOfTitle:'História de teste',reusedMediaCount:11,reuseNotice:'11 mídias prontas compatíveis copiadas.',storyboardApproval:null,budgetApproval:null};
 fetch.mockImplementation(async(url,options={})=>url.endsWith('/revision-copy')?{ok:true,json:async()=>copied}:baseFetch(url,options));
 await openFilm();expect(host.querySelector('[data-testid="film-create-revision-copy"]').disabled).toBe(false);
 expect(host.querySelector('[aria-label="Título da cena em revisão"]').matches(':disabled')).toBe(true);
 await act(async()=>host.querySelector('[data-testid="film-create-revision-copy"]').click());
 expect(JSON.stringify(current)).toBe(original);
 expect(host.textContent).toContain('O original permanece intacto');
 expect(host.textContent).toContain('11 mídias reaproveitadas');
 expect(host.querySelector('[aria-label="Título da cena em revisão"]').matches(':disabled')).toBe(false);
 expect(host.querySelector('[data-testid="film-generate"]').disabled).toBe(true);
 expect(host.querySelector('[data-testid="film-approve-storyboard"]').disabled).toBe(true);
 expect(fetch.mock.calls.filter(([u,o])=>o.method==='POST').map(([u])=>u)).toEqual(['/api/films/film/revision-copy']);
});

test('revision copy is disabled for local changes and active or uncertain production',async()=>{
 await openFilm();field('Título da cena em revisão','Título local ainda não salvo');
 expect(host.querySelector('[data-testid="film-create-revision-copy"]').disabled).toBe(true);
 expect(host.textContent).toContain('Salve as alterações antes de copiar');
 expect(fetch.mock.calls.some(([u])=>u.endsWith('/revision-copy'))).toBe(false);
});

test('failed copy retries the same request identity without generating media',async()=>{
 await openFilm();const baseFetch=fetch.getMockImplementation();let attempts=0;
 fetch.mockImplementation(async(url,options={})=>url.endsWith('/revision-copy')?{ok:++attempts>1,json:async()=>attempts===1?{detail:'Cópia não confirmada; tente novamente.'}:{...draft(),id:'copy',revisionOfFilmId:'film'}}:baseFetch(url,options));
 await act(async()=>host.querySelector('[data-testid="film-create-revision-copy"]').click());
 expect(host.textContent).toContain('Cópia não confirmada');
 await act(async()=>host.querySelector('[data-testid="film-create-revision-copy"]').click());
 const calls=fetch.mock.calls.filter(([u])=>u.endsWith('/revision-copy'));
 expect(JSON.parse(calls[0][1].body).requestId).toBe(JSON.parse(calls[1][1].body).requestId);
 expect(fetch.mock.calls.some(([u])=>u.endsWith('/generate')||u.includes('/approve-'))).toBe(false);
});

test.each(['planning','generating','unknown'])('revision copy stays disabled while status is %s',async status=>{
 current={...draft(),status};await openFilm();
 expect(host.querySelector('[data-testid="film-create-revision-copy"]').disabled).toBe(true);
 expect(fetch.mock.calls.some(([u])=>u.endsWith('/revision-copy'))).toBe(false);
});

test('zero-cost reuse still requires explicit new budget approval and displays zero ceiling',async()=>{
 const baseFetch=fetch.getMockImplementation();
 fetch.mockImplementation(async(url,options={})=>{
  const response=await baseFetch(url,options);
  if(url.endsWith('/approve-storyboard')){current.quote={...priced(),estimatedUsd:0,suggestedCeilingUsd:0};return{ok:true,json:async()=>current};}
  return response;
 });
 await openFilm();act(()=>host.querySelector('[aria-label="Confirmar revisão do storyboard"]').click());
 await act(async()=>host.querySelector('[data-testid="film-approve-storyboard"]').click());
 expect(host.querySelector('[aria-label="Limite do orçamento do filme"]').value).toBe('0.00');
 expect(host.querySelector('[data-testid="film-approve-budget"]').disabled).toBe(true);
 expect(host.querySelector('[data-testid="film-generate"]').disabled).toBe(true);
 expect(fetch.mock.calls.some(([u])=>u.endsWith('/approve-budget')||u.endsWith('/generate'))).toBe(false);
});
