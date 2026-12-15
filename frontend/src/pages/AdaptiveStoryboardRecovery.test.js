import fs from 'fs';
import path from 'path';

test('zero-call recovery uses a separate explicit query and never treats click events as consent',()=>{
 const source=fs.readFileSync(path.join(__dirname,'Agent.jsx'),'utf8');
 expect(source).toContain('reuseOnly = reuseOnly === true');
 expect(source).toContain("reuseOnly?'recover-storyboard-no-ai':'generate-storyboard'");
 expect(source).not.toContain('generate-storyboard${reuseOnly?');
 expect(source).toContain('onClick={()=>handleGenerateStoryboard(true)}');
 expect(source).toContain('Recuperar Storyboard salvo — sem IA ou novas cobranças');
});
