import React from 'react';
import DOMPurify from 'dompurify';
import {getApiUrl} from '../../../utils/apiUrl';
import {didacticPptxFit} from '../../../lib/didacticPptxFit';
export function pptxPreviewDocument(content){
 const body=DOMPurify.sanitize(content||'').replace(/src="\/api\/projects\//g,'src="'+getApiUrl()+'/api/projects/');
 return '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>html,body{margin:0;padding:0;background:#101a30}img{display:block}p{margin:0}</style><body>'+body+'<script>'+didacticPptxFit+'</script></body></html>';
}
export default function DidacticPptxPreview({slide}){
 return <section className="space-y-2" data-testid="didactic-pptx-preview">
  <p className="text-xs text-cyan-200">Slide original {slide.originalSlide} · formas e objetos agrupados. Confira fontes e quebras; esta prévia é estática.</p>
  <iframe title={'Composição PPTX: '+slide.title} sandbox="allow-scripts" srcDoc={pptxPreviewDocument(slide.elements?.map(e=>e.content||'').join(''))} className="block w-full h-[540px] rounded border border-cyan-700" />
 </section>;
}
