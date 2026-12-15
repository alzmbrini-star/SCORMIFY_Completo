import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import IntegrationsHealthPanel from './IntegrationsHealthPanel';
jest.mock('../contexts/AuthContext',()=>({authHeaders:()=>({})}));
jest.mock('../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('../components/ui/button',()=>({Button:({children,...props})=><button {...props}>{children}</button>}));
jest.mock('../components/ui/card',()=>({Card:({children,...props})=><div {...props}>{children}</div>}));
jest.mock('../components/ui/badge',()=>({Badge:({children})=><span>{children}</span>}));
let host,root;
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host)});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();jest.restoreAllMocks()});
test('SlideKiln replaces retired provider, distinguishes configured from online and never converts',async()=>{
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>({integrations:{slidekiln:{status:'configured',note:'Saldo e cotas não consultados; nenhuma conversão iniciada.'},convertapi:{status:'ok',balance:{secondsLeft:100}}},overall:'ok'})}));
 await act(async()=>root.render(<IntegrationsHealthPanel/>));
 const card=host.querySelector('[data-testid="integration-card-slidekiln"]');
 expect(card.textContent).toContain('SlideKiln');expect(card.textContent).toContain('Configurado');
 expect(card.textContent).toContain('Saldo e cotas não consultados');expect(card.textContent).not.toContain('Online');
 expect(host.textContent).not.toContain('ConvertAPI');expect(host.querySelector('[data-testid="integration-card-convertapi"]')).toBeNull();
 expect(fetch).toHaveBeenCalledTimes(1);expect(fetch.mock.calls[0][0]).toBe('/api/admin/integrations-health');
 expect(fetch.mock.calls[0][1].method).toBeUndefined();
});
test('missing SlideKiln key is not shown as an operational connection',async()=>{
 global.fetch=jest.fn(async()=>({ok:true,json:async()=>({integrations:{slidekiln:{status:'not_configured',error:'Configure SLIDEKILN_API_KEY no servidor.'}},overall:'ok'})}));
 await act(async()=>root.render(<IntegrationsHealthPanel/>));
 const card=host.querySelector('[data-testid="integration-card-slidekiln"]');
 expect(card.textContent).toContain('Nao configurado');expect(card.textContent).toContain('SLIDEKILN_API_KEY');
 expect(fetch).toHaveBeenCalledTimes(1);
});
