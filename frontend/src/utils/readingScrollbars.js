// Keep the rules aligned with backend/services/reading_scrollbars.py.
export const scrollbarId='scormify-reading-scrollbars-v1';
export function scrollbarStyle(selector){return '<style id="'+scrollbarId+'">'+`
SELECTOR{scrollbar-width:thin;scrollbar-color:#788797 transparent}
SELECTOR::-webkit-scrollbar{width:6px;height:6px}
SELECTOR::-webkit-scrollbar-track{background:transparent}
SELECTOR::-webkit-scrollbar-thumb{background:#788797;border-radius:999px}
SELECTOR::-webkit-scrollbar-thumb:hover{background:#546879}
SELECTOR::-webkit-scrollbar-button{display:none;width:0;height:0}
@media(forced-colors:active){SELECTOR{scrollbar-color:auto}}
`.replaceAll('SELECTOR',selector)+'</style>';}
