import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import axios from 'axios';
import {useEditorAI} from './useEditorAI';
import {authHeaders} from '../../../contexts/AuthContext';

jest.mock('axios',()=>({post:jest.fn(),get:jest.fn()}));
jest.mock('sonner',()=>({toast:{success:jest.fn(),error:jest.fn(),info:jest.fn()}}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=> 'https://backend.test'}));
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:jest.fn()}));
jest.mock('../../../utils/htmlUtils',()=>({
  resolveAssetUrls:html=>html,sanitizeHtmlContent:html=>html,stripDomainFromAssetUrls:html=>html,
}));
globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host, root, editor, props;
const existing = {id:'element-a',type:'html',htmlContent:'<p>Texto original</p>'};
const slideA = {id:'a',title:'Primeiro',elements:[existing]};
const slideB = {id:'b',title:'Segundo',elements:[]};
const receipt = 'ad54dbaa-de13-48b5-bbc6-3945ab22f75e';
function Harness() { editor=useEditorAI(props);return null; }
async function render() { await act(async()=>root.render(<Harness/>)); }
beforeEach(()=>{
  host=document.createElement('div');document.body.append(host);root=createRoot(host);
  axios.post.mockReset();
  axios.get.mockReset();
  Object.defineProperty(global,'crypto',{configurable:true,value:{randomUUID:jest.fn(()=>receipt)}});
  authHeaders.mockReset().mockImplementation(headers=>({...headers, Authorization:'Bearer test'}));
  props={currentProject:{id:'p',name:'Curso',course:{slides:[slideA,slideB]}},currentSlide:slideA,
    addElement:jest.fn(),updateElement:jest.fn()};
});
afterEach(()=>{act(()=>root.unmount());host.remove();});

test('generates once with session header, no cookies, and no automatic draft replacement',async()=>{
  await render();
  await act(async()=>editor.handleEditHtmlElement(existing));
  let finish;
  axios.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
  let pending;
  await act(async()=>{pending=editor.generateTextWithAI('Explique o conceito');});
  await expect(editor.generateTextWithAI('Explique o conceito')).resolves.toBeNull();
  expect(axios.post).toHaveBeenCalledTimes(1);
  const [url,payload,options]=axios.post.mock.calls[0];
  expect(url).toBe('https://backend.test/api/ai/text-preview-jobs');
  expect(payload.requestId).toBe(receipt);
  expect(options.headers.Authorization).toBe('Bearer test');
  expect(options.withCredentials).toBe(false);
  expect(payload.context).toContain('Primeiro');
  await act(async()=>{
    finish({data:{requestId:receipt,state:'ready',content:'<p>Nova explicação</p>'}});
    await expect(pending).resolves.toBe('<p>Nova explicação</p>');
  });
  expect(editor.richTextContent).toBe(existing.htmlContent);
  expect(props.updateElement).not.toHaveBeenCalled();
});

test('preserves the cookie-only authentication path', async()=>{
  authHeaders.mockImplementation(headers=>headers);
  await render();
  await act(async()=>editor.handleOpenRichText());
  axios.post.mockResolvedValueOnce({data:{requestId:receipt,state:'ready',content:'<p>Resultado</p>'}});
  await act(async()=>expect(editor.generateTextWithAI('Explique o conceito')).resolves.toBe('<p>Resultado</p>'));
  expect(axios.post.mock.calls[0][2].withCredentials).toBe(true);
});

test('a lost submission response is followed by a status read, never by another paid POST',async()=>{
  await render(); await act(async()=>editor.handleEditHtmlElement(existing));
  axios.post.mockRejectedValueOnce(Object.assign(new Error('Network Error'), {code:'ERR_NETWORK'}));
  axios.get.mockResolvedValue({data:{requestId:receipt,state:'ready',content:'<p>Recuperado</p>'}});
  await act(async()=>expect(editor.generateTextWithAI('Explique o conceito')).resolves.toBe('<p>Recuperado</p>'));
  await act(async()=>expect(editor.generateTextWithAI('Explique o conceito',{recoverOnly:true})).resolves.toBe('<p>Recuperado</p>'));
  expect(axios.post).toHaveBeenCalledTimes(1);
  expect(axios.get).toHaveBeenCalledTimes(2);
  expect(axios.get.mock.calls.every(([url])=>url.endsWith(`/${receipt}`))).toBe(true);
  expect(editor.richTextContent).toBe(existing.htmlContent);
  expect(props.addElement).not.toHaveBeenCalled();expect(props.updateElement).not.toHaveBeenCalled();
});

test('a failed receipt stays safe to check and only an explicit new request posts again', async()=>{
  await render();
  axios.post.mockResolvedValueOnce({data:{requestId:receipt,state:'failed',detail:'O provedor não confirmou.'}});
  await act(async()=>expect(editor.generateTextWithAI('Explique o conceito')).rejects.toMatchObject({textPreviewReceipt:true}));
  axios.get.mockResolvedValueOnce({data:{requestId:receipt,state:'failed',detail:'O provedor não confirmou.'}});
  await act(async()=>expect(editor.generateTextWithAI('Explique o conceito')).rejects.toThrow('O provedor não confirmou.'));
  expect(axios.post).toHaveBeenCalledTimes(1);
  const next='6c577c95-5009-4285-921f-c345c31ba281';
  crypto.randomUUID.mockReturnValueOnce(next);
  axios.post.mockResolvedValueOnce({data:{requestId:next,state:'ready',content:'<p>Nova opção</p>'}});
  await act(async()=>expect(editor.generateTextWithAI('Explique o conceito',{newRequest:true})).resolves.toBe('<p>Nova opção</p>'));
  expect(axios.post.mock.calls[1][1].requestId).toBe(next);
});

test('returns the existing image reference and the already received fallback with no duplicate request',async()=>{
  await render();
  let finish;
  axios.post.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
  let pending;
  await act(async()=>{pending=editor.generateImageWithAI(' Ilustre a conversa ');});
  await expect(editor.generateImageWithAI('Ilustre a conversa')).resolves.toBeNull();
  expect(axios.post).toHaveBeenCalledTimes(1);
  const [url,payload,options]=axios.post.mock.calls[0];
  expect(url).toBe('https://backend.test/api/ai/generate-image');
  expect(payload).toMatchObject({prompt:'Ilustre a conversa', size:'1024x1024'});
  expect(options.headers.Authorization).toBe('Bearer test');
  await act(async()=>{
    const fallback='data:image/jpeg;base64,YWJj';
    finish({data:{success:true,imageUrl:'/api/assets/test.jpg',imageBase64:fallback}});
    await expect(pending).resolves.toEqual({url:'/api/assets/test.jpg',previewData:fallback});
  });
  expect(editor.richTextContent).toBe('');
  expect(props.addElement).not.toHaveBeenCalled();
  expect(props.updateElement).not.toHaveBeenCalled();
});

test('saves to the slide where the draft started and suppresses duplicate save',async()=>{
  await render();
  await act(async()=>{editor.handleOpenRichText();editor.setRichTextContent('<p>Novo texto</p>');});
  props={...props,currentSlide:slideB};
  await render();
  let finish;
  props.addElement.mockReturnValueOnce(new Promise(resolve=>{finish=resolve;}));
  let pending;
  await act(async()=>{pending=editor.handleAddRichTextToSlide();});
  await act(async()=>editor.handleAddRichTextToSlide());
  expect(props.addElement).toHaveBeenCalledTimes(1);
  expect(props.addElement.mock.calls[0][0]).toBe('a');
  await act(async()=>{finish();await pending;});
  expect(editor.showRichTextDialog).toBe(false);
});

test('a removed block is not recreated and a failed save preserves the draft',async()=>{
  await render();
  await act(async()=>editor.handleEditHtmlElement(existing));
  await act(async()=>editor.setRichTextContent('<p>Revisão</p>'));
  props={...props,currentProject:{...props.currentProject,course:{slides:[{...slideA,elements:[]},slideB]}}};
  await render();
  await act(async()=>editor.handleAddRichTextToSlide());
  expect(props.addElement).not.toHaveBeenCalled();
  expect(props.updateElement).not.toHaveBeenCalled();
  expect(editor.richTextContent).toBe('<p>Revisão</p>');
  expect(editor.rtfSaveFailed).toBe(true);
  expect(editor.showRichTextDialog).toBe(true);
});

test('whole pages are not placed in the visual text editor',async()=>{
  await render();
  await act(async()=>editor.handleEditHtmlElement({...existing,htmlContent:'<!doctype html><html><body>Atividade</body></html>'}));
  expect(editor.showRichTextDialog).toBe(false);
  expect(props.updateElement).not.toHaveBeenCalled();
});

test('a rejected update neither closes the dialog nor inserts another element',async()=>{
  await render();
  await act(async()=>editor.handleEditHtmlElement(existing));
  await act(async()=>editor.setRichTextContent('<p>Revisão pronta</p>'));
  props.updateElement.mockRejectedValueOnce({response:{status:403}});
  await act(async()=>editor.handleAddRichTextToSlide());
  expect(props.updateElement).toHaveBeenCalledWith('a','element-a',{htmlContent:'<p>Revisão pronta</p>'});
  expect(props.addElement).not.toHaveBeenCalled();
  expect(editor.showRichTextDialog).toBe(true);
  expect(editor.rtfSaveFailed).toBe(true);
  expect(editor.richTextContent).toBe('<p>Revisão pronta</p>');
});
