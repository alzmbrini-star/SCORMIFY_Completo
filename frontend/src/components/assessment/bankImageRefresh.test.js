import { assessmentSnapshot, previewBankImages, bankImagePatch } from './bankImageRefresh';
const question = { id:'q1', title:'Primeira', prompt:'Pergunta', points:7, options:[{id:'a',text:'Resposta',isCorrect:true}], explanation:'Feedback', media:null };
const media = {kind:'image',url:'/api/projects/p/assets/image.png',name:'Imagem'};
const config = {title:'Prova',allowSkip:false,adaptiveMode:true,questions:[question,{...question,id:'q2'}]};
const html = '<style>.custom{color:red}</style><script id="assessment-data" type="application/json">'+JSON.stringify({...config,assetBase:'https://example.com'})+'</script><script>originalRuntime()</script>';
const element = {id:'e',x:30,y:40,width:800,height:400,startTime:3,timelineEffects:{entry:'fade'},assessmentConfig:{title:'Prova',textColors:{text:'#123456'},questionIds:['q1','q2']},htmlContent:html};

test.each([false,true])('matches exact IDs, changes only support media, preserves source (%s)', inline=>{
 const input=inline?{...element,assessmentConfig:{...element.assessmentConfig,...config}}:element;
 const before=JSON.stringify(input);
 const result=previewBankImages(input,[{...question,title:'Changed',points:99,options:[],media},{...question,id:'unrelated',media}]);
 expect(result.changes).toHaveLength(1);expect(result.missing).toEqual([2]);
 expect(result.config.questions[0]).toEqual({...question,media});
 expect(result.config.questions[1]).toEqual(config.questions[1]);
 expect(JSON.stringify(input)).toBe(before);
 const patch=bankImagePatch(input,result.config);
 expect(Object.keys(patch).sort()).toEqual(['assessmentConfig','htmlContent']);
 expect(patch.assessmentConfig.textColors).toEqual(element.assessmentConfig.textColors);
 expect(patch.htmlContent).toContain('<style>.custom{color:red}</style>');
 expect(patch.htmlContent).toContain('<script>originalRuntime()</script>');
 expect(patch.htmlContent).toContain('https://example.com');
 expect(assessmentSnapshot({...input,...patch}).questions[0].media).toEqual(media);
 expect(previewBankImages({...input,...patch},[{...question,media}]).changes).toHaveLength(0);
});
test('missing, duplicate, non-image and removed bank media never erase slide images',()=>{
 const input={...element,assessmentConfig:{...config,questions:[{...question,media}]}};
 for(const bank of [[],[question],[{...question,media:{kind:'video',url:'video'}}],[{...question,media},{...question,media}]]){
  expect(previewBankImages(input,bank).config.questions[0].media).toEqual(media);
  expect(previewBankImages(input,bank).changes).toHaveLength(0);
 }
});
test('display-only image preparation query does not cause repeated updates',()=>{
 const input={...element,assessmentConfig:{...config,questions:[{...question,media:{...media,url:media.url+'?astryx_image=v1'}}]}};
 expect(previewBankImages(input,[{...question,media}]).changes).toHaveLength(0);
});
test('data patch escapes script injection and rejects unreadable snapshots without executing scripts',()=>{
 const result=previewBankImages(element,[{...question,media:{...media,name:'</script><script>alert(1)</script>'}}]);
 expect(bankImagePatch(element,result.config).htmlContent).not.toContain('name":"</script>');
 expect(()=>assessmentSnapshot({htmlContent:'<script>throw 1</script>'})).toThrow();
 expect(()=>bankImagePatch({htmlContent:'custom'},config)).toThrow();
});
