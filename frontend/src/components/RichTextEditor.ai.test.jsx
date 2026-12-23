import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import RichTextEditor from './RichTextEditor';

jest.mock('./ui/popover', () => ({
  Popover: ({children}) => <div>{children}</div>,
  PopoverTrigger: ({children}) => <>{children}</>,
  PopoverContent: ({children}) => <div>{children}</div>,
}));
jest.mock('./ui/select', () => ({
  Select: ({children}) => <div>{children}</div>,
  SelectContent: ({children}) => <div>{children}</div>,
  SelectItem: ({children}) => <div>{children}</div>,
  SelectTrigger: ({children}) => <div>{children}</div>,
  SelectValue: () => null,
}));
jest.mock('./ui/button', () => ({Button: ({children, size, variant, ...p}) => <button {...p}>{children}</button>}));
jest.mock('./ui/label', () => ({Label: ({children, ...p}) => <label {...p}>{children}</label>}));
jest.mock('./ui/input', () => ({Input: p => <input {...p}/>}));
jest.mock('./ui/textarea', () => ({Textarea: p => <textarea {...p}/>}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let host, root, oldCommand, oldRaf;

beforeEach(() => {
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  oldCommand = document.execCommand;
  oldRaf = window.requestAnimationFrame;
  document.execCommand = jest.fn(() => false);
  window.requestAnimationFrame = fn => { fn(); return 1; };
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  window.getSelection().removeAllRanges();
  document.execCommand = oldCommand;
  window.requestAnimationFrame = oldRaf;
});

const draft = () => host.querySelector('[contenteditable]');
const preview = () => host.querySelector('[aria-label="Prévia do texto gerado"]');
const click = label => [...host.querySelectorAll('button')].find(button => button.textContent.trim() === label).click();
const setValue = (field, value) => {
  Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), 'value').set.call(field, value);
  field.dispatchEvent(new Event('input', {bubbles: true}));
};
const writePrompt = () => act(() => setValue(host.querySelector('[aria-label="Pedido para gerar texto"]'), 'Escreva um exemplo didático.'));
async function openEditor(onGenerateAI, onChange = jest.fn()) {
  await act(async () => root.render(<RichTextEditor content="<p>Meu rascunho</p>" onGenerateAI={onGenerateAI} onChange={onChange}/>));
  if (onGenerateAI) act(() => click('Gerar com IA'));
}

test('previews generated text without replacing the current draft and inserts only after confirmation', async () => {
  const generate = jest.fn().mockResolvedValue('<h2>Exemplo</h2><p>Texto sugerido.</p>');
  const change = jest.fn();
  await openEditor(generate, change);
  writePrompt();
  await act(async () => click('Gerar'));
  expect(generate).toHaveBeenCalledTimes(1);
  expect(preview().querySelector('h2').textContent).toBe('Exemplo');
  expect(draft().innerHTML).toBe('<p>Meu rascunho</p>');
  expect(change).not.toHaveBeenCalled();
  act(() => draft().focus());
  expect(preview()).not.toBeNull();
  act(() => click('Inserir ao final do rascunho'));
  expect(draft().textContent).toBe('Meu rascunhoExemploTexto sugerido.');
  expect(change).toHaveBeenCalledTimes(1);
  expect(preview()).toBeNull();
});

test('closing the proposal before the request returns keeps the draft and discards late results', async () => {
  let resolve;
  const generate = jest.fn(() => new Promise(done => { resolve = done; }));
  const change = jest.fn();
  await openEditor(generate, change);
  writePrompt();
  act(() => click('Gerar'));
  act(() => click('Fechar'));
  await act(async () => resolve('<p>Proposta atrasada</p>'));
  expect(preview()).toBeNull();
  expect(draft().textContent).toBe('Meu rascunho');
  expect(change).not.toHaveBeenCalled();
});

test('reports an actionable error without clearing the draft', async () => {
  const generate = jest.fn().mockRejectedValue(new Error('Sessão expirada. Entre novamente.'));
  await openEditor(generate);
  writePrompt();
  await act(async () => click('Gerar'));
  expect(host.querySelector('[role="alert"]').textContent).toContain('Sessão expirada');
  expect(draft().textContent).toBe('Meu rascunho');
});

test('lost response offers read-only recovery and leaves the draft unchanged', async () => {
  const generate = jest.fn().mockRejectedValueOnce(Object.assign(new Error('Resposta interrompida'), {textPreviewReceipt:true}))
    .mockResolvedValueOnce('<p>Resultado recuperado.</p>');
  const change = jest.fn();
  await openEditor(generate, change);
  writePrompt();
  await act(async()=>click('Gerar'));
  await act(async()=>click('Consultar resultado — sem gerar'));
  expect(generate).toHaveBeenNthCalledWith(2,'Escreva um exemplo didático.',{recoverOnly:true});
  expect(preview().textContent).toBe('Resultado recuperado.');
  expect(change).not.toHaveBeenCalled();
  expect(draft().textContent).toBe('Meu rascunho');
});

test('preparing a new paid request makes no call until a separate explicit click', async () => {
  const generate = jest.fn().mockRejectedValueOnce(Object.assign(new Error('Falha anterior'), {textPreviewReceipt:true}))
    .mockResolvedValueOnce('<p>Nova proposta.</p>');
  await openEditor(generate);
  writePrompt();
  await act(async()=>click('Gerar'));
  await act(async()=>click('Preparar outro pedido'));
  expect(generate).toHaveBeenCalledTimes(1);
  expect(host.querySelector('[role="alert"]').textContent).toContain('pode consumir créditos');
  await act(async()=>click('Gerar novo pedido'));
  expect(generate).toHaveBeenNthCalledWith(2,'Escreva um exemplo didático.',{newRequest:true});
});

test('formatted paste uses the editor selection and keeps safe table/paragraph formatting', async () => {
  const change = jest.fn();
  await openEditor(undefined, change);
  const range = document.createRange();
  range.selectNodeContents(draft());
  range.collapse(false);
  window.getSelection().removeAllRanges();
  window.getSelection().addRange(range);
  const paste = new Event('paste', {bubbles: true, cancelable: true});
  Object.defineProperty(paste, 'clipboardData', {value: {getData: type => type === 'text/html'
    ? '<style>p { color: red }</style><p><strong>Colado</strong></p><table><tr><td>Dados</td></tr></table>' : ''}});
  act(() => draft().dispatchEvent(paste));
  expect(draft().querySelector('strong').textContent).toBe('Colado');
  expect(draft().querySelector('td').textContent).toBe('Dados');
  expect(draft().querySelector('style')).toBeNull();
  expect(draft().firstElementChild.textContent).toBe('Meu rascunho');
  expect(change).toHaveBeenCalled();
});

test('inserting a URL uses the text selected before moving to the link field', async () => {
  await openEditor();
  const range = document.createRange();
  const text = draft().querySelector('p').firstChild;
  range.setStart(text, 4);
  range.setEnd(text, text.length);
  window.getSelection().removeAllRanges();
  window.getSelection().addRange(range);
  act(() => host.querySelector('[title="Inserir link"]').dispatchEvent(new MouseEvent('mousedown', {bubbles:true})));
  const field = host.querySelector('[placeholder="https://..."]');
  field.focus();
  window.getSelection().removeAllRanges();
  act(() => setValue(field, 'https://example.test/guia'));
  act(() => click('Inserir Link'));
  const link = draft().querySelector('a');
  expect(link.textContent).toBe('rascunho');
  expect(link.getAttribute('href')).toBe('https://example.test/guia');
  expect(draft().textContent).toBe('Meu rascunho');
});

const imagePath = '/api/assets/image-test.jpg';
const embeddedImage = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a6ioAAAAASUVORK5CYII=';
const imageTrigger = () => host.querySelector('button[aria-label="Gerar imagem com IA"]');
const imagePreview = () => host.querySelector('[data-testid="ai-image-preview"]');
const useImage = () => host.querySelector('[data-testid="ai-image-use-btn"]');
const imageEvent = event => act(() => imagePreview().dispatchEvent(new Event(event)));
async function openImageEditor(onGenerateAIImage, onChange = jest.fn(), onSaveAIImageToGallery) {
  await act(async () => root.render(<RichTextEditor content="<p>Meu rascunho</p>" onGenerateAIImage={onGenerateAIImage} onChange={onChange} onSaveAIImageToGallery={onSaveAIImageToGallery}/>));
  act(() => imageTrigger().click());
  act(() => setValue(host.querySelector('[aria-label="Descrição da imagem"]'), 'Ilustração de uma conversa'));
}

test('saving to the Gallery reuses the existing image without inserting it or generating again', async () => {
  const generate = jest.fn().mockResolvedValue({url: imagePath, previewData: embeddedImage, assetId: 'image-test.jpg'});
  const saveToGallery = jest.fn().mockResolvedValue();
  const change = jest.fn();
  await openImageEditor(generate, change, saveToGallery);
  await act(async () => click('Gerar imagem'));
  expect(saveToGallery).not.toHaveBeenCalled();
  imageEvent('load');
  await act(async () => click('Salvar na Galeria'));
  expect(saveToGallery).toHaveBeenCalledTimes(1);
  expect(saveToGallery).toHaveBeenCalledWith({assetId:'image-test.jpg', prompt:'Ilustração de uma conversa'});
  expect(generate).toHaveBeenCalledTimes(1);
  expect(draft().querySelector('img')).toBeNull();
  expect(change).not.toHaveBeenCalled();
  expect(host.textContent).toContain('Imagem guardada na Galeria');
});

test('registers a selected legacy image without editing the saved block', async () => {
  const filename = '12345678-abcd-1234-abcd-0123456789ab.jpg';
  const content = '<p><img src="/api/assets/' + filename + '" alt="Original"></p>';
  const save = jest.fn().mockResolvedValue();
  const change = jest.fn();
  await act(async () => root.render(<RichTextEditor content={content}
    onSaveAIImageToGallery={save} allowSavedImageGallery onChange={change}/>));
  await act(async () => draft().querySelector('img').click());
  await act(async () => click('Salvar imagem selecionada na Galeria'));
  expect(save).toHaveBeenCalledWith({assetId: filename, existing: true});
  expect(change).not.toHaveBeenCalled();
  expect(host.textContent).toContain('Imagem selecionada salva na Galeria');
});

test('opening and hiding the image panel during generation preserves the result without sending another request', async () => {
  let finish;
  const generate = jest.fn(() => new Promise(resolve => { finish = resolve; }));
  const change = jest.fn();
  await openImageEditor(generate, change);
  const button = host.querySelector('[data-testid="ai-image-generate-btn"]');
  act(() => {button.click(); button.click();});
  expect(generate).toHaveBeenCalledTimes(1);
  act(() => click('Ocultar painel de imagem'));
  await act(async () => finish({url: imagePath, previewData: embeddedImage}));
  expect(imagePreview()).toBeNull();
  act(() => imageTrigger().click());
  expect(imagePreview().getAttribute('src')).toContain(imagePath);
  expect(useImage().disabled).toBe(true);
  imageEvent('load');
  act(() => draft().focus());
  expect(useImage().disabled).toBe(false);
  expect(draft().innerHTML).toBe('<p>Meu rascunho</p>');
  expect(change).not.toHaveBeenCalled();
  act(() => useImage().click());
  expect(draft().querySelector('img').getAttribute('src')).toContain(imagePath);
  expect(draft().textContent).toBe('Meu rascunho');
  expect(change).toHaveBeenCalledTimes(1);
});

test('a broken asset address falls back to the already received image, even when inserted later', async () => {
  const generate = jest.fn().mockResolvedValue({url: imagePath, previewData: embeddedImage});
  await openImageEditor(generate);
  await act(async () => click('Gerar imagem'));
  imageEvent('error');
  expect(imagePreview().getAttribute('src')).toBe(embeddedImage);
  expect(draft().querySelector('img')).toBeNull();
  expect(useImage().disabled).toBe(true);
  imageEvent('load');
  act(() => useImage().click());
  expect(draft().querySelector('img').getAttribute('src')).toBe(embeddedImage);
  expect(generate).toHaveBeenCalledTimes(1);
});

test('retrying a failed preview only reloads the saved source, and preparing a new prompt does not call AI', async () => {
  const generate = jest.fn().mockResolvedValue({url: imagePath});
  await openImageEditor(generate);
  await act(async () => click('Gerar imagem'));
  imageEvent('error');
  expect(host.querySelector('[role="alert"]').textContent).toContain('não pôde ser exibida');
  expect(useImage().disabled).toBe(true);
  act(() => click('Recarregar prévia — sem gerar'));
  expect(imagePreview().getAttribute('src')).toContain(imagePath);
  expect(generate).toHaveBeenCalledTimes(1);
  act(() => click('Preparar outro pedido'));
  expect(host.querySelector('[aria-label="Descrição da imagem"]').value).toBe('Ilustração de uma conversa');
  expect(generate).toHaveBeenCalledTimes(1);
  expect(draft().querySelector('img')).toBeNull();
});
