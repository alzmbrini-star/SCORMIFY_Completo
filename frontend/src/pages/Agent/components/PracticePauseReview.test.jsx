import React,{act} from 'react';
import {createRoot} from 'react-dom/client';
import Review from './PracticePauseReview';
jest.mock('../../../contexts/AuthContext',()=>({authHeaders:h=>h}));
jest.mock('../../../utils/apiUrl',()=>({getApiUrl:()=>''}));
let host,root;
const spec={kind:'choice',prompt:'Qual é a observação?',options:['Um fato','Uma intenção'],correct:0,feedback:'Relate fatos antes de atribuir intenções.'};
const storyboard={slides:[{practicePause:spec}]},proposal={id:'p1',rows:[{index:0,topic:'Empatia',spec}],previews:['<p>Prévia segura</p>'],message:'Prévia pronta'};
const button=t=>[...host.querySelectorAll('button')].find(b=>b.textContent===t);
beforeEach(()=>{globalThis.IS_REACT_ACT_ENVIRONMENT=true;host=document.createElement('div');document.body.append(host);root=createRoot(host);global.fetch=jest.fn().mockResolvedValue({ok:true,json:async()=>proposal});});
afterEach(async()=>{await act(async()=>root.unmount());host.remove();});
test('opt-in preview never generates media and confirmation requires explicit consent',async()=>{
 const confirmed=jest.fn();await act(async()=>root.render(<Review enabled sessionId="s" storyboard={storyboard} onConfirmed={confirmed}/>));
 expect(fetch).not.toHaveBeenCalled();await act(async()=>button('Preparar prévia das pausas').click());
 expect(JSON.parse(fetch.mock.calls[0][1].body)).toMatchObject({action:'prepare',rows:[{index:0,spec}]});
 expect(host.querySelector('iframe').getAttribute('sandbox')).toBe('allow-scripts');
 expect(button('Confirmar Pausas para praticar').disabled).toBe(true);expect(confirmed).not.toHaveBeenCalledWith(true);
 await act(async()=>host.querySelector('input[type="checkbox"]').click());await act(async()=>button('Confirmar Pausas para praticar').click());
 expect(JSON.parse(fetch.mock.calls[1][1].body)).toMatchObject({action:'confirm',confirm:true,proposalId:'p1'});expect(confirmed).toHaveBeenCalledWith(true);
 await act(async()=>button('Descartar prévia das pausas').click());expect(button('Confirmar Pausas para praticar')).toBeUndefined();expect(confirmed).toHaveBeenLastCalledWith(false);
});
test('off/disabled options and changed storyboard never reuse approval',async()=>{
 const confirmed=jest.fn();await act(async()=>root.render(<Review enabled={false} sessionId="s" storyboard={storyboard} onConfirmed={confirmed}/>));expect(host.textContent).toBe('');
 await act(async()=>root.render(<Review enabled disabled sessionId="s" storyboard={storyboard} onConfirmed={confirmed}/>));expect(button('Preparar prévia das pausas').disabled).toBe(true);expect(fetch).not.toHaveBeenCalled();
 await act(async()=>root.render(<Review enabled sessionId="s" storyboard={storyboard} onConfirmed={confirmed}/>));await act(async()=>button('Preparar prévia das pausas').click());
 await act(async()=>root.render(<Review enabled sessionId="s" storyboard={{slides:[]}} onConfirmed={confirmed}/>));expect(button('Confirmar Pausas para praticar')).toBeUndefined();expect(confirmed).toHaveBeenLastCalledWith(false);
});
