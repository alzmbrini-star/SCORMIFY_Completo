import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import axios from 'axios';
import CostReportPanel from './CostReportPanel';
jest.mock('axios');
jest.mock('@/lib/utils',()=>({cn:(...classes)=>classes.filter(Boolean).join(' ')}),{virtual:true});
jest.mock('../ui/dialog',()=>({
 Dialog:({open,children})=>open?<div>{children}</div>:null,
 DialogContent:({children,...props})=><div {...props}>{children}</div>,
 DialogHeader:({children})=><div>{children}</div>,DialogTitle:({children})=><h2>{children}</h2>,
 DialogFooter:({children})=><div>{children}</div>,DialogDescription:({children})=><p>{children}</p>,
}));
jest.mock('../../utils/apiUrl',()=>({getApiUrl:()=>''}));
jest.mock('sonner',()=>({toast:{success:jest.fn(),error:jest.fn()}}));
const report={companies:[{companyId:'c',companyName:'Cliente',projects:{total:44},tutor:{total:15,brl:0.38,usd:0.08},totalBrl:0.38,totalUsd:0.08,approvedBudgets:{count:9,brl:30.23}}],pricing:{usdToBrl:5},approvedBudgets:{byCompany:{c:{count:9,brl:30.23,missingBrl:1}},rows:[]},usageWarnings:['Consulta parcial de teste']};
let root,host;
beforeEach(()=>{global.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);axios.get.mockResolvedValue({data:report});axios.put.mockResolvedValue({});});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();jest.clearAllMocks();});
test('partial tracked usage and approvals remain separate, BRL-only, without invented spend',async()=>{
 await act(async()=>root.render(<CostReportPanel/>));
 const usage=host.querySelector('[data-testid="cost-grand-total"]');
 expect(usage.textContent).toContain('estimativa parcial');expect(usage.textContent).toContain('0,38');
 expect(usage.textContent).not.toContain('30,23');expect(usage.textContent).toContain('não apurado');
 expect(host.querySelector('[data-testid="cost-approved-summary"]').textContent).toContain('30,23');
 expect(host.textContent).toContain('sem estimativa histórica');expect(host.textContent).toContain('Consulta parcial de teste');
 expect(host.textContent).not.toContain('US$');expect(host.textContent).not.toContain('Custo total estimado');
 expect(host.querySelector('[data-testid="cost-currency-USD"]')).toBeNull();
 expect(axios.put).not.toHaveBeenCalled();
});
test('pricing displays BRL and saves original USD reference without double conversion',async()=>{
 await act(async()=>root.render(<CostReportPanel/>));
 axios.get.mockResolvedValue({data:{rates:{tutor:0.005},usdToBrl:5,defaults:{tutor:0.005},defaultUsdToBrl:5,kreaOverrides:{},kreaCatalog:[]}});
 await act(async()=>host.querySelector('[data-testid="cost-edit-pricing-btn"]').click());
 expect(document.querySelector('[data-testid="pricing-rate-tutor"]').value).toBe('0.025');
 await act(async()=>document.querySelector('[data-testid="pricing-save-btn"]').click());
 expect(axios.put).toHaveBeenCalledWith('/api/admin/cost-pricing',{rates:{tutor:0.005},usdToBrl:5,kreaOverrides:{}});
});
