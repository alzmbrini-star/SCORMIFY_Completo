import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import AssessmentBankImages from './AssessmentBankImages';
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
jest.mock('../../contexts/AuthContext',()=>({authHeaders:()=>({Authorization:'test'})}));
jest.mock('../../utils/apiUrl',()=>({getApiUrl:()=>'/api-host'}));
jest.mock('../ui/button',()=>({Button:({children,variant,...props})=><button {...props}>{children}</button>}));
jest.mock('../ui/dialog',()=>({Dialog:({open,children})=>open?<div>{children}</div>:null,DialogContent:({children,...props})=><div {...props}>{children}</div>,DialogDescription:({children})=><p>{children}</p>,DialogFooter:({children})=><div>{children}</div>,DialogHeader:({children})=><div>{children}</div>,DialogTitle:({children})=><h2>{children}</h2>}));
jest.mock('./assessmentFrame',()=>({assessmentFrameDocument:()=>'<html>preview</html>',assessmentFrameSandbox:'allow-scripts',assessmentFrameAllow:'fullscreen'}));
const element={id:'slide4-assessment',assessmentConfig:{questions:[{id:'q',prompt:'Original',points:8,options:[{isCorrect:true,text:'A'}]}]},htmlContent:'<script id="assessment-data" type="application/json">{"questions":[{"id":"q"}]}</script>'};
let root,container,update;
beforeEach(()=>{container=document.createElement('div');document.body.appendChild(container);root=createRoot(container);update=jest.fn();global.fetch=jest.fn().mockResolvedValue({ok:true,json:async()=>({items:[{id:'q',prompt:'Different',points:99,media:{kind:'image',url:'/saved.png'}}]})});});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();jest.restoreAllMocks();});
const click=async text=>{await act(async()=>[...container.querySelectorAll('button')].find(b=>b.textContent===text).click());};
const render=async (value=element)=>{await act(async()=>root.render(<AssessmentBankImages element={value} projectId="project" onUpdate={update}/>));};
test('read-only preview, cancel, then explicit confirmation patches only selected assessment',async()=>{
 await render();await click('Atualizar imagens do Banco');
 expect(global.fetch.mock.calls[0][0]).toBe('/api-host/api/assessment-questions?projectId=project');
 expect(global.fetch.mock.calls[0][1].method).toBeUndefined();
 expect(update).not.toHaveBeenCalled();expect(container.querySelector('iframe')).not.toBeNull();
 await click('Cancelar');expect(update).not.toHaveBeenCalled();
 await click('Atualizar imagens do Banco');await click('Confirmar atualização das imagens');
 expect(update).toHaveBeenCalledTimes(1);
 expect(update.mock.calls[0][0].assessmentConfig.questions[0]).toEqual({...element.assessmentConfig.questions[0],media:{kind:'image',url:'/saved.png'}});
 expect(Object.keys(update.mock.calls[0][0]).sort()).toEqual(['assessmentConfig','htmlContent']);
 expect(global.fetch).toHaveBeenCalledTimes(2);
});
test('changed assessment during preview is rejected',async()=>{
 await render();await click('Atualizar imagens do Banco');await render({...element,x:99});
 await click('Confirmar atualização das imagens');expect(update).not.toHaveBeenCalled();expect(container.textContent).toContain('mudou durante');
});
test('bank access failure cannot modify the course',async()=>{
 global.fetch.mockResolvedValue({ok:false,json:async()=>({detail:'Sem acesso'})});
 await render();await click('Atualizar imagens do Banco');expect(container.textContent).toContain('Sem acesso');expect(update).not.toHaveBeenCalled();
});
