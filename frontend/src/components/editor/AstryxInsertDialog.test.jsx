import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import axios from 'axios';
import Dialog from './AstryxInsertDialog';

jest.mock('../ui/dialog',()=>{const Wrap=({children})=><div>{children}</div>;return {
  Dialog:Wrap,DialogContent:Wrap,DialogDescription:Wrap,DialogHeader:Wrap,DialogTitle:Wrap,
};});
jest.mock('../ui/button',()=>({Button:({children,variant,...props})=><button {...props}>{children}</button>}));
jest.mock('../../contexts/AuthContext',()=>({authHeaders:headers=>headers}));
jest.mock('../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../utils/htmlUtils',()=>({resolveAssetUrls:v=>v}));
jest.mock('axios',()=>({post:jest.fn(),get:jest.fn()}));

global.IS_REACT_ACT_ENVIRONMENT=true;
let host,root,inserted,close;
const review={html:'<p>Prévia local</p>',fingerprint:'reviewed',position:6};
const receipt='74555dd2-fee8-4739-b045-a332d7aed611';
beforeEach(async()=>{
  Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:jest.fn(()=>receipt)}});
  axios.post.mockReset();axios.get.mockReset();
  host=document.createElement('div'); document.body.append(host); root=createRoot(host);
  inserted=jest.fn(); close=jest.fn(); global.fetch=jest.fn(async()=>({ok:true,json:async()=>review}));
  await act(async()=>root.render(<Dialog projectId="original" onClose={close} onInserted={inserted}/>));
});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();});

const button=name=>[...host.querySelectorAll('button')].find(n=>n.textContent===name);
const click=async name=>act(async()=>button(name).click());
const model=async name=>act(async()=>[...host.querySelectorAll('button')].find(n=>n.querySelector('strong')?.textContent===name).click());
const input=async(label,text)=>act(async()=>{
  const el=[...host.querySelectorAll('label')].find(n=>n.textContent.startsWith(label)).querySelector('input,textarea');
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el),'value').set.call(el,text);
  el.dispatchEvent(new Event('input',{bubbles:true}));
});
const check=()=>act(async()=>host.querySelector('[aria-label="Confirmar prévia do novo slide"]').click());

test('text authored in the form is previewed before the current project gets one slide',async()=>{
  expect(button('Preparar prévia — sem inserir').disabled).toBe(true);
  await input('Título do slide','Feedback');await input('Texto da explicação','Use uma descrição concreta.');
  await click('Preparar prévia — sem inserir');
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0][0]).toBe('/api/projects/original/astryx-slides/preview');
  const draft=JSON.parse(fetch.mock.calls[0][1].body);
  expect(draft).toMatchObject({template:'explanation',title:'Feedback',body:'Use uma descrição concreta.'});
  expect(draft.confirm).toBeUndefined();expect(inserted).not.toHaveBeenCalled();
  expect(button('Confirmar e inserir slide').disabled).toBe(true);
  await check();
  fetch.mockResolvedValueOnce({ok:true,json:async()=>({slide:{id:'one'},position:6})});
  await click('Confirmar e inserir slide');
  expect(fetch.mock.calls[1][0]).toBe('/api/projects/original/astryx-slides/insert');
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({...draft,confirm:true,fingerprint:'reviewed'});
  expect(inserted).toHaveBeenCalledWith({slide:{id:'one'},position:6});expect(close).toHaveBeenCalledTimes(1);
});

test('comparison fields are required and any edit clears confirmation',async()=>{
  await model('Comparação em cartões');await input('Título do slide','Compare');
  await input('Título do primeiro cartão','Antes');await input('Texto do primeiro cartão','Texto A.');
  await input('Título do segundo cartão','Depois');
  expect(button('Preparar prévia — sem inserir').disabled).toBe(true);
  await input('Texto do segundo cartão','Texto B.');await click('Preparar prévia — sem inserir');
  await check();await input('Texto do segundo cartão','Nova versão');
  expect(host.querySelector('iframe')).toBeNull();
  expect(button('Confirmar e inserir slide').disabled).toBe(true);
  await click('Cancelar sem inserir');
  expect(fetch).toHaveBeenCalledTimes(1);expect(close).toHaveBeenCalledTimes(1);expect(inserted).not.toHaveBeenCalled();
});

test('timeline requires complete milestones, preserves order and lets the author add or remove them',async()=>{
  await model('Linha do tempo');await input('Título do slide','Histórico');
  await input('Data ou rótulo do marco 1','Semana 1');await input('Descrição do marco 1','Diagnóstico.');
  expect(button('Preparar prévia — sem inserir').disabled).toBe(true);
  await input('Data ou rótulo do marco 2','Semana 2');await input('Descrição do marco 2','Validação.');
  await click('Adicionar marco');
  expect(button('Preparar prévia — sem inserir').disabled).toBe(true);
  await input('Data ou rótulo do marco 3','Semana 3');await input('Descrição do marco 3','Aplicação.');
  await click('Remover marco 2');
  await click('Preparar prévia — sem inserir');
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({template:'timeline',milestones:[
    {label:'Semana 1',text:'Diagnóstico.'},{label:'Semana 3',text:'Aplicação.'},
  ]});
  await check();await input('Descrição do marco 2','Aplicação revisada.');
  expect(host.querySelector('iframe')).toBeNull();
  expect(button('Confirmar e inserir slide').disabled).toBe(true);
  expect(axios.post).not.toHaveBeenCalled();expect(inserted).not.toHaveBeenCalled();
});

test.each([
  ['Estudo de caso','case',[['Situação do caso','Um pedido ficou sem resposta.'],['Como agir','Peça contexto.'],['O que aprender','Não suponha a intenção.']],
    {caseSituation:'Um pedido ficou sem resposta.',caseAction:'Peça contexto.',caseLearning:'Não suponha a intenção.'}],
  ['Checklist','checklist',[['Itens do checklist','Observe o fato.\n\nOuça antes de responder.']],
    {points:['Observe o fato.','Ouça antes de responder.']}],
  ['Resumo do módulo','summary',[['Mensagem principal (opcional)','Busque contexto.'],['Pontos-chave','Observe.\nPergunte.']],
    {keyMessage:'Busque contexto.',points:['Observe.','Pergunte.']}],
])('%s prepares only a preview with authored content and no AI calls',async(name,template,fields,expected)=>{
  await model(name);await input('Título do slide','Comunicação');
  expect(button('Gerar com IA')).toBeUndefined();
  expect(button('Preparar prévia — sem inserir').disabled).toBe(true);
  for(const [label,value] of fields)await input(label,value);
  await click('Preparar prévia — sem inserir');
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0][0]).toMatch(/\/preview$/);
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({template,...expected});
  expect(button('Confirmar e inserir slide').disabled).toBe(true);
  expect(axios.post).not.toHaveBeenCalled();expect(inserted).not.toHaveBeenCalled();
});

test('summary rejects extra points or a long line without calling preview',async()=>{
  await model('Resumo do módulo');await input('Título do slide','Revisão');
  await input('Pontos-chave','Um\nDois\nTrês\nQuatro\nCinco\nSeis');
  expect(button('Preparar prévia — sem inserir').disabled).toBe(true);
  await input('Pontos-chave','A'.repeat(241)+'\nPonto 2');
  expect(button('Preparar prévia — sem inserir').disabled).toBe(true);
  expect(host.querySelector('[role="alert"]').textContent).toContain('240 caracteres');
  expect(fetch).not.toHaveBeenCalled();
});

test('a lost response can retry the same insert without generating a second request id',async()=>{
  await input('Título do slide','Revisar');await input('Texto da explicação','Texto próprio.');
  await click('Preparar prévia — sem inserir');await check();
  fetch.mockRejectedValueOnce(Error('Resposta perdida'));
  await click('Confirmar e inserir slide');expect(host.textContent).toContain('Resposta perdida');expect(inserted).not.toHaveBeenCalled();
  fetch.mockResolvedValueOnce({ok:true,json:async()=>({slide:{id:'one'},alreadyInserted:true})});
  await click('Confirmar e inserir slide');
  expect(fetch.mock.calls[2][1].body).toBe(fetch.mock.calls[1][1].body);expect(inserted).toHaveBeenCalledTimes(1);
});

const explanation=()=>[...host.querySelectorAll('label')].find(n=>n.textContent.startsWith('Texto da explicação')).querySelector('textarea');

test('AI proposal is only for Explanation and applies to the field only after review',async()=>{
  await model('Capa editorial');expect(button('Gerar com IA')).toBeUndefined();
  await model('Três passos');expect(button('Gerar com IA')).toBeUndefined();
  await model('Comparação em cartões');expect(button('Gerar com IA')).toBeUndefined();
  await model('Explicação');await click('Gerar com IA');
  expect(button('Gerar explicação').disabled).toBe(true);expect(axios.post).not.toHaveBeenCalled();
  await input('Título do slide','Feedback');await input('Tema curto (opcional)','Empatia');
  await input('Texto da explicação','O texto que o autor já escreveu.');
  await input('Orientação para a IA','Exemplo para iniciantes.');
  await click('Preparar prévia — sem inserir');await check();
  axios.post.mockResolvedValueOnce({data:{requestId:receipt,state:'ready',content:'<p>Observe o fato.</p><p>Peça contexto.<script>ignorar()</script></p>'}});
  await click('Gerar explicação');
  expect(axios.post).toHaveBeenCalledTimes(1);
  const [url,payload]=axios.post.mock.calls[0];
  expect(url).toBe('/api/ai/text-preview-jobs');
  expect(payload.context).toContain('Feedback');expect(payload.context).toContain('Empatia');
  expect(payload.context).toContain('Exemplo para iniciantes.');expect(payload.context).not.toContain('O texto que o autor já escreveu.');
  expect(host.querySelector('[aria-label="Sugestão de explicação"]').value).toBe('Observe o fato.\nPeça contexto.');
  expect(explanation().value).toBe('O texto que o autor já escreveu.');
  expect(fetch).toHaveBeenCalledTimes(1);expect(inserted).not.toHaveBeenCalled();
  await click('Usar no texto da explicação');
  expect(explanation().value).toBe('Observe o fato.\nPeça contexto.');
  expect(host.querySelector('iframe')).toBeNull();expect(button('Confirmar e inserir slide').disabled).toBe(true);
  await click('Preparar prévia — sem inserir');
  expect(JSON.parse(fetch.mock.calls[1][1].body).body).toBe(explanation().value);
  expect(fetch.mock.calls.every(([path])=>path.endsWith('/preview'))).toBe(true);
});

test('reading a lost AI result never starts a second generation or writes the course',async()=>{
  await input('Título do slide','Escuta ativa');await click('Gerar com IA');
  axios.post.mockRejectedValueOnce(new Error('Resposta perdida'));
  axios.get.mockResolvedValueOnce({data:{requestId:receipt,state:'unconfirmed',detail:'Resposta ainda não confirmada'}});
  await click('Gerar explicação');
  expect(host.textContent).toContain('Resposta ainda não confirmada');
  axios.get.mockResolvedValueOnce({data:{requestId:receipt,state:'ready',content:'<p>Escute antes de responder.</p>'}});
  await click('Consultar resultado — sem gerar');
  expect(axios.post).toHaveBeenCalledTimes(1);
  expect(axios.get.mock.calls.every(([url])=>url.endsWith('/'+receipt))).toBe(true);
  expect(explanation().value).toBe('');expect(fetch).not.toHaveBeenCalled();expect(inserted).not.toHaveBeenCalled();
});
