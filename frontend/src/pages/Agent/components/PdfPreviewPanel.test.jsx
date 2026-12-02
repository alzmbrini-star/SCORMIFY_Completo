import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import PdfPreviewPanel from './PdfPreviewPanel';
const mockNavigate=jest.fn(),mockError=jest.fn();
jest.mock('react-router-dom',()=>({useNavigate:()=>mockNavigate}));
jest.mock('sonner',()=>({toast:{error:(...args)=>mockError(...args),success:jest.fn()}}));
jest.mock('../../../components/ui/button',()=>({Button:({children,variant,size,...props})=><button {...props}>{children}</button>}));
jest.mock('../../../components/ui/input',()=>({Input:props=><input {...props}/>}));
jest.mock('../../../components/ui/badge',()=>({Badge:({children})=><span>{children}</span>}));
let root,container,oldFetch;
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;jest.useFakeTimers();mockError.mockClear();oldFetch=global.fetch;container=document.createElement('div');document.body.append(container);root=createRoot(container);});
afterEach(async()=>{await act(async()=>root.unmount());container.remove();global.fetch=oldFetch;jest.useRealTimers();});
test('reload observes saved faithful job and offers resume without posting a conversion',async()=>{
  global.fetch=jest.fn(async(url)=>({ok:true,json:async()=>url.includes('faithful-status')?
    {status:'error',resumable:true,message:'Retome as páginas salvas'}:
    {faithfulProjectId:'interrupted',fileName:'Original.pdf',pdfExtractionStatus:{status:'cancelled'}}}));
  await act(async()=>root.render(<PdfPreviewPanel sessionId="session" apiBase="https://backend.test"/>));
  expect(container.textContent).toContain('Retomar Modo Fiel');
  expect(container.textContent).toContain('Retome as páginas salvas');
  expect(global.fetch.mock.calls.every(([,options])=>!options?.method)).toBe(true);
});

test('reload keeps observing an active job instead of starting another conversion',async()=>{
  global.fetch=jest.fn(async(url)=>({ok:true,json:async()=>url.includes('faithful-status')?
    {status:'processing',progress:45,message:'Página 2 salva'}:
    {faithfulProjectId:'active',fileName:'Original.pdf',pdfExtractionStatus:{status:'cancelled'}}}));
  await act(async()=>root.render(<PdfPreviewPanel sessionId="session" apiBase="https://backend.test"/>));
  expect(container.querySelector('[data-testid="pdf-preview-processing"]')).not.toBeNull();
  await act(async()=>jest.advanceTimersByTime(2000));
  expect(global.fetch.mock.calls.filter(([url])=>url.includes('faithful-status'))).toHaveLength(2);
  expect(global.fetch.mock.calls.every(([,options])=>!options?.method)).toBe(true);
});
test('temporary connection failure retries observation without restarting the job',async()=>{
  let polls=0;
  global.fetch=jest.fn(async(url)=>{
    if(url.includes('faithful-status') && ++polls===2) throw new TypeError('Failed to fetch');
    return {ok:true,json:async()=>url.includes('faithful-status')?
      {status:'processing',progress:45,message:'Página 2 salva'}:
      {faithfulProjectId:'active',fileName:'Original.pdf',pdfExtractionStatus:{status:'cancelled'}}};
  });
  await act(async()=>root.render(<PdfPreviewPanel sessionId="session" apiBase="https://backend.test"/>));
  await act(async()=>jest.advanceTimersByTime(2000));
  expect(container.textContent).toContain('Reconectando');
  await act(async()=>jest.advanceTimersByTime(2000));
  expect(container.textContent).toContain('Página 2 salva');
  expect(polls).toBe(3);
  expect(global.fetch.mock.calls.every(([,options])=>!options?.method)).toBe(true);
});
test('permanent worker error exits polling promptly instead of retrying thirty minutes',async()=>{
  global.fetch=jest.fn(async(url,options)=>({ok:true,json:async()=> options?.method==='POST'?{projectId:'new'}:url.includes('faithful-status')?{status:'error',message:'Falha ao salvar a página 2'}:{pdfExtractionStatus:{status:'pdf_ready'},fileName:'Grande.pdf'}}));
  await act(async()=>root.render(<PdfPreviewPanel sessionId="session" apiBase="https://backend.test"/>));
  expect(container.textContent).toContain('PNG sem perdas');
  await act(async()=>container.querySelector('[data-testid="pdf-faithful-mode-btn"]').click());
  expect(container.querySelector('[data-testid="pdf-preview-processing"]')).not.toBeNull();
  await act(async()=>jest.advanceTimersByTime(2000));
  expect(mockError).toHaveBeenCalledWith('Falha ao salvar a página 2');
  expect(container.textContent).toContain('Conversão em Modo Fiel interrompida');
  const requests=global.fetch.mock.calls.filter(([url])=>url.includes('faithful-status')).length;
  await act(async()=>jest.advanceTimersByTime(120000));
  expect(global.fetch.mock.calls.filter(([url])=>url.includes('faithful-status'))).toHaveLength(requests);
  expect(mockNavigate).not.toHaveBeenCalled();
});
test('starting faithful conversion clears a previous extraction failure banner',async()=>{
  global.fetch=jest.fn(async(url,options)=>({ok:true,json:async()=> options?.method==='POST'?{projectId:'new'}:url.includes('pdf-preview')?{hasPdf:true,extractionFailed:true,statusMessage:'Extração cancelada',fileName:'Grande.pdf'}:{pdfExtractionStatus:{status:'cancelled'}}}));
  await act(async()=>root.render(<PdfPreviewPanel sessionId="session" apiBase="https://backend.test"/>));
  expect(container.textContent).toContain('Extracao automatica nao produziu imagens');
  await act(async()=>container.querySelector('[data-testid="pdf-faithful-mode-btn-failed"]').click());
  expect(container.querySelector('[data-testid="pdf-preview-processing"]')).not.toBeNull();
  expect(container.textContent).not.toContain('Extracao automatica nao produziu imagens');
});
