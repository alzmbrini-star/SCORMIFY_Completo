import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import AnalysisRecoveryNotice from './AnalysisRecoveryNotice';
test('interrupted state explains preserved file and explicit paid recovery',()=>{
 const html=renderToStaticMarkup(<AnalysisRecoveryNotice recovery={{status:'interrupted',message:'Execução interrompida'}}/>);
 for(const text of ['rascunho preservado','Retomar análise','Não é necessário reenviar','pode ter consumido créditos','Não há repetição paga automática'])expect(html).toContain(text);
});
test('running and recovered states never ask to repeat a paid call',()=>{
 const html=renderToStaticMarkup(<AnalysisRecoveryNotice recovery={{status:'running',message:'Mesma execução'}}/>);
 expect(html).toContain('Mesma execução');expect(html).not.toContain('Use Retomar');
 expect(renderToStaticMarkup(<AnalysisRecoveryNotice recovery={{status:'recovered'}}/>)).toBe('');
});
