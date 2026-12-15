import fs from 'fs';
import path from 'path';
test('Dashboard offers only approved SlideKiln import, with final-assessment option preserved',()=>{
 const source=fs.readFileSync(path.join(__dirname,'Dashboard.jsx'),'utf8');
 expect(source).toContain('<SlideKilnImport companyId={uploadCompanyId} onComplete={finishPptImport}/>');
 expect(source).toContain('Adicionar avaliações ao final após converter');
 expect(source).toContain('slidekiln-company');
 expect(source).not.toMatch(/convertapi|uploadPPT|pptProvider|processingJobId/i);
 const context=fs.readFileSync(path.join(__dirname,'../contexts/ProjectContext.jsx'),'utf8');
 expect(context).not.toContain('/ppt/upload');
});
