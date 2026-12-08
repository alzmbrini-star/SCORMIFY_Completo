import {applyRichTextPixelSize} from './richTextFontSize';
let root,selection,command;
beforeEach(()=>{
 root=document.createElement('div');root.contentEditable='true';document.body.append(root);selection=window.getSelection();
 command=document.execCommand;
 document.execCommand=jest.fn((name,unused,html)=>{expect(name).toBe('insertHTML');const range=selection.getRangeAt(0);range.deleteContents();range.insertNode(range.createContextualFragment(html));return true;});
});
afterEach(()=>{selection.removeAllRanges();root.remove();document.execCommand=command;});
function choose(start,a,end,b){const r=document.createRange();r.setStart(start,a);r.setEnd(end,b);selection.removeAllRanges();selection.addRange(r);}
test.each([10,12,14,16,18,24,36,40,48,60,72])('%ipx is serialized as exact CSS without changing text or unselected formatting',size=>{
 root.innerHTML='<p style="color:red"><strong>Texto grande</strong> continua</p>';
 const text=root.querySelector('strong').firstChild;choose(text,0,text,text.length);
 expect(applyRichTextPixelSize(root,String(size))).toBe(true);
 expect(root.querySelector('strong span').style.fontSize).toBe(size+'px');
 expect(root.textContent).toBe('Texto grande continua');expect(root.querySelector('p').style.color).toBe('red');
 expect(selection.toString()).toBe('Texto grande');expect(root.querySelector('font')).toBeNull();
});
test('partial old 48px text gets 36px only inside the selected text, preserving links and emphasis',()=>{
 root.innerHTML='<p><a href="https://example.com"><em style="font-size:48px;color:blue">antes meio depois</em></a></p>';
 const text=root.querySelector('em').firstChild;choose(text,6,text,10);
 applyRichTextPixelSize(root,36);
 expect(root.querySelector('em').style.fontSize).toBe('48px');expect(root.querySelector('em span').textContent).toBe('meio');
 expect(root.querySelector('em span').style.fontSize).toBe('36px');expect(root.querySelector('a').getAttribute('href')).toBe('https://example.com');
 expect(root.textContent).toBe('antes meio depois');
});
test('multi-block selection sizes text runs without wrapping paragraphs in inline spans',()=>{
 root.innerHTML='<p><strong>Primeiro</strong></p><ul><li><a href="https://example.com">Segundo</a></li></ul>';
 const first=root.querySelector('strong').firstChild,last=root.querySelector('a').firstChild;choose(first,0,last,last.length);
 applyRichTextPixelSize(root,24);
 expect(root.querySelector('span p,span ul,span li')).toBeNull();expect(root.querySelectorAll('span').length).toBe(2);
 expect(root.querySelector('a').getAttribute('href')).toBe('https://example.com');
});
test('collapsed, outside and invalid selections do not silently change the entire slide',()=>{
 root.innerHTML='<p>Intacto</p>';const before=root.innerHTML,text=root.firstChild.firstChild;choose(text,0,text,0);
 expect(applyRichTextPixelSize(root,36)).toBe(false);choose(text,0,text,7);
 expect(applyRichTextPixelSize(root,400)).toBe(false);expect(root.innerHTML).toBe(before);expect(document.execCommand).not.toHaveBeenCalled();
});
