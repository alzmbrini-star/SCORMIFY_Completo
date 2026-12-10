import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import AssessmentQuestionReview from './AssessmentQuestionReview';
import StoryboardLearningContext from './StoryboardLearningContext';
const questions=[
 {id:'one',type:'single_choice',prompt:'Escolha',options:[{id:'a',text:'Resposta A',isCorrect:true}],explanation:'Feedback A'},
 {id:'two',type:'multiple_choice',prompt:'Selecione',options:[{id:'a',text:'Resposta B',isCorrect:true},{id:'b',text:'Resposta C',isCorrect:true}]},
 {id:'three',type:'ordering',prompt:'Ordene',items:[{id:'a',text:'Executar'},{id:'b',text:'Preparar'}],correctOrder:['b','a']},
 {id:'four',type:'categorization',prompt:'Classifique',items:[{id:'a',text:'Conferir',correctTarget:'t'}],targets:[{id:'t',label:'Antes'}]},
];
test('all four types and their actual keys appear without assuming options exist',()=>{
 const html=renderToStaticMarkup(<AssessmentQuestionReview questions={questions}/>);
 for(const name of ['Escolha simples','Múltipla seleção','Ordenar etapas','Classificar / arrastar e soltar','Resposta B','Resposta C','Antes','Feedback A'])expect(html).toContain(name);
 expect(html.indexOf('Preparar')).toBeLessThan(html.indexOf('Executar'));
});
test.each(['assessmentActivity','guidedActivity'])('storyboard reviews mixed questions in %s',key=>{
 const slide={[key]:{kind:'assessment',questions}};
 expect(renderToStaticMarkup(<StoryboardLearningContext slide={slide}/>)).toContain('Revisar questões, tipos, gabarito e feedback');
});
