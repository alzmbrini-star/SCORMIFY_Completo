import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {ExportDialog} from './ExportDialog';
jest.mock('../../../components/ui/dialog',()=>Object.fromEntries(['Dialog','DialogContent','DialogHeader','DialogTitle','DialogDescription','DialogFooter'].map(name=>[name,({children})=><div>{children}</div>])));
jest.mock('../../../components/ui/button',()=>({Button:({children,asChild,...props})=>asChild?require('react').cloneElement(children,props):<button {...props}>{children}</button>}));
jest.mock('../../../components/ui/switch',()=>({Switch:({checked,onCheckedChange,...props})=><button role="switch" aria-checked={checked} onClick={()=>onCheckedChange(!checked)} {...props}/>}));
let div,root,props;
global.IS_REACT_ACT_ENVIRONMENT=true;
beforeEach(()=>{div=document.createElement('div');document.body.appendChild(div);root=createRoot(div);props={open:true,currentProject:{id:'p',singlePageMode:false,enableVlibras:true},handleExport:jest.fn(),handleExportHTML:jest.fn()};});
afterEach(()=>{act(()=>root.unmount());div.remove();});
test('local selection immediately reaches both exporters without mutating saved course',async()=>{
 const before=JSON.stringify(props.currentProject);
 await act(async()=>root.render(<ExportDialog {...props}/>));
 await act(async()=>div.querySelector('[data-testid=single-page-toggle]').click());
 await act(async()=>div.querySelector('[data-testid=vlibras-toggle]').click());
 await act(async()=>div.querySelector('[data-testid=generate-html-btn]').click());
 await act(async()=>div.querySelector('[data-testid=generate-scorm-btn]').click());
 expect(props.handleExportHTML).toHaveBeenCalledWith({singlePage:true,enableVlibras:false});
 expect(props.handleExport).toHaveBeenCalledWith({singlePage:true,enableVlibras:false});
 expect(JSON.stringify(props.currentProject)).toBe(before);
 await act(async()=>div.querySelector('[data-testid=single-page-toggle]').click());
 await act(async()=>div.querySelector('[data-testid=generate-html-btn]').click());
 expect(props.handleExportHTML).toHaveBeenLastCalledWith({singlePage:false,enableVlibras:false});
});
test('guided course stays in slides and loading shows progress with disabled controls',async()=>{
 props.currentProject={id:'p',singlePageMode:true,course:{metadata:{guidedPath:true}}};
 await act(async()=>root.render(<ExportDialog {...props}/>));
 expect(div.querySelector('[data-testid=single-page-toggle]').disabled).toBe(true);
 await act(async()=>div.querySelector('[data-testid=generate-scorm-btn]').click());
 expect(props.handleExport).toHaveBeenCalledWith({singlePage:false,enableVlibras:true});
 await act(async()=>root.render(<ExportDialog {...props} exportLoading videoExportProgress={42} videoExportMessage="Preparando · Tarefa abc"/>));
 expect(div.querySelector('[role=status]').textContent).toContain('Tarefa abc');
 expect(div.querySelector('progress').value).toBe(42);
 expect(div.querySelector('[data-testid=vlibras-toggle]').disabled).toBe(true);
});
test('failure remains visible after export stops',async()=>{
 await act(async()=>root.render(<ExportDialog {...props} exportLoading={false} videoExportMessage="Falha na exportação · Tarefa abc. O curso não foi alterado."/>));
 expect(div.querySelector('[role=alert]').textContent).toContain('Tarefa abc');
});

test.each([
  ['https://example.org/api/exports/course.html',null],
  ['https://example.org/api/exports/course.zip',null],
  ['blob:local-video','movie.webm'],
])('ready export uses a native download link without buffering %s',async(url,name)=>{
  await act(async()=>root.render(<ExportDialog {...props} downloadUrl={url} downloadFilename={name}/>));
  const link=div.querySelector('a[data-testid="download-export-btn"]');
  expect(link.textContent).toBe('Baixar Arquivo');
  expect(link.getAttribute('href')).toBe(url);
  expect(link.getAttribute('download')).toBe(url.startsWith('blob:')?name:null);
  expect(link.getAttribute('data-testid')).toBe('download-export-btn');
});

test('document timer advances without starting another export and resets per stage',async()=>{
 jest.useFakeTimers();
 try{
  await act(async()=>root.render(<ExportDialog {...props} exportLoading videoExportProgress={60} videoExportMessage="Slide 27 · imagem 1 de 2: preparando cópia sem perdas"/>));
  await act(async()=>jest.advanceTimersByTime(65000));
  expect(div.querySelector('[data-testid=document-export-timing]').textContent).toContain('60%');
  expect(div.querySelector('[data-testid=document-export-timing]').textContent).toContain('1min 05s');
  expect(div.textContent).toContain('Etapa atual há 1min 05s');
  await act(async()=>root.render(<ExportDialog {...props} exportLoading videoExportProgress={61} videoExportMessage="Slide 27 · imagem 2 de 2: reutilizando cópia pronta"/>));
  expect(div.textContent).toContain('Etapa atual há 0min 00s');
  expect(div.querySelector('[data-testid=document-export-timing]').textContent).toContain('1min 05s');
  expect(props.handleExport).not.toHaveBeenCalled();
  expect(props.handleExportHTML).not.toHaveBeenCalled();
  await act(async()=>root.render(<ExportDialog {...props} exportLoading={false}/>));
  expect(div.querySelector('[data-testid=document-export-timing]')).toBe(null);
  await act(async()=>jest.advanceTimersByTime(5000));
  expect(props.handleExportHTML).not.toHaveBeenCalled();
 }finally{jest.useRealTimers();}
});
