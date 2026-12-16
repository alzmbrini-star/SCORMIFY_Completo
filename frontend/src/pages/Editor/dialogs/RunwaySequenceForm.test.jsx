import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import RunwaySequenceForm from './RunwaySequenceForm';
jest.mock('../../../components/ui/button',()=>({Button:({size,variant,...p})=><button {...p}/>}));
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
let root,host,current;
const scenes=[{title:'Chegada',visual:'Uma colega chega ao escritório e cumprimenta a equipe.',narration:'Bom dia.',duration:5},{title:'Planejamento',visual:'A equipe organiza suas atividades em um painel.',narration:'Vamos planejar.',duration:10}];
const find=text=>[...host.querySelectorAll('button')].find(b=>b.textContent===text);
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);current=null;
 if(!global.crypto)global.crypto={};
 Object.defineProperty(global.crypto,'randomUUID',{configurable:true,value:()=> '00000000-0000-4000-8000-000000000001'});
 global.fetch=jest.fn(async(path,options={})=>{let result={};const body=typeof options.body==='string'?JSON.parse(options.body):null;
  if(path==='/api/films/config')result={runway:true,mediaTools:true,narration:true};
  else if(path.startsWith('/api/films?'))result={films:[]};
  else if(path==='/api/runway/script-preview')result={scenes,text:'Cena 1 — Chegada\nVisual: Uma colega chega.\nCena 2 — Planejamento',sourceName:'Roteiro.docx',warning:'Revise a extração.'};
  else if(path==='/api/runway/script-drafts')result=current={id:'new-film',status:'draft',revision:'r1',board:body.board};
  else if(path.includes('approve-storyboard'))result=current={...current,status:'storyboard_approved',quote:{id:'q',duration:15,ratesVersion:'test',estimatedUsd:1.8,suggestedCeilingUsd:2,items:[{label:'Vídeos',quantity:15,unit:'segundos',usd:1.8}],disclaimer:'Estimativa.'}};
  else if(path==='/api/films/exchange-rate')result={available:true,rate:5,asOfDate:'2026-12-15'};
  else if(path.includes('approve-budget'))result=current={...current,status:'budget_approved'};
  else if(path.endsWith('/generate'))result=current={...current,status:'generating'};
  else result=current;
  return{ok:true,json:async()=>result};});
});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();jest.restoreAllMocks()});
async function open(){await act(async()=>root.render(<RunwaySequenceForm projectId="original" onBusyChange={()=>{}}/>))}
async function upload(name='Roteiro.docx'){const field=host.querySelector('[aria-label="Roteiro DOCX Runway"]');Object.defineProperty(field,'files',{configurable:true,value:[new File(['test'],name)]});await act(async()=>field.dispatchEvent(new Event('change',{bubbles:true})))}
test('opening and invalid files cannot generate or save anything',async()=>{await open();expect(fetch.mock.calls.every(([,o])=>o.method==='GET')).toBe(true);await upload('bad.docm');expect(host.textContent).toContain('DOCM');expect(fetch.mock.calls.every(([,o])=>o.method==='GET')).toBe(true)});
test('DOCX yields editable reordered scenes and requires explicit save, storyboard, budget and generate',async()=>{
 await open();await upload();expect(host.querySelector('[aria-label="Visual sequencial 1"]').value).toBe(scenes[0].visual);
 expect(fetch.mock.calls.filter(([p])=>p.endsWith('script-drafts'))).toHaveLength(0);
 await act(async()=>find('Descer cena 1').click());expect(host.querySelector('[aria-label="Título sequencial 1"]').value).toBe('Planejamento');
 await act(async()=>host.querySelector('[aria-label="Revisar cenas importadas"]').click());
 await act(async()=>find('Salvar roteiro revisado — sem gerar').click());
 const saved=fetch.mock.calls.find(([p])=>p.endsWith('script-drafts'));expect(JSON.parse(saved[1].body)).toMatchObject({sourceProjectId:'original',board:{workflow:'runway_script',narrationEnabled:false}});
 expect(host.querySelector('[data-testid="generate-runway-sequence"]').disabled).toBe(true);
 await act(async()=>host.querySelector('[aria-label="Aprovar revisão das cenas"]').click());await act(async()=>find('Aprovar cenas e consultar orçamento — sem gerar').click());
 expect(host.textContent).toContain('R$');expect(fetch.mock.calls.some(([p])=>p.endsWith('/generate'))).toBe(false);
 await act(async()=>host.querySelector('[aria-label="Confirmar orçamento do filme"]').click());await act(async()=>host.querySelector('[data-testid="film-approve-budget"]').click());
 expect(fetch.mock.calls.some(([p])=>p.endsWith('/generate'))).toBe(false);
 await act(async()=>{host.querySelector('[data-testid="generate-runway-sequence"]').click();host.querySelector('[data-testid="generate-runway-sequence"]').click()});
 expect(fetch.mock.calls.filter(([p])=>p.endsWith('/generate'))).toHaveLength(1);
});

test('legacy reconciliation requires administrator capability, receipt and explicit verification and never generates',async()=>{
 const base=global.fetch;
 const old={id:'old',revision:'same',board:{...scenes,scenes,characters:[],title:'Yamaha',narrationEnabled:false,music:false},status:'unknown',operations:{video_1:{status:'unknown'}}};
 global.fetch=jest.fn(async(path,opts)=>{
  if(path==='/api/films/config')return{ok:true,json:async()=>({creditReconciliation:true})};
  if(path.startsWith('/api/films?'))return{ok:true,json:async()=>({films:[{...old,board:{...old.board,workflow:'runway_script'}}]})};
  if(path==='/api/films/old')return{ok:true,json:async()=>old};
  if(path.endsWith('reconcile-credit-rejection'))return{ok:true,json:async()=>({...old,status:'failed'})};
  return base(path,opts);
 });
 await open();await act(async()=>find('Yamaha · unknown').click());
 expect(find('Registrar recusa de video_1 — sem gerar').disabled).toBe(true);
 await act(async()=>{const e=host.querySelector('[aria-label="ID da recusa Runway"]');Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),'value').set.call(e,'6df154af-89da-4b25-8f40-9ec35101518e');e.dispatchEvent(new Event('input',{bubbles:true}))});
 expect(find('Registrar recusa de video_1 — sem gerar').disabled).toBe(true);
 await act(async()=>host.querySelector('[aria-label="Conferir recusa sem tarefa"]').click());
 await act(async()=>find('Registrar recusa de video_1 — sem gerar').click());
 const calls=fetch.mock.calls.filter(([p,o])=>o?.method==='POST');
 expect(calls).toHaveLength(1);expect(calls[0][0]).toContain('/reconcile-credit-rejection');
 expect(JSON.parse(calls[0][1].body)).toMatchObject({operation:'video_1',revision:'same',verifiedNoTask:true});
 expect(fetch.mock.calls.some(([p])=>p.endsWith('/generate'))).toBe(false);
});

test('completed script creates one independent revision without generation or inherited consent',async()=>{
 const base=global.fetch;
 const original={id:'done',revision:'original-rev',status:'completed',readyMediaCount:7,board:{scenes,characters:[],title:'Yamaha',narrationEnabled:false,music:false}};
 const copied={...original,id:'review',status:'draft',revision:'review-rev',revisionOfFilmId:'done',revisionOfTitle:'Yamaha',reusedMediaCount:7,reuseNotice:'7 mídias copiadas.'};
 global.fetch=jest.fn(async(path,opts)=>{
  if(path.startsWith('/api/films?'))return{ok:true,json:async()=>({films:[{...original,board:{...original.board,workflow:'runway_script'}}]})};
  if(path==='/api/films/done')return{ok:true,json:async()=>original};
  if(path.endsWith('/revision-copy'))return{ok:true,json:async()=>copied};
  return base(path,opts);
 });
 await open();await act(async()=>find('Yamaha · completed').click());
 expect(host.querySelector('[aria-label="Visual sequencial 1"]').disabled).toBe(false); // disabled by the ancestor fieldset
 expect(host.querySelector('fieldset').disabled).toBe(true);
 await act(async()=>{find('Criar cópia de revisão — sem gerar mídias').click();find('Criar cópia de revisão — sem gerar mídias').click()});
 const posts=fetch.mock.calls.filter(([,o])=>o?.method==='POST');
 expect(posts).toHaveLength(1);expect(posts[0][0]).toBe('/api/films/done/revision-copy');
 expect(JSON.parse(posts[0][1].body)).toMatchObject({revision:'original-rev',requestId:'00000000-0000-4000-8000-000000000001'});
 expect(host.textContent).toContain('7 mídias reaproveitadas');
 expect(host.querySelector('fieldset').disabled).toBe(false);
 expect(host.querySelector('[aria-label="Aprovar revisão das cenas"]').checked).toBe(false);
 expect(host.querySelector('[data-testid="generate-runway-sequence"]').disabled).toBe(true);
 expect(fetch.mock.calls.some(([p])=>p.endsWith('/generate')||p.includes('approve-budget'))).toBe(false);
});
