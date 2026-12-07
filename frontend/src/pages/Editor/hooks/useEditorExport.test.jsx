import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import axios from 'axios';
import {useEditorExport} from './useEditorExport';
jest.mock('axios',()=>({get:jest.fn(),post:jest.fn()}));
jest.mock('sonner',()=>({toast:{success:jest.fn(),warning:jest.fn(),error:jest.fn()}}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=> 'https://backend.invalid'}));
jest.mock('../../../utils/clientVideoExport',()=>({generateVideoClientSide:jest.fn()}));
let div,root,api,exportScorm;
global.IS_REACT_ACT_ENVIRONMENT=true;
function Harness(){api=useEditorExport({currentProject:{id:'p',singlePageMode:false},exportScorm});return null;}
beforeEach(()=>{jest.clearAllMocks();div=document.createElement('div');root=createRoot(div);exportScorm=jest.fn();act(()=>root.render(<Harness/>));});
afterEach(()=>{act(()=>root.unmount());});
test('HTML uses explicit local options and retains failed task diagnostics',async()=>{
 axios.post.mockResolvedValue({data:{jobId:'html-job'}});
 axios.get.mockResolvedValue({data:{status:'failed',message:'Falha no pacote',progress:25}});
 const log=jest.spyOn(console,'error').mockImplementation(()=>{});
 await act(async()=>api.handleExportHTML({singlePage:true,enableVlibras:false}));
 expect(axios.post).toHaveBeenCalledWith('https://backend.invalid/api/course/p/export-html',{singlePage:true,enableVlibras:false});
 expect(api.exportLoading).toBe(false);
 expect(api.videoExportMessage).toContain('html-job');
 expect(api.videoExportMessage).toContain('O curso não foi alterado');
 log.mockRestore();
});
test('SCORM forwards both options and completes async download',async()=>{
 exportScorm.mockResolvedValue({jobId:'scorm-job'});
 axios.get.mockResolvedValue({data:{status:'completed',result:{downloadUrl:'/download/file.zip',mode:'single_page'}}});
 await act(async()=>api.handleExport({singlePage:true,enableVlibras:false}));
 expect(exportScorm).toHaveBeenCalledWith({singlePage:true,enableVlibras:false});
 expect(api.downloadUrl).toBe('https://backend.invalid/download/file.zip');
 expect(api.exportLoading).toBe(false);
});

test('reopens existing HTML task and recovers once without starting another export',async()=>{
 const old={id:'saved-job',status:'interrupted',recoverable:true,message:'Interrompida'};
 axios.get.mockImplementation(async url=>({data:url.endsWith('/latest')?old:{id:'saved-job',status:'completed',result:{downloadUrl:'/exports/recovered.html'}}}));
 axios.post.mockResolvedValue({data:{id:'saved-job',status:'processing'}});
 await act(async()=>api.setShowExportDialog(true));
 expect(api.htmlRecovery.id).toBe('saved-job');
 await act(async()=>{await Promise.all([api.recoverHtmlExport(),api.recoverHtmlExport()]);});
 expect(axios.post).toHaveBeenCalledTimes(1);
 expect(axios.post).toHaveBeenCalledWith('https://backend.invalid/api/course/p/export-html/jobs/saved-job/recover',{confirm:true,useCurrentSavedVersion:true});
 expect(api.downloadUrl).toBe('https://backend.invalid/exports/recovered.html');
 expect(exportScorm).not.toHaveBeenCalled();
});

test('already ready HTML is opened without any recovery or generation POST',async()=>{
 const ready={id:'ready',status:'completed',result:{downloadUrl:'/exports/ready.html'}};
 axios.get.mockResolvedValue({data:ready});
 await act(async()=>api.setShowExportDialog(true));
 await act(async()=>api.recoverHtmlExport());
 expect(axios.post).not.toHaveBeenCalled();
 expect(api.downloadUrl).toContain('ready.html');
});

test('changed course conflict preserves diagnostic and never retries automatically',async()=>{
 axios.get.mockResolvedValue({data:{id:'old',status:'failed',recoverable:true}});
 axios.post.mockRejectedValue({response:{data:{detail:'O curso foi editado'}}});
 await act(async()=>api.setShowExportDialog(true));
 await act(async()=>api.recoverHtmlExport());
 expect(axios.post).toHaveBeenCalledTimes(1);
 expect(api.videoExportMessage).toContain('O curso foi editado');
 expect(api.videoExportMessage).toContain('O curso não foi alterado');
 expect(api.exportLoading).toBe(false);
});
