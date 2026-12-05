import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import ApprovedBudgets from './ApprovedBudgets';
const data={byCompany:{c:{count:1,usd:1,brl:5.5,missingBrl:0}},rows:[{id:'q',companyId:'c',kind:'SlideKiln',label:'Teste',sourceId:'job',approvedAt:'2026-12-05T12:00:00Z',estimatedUsd:1,estimatedBrl:5.5,limitUsd:2,limitBrl:11,exchange:{rate:5.5,asOfDate:'2026-12-04'},status:'failed'}]};
test('approval estimate and ceiling are separate and original FX is shown',()=>{
 const html=renderToStaticMarkup(<ApprovedBudgets data={data} companies={[{companyId:'c',companyName:'Cliente'}]}/>);
 for(const text of ['Cliente','SlideKiln','Limite autorizado','5,50','11,00','2026-12-04','failed','não são cobranças','Não são somados'])expect(html).toContain(text);
 const brl=renderToStaticMarkup(<ApprovedBudgets data={data} currency="USD"/>);expect(brl).toContain('Estimativa BRL');expect(brl).not.toContain('US$');expect(brl).toContain('5,50');
});
test('missing historical values and partial query warnings are explicit',()=>{
 const html=renderToStaticMarkup(<ApprovedBudgets data={{...data,byCompany:{c:{count:1,missingBrl:1}},rows:[{...data.rows[0],estimatedBrl:null}],warnings:['Consulta incompleta']}}/>);
 expect(html).toContain('Não registrado');expect(html).toContain('Consulta incompleta');expect(html).toContain('sem estimativa histórica');
 expect(renderToStaticMarkup(<ApprovedBudgets data={{rows:[],byCompany:{}}}/>)).toContain('Nenhum orçamento aprovado');
});
