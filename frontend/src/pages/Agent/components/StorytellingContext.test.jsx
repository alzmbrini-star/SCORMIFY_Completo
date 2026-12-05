import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import StorytellingOptions from './StorytellingOptions';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
let host,root,setConfig,reuse;
const config={title:'Empatia',narrativeMode:'storytelling',storytellingContext:'Contexto original',enabledResources:{quiz:true,scenario:true,interactive_assessment:true}};
const button=text=>Array.from(host.querySelectorAll('button')).find(b=>b.textContent.trim()===text);
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);setConfig=jest.fn();reuse=jest.fn();if(!global.crypto)global.crypto={};Object.defineProperty(global.crypto,'randomUUID',{configurable:true,value:()=> '00000000-0000-4000-8000-000000000001'});global.fetch=jest.fn(async()=>({ok:true,json:async()=>({status:'done',context:'Alex e Dani praticam empatia em uma situação fictícia.'})}));});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();jest.restoreAllMocks();});
test('suggestion is an editable candidate; explicit use changes only context',async()=>{
 await act(async()=>root.render(<StorytellingOptions config={config} setConfig={setConfig} sessionId="s" onReuseInFilm={reuse}/>));
 await act(async()=>button('Sugerir contexto com IA').click());
 expect(fetch).toHaveBeenCalledTimes(1);expect(setConfig).not.toHaveBeenCalled();
 expect(host.querySelector('[aria-label="Sugestão de contexto"]').value).toContain('Alex e Dani');
 await act(async()=>button('Usar sugestão revisada').click());
 const changed=setConfig.mock.calls[0][0](config);expect(changed.enabledResources).toEqual(config.enabledResources);expect(changed.storytellingContext).toContain('Alex e Dani');
 await act(async()=>button('Usar contexto no Filme educativo').click());expect(reuse).toHaveBeenCalledTimes(1);
 expect(fetch).toHaveBeenCalledTimes(1);
});
test('rapid double click submits once and failed response preserves authored context',async()=>{
 let done;fetch.mockImplementation(()=>new Promise(resolve=>{done=resolve;}));
 await act(async()=>root.render(<StorytellingOptions config={config} setConfig={setConfig} sessionId="s"/>));
 await act(async()=>{button('Sugerir contexto com IA').click();button('Sugerir contexto com IA').click();});
 expect(fetch).toHaveBeenCalledTimes(1);
 await act(async()=>done({ok:false,json:async()=>({detail:'Sem confirmação; nenhuma repetição automática.'})}));
 expect(setConfig).not.toHaveBeenCalled();expect(host.textContent).toContain('Sem confirmação');
 expect(host.querySelector('textarea').value).toBe('Contexto original');
});
test('oversized proposal is visible intact and requires shortening, without overwriting or retrying',async()=>{
 const long='Alex e Dani praticam empatia. '.repeat(70);
 fetch.mockImplementation(async()=>({ok:true,json:async()=>({status:'done',context:long,needsShortening:true})}));
 await act(async()=>root.render(<StorytellingOptions config={config} setConfig={setConfig} sessionId="s"/>));
 await act(async()=>button('Sugerir contexto com IA').click());
 expect(host.querySelector('[aria-label="Sugestão de contexto"]').value).toBe(long);
 expect(button('Usar sugestão revisada').disabled).toBe(true);
 expect(host.textContent).toContain('texto completo foi preservado');
 expect(setConfig).not.toHaveBeenCalled();expect(fetch).toHaveBeenCalledTimes(1);
});
