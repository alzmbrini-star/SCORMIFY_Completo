// Apply an exact logical-pixel size, not the browser's legacy HTML sizes 1..7.
// Keep native editing undo and preserve inline markup/links and block structure.
export function applyRichTextPixelSize(root, pixels, selection = window.getSelection()) {
  const size = Number(pixels);
  if (!root || !Number.isFinite(size) || size < 8 || size > 96 || !selection?.rangeCount) return false;
  const range = selection.getRangeAt(0);
  if (range.collapsed || !root.contains(range.startContainer) || !root.contains(range.endContainer)) return false;
  const doc = root.ownerDocument;
  const prefix = range.cloneRange();prefix.selectNodeContents(root);prefix.setEnd(range.startContainer,range.startOffset);
  const start = prefix.toString().length, length = range.toString().length;
  if (!length) return false;
  const fragment = range.cloneContents(), walker = doc.createTreeWalker(fragment, 4), nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  nodes.forEach(node => {const span=doc.createElement('span');span.style.fontSize=size+'px';node.replaceWith(span);span.appendChild(node);});
  const holder=doc.createElement('div');holder.appendChild(fragment);
  // cloneContents omits ancestors when selecting inside a bold/link/span run.
  // Native insertion can remove that now-empty ancestor, so carry its inline
  // semantics in the inserted fragment rather than relying on browser merging.
  let ancestor=range.commonAncestorContainer;
  if(ancestor.nodeType===3)ancestor=ancestor.parentElement;
  while(ancestor && ancestor!==root && /^(SPAN|STRONG|B|EM|I|U|S|STRIKE|DEL|INS|MARK|SMALL|SUB|SUP|A|FONT|CODE)$/.test(ancestor.tagName)){
    const copy=ancestor.cloneNode(false);copy.removeAttribute('id');
    while(holder.firstChild)copy.appendChild(holder.firstChild);
    holder.appendChild(copy);ancestor=ancestor.parentElement;
  }
  if (!doc.execCommand('insertHTML',false,holder.innerHTML)) return false;
  // insertHTML collapses the caret in some browsers. Retain the selected text
  // so another size/color can be chosen without changing unselected content.
  const texts=doc.createTreeWalker(root,4);let offset=0,first=null,last=null;
  while(texts.nextNode()){
    const node=texts.currentNode,next=offset+node.length;
    if(!first && start>=offset && start<next)first=[node,start-offset];
    if(start+length>offset && start+length<=next){last=[node,start+length-offset];break;}
    offset=next;
  }
  if(first&&last){const selected=doc.createRange();selected.setStart(...first);selected.setEnd(...last);selection.removeAllRanges();selection.addRange(selected);}
  return true;
}
