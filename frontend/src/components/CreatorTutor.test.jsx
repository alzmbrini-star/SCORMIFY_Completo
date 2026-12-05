import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import CreatorTutor from './CreatorTutor';
jest.mock('react-router-dom',()=>({useLocation:()=>({pathname:'/agent'}),useNavigate:()=>jest.fn()}));
jest.mock('../contexts/AuthContext',()=>({useAuth:()=>({user:{user_id:'author'},isAuthenticated:true,loading:false}),authHeaders:()=>({})}));
jest.mock('../utils/apiUrl',()=>({getApiUrl:()=>''}));
test('experience comparison opens as a server-authorized quick guide without an AI request',async()=>{
 global.IS_REACT_ACT_ENVIRONMENT=true;
 const original=Element.prototype.scrollIntoView;Element.prototype.scrollIntoView=jest.fn();
 const host=document.createElement('div');document.body.append(host);const root=createRoot(host);
 const fetchBefore=global.fetch;global.fetch=jest.fn(async()=>({ok:true,json:async()=>({topics:[{id:'experience-styles',title:'Estilo da experiência: diferenças e como escolher',steps:['Slides premium variados; Jornada Visual Ilustrada; Percurso guiado.','Astryx e Storytelling são escolhas distintas.'],link:{label:'Abrir Agente IA',href:'/agent'}}]})}));
 try{
  await act(async()=>root.render(<CreatorTutor/>));
  await act(async()=>host.querySelector('[aria-label="Abrir Tutor do Criador"]').click());
  const guide=Array.from(host.querySelectorAll('button')).find(b=>b.textContent==='Estilo da experiência: diferenças e como escolher');
  expect(guide).toBeDefined();await act(async()=>guide.click());
  expect(host.querySelector('[aria-label="Conversa com o Tutor"]').textContent).toContain('Astryx e Storytelling');
  expect(global.fetch).toHaveBeenCalledTimes(1);
  expect(global.fetch.mock.calls[0][0]).toBe('/api/creator-tutor/guide?path=%2Fagent');
 }finally{await act(async()=>root.unmount());host.remove();global.fetch=fetchBefore;Element.prototype.scrollIntoView=original;}
});
