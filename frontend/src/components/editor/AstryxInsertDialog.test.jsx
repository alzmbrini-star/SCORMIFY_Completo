import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import Dialog from './AstryxInsertDialog';

jest.mock('../ui/dialog',()=>{const Wrap=({children})=><div>{children}</div>;return {
  Dialog:Wrap,DialogContent:Wrap,DialogDescription:Wrap,DialogHeader:Wrap,DialogTitle:Wrap,
};});
jest.mock('../ui/button',()=>({Button:({children,variant,...props})=><button {...props}>{children}</button>}));
jest.mock('../../contexts/AuthContext',()=>({authHeaders:headers=>headers}));
jest.mock('../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../../utils/htmlUtils',()=>({resolveAssetUrls:v=>v}));

global.IS_REACT_ACT_ENVIRONMENT=true;
let host,root,inserted,close;
const review={html:'<p>Prévia local</p>',fingerprint:'reviewed',position:6};
beforeEach(async()=>{
  Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:jest.fn(()=> '74555dd2-fee8-4739-b045-a332d7aed611')}});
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

test('a lost response can retry the same insert without generating a second request id',async()=>{
  await input('Título do slide','Revisar');await input('Texto da explicação','Texto próprio.');
  await click('Preparar prévia — sem inserir');await check();
  fetch.mockRejectedValueOnce(Error('Resposta perdida'));
  await click('Confirmar e inserir slide');expect(host.textContent).toContain('Resposta perdida');expect(inserted).not.toHaveBeenCalled();
  fetch.mockResolvedValueOnce({ok:true,json:async()=>({slide:{id:'one'},alreadyInserted:true})});
  await click('Confirmar e inserir slide');
  expect(fetch.mock.calls[2][1].body).toBe(fetch.mock.calls[1][1].body);expect(inserted).toHaveBeenCalledTimes(1);
});
