import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import axios from 'axios';
import PptFinalAssessments from './PptFinalAssessments';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn(),put:jest.fn()}));
jest.mock('./ui/button',()=>({Button:props=><button {...props}/>}));
jest.mock('./quiz/QuizPlayer',()=>()=> <div>Player tradicional</div>);
jest.mock('./scenario/ScenarioPlayer',()=>()=> <div>Player de cenário</div>);
jest.mock('./ui/dialog',()=>({Dialog:({children})=><div>{children}</div>,DialogContent:({children})=><div>{children}</div>,DialogHeader:({children})=><div>{children}</div>,DialogTitle:({children})=><h2>{children}</h2>,DialogDescription:({children})=><p>{children}</p>}));
const source={pages:[{number:1,text:'Questão 1: Como colaborar?\nA) Ajudar\nB) Ignorar\nGabarito: A',notes:'',imageUrl:'/api/projects/p/assets/a.jpg'}],warnings:[]};
const rows=[{id:'r1',format:'quiz',prompt:'Como colaborar?',options:['Ajudar','Ignorar'],correctIndex:0,sourcePage:1,difficulty:2,imageUrl:source.pages[0].imageUrl,imageAlt:'Equipe',context:'',explanation:'Colaboração'}];
const draft={id:'draft',projectId:'p',state:'review',revision:1,mode:'extract',rows,sourcePages:source.pages,warnings:[],options:{quizCount:1,imageCount:0,scenarioCount:0},budget:{maxBrl:0}};
let div,root;
global.IS_REACT_ACT_ENVIRONMENT=true;
beforeEach(()=>{div=document.createElement('div');document.body.appendChild(div);root=createRoot(div);jest.clearAllMocks();axios.get.mockResolvedValue({data:{source,drafts:[]}});});
afterEach(()=>{act(()=>root.unmount());div.remove();});
const render=element=>act(()=>root.render(element));
const screen={
 getByRole:(_role,{name})=>{const found=[...div.querySelectorAll('button')].find(b=>b.textContent===name);if(!found)throw Error('Missing button '+name);return found;},
 getByLabelText:name=>{const found=div.querySelector('[aria-label="'+name+'"]')||[...div.querySelectorAll('label')].find(l=>l.textContent.startsWith(name))?.querySelector('input,select,textarea');if(!found)throw Error('Missing label '+name);return found;},
 async findByRole(role,options){await act(async()=>{});return this.getByRole(role,options);},
 async findByLabelText(name){await act(async()=>{});return this.getByLabelText(name);}
};
const fireEvent={click:node=>act(()=>node.click()),change:(node,{target})=>act(()=>{Object.getOwnPropertyDescriptor(Object.getPrototypeOf(node),'value').set.call(node,target.value);node.dispatchEvent(new Event(node.tagName==='SELECT'?'change':'input',{bubbles:true}));})};
const waitFor=async check=>{await act(async()=>{});check();};

test('opening the tool and configuring options never generates or applies anything',async()=>{
 render(<PptFinalAssessments projectId="p" onClose={()=>{}} onApplied={()=>{}}/>);
 await screen.findByRole('button',{name:'Preparar extração — R$ 0,00'});
 fireEvent.change(screen.getByLabelText('Quiz tradicional'),{target:{value:'5'}});
 expect(axios.post).not.toHaveBeenCalled();
});

test('AI call requires a quote and both explicit approvals',async()=>{
 const budget={maxBrl:.25,maxUsd:.05,exchange:{rate:5,asOfDate:'2026-12-02'},pricing:{model:'gpt-4.1-mini',checkedAt:'2026-12-02'},notice:'Uma chamada'};
 axios.post.mockResolvedValueOnce({data:{...draft,state:'awaiting_approval',mode:'generate',budget,expiresAt:'2026-12-02T19:00:00Z'}}).mockResolvedValueOnce({data:{...draft,state:'attention',message:'Teste sem chamar provedor'}});
 render(<PptFinalAssessments projectId="p" onClose={()=>{}} onApplied={()=>{}}/>);
 await screen.findByRole('button',{name:'Preparar extração — R$ 0,00'});
 fireEvent.change(screen.getByLabelText('Como preparar'),{target:{value:'generate'}});
 fireEvent.click(screen.getByRole('button',{name:'Preparar orçamento — ainda não chama IA'}));
 const approve=await screen.findByRole('button',{name:'Aprovar custo e gerar prévia'});
 expect(approve.disabled).toBe(true);expect(axios.post).toHaveBeenCalledTimes(1);
 fireEvent.click(screen.getByLabelText('Tenho direito de enviar o conteúdo selecionado à OpenAI.'));
 expect(approve.disabled).toBe(true);
 fireEvent.click(screen.getByLabelText('Aprovo esta chamada e o limite em reais acima.'));
 fireEvent.click(approve);
 await waitFor(()=>expect(axios.post).toHaveBeenCalledTimes(2));
 expect(axios.post.mock.calls[1][1]).toEqual({approveCost:true,confirmRights:true,maxBrl:.25});
});

test('edited draft must be saved and explicitly reviewed before apply',async()=>{
 axios.post.mockResolvedValueOnce({data:draft}).mockResolvedValueOnce({data:{applied:true}});
 axios.put.mockImplementation((_url,payload)=>Promise.resolve({data:{...draft,revision:2,rows:payload.rows}}));
 const applied=jest.fn();
 render(<PptFinalAssessments projectId="p" onClose={()=>{}} onApplied={applied}/>);
 fireEvent.click(await screen.findByRole('button',{name:'Preparar extração — R$ 0,00'}));
 const enunciado=await screen.findByLabelText('Enunciado 1');
 fireEvent.change(enunciado,{target:{value:'Texto revisado pelo autor'}});
 const apply=screen.getByRole('button',{name:'Aplicar avaliações ao final do curso'});
 expect(apply.disabled).toBe(true);
 fireEvent.click(screen.getByRole('button',{name:'Salvar revisão da prévia'}));
 await waitFor(()=>expect(axios.put).toHaveBeenCalledTimes(1));
 const review=screen.getByLabelText('Revisei enunciados, gabaritos, imagens e consequências desta versão.');
 await waitFor(()=>expect(review.disabled).toBe(false));
 fireEvent.click(review);fireEvent.click(apply);
 await waitFor(()=>expect(applied).toHaveBeenCalledWith('p'));
 expect(axios.post.mock.calls[1][1]).toEqual({revision:2,confirmReview:true});
});
