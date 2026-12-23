import React, { useState, useRef, useCallback, useEffect, useId } from 'react';
import { getApiUrl } from '../utils/apiUrl';
import { applyRichTextPixelSize } from '../utils/richTextFontSize';
import { cleanEditorFragment, hasRichText, validRichTextUrl } from '../utils/richTextSafety';
import {CHALK_FONTS,ensureTimelineFonts,bundledFontsInHtml} from '../lib/timelineFonts';
import {EDITOR_EMOJIS,emojiSearch} from '../lib/editorEmojis';
import { 
  Bold, Italic, Underline as UnderlineIcon, Strikethrough,
  AlignLeft, AlignCenter, AlignRight, AlignJustify,
  List, ListOrdered, Link as LinkIcon, Image as ImageIcon,
  Table as TableIcon, Undo, Redo, Heading1, Heading2, Heading3,
  Sparkles, Loader2, Grid3X3, Type, Palette, Trash2, Move, Maximize2, Smile
} from 'lucide-react';
import { Button } from './ui/button';
import { Popover, PopoverContent, PopoverTrigger } from './ui/popover';
import { Input } from './ui/input';
import { Textarea } from './ui/textarea';
import { Label } from './ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select';

// Available fonts — Google Fonts (same set used by the AI Agent design
// templates, loaded in index.html) followed by classic system fonts.
const FONTS = [
  { name: 'Chalk — Cabin Sketch', value: '"Cabin Sketch", cursive' },
  { name: 'Chalk — Fredericka the Great', value: '"Fredericka the Great", serif' },
  { name: 'Inter', value: 'Inter, sans-serif' },
  { name: 'Manrope', value: 'Manrope, sans-serif' },
  { name: 'Sora', value: 'Sora, sans-serif' },
  { name: 'IBM Plex Sans', value: '"IBM Plex Sans", sans-serif' },
  { name: 'Archivo', value: 'Archivo, sans-serif' },
  { name: 'Outfit', value: 'Outfit, sans-serif' },
  { name: 'Poppins', value: 'Poppins, sans-serif' },
  { name: 'Montserrat', value: 'Montserrat, sans-serif' },
  { name: 'Nunito', value: 'Nunito, sans-serif' },
  { name: 'Lato', value: 'Lato, sans-serif' },
  { name: 'Open Sans', value: '"Open Sans", sans-serif' },
  { name: 'Raleway', value: 'Raleway, sans-serif' },
  { name: 'Roboto', value: 'Roboto, sans-serif' },
  { name: 'Source Sans 3', value: '"Source Sans 3", sans-serif' },
  { name: 'Oswald', value: 'Oswald, sans-serif' },
  { name: 'Fraunces', value: 'Fraunces, serif' },
  { name: 'Source Serif 4', value: '"Source Serif 4", serif' },
  { name: 'Playfair Display', value: '"Playfair Display", serif' },
  { name: 'Merriweather', value: 'Merriweather, serif' },
  { name: 'JetBrains Mono', value: '"JetBrains Mono", monospace' },
  { name: 'Arial', value: 'Arial, sans-serif' },
  { name: 'Helvetica', value: 'Helvetica, sans-serif' },
  { name: 'Verdana', value: 'Verdana, sans-serif' },
  { name: 'Tahoma', value: 'Tahoma, sans-serif' },
  { name: 'Trebuchet MS', value: '"Trebuchet MS", sans-serif' },
  { name: 'Georgia', value: 'Georgia, serif' },
  { name: 'Times New Roman', value: '"Times New Roman", serif' },
  { name: 'Courier New', value: '"Courier New", monospace' },
  { name: 'Impact', value: 'Impact, sans-serif' },
  { name: 'Comic Sans MS', value: '"Comic Sans MS", cursive' },
];

// Font sizes
const FONT_SIZES = [
  { name: '10px', value: '10' },
  { name: '12px', value: '12' },
  { name: '14px', value: '14' },
  { name: '16px', value: '16' },
  { name: '18px', value: '18' },
  { name: '24px', value: '24' },
  { name: '36px', value: '36' },
  { name: '40px', value: '40' },
  { name: '48px', value: '48' },
  { name: '60px', value: '60' },
  { name: '72px', value: '72' },
];

// Preset colors
const COLORS = [
  '#FFFFFF', '#000000', '#FF0000', '#00FF00', '#0000FF',
  '#FFFF00', '#FF00FF', '#00FFFF', '#FFA500', '#800080',
  '#008000', '#000080', '#808080', '#C0C0C0', '#FFD700',
  '#22d3ee', '#a855f7', '#ec4899', '#f97316', '#84cc16',
];

const MenuButton = ({ onClick, isActive, disabled, children, title }) => (
  <button
    onMouseDown={e=>e.preventDefault()}
    onClick={(e) => {
      e.preventDefault();
      onClick?.();
    }}
    disabled={disabled}
    title={title}
    type="button"
    className={`p-1.5 rounded hover:bg-slate-700 transition-colors ${
      isActive ? 'bg-slate-700 text-cyan-400' : 'text-slate-300'
    } ${disabled ? 'opacity-50 cursor-not-allowed' : ''}`}
  >
    {children}
  </button>
);

export const RichTextEditor = ({ 
  content, 
  onChange, 
  onGenerateAI,
  onGenerateAIImage,
  onSaveAIImageToGallery,
  allowSavedImageGallery = false,
  isGenerating = false,
  isGeneratingImage = false,
  placeholder = 'Digite ou gere texto com IA...',
  className = ''
}) => {
  const [showAIPrompt, setShowAIPrompt] = useState(false);
  const [aiPrompt, setAIPrompt] = useState('');
  const [aiTextPreview, setAITextPreview] = useState('');
  const [aiTextError, setAITextError] = useState('');
  const [aiTextPending, setAITextPending] = useState(false);
  const [aiTextRecovery, setAITextRecovery] = useState(false);
  const [aiTextNew, setAITextNew] = useState(false);
  const aiTextFlight = useRef(false), aiTextEpoch = useRef(0);
  const [showAIImagePrompt, setShowAIImagePrompt] = useState(false);
  const [aiImagePrompt, setAIImagePrompt] = useState('');
  const [aiImagePreview, setAIImagePreview] = useState(null);
  const [aiImageSource, setAIImageSource] = useState('');
  const [aiImageLoad, setAIImageLoad] = useState('idle');
  const [aiImageRetry, setAIImageRetry] = useState(0);
  const [aiImageError, setAIImageError] = useState('');
  const [aiImagePending, setAIImagePending] = useState(false);
  const aiImageFlight = useRef(false);
  const [aiImageGalleryStatus, setAIImageGalleryStatus] = useState('idle');
  const aiImageGalleryFlight = useRef(false);
  const [linkUrl, setLinkUrl] = useState('');
  const [showLinkInput, setShowLinkInput] = useState(false);
  const [imageUrl, setImageUrl] = useState('');
  const [showImageInput, setShowImageInput] = useState(false);
  const [showTableConfig, setShowTableConfig] = useState(false);
  const [tableRows, setTableRows] = useState(3);
  const [tableCols, setTableCols] = useState(3);
  const [selectedImage, setSelectedImage] = useState(null);
  const [savedImageGallery, setSavedImageGallery] = useState(null);
  const [isResizing, setIsResizing] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0, imgX: 0, imgY: 0 });
  const [resizeStart, setResizeStart] = useState({ x: 0, y: 0, width: 0, height: 0 });
  const [showFontSelect, setShowFontSelect] = useState(false);
  const [showColorPicker, setShowColorPicker] = useState(false);
  const [showFontSizeSelect, setShowFontSizeSelect] = useState(false);
  const [currentFont, setCurrentFont] = useState('Arial, sans-serif');
  const [currentColor, setCurrentColor] = useState('#FFFFFF');
  const [currentFontSize, setCurrentFontSize] = useState('14');
  const [fontSizeNotice, setFontSizeNotice] = useState('');
  const fontSizeRangeRef = useRef(null);
  const linkRangeRef=useRef(null), imageRangeRef=useRef(null), tableRangeRef=useRef(null);
  const fontFamilyRangeRef=useRef(null),emojiRangeRef=useRef(null),emojiHtmlRef=useRef(null);
  const [showEmojiPicker,setShowEmojiPicker]=useState(false),[emojiQuery,setEmojiQuery]=useState(''),[toolbarNotice,setToolbarNotice]=useState('');
  const [customColor, setCustomColor] = useState('#FFFFFF');
  const [imageControlsPosition, setImageControlsPosition] = useState({ top: 0, left: 0, width: 0 });
  const editorRef = useRef(null);
  const lastContentRef = useRef(content);
  const initialContentRef = useRef(content);
  const isMountedRef = useRef(false);
  useEffect(()=>{if(bundledFontsInHtml(content).length)ensureTimelineFonts().catch(()=>setToolbarNotice('Não foi possível carregar as fontes especiais. Confira a conexão e tente novamente.'));},[content]);

  // Normalize legacy HTML4 markup emitted by older `document.execCommand`
  // sessions (or pasted from external rich-text sources) into modern inline
  // CSS. The Aesthetic Analyzer + downstream WCAG sweepers can both reason
  // about inline `style="color:..."`, so converting `<font color="...">`
  // here means every new content save is automatically "modernized".
  //
  // Conversions:
  //   <font color="X">       → <span style="color:X">
  //   <font face="X">        → <span style="font-family:X">
  //   <font size="N">        → <span style="font-size:<Npx>">   (HTML size 1..7)
  //   Any combination of attrs collapses to a single <span style="...">.
  const normalizeLegacyMarkup = useCallback((html) => {
    if (!html || typeof html !== 'string') return html;
    if (!/<font[\s>]/i.test(html)) return html;
    try {
      const doc = new DOMParser().parseFromString(`<body>${html}</body>`, 'text/html');
      // HTML4 size 1..7 maps roughly to 10/13/16/18/24/32/48 px.
      const sizeMap = { '1': '10px', '2': '13px', '3': '16px', '4': '18px', '5': '24px', '6': '32px', '7': '48px' };
      doc.body.querySelectorAll('font').forEach((node) => {
        const span = doc.createElement('span');
        const decls = [];
        const color = node.getAttribute('color');
        const face = node.getAttribute('face');
        const size = node.getAttribute('size');
        if (color) decls.push(`color:${color}`);
        if (face) decls.push(`font-family:${face}`);
        if (size && sizeMap[String(size).trim()]) decls.push(`font-size:${sizeMap[String(size).trim()]}`);
        // Explicit CSS overrides the legacy size attribute and must survive save.
        if (node.getAttribute('style')) decls.push(node.getAttribute('style'));
        if (decls.length) span.setAttribute('style', decls.join(';'));
        // Move children into span
        while (node.firstChild) span.appendChild(node.firstChild);
        node.replaceWith(span);
      });
      return doc.body.innerHTML;
    } catch {
      // If parsing fails, keep the original — better than breaking the editor.
      return html;
    }
  }, []);

  // Switch contentEditable to emit modern inline CSS instead of legacy
  // `<font color>` tags. This MUST run once per editor instance and is
  // safe to repeat (the spec says it's a no-op when already enabled).
  // Browsers: Chrome/Edge/Safari support it; Firefox always uses CSS,
  // so the call simply has no effect there.
  const enableModernStyling = useCallback(() => {
    try {
      document.execCommand('styleWithCSS', false, true);
    } catch {
      /* noop on unsupported browsers */
    }
  }, []);

  // Initialize content on mount - use requestAnimationFrame to avoid React conflicts
  useEffect(() => {
    isMountedRef.current = true;
    enableModernStyling();

    if (editorRef.current && initialContentRef.current) {
      // Normalize ANY pre-existing legacy `<font>` so downstream saves are clean.
      const normalized = normalizeLegacyMarkup(cleanEditorFragment(initialContentRef.current));
      if (normalized !== initialContentRef.current) {
        initialContentRef.current = normalized;
        lastContentRef.current = normalized;
        // Bubble the normalization up so the model is saved without `<font>`.
        // Use a microtask so onChange runs after the parent has mounted.
        Promise.resolve().then(() => {
          if (isMountedRef.current) onChange?.(normalized);
        });
      }
      // Use RAF to ensure this runs outside React's render cycle
      requestAnimationFrame(() => {
        if (isMountedRef.current && editorRef.current) {
          editorRef.current.innerHTML = initialContentRef.current;
        }
      });
    }

    return () => {
      isMountedRef.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Handle content prop changes after init
  useEffect(() => {
    if (!isMountedRef.current) return;

    if (editorRef.current && content !== lastContentRef.current) {
      const normalized = normalizeLegacyMarkup(cleanEditorFragment(content));
      // Use RAF to ensure this runs outside React's render cycle
      requestAnimationFrame(() => {
        if (isMountedRef.current && editorRef.current && normalized !== lastContentRef.current) {
          editorRef.current.innerHTML = normalized;
          lastContentRef.current = normalized;
          // If we modernized, push the cleaner version back up.
          if (normalized !== content) {
            onChange?.(normalized);
          }
        }
      });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [content]);

  // Update image controls position when image is selected
  useEffect(() => {
    if (selectedImage && editorRef.current) {
      const updatePosition = () => {
        const imgRect = selectedImage.getBoundingClientRect();
        const editorRect = editorRef.current.getBoundingClientRect();
        setImageControlsPosition({
          top: imgRect.top - editorRect.top,
          left: imgRect.left - editorRect.left,
          width: imgRect.width,
          height: imgRect.height
        });
      };
      updatePosition();
      // Update on scroll/resize
      window.addEventListener('scroll', updatePosition);
      window.addEventListener('resize', updatePosition);
      return () => {
        window.removeEventListener('scroll', updatePosition);
        window.removeEventListener('resize', updatePosition);
      };
    }
  }, [selectedImage, isResizing]);

  // Delete selected image
  const deleteSelectedImage = useCallback(() => {
    if (!selectedImage || !editorRef.current) return;
    
    // Check if image is inside a wrapper div (for centered images)
    const parentDiv = selectedImage.parentElement;
    if (parentDiv && parentDiv.tagName === 'DIV' && parentDiv.style.textAlign === 'center') {
      parentDiv.remove();
    } else {
      selectedImage.remove();
    }
    
    setSelectedImage(null);
    
    // Update content
    const newContent = editorRef.current.innerHTML;
    lastContentRef.current = newContent;
    onChange?.(newContent);
  }, [selectedImage, onChange]);

  // Change image alignment/wrap
  const changeImageAlignment = useCallback((alignment) => {
    if (!selectedImage || !editorRef.current) return;
    
    const currentSrc = selectedImage.src;
    const currentAlt = selectedImage.alt || 'image';
    const currentWidth = selectedImage.style.width || selectedImage.width;
    const currentMaxWidth = selectedImage.style.maxWidth;
    
    // Store the position to insert at
    const range = document.createRange();
    const parentDiv = selectedImage.parentElement;
    
    // Remove current image and its container if any
    if (parentDiv && parentDiv.tagName === 'DIV' && parentDiv.style.textAlign === 'center') {
      range.setStartBefore(parentDiv);
      parentDiv.remove();
    } else {
      range.setStartBefore(selectedImage);
      selectedImage.remove();
    }
    
    // Set selection to insertion point
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    
    // Create style with preserved width
    const widthStyle = currentWidth ? `width: ${typeof currentWidth === 'number' ? currentWidth + 'px' : currentWidth};` : '';
    const maxWidthStyle = currentMaxWidth || '';
    
    // Create new image with desired alignment
    let newImgHtml;
    switch (alignment) {
      case 'left':
        // Float left - text wraps around on the right
        newImgHtml = `<img src="${currentSrc}" alt="${currentAlt}" class="rtf-image-float-left" style="float: left; ${widthStyle || 'max-width: 45%;'} height: auto; border-radius: 4px; margin: 0 16px 12px 0;" />`;
        break;
      case 'right':
        // Float right - text wraps around on the left
        newImgHtml = `<img src="${currentSrc}" alt="${currentAlt}" class="rtf-image-float-right" style="float: right; ${widthStyle || 'max-width: 45%;'} height: auto; border-radius: 4px; margin: 0 0 12px 16px;" />`;
        break;
      case 'center':
        // Centered image - no text wrap
        newImgHtml = `<div style="text-align: center; width: 100%; margin: 12px 0; clear: both;"><img src="${currentSrc}" alt="${currentAlt}" class="rtf-image-center" style="${widthStyle || 'max-width: 80%;'} height: auto; border-radius: 4px; display: inline-block;" /></div>`;
        break;
      case 'inline':
      default:
        // Inline/block image - no float
        newImgHtml = `<img src="${currentSrc}" alt="${currentAlt}" class="rtf-image-inline" style="${widthStyle || 'max-width: 100%;'} height: auto; border-radius: 4px; margin: 8px 0; display: block; clear: both;" />`;
        break;
    }
    
    // Insert at cursor position
    document.execCommand('insertHTML', false, newImgHtml);
    
    setSelectedImage(null);
    
    // Update content
    const newContent = editorRef.current.innerHTML;
    lastContentRef.current = newContent;
    onChange?.(newContent);
  }, [selectedImage, onChange]);

  // Handle image click for selection
  const handleEditorClick = useCallback((e) => {
    const img = e.target.closest('img');
    if (img && editorRef.current?.contains(img)) {
      e.preventDefault();
      // Remove selection from all images
      editorRef.current.querySelectorAll('img.selected-image').forEach(i => {
        i.classList.remove('selected-image');
      });
      // Select this image
      img.classList.add('selected-image');
      setSelectedImage(img);
    } else if (!e.target.closest('.resize-handle')) {
      // Deselect if clicking outside
      if (selectedImage) {
        selectedImage.classList.remove('selected-image');
        setSelectedImage(null);
      }
    }
  }, [selectedImage]);

  // Handle image resize start
  const handleResizeStart = useCallback((e, direction) => {
    e.preventDefault();
    e.stopPropagation();
    if (!selectedImage) return;
    
    const rect = selectedImage.getBoundingClientRect();
    setIsResizing(true);
    setResizeStart({
      x: e.clientX,
      y: e.clientY,
      width: rect.width,
      height: rect.height,
      direction
    });
  }, [selectedImage]);

  // Handle image drag start
  const handleDragStart = useCallback((e) => {
    e.preventDefault();
    e.stopPropagation();
    if (!selectedImage) return;
    
    // Get current position
    const currentLeft = parseInt(selectedImage.style.left) || 0;
    const currentTop = parseInt(selectedImage.style.top) || 0;
    
    setIsDragging(true);
    setDragStart({
      x: e.clientX,
      y: e.clientY,
      imgX: currentLeft,
      imgY: currentTop
    });
  }, [selectedImage]);

  // Handle mouse move for drag
  useEffect(() => {
    if (!isDragging || !selectedImage) return;

    const handleMouseMove = (e) => {
      const dx = e.clientX - dragStart.x;
      const dy = e.clientY - dragStart.y;
      
      const newX = dragStart.imgX + dx;
      const newY = dragStart.imgY + dy;
      
      // Update position
      selectedImage.style.left = `${newX}px`;
      selectedImage.style.top = `${newY}px`;
    };

    const handleMouseUp = () => {
      setIsDragging(false);
      // Update content after drag
      if (editorRef.current) {
        const newContent = editorRef.current.innerHTML;
        lastContentRef.current = newContent;
        onChange?.(newContent);
      }
    };

    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseup', handleMouseUp);
    
    return () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
    };
  }, [isDragging, selectedImage, dragStart, onChange]);

  // Handle mouse move for resize
  useEffect(() => {
    if (!isResizing || !selectedImage) return;

    const handleMouseMove = (e) => {
      const dx = e.clientX - resizeStart.x;
      const dy = e.clientY - resizeStart.y;
      const aspectRatio = resizeStart.width / resizeStart.height;
      
      let newWidth = resizeStart.width;
      let newHeight = resizeStart.height;
      
      // Maintain aspect ratio while resizing
      if (resizeStart.direction === 'se' || resizeStart.direction === 'corner') {
        newWidth = Math.max(50, resizeStart.width + dx);
        newHeight = newWidth / aspectRatio;
      } else if (resizeStart.direction === 'e') {
        newWidth = Math.max(50, resizeStart.width + dx);
      } else if (resizeStart.direction === 's') {
        newHeight = Math.max(50, resizeStart.height + dy);
      }
      
      selectedImage.style.width = `${newWidth}px`;
      selectedImage.style.height = `${newHeight}px`;
    };

    const handleMouseUp = () => {
      setIsResizing(false);
      // Update content after resize
      if (editorRef.current) {
        const newContent = editorRef.current.innerHTML;
        lastContentRef.current = newContent;
        onChange?.(newContent);
      }
    };

    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseup', handleMouseUp);
    
    return () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
    };
  }, [isResizing, selectedImage, resizeStart, onChange]);

  const saveSelection = useCallback(() => {
    const selection = window.getSelection();
    if (selection && selection.rangeCount > 0) {
      return selection.getRangeAt(0).cloneRange();
    }
    return null;
  }, []);

  const restoreSelection = useCallback((range) => {
    if (range) {
      const selection = window.getSelection();
      if (selection) {
        selection.removeAllRanges();
        selection.addRange(range);
      }
    }
  }, []);

  const scopedSelection=useCallback(()=>{
    const range=saveSelection();return range&&editorRef.current?.contains(range.startContainer)&&editorRef.current?.contains(range.endContainer)?range:null;
  },[saveSelection]);
  const focusAtRange=useCallback(range=>{
    const editor=editorRef.current;if(!editor)return false;editor.focus();
    if(range&&editor.contains(range.startContainer)&&editor.contains(range.endContainer))restoreSelection(range);
    else{const end=document.createRange();end.selectNodeContents(editor);end.collapse(false);restoreSelection(end);}
    return true;
  },[restoreSelection]);
  const notifyDraft = useCallback(() => {
    const html = editorRef.current?.innerHTML;
    if (html !== undefined && html !== lastContentRef.current) {
      lastContentRef.current = html;
      onChange?.(html);
    }
  }, [onChange]);
  const insertFragment = useCallback((html, requestedRange) => {
    if (!html || !focusAtRange(requestedRange)) return false;
    if (!document.execCommand?.('insertHTML', false, html)) {
      const range = scopedSelection();
      if (!range) return false;
      const fragment = range.createContextualFragment(html);
      const last = fragment.lastChild;
      if (!last) return false;
      range.deleteContents();
      range.insertNode(fragment);
      range.setStartAfter(last);
      range.collapse(true);
      restoreSelection(range);
    }
    notifyDraft();
    return true;
  }, [focusAtRange, scopedSelection, restoreSelection, notifyDraft]);
  const insertEmoji=useCallback(emoji=>{
    if(emojiHtmlRef.current!==null&&editorRef.current?.innerHTML!==emojiHtmlRef.current){setToolbarNotice('O texto mudou enquanto o seletor estava aberto. Selecione novamente onde deseja inserir o emoji.');setShowEmojiPicker(false);return;}
    if(!EDITOR_EMOJIS.some(item=>item.value===emoji)||!focusAtRange(emojiRangeRef.current))return;
    enableModernStyling();
    if(!document.execCommand?.('insertText',false,emoji)){
      const selection=window.getSelection(),range=scopedSelection();if(!range)return;
      range.deleteContents();const text=document.createTextNode(emoji);range.insertNode(text);range.setStartAfter(text);range.collapse(true);selection.removeAllRanges();selection.addRange(range);
    }
    emojiRangeRef.current=scopedSelection();setShowEmojiPicker(false);setEmojiQuery('');
    const html=editorRef.current.innerHTML;if(html!==lastContentRef.current){lastContentRef.current=html;onChange?.(html);}
  },[enableModernStyling,focusAtRange,scopedSelection,onChange]);

  // Show the actual size, including old values not present in the preset menu.
  const pxToPresetValue = useCallback((px) => {
    const target = parseFloat(px);
    if (!Number.isFinite(target) || target <= 0) return null;
    return String(Math.round(target * 100) / 100);
  }, []);

  // Sync the toolbar's font-size dropdown with the current caret position.
  // Listens to `selectionchange` events on the document and on every focus
  // movement inside the editor; cheap because we only read computedStyle
  // of one element. Bails out gracefully when the selection isn't inside
  // this editor (avoids cross-instance contamination).
  const syncFontSizeFromSelection = useCallback(() => {
    if (!editorRef.current) return;
    const sel = window.getSelection();
    if (!sel || sel.rangeCount === 0) return;
    const range = sel.getRangeAt(0);
    // Make sure the active selection is inside THIS editor instance.
    if (!editorRef.current.contains(range.startContainer)) return;
    // Walk up to find an element node to inspect (text nodes have no
    // computedStyle on their own).
    let node = range.startContainer;
    if (node.nodeType === Node.TEXT_NODE) node = node.parentElement;
    if (!node || node.nodeType !== Node.ELEMENT_NODE) return;
    try {
      const cs = window.getComputedStyle(node);
      const fs = cs && cs.fontSize;  // e.g. "20px"
      const preset = pxToPresetValue(fs);
      if (preset) {
        setCurrentFontSize((prev) => (prev !== preset ? preset : prev));
      }
    } catch {
      /* noop — DOM may be detached briefly during teardown */
    }
  }, [pxToPresetValue]);

  // Wire selection sync to document-level selectionchange + editor focus.
  // selectionchange fires whenever the caret moves, including arrow keys,
  // clicks, drag-select, and programmatic range changes from execCommand.
  useEffect(() => {
    const handler = () => syncFontSizeFromSelection();
    document.addEventListener('selectionchange', handler);
    return () => document.removeEventListener('selectionchange', handler);
  }, [syncFontSizeFromSelection]);

  const execCommand = useCallback((command, value = null) => {
    if (!focusAtRange(scopedSelection())) return;
    enableModernStyling();
    document.execCommand?.(command, false, value);
    notifyDraft();
  }, [focusAtRange, scopedSelection, enableModernStyling, notifyDraft]);

  const closeAIText = useCallback(() => {
    aiTextEpoch.current += 1;
    setShowAIPrompt(false);
    setAITextPreview('');
    setAITextError('');
    setAITextRecovery(false);
    setAITextNew(false);
  }, []);

  const handleAIGenerate = useCallback(async () => {
    const prompt = aiPrompt.trim();
    if (prompt.length < 3 || prompt.length > 4000 || !onGenerateAI || isGenerating || aiTextFlight.current) return;
    aiTextFlight.current = true;
    const epoch = ++aiTextEpoch.current;
    setAITextPending(true);
    setAITextError('');
    setAITextPreview('');
    try {
      const result = await (aiTextRecovery ? onGenerateAI(prompt, {recoverOnly:true}) :
        aiTextNew ? onGenerateAI(prompt, {newRequest:true}) : onGenerateAI(prompt));
      const generated = cleanEditorFragment(result, {generated:true});
      if (!isMountedRef.current || epoch !== aiTextEpoch.current) return;
      if (!hasRichText(generated)) throw new Error('A resposta não trouxe texto utilizável.');
      setAITextPreview(generated);
      setAITextRecovery(false);
    } catch (error) {
      if (isMountedRef.current && epoch === aiTextEpoch.current) {
        setAITextError(error?.message || 'Falha ao gerar texto. O rascunho foi mantido.');
        setAITextRecovery(Boolean(error?.textPreviewReceipt));
      }
    } finally {
      aiTextFlight.current = false;
      if (isMountedRef.current) {setAITextPending(false);setAITextNew(false);}
    }
  }, [aiPrompt, onGenerateAI, isGenerating, aiTextRecovery, aiTextNew]);

  const insertAIText = useCallback(() => {
    if (!aiTextPreview || !insertFragment(aiTextPreview, null)) return;
    closeAIText();
    setAIPrompt('');
  }, [aiTextPreview, insertFragment, closeAIText]);

  const handleAIImageGenerate = useCallback(async () => {
    const prompt = aiImagePrompt.trim();
    if (!prompt || !onGenerateAIImage || isGeneratingImage || aiImageFlight.current || aiImagePreview) return;
    aiImageFlight.current = true;
    setAIImagePending(true);
    setAIImageError('');
    try {
      const result = await onGenerateAIImage(prompt);
      if (!isMountedRef.current) return;
      const address = validRichTextUrl(result?.url, {image: true});
      const fallback = validRichTextUrl(result?.previewData, {image: true});
      const primary = address.startsWith('/api/') ? getApiUrl() + address : address || fallback;
      if (!primary) throw new Error('Nenhum arquivo de imagem utilizável foi recebido.');
      setAIImageGalleryStatus('idle');
      setAIImagePreview({primary, fallback, prompt, assetId: result?.assetId});
      setAIImageSource(primary);
      setAIImageLoad('loading');
    } catch (error) {
      if (isMountedRef.current) {
        const status = error?.response?.status;
        setAIImageError(status === 401 ? 'Sua sessão expirou. O rascunho foi mantido.'
          : status === 403 ? 'Sua sessão não tem permissão para gerar imagens.'
          : 'Não foi possível confirmar a imagem gerada. O rascunho foi mantido. Nenhuma nova tentativa foi iniciada.');
      }
    } finally {
      aiImageFlight.current = false;
      if (isMountedRef.current) setAIImagePending(false);
    }
  }, [aiImagePrompt, onGenerateAIImage, isGeneratingImage, aiImagePreview]);

  const handleAIImageLoadError = useCallback(() => {
    const fallback = aiImagePreview?.fallback;
    if (fallback && fallback !== aiImageSource) {
      setAIImageSource(fallback);
      setAIImageLoad('loading');
    } else {
      setAIImageLoad('error');
    }
  }, [aiImagePreview, aiImageSource]);

  const reloadAIImagePreview = useCallback(() => {
    if (!aiImagePreview) return;
    setAIImageSource(aiImagePreview.primary);
    setAIImageLoad('loading');
    setAIImageRetry(attempt => attempt + 1);
  }, [aiImagePreview]);

  const handleSaveAIImageToGallery = useCallback(async () => {
    if (!onSaveAIImageToGallery || !aiImagePreview?.assetId || aiImageLoad !== 'ready' ||
        aiImageGalleryFlight.current || aiImageGalleryStatus === 'saved') return;
    aiImageGalleryFlight.current = true;
    setAIImageGalleryStatus('saving');
    try {
      await onSaveAIImageToGallery({assetId: aiImagePreview.assetId, prompt: aiImagePreview.prompt});
      if (isMountedRef.current) setAIImageGalleryStatus('saved');
    } catch {
      if (isMountedRef.current) setAIImageGalleryStatus('error');
    } finally {
      aiImageGalleryFlight.current = false;
    }
  }, [onSaveAIImageToGallery, aiImagePreview, aiImageLoad, aiImageGalleryStatus]);

  const savedAssetId = allowSavedImageGallery && onSaveAIImageToGallery && selectedImage
    ? selectedImage.getAttribute('src')?.match(/\/api\/assets\/([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\.jpg)(?:[?#].*)?$/)?.[1]
    : null;
  const handleSaveSelectedImage = async () => {
    if (!savedAssetId || aiImageGalleryFlight.current) return;
    aiImageGalleryFlight.current = true;
    setSavedImageGallery({id: savedAssetId, status: 'saving'});
    try {
      await onSaveAIImageToGallery({assetId: savedAssetId, existing: true});
      if (isMountedRef.current) setSavedImageGallery({id: savedAssetId, status: 'saved'});
    } catch {
      if (isMountedRef.current) setSavedImageGallery({id: savedAssetId, status: 'error'});
    } finally {
      aiImageGalleryFlight.current = false;
    }
  };

  const handleInsertAIImage = useCallback(() => {
    if (!aiImagePreview || aiImageLoad !== 'ready' || !editorRef.current) return;
    const src = validRichTextUrl(aiImageSource, {image: true});
    if (!src) return;
    const wrapper = document.createElement('div');
    wrapper.style.cssText = 'text-align:center;width:100%;margin:12px 0;clear:both';
    const img = document.createElement('img');
    img.setAttribute('src', src);
    img.alt = aiImagePreview.prompt;
    img.className = 'rtf-image-center ai-generated';
    img.style.cssText = 'max-width:80%;height:auto;border-radius:4px;display:inline-block';
    wrapper.append(img);
    if (!insertFragment(wrapper.outerHTML, null)) return;
    
    // Scroll to the bottom to show the new image
    editorRef.current.scrollTop = editorRef.current.scrollHeight;
    
    setShowAIImagePrompt(false);
    setAIImagePrompt('');
    setAIImagePreview(null);
    setAIImageSource('');
    setAIImageLoad('idle');
  }, [aiImagePreview, aiImageSource, aiImageLoad, insertFragment]);

  const prepareAnotherAIImage = useCallback(() => {
    setAIImagePreview(null);
    setAIImageSource('');
    setAIImageLoad('idle');
    setAIImageError('');
  }, []);

  const addLink = useCallback(() => {
    const href = validRichTextUrl(linkUrl);
    if (!href) {setToolbarNotice('Informe um endereço de link válido.');return;}
    if (!focusAtRange(linkRangeRef.current)) return;
    const range = scopedSelection();
    if (range && !range.collapsed && document.execCommand?.('createLink', false, href)) {
      notifyDraft();
    } else {
      const link = document.createElement('a');
      link.setAttribute('href', href);
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.style.cssText = 'color:#22d3ee;text-decoration:underline';
      if (range && !range.collapsed) link.append(range.cloneContents());
      else link.textContent = href;
      if (!insertFragment(link.outerHTML, range)) return;
    }
    setToolbarNotice('');
    setLinkUrl('');
    setShowLinkInput(false);
  }, [linkUrl, focusAtRange, scopedSelection, notifyDraft, insertFragment]);

  const addImage = useCallback((alignment = 'inline') => {
    const src = validRichTextUrl(imageUrl, {image:true});
    if (!src) {setToolbarNotice('Informe um endereço de imagem válido.');return;}
    const safeSrc = src.replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
    
    let imgHtml;
    switch (alignment) {
      case 'left':
        // Float left - text wraps around on the right
        imgHtml = `<img src="${safeSrc}" alt="Imagem" class="rtf-image-float-left" style="float: left; max-width: 45%; height: auto; border-radius: 4px; margin: 0 16px 12px 0; clear: left;" />`;
        break;
      case 'right':
        // Float right - text wraps around on the left
        imgHtml = `<img src="${safeSrc}" alt="Imagem" class="rtf-image-float-right" style="float: right; max-width: 45%; height: auto; border-radius: 4px; margin: 0 0 12px 16px; clear: right;" />`;
        break;
      case 'center':
        // Centered image - text above and below only
        imgHtml = `<div style="text-align: center; width: 100%; margin: 12px 0; clear: both;"><img src="${safeSrc}" alt="Imagem" class="rtf-image-center" style="max-width: 80%; height: auto; border-radius: 4px; display: inline-block;" /></div>`;
        break;
      case 'inline':
      default:
        // Inline image - follows text flow
        imgHtml = `<img src="${safeSrc}" alt="Imagem" class="rtf-image-inline" style="max-width: 100%; height: auto; border-radius: 4px; margin: 8px 0; display: block;" />`;
        break;
    }
    if (!insertFragment(imgHtml, imageRangeRef.current)) return;
    setToolbarNotice('');
    setImageUrl('');
    setShowImageInput(false);
  }, [imageUrl, insertFragment]);

  const insertTable = useCallback(() => {
    const rows = Math.max(1, Math.min(10, tableRows));
    const cols = Math.max(1, Math.min(10, tableCols));
    
    let headerCells = '';
    let bodyCells = '';
    
    for (let c = 0; c < cols; c++) {
      headerCells += `<th>Coluna ${c + 1}</th>`;
    }
    
    for (let r = 0; r < rows - 1; r++) {
      let rowCells = '';
      for (let c = 0; c < cols; c++) {
        rowCells += `<td>Dado ${r * cols + c + 1}</td>`;
      }
      bodyCells += `<tr>${rowCells}</tr>`;
    }
    
    const table = `<table class="rtf-table"><thead><tr>${headerCells}</tr></thead><tbody>${bodyCells}</tbody></table><p><br></p>`;
    
    if (insertFragment(table, tableRangeRef.current)) setShowTableConfig(false);
  }, [insertFragment, tableRows, tableCols]);

  // Apply font family to selection
  const applyFont = useCallback(async (fontFamily) => {
    const range=fontFamilyRangeRef.current||scopedSelection();
    const source=editorRef.current,expected=source?.innerHTML;
    if(CHALK_FONTS.some(f=>fontFamily.includes(f))){
      try{await ensureTimelineFonts();await document.fonts?.load('24px '+fontFamily);}
      catch(_){setToolbarNotice('Não foi possível carregar a fonte Chalk. Confira a conexão e escolha novamente.');return;}
    }
    if(editorRef.current!==source||editorRef.current?.innerHTML!==expected){setToolbarNotice('O texto mudou durante o carregamento. Selecione o trecho e escolha a fonte novamente.');return;}
    if(!focusAtRange(range))return;
    enableModernStyling();
    document.execCommand('fontName', false, fontFamily);
    setCurrentFont(fontFamily);
    setShowFontSelect(false);
    setToolbarNotice('');

    // Update content
    if (editorRef.current) {
      const newContent = editorRef.current.innerHTML;
      if(newContent!==lastContentRef.current){lastContentRef.current = newContent;onChange?.(newContent);}
    }
  }, [onChange, enableModernStyling,focusAtRange,scopedSelection]);

  // Apply text color to selection
  const applyColor = useCallback((color) => {
    if (editorRef.current) {
      editorRef.current.focus();
    }
    enableModernStyling();
    document.execCommand('foreColor', false, color);
    setCurrentColor(color);
    setShowColorPicker(false);

    // Update content
    if (editorRef.current) {
      const newContent = editorRef.current.innerHTML;
      lastContentRef.current = newContent;
      onChange?.(newContent);
    }
  }, [onChange, enableModernStyling]);

  // Apply font size to selection
  const applyFontSize = useCallback((size) => {
    if (editorRef.current) {
      editorRef.current.focus();
    }
    const saved = fontSizeRangeRef.current;
    if (saved && editorRef.current?.contains(saved.startContainer) && editorRef.current?.contains(saved.endContainer)) restoreSelection(saved);
    if (!applyRichTextPixelSize(editorRef.current, size)) {
      setFontSizeNotice('Selecione o trecho do texto que deseja redimensionar e escolha o tamanho novamente.');
      setShowFontSizeSelect(false);
      return;
    }
    fontSizeRangeRef.current = saveSelection();
    setFontSizeNotice('');
    setCurrentFontSize(size);
    setShowFontSizeSelect(false);

    // Update content
    if (editorRef.current) {
      const newContent = editorRef.current.innerHTML;
      lastContentRef.current = newContent;
      onChange?.(newContent);
    }
    // Sync after the native insertion without rounding to a legacy preset.
    setTimeout(syncFontSizeFromSelection, 0);
  }, [onChange, saveSelection, restoreSelection, syncFontSizeFromSelection]);

  const formatBlock = useCallback((tag) => {
    execCommand('formatBlock', tag);
  }, [execCommand]);

  const handleInput = useCallback((e) => {
    const newContent = e.currentTarget.innerHTML;
    lastContentRef.current = newContent;
    onChange?.(newContent);
  }, [onChange]);

  const handlePaste = useCallback((e) => {
    const dt = e.clipboardData;
    if (!dt) return;
    const html = dt.getData('text/html');
    if (!html) return;
    e.preventDefault();
    const cleaned = normalizeLegacyMarkup(cleanEditorFragment(html));
    if (hasRichText(cleaned)) insertFragment(cleaned, scopedSelection());
    else {
      const text = document.createElement('div');
      text.textContent = dt.getData('text/plain');
      if (text.textContent) insertFragment(text.innerHTML.replace(/\r?\n/g, '<br>'), scopedSelection());
    }
  }, [normalizeLegacyMarkup, insertFragment, scopedSelection]);

  const textBusy = isGenerating || aiTextPending;
  const aiTextPanelId = useId();
  const imageBusy = isGeneratingImage || aiImagePending;
  const aiImagePanelId = useId();
  return (
    <div className={`border rounded-lg overflow-hidden bg-slate-900 ${className}`}>
      {/* Toolbar */}
      <div className="flex flex-wrap items-center gap-0.5 p-2 border-b bg-slate-800/50">
        {/* Keep the panel within the modal so focus changes cannot discard a proposal. */}
        <Button
          variant="ghost"
          size="sm"
          type="button"
          className="gap-1 text-purple-400 hover:text-purple-300 hover:bg-purple-500/20"
          disabled={!onGenerateAI}
          aria-expanded={showAIPrompt}
          aria-controls={showAIPrompt ? aiTextPanelId : undefined}
          onClick={showAIPrompt ? closeAIText : () => setShowAIPrompt(true)}
        >
          {textBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
          Gerar com IA
        </Button>

        <Button
          variant="ghost"
          size="sm"
          type="button"
          className="gap-1 text-cyan-400 hover:text-cyan-300 hover:bg-cyan-500/20"
          disabled={!onGenerateAIImage}
          title="Gerar imagem com IA"
          aria-label="Gerar imagem com IA"
          aria-expanded={showAIImagePrompt}
          aria-controls={showAIImagePrompt ? aiImagePanelId : undefined}
          onClick={() => setShowAIImagePrompt(open => !open)}
        >
          {imageBusy ? <Loader2 className="w-4 h-4 animate-spin" /> : <ImageIcon className="w-4 h-4" />}
          <Sparkles className="w-3 h-3" />
        </Button>

        <div className="w-px h-6 bg-slate-700 mx-1" />
        <Popover open={showEmojiPicker} onOpenChange={setShowEmojiPicker}>
          <PopoverTrigger asChild><button type="button" title="Inserir emoji" aria-label="Inserir emoji" className="p-1.5 rounded hover:bg-slate-700 text-slate-300" onMouseDown={()=>{emojiRangeRef.current=scopedSelection();emojiHtmlRef.current=editorRef.current?.innerHTML;}} onKeyDown={()=>{emojiRangeRef.current=scopedSelection()||emojiRangeRef.current;emojiHtmlRef.current=editorRef.current?.innerHTML;}}><Smile className="w-4 h-4"/></button></PopoverTrigger>
          <PopoverContent className="w-72 max-w-[90vw] bg-slate-800 border-slate-700 p-3"><div className="space-y-2">
            <Label>Inserir emoji</Label><Input aria-label="Buscar emoji" placeholder="Buscar emoji..." value={emojiQuery} onChange={e=>setEmojiQuery(e.target.value)}/>
            <div className="grid grid-cols-6 gap-1 max-h-60 overflow-y-auto">{EDITOR_EMOJIS.filter(item=>emojiSearch(item.label).includes(emojiSearch(emojiQuery))).map(item=><button type="button" key={item.value} title={item.label} aria-label={`Inserir emoji: ${item.label}`} className="rounded p-2 text-xl hover:bg-slate-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-cyan-400" onMouseDown={e=>e.preventDefault()} onClick={()=>insertEmoji(item.value)}>{item.value}</button>)}</div>
            {!EDITOR_EMOJIS.some(item=>emojiSearch(item.label).includes(emojiSearch(emojiQuery)))&&<p role="status" className="text-xs">Nenhum emoji encontrado.</p>}
          </div></PopoverContent>
        </Popover>
        <Popover open={showFontSelect} onOpenChange={open=>{setShowFontSelect(open);if(open)ensureTimelineFonts().catch(()=>setToolbarNotice('Não foi possível carregar as fontes especiais. Confira a conexão.'));}}>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="p-1.5 rounded hover:bg-slate-700 text-slate-300 flex items-center gap-1"
              title="Fonte"
              onMouseDown={()=>{fontFamilyRangeRef.current=scopedSelection();}}
              onKeyDown={()=>{fontFamilyRangeRef.current=scopedSelection()||fontFamilyRangeRef.current;}}
            >
              <Type className="w-4 h-4" />
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-48 bg-slate-800 border-slate-700 p-2">
            <div className="space-y-1">
              <Label className="text-xs text-slate-400">Selecionar Fonte</Label>
              <div className="max-h-64 overflow-y-auto space-y-1">
                {FONTS.map((font) => (
                  <button
                    key={font.name}
                    type="button"
                    onMouseDown={e=>e.preventDefault()}
                    onClick={() => applyFont(font.value)}
                    className={`w-full text-left px-2 py-1.5 rounded text-sm hover:bg-slate-700 ${
                      currentFont === font.value ? 'bg-slate-700 text-cyan-400' : 'text-slate-200'
                    }`}
                    style={{ fontFamily: font.value }}
                  >
                    {font.name}
                  </button>
                ))}
              </div>
            </div>
          </PopoverContent>
        </Popover>

        {/* Color Picker */}
        <Popover open={showColorPicker} onOpenChange={setShowColorPicker}>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="p-1.5 rounded hover:bg-slate-700 text-slate-300 flex items-center gap-1"
              title="Cor do texto"
            >
              <Palette className="w-4 h-4" />
              <div 
                className="w-3 h-3 rounded-sm border border-slate-500" 
                style={{ backgroundColor: currentColor }}
              />
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-56 bg-slate-800 border-slate-700 p-3">
            <div className="space-y-3">
              <Label className="text-xs text-slate-400">Cor do Texto</Label>
              <div className="grid grid-cols-5 gap-1.5">
                {COLORS.map((color) => (
                  <button
                    key={color}
                    type="button"
                    onClick={() => applyColor(color)}
                    className={`w-8 h-8 rounded border-2 transition-transform hover:scale-110 ${
                      currentColor === color ? 'border-cyan-400 ring-2 ring-cyan-400/50' : 'border-slate-600'
                    }`}
                    style={{ backgroundColor: color }}
                    title={color}
                  />
                ))}
              </div>
              <div className="flex items-center gap-2">
                <Input
                  type="color"
                  value={customColor}
                  onChange={(e) => setCustomColor(e.target.value)}
                  className="w-10 h-8 p-0 border-slate-600 cursor-pointer"
                />
                <Input
                  type="text"
                  value={customColor}
                  onChange={(e) => setCustomColor(e.target.value)}
                  placeholder="#FFFFFF"
                  className="flex-1 h-8 bg-slate-900 border-slate-600 text-xs"
                />
                <Button 
                  size="sm" 
                  type="button"
                  onClick={() => applyColor(customColor)}
                  className="h-8 px-2 text-xs"
                >
                  Aplicar
                </Button>
              </div>
            </div>
          </PopoverContent>
        </Popover>

        {/* Font Size Selector */}
        <Popover open={showFontSizeSelect} onOpenChange={setShowFontSizeSelect}>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="p-1.5 rounded hover:bg-slate-700 text-slate-300 flex items-center gap-1 text-xs font-medium min-w-[40px] justify-center"
              title="Tamanho da fonte"
              onMouseDown={() => { fontSizeRangeRef.current = saveSelection(); }}
              onKeyDown={() => { fontSizeRangeRef.current = saveSelection(); }}
            >
              {currentFontSize}px
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-28 max-h-80 overflow-y-auto bg-slate-800 border-slate-700 p-2" onOpenAutoFocus={e=>e.preventDefault()} onCloseAutoFocus={e=>e.preventDefault()}>
            <div className="space-y-1">
              <Label className="text-xs text-slate-400">Tamanho</Label>
              <div className="space-y-1">
                {FONT_SIZES.map((size) => (
                  <button
                    key={size.value}
                    type="button"
                    onClick={() => applyFontSize(size.value)}
                    onMouseDown={e=>e.preventDefault()}
                    className={`w-full text-left px-2 py-1 rounded text-sm hover:bg-slate-700 ${
                      currentFontSize === size.value ? 'bg-slate-700 text-cyan-400' : 'text-slate-200'
                    }`}
                  >
                    {size.name}
                  </button>
                ))}
              </div>
            </div>
          </PopoverContent>
        </Popover>

        <div className="w-px h-6 bg-slate-700 mx-1" />

        {/* Undo/Redo */}
        <MenuButton onClick={() => execCommand('undo')} title="Desfazer">
          <Undo className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => execCommand('redo')} title="Refazer">
          <Redo className="w-4 h-4" />
        </MenuButton>

        <div className="w-px h-6 bg-slate-700 mx-1" />

        {/* Headings */}
        <MenuButton onClick={() => formatBlock('h1')} title="Título 1">
          <Heading1 className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => formatBlock('h2')} title="Título 2">
          <Heading2 className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => formatBlock('h3')} title="Título 3">
          <Heading3 className="w-4 h-4" />
        </MenuButton>

        <div className="w-px h-6 bg-slate-700 mx-1" />

        {/* Text formatting */}
        <MenuButton onClick={() => execCommand('bold')} title="Negrito">
          <Bold className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => execCommand('italic')} title="Itálico">
          <Italic className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => execCommand('underline')} title="Sublinhado">
          <UnderlineIcon className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => execCommand('strikeThrough')} title="Riscado">
          <Strikethrough className="w-4 h-4" />
        </MenuButton>

        <div className="w-px h-6 bg-slate-700 mx-1" />

        {/* Alignment */}
        <MenuButton onClick={() => execCommand('justifyLeft')} title="Alinhar à esquerda">
          <AlignLeft className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => execCommand('justifyCenter')} title="Centralizar">
          <AlignCenter className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => execCommand('justifyRight')} title="Alinhar à direita">
          <AlignRight className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => execCommand('justifyFull')} title="Justificar">
          <AlignJustify className="w-4 h-4" />
        </MenuButton>

        <div className="w-px h-6 bg-slate-700 mx-1" />

        {/* Lists */}
        <MenuButton onClick={() => execCommand('insertUnorderedList')} title="Lista">
          <List className="w-4 h-4" />
        </MenuButton>
        <MenuButton onClick={() => execCommand('insertOrderedList')} title="Lista numerada">
          <ListOrdered className="w-4 h-4" />
        </MenuButton>

        <div className="w-px h-6 bg-slate-700 mx-1" />

        {/* Link */}
        <Popover open={showLinkInput} onOpenChange={setShowLinkInput}>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="p-1.5 rounded hover:bg-slate-700 text-slate-300"
              title="Inserir link"
              onMouseDown={()=>{linkRangeRef.current=scopedSelection();}}
              onKeyDown={()=>{linkRangeRef.current=scopedSelection()||linkRangeRef.current;}}
            >
              <LinkIcon className="w-4 h-4" />
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-64 bg-slate-800 border-slate-700">
            <div className="space-y-2">
              <Input
                value={linkUrl}
                onChange={(e) => setLinkUrl(e.target.value)}
                placeholder="https://..."
                className="bg-slate-900 border-slate-700"
              />
              <Button onClick={addLink} size="sm" type="button" className="w-full">
                Inserir Link
              </Button>
            </div>
          </PopoverContent>
        </Popover>

        {/* Image */}
        <Popover open={showImageInput} onOpenChange={setShowImageInput}>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="p-1.5 rounded hover:bg-slate-700 text-slate-300"
              title="Inserir imagem"
              onMouseDown={()=>{imageRangeRef.current=scopedSelection();}}
              onKeyDown={()=>{imageRangeRef.current=scopedSelection()||imageRangeRef.current;}}
              data-testid="rtf-image-btn"
            >
              <ImageIcon className="w-4 h-4" />
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-80 bg-slate-800 border-slate-700">
            <div className="space-y-3">
              <h4 className="font-medium text-sm text-slate-100">Inserir Imagem</h4>
              <Input
                value={imageUrl}
                onChange={(e) => setImageUrl(e.target.value)}
                placeholder="URL da imagem..."
                className="bg-slate-900 border-slate-700"
                data-testid="rtf-image-url-input"
              />
              
              {/* Image Alignment Options */}
              <div className="space-y-2">
                <Label className="text-xs text-slate-400">Posicionamento</Label>
                <div className="grid grid-cols-2 gap-2">
                  <Button 
                    onClick={() => addImage('inline')} 
                    size="sm" 
                    type="button" 
                    variant="outline"
                    className="text-xs h-auto py-2 flex flex-col items-center gap-1"
                    disabled={!imageUrl.trim()}
                    data-testid="rtf-image-inline-btn"
                  >
                    <div className="w-8 h-6 border border-slate-500 rounded flex items-center justify-center">
                      <div className="w-4 h-3 bg-slate-500 rounded-sm"></div>
                    </div>
                    Em linha
                  </Button>
                  <Button 
                    onClick={() => addImage('center')} 
                    size="sm" 
                    type="button" 
                    variant="outline"
                    className="text-xs h-auto py-2 flex flex-col items-center gap-1"
                    disabled={!imageUrl.trim()}
                    data-testid="rtf-image-center-btn"
                  >
                    <div className="w-8 h-6 border border-slate-500 rounded flex flex-col items-center justify-center gap-0.5">
                      <div className="w-6 h-0.5 bg-slate-600 rounded"></div>
                      <div className="w-4 h-2 bg-cyan-500 rounded-sm"></div>
                      <div className="w-6 h-0.5 bg-slate-600 rounded"></div>
                    </div>
                    Centralizada
                  </Button>
                  <Button 
                    onClick={() => addImage('left')} 
                    size="sm" 
                    type="button" 
                    className="text-xs h-auto py-2 flex flex-col items-center gap-1 bg-cyan-600 hover:bg-cyan-700"
                    disabled={!imageUrl.trim()}
                    data-testid="rtf-image-float-left-btn"
                  >
                    <div className="w-8 h-6 border border-cyan-400 rounded flex items-start gap-0.5 p-0.5">
                      <div className="w-2 h-3 bg-cyan-400 rounded-sm flex-shrink-0"></div>
                      <div className="flex flex-col gap-0.5 flex-1">
                        <div className="w-full h-0.5 bg-slate-400 rounded"></div>
                        <div className="w-full h-0.5 bg-slate-400 rounded"></div>
                        <div className="w-full h-0.5 bg-slate-400 rounded"></div>
                      </div>
                    </div>
                    Flutuar Esquerda
                  </Button>
                  <Button 
                    onClick={() => addImage('right')} 
                    size="sm" 
                    type="button" 
                    className="text-xs h-auto py-2 flex flex-col items-center gap-1 bg-cyan-600 hover:bg-cyan-700"
                    disabled={!imageUrl.trim()}
                    data-testid="rtf-image-float-right-btn"
                  >
                    <div className="w-8 h-6 border border-cyan-400 rounded flex items-start gap-0.5 p-0.5">
                      <div className="flex flex-col gap-0.5 flex-1">
                        <div className="w-full h-0.5 bg-slate-400 rounded"></div>
                        <div className="w-full h-0.5 bg-slate-400 rounded"></div>
                        <div className="w-full h-0.5 bg-slate-400 rounded"></div>
                      </div>
                      <div className="w-2 h-3 bg-cyan-400 rounded-sm flex-shrink-0"></div>
                    </div>
                    Flutuar Direita
                  </Button>
                </div>
              </div>
              
              <div className="border-t border-slate-700 pt-2">
                <p className="text-xs text-slate-400">
                  <strong>Em linha:</strong> segue o fluxo do texto<br/>
                  <strong>Centralizada:</strong> imagem centralizada com texto acima/abaixo<br/>
                  <strong>Flutuar Esquerda/Direita:</strong> texto contorna a imagem
                </p>
              </div>
            </div>
          </PopoverContent>
        </Popover>

        {/* Table */}
        <Popover open={showTableConfig} onOpenChange={setShowTableConfig}>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="p-1.5 rounded hover:bg-slate-700 text-slate-300"
              title="Inserir tabela"
              onMouseDown={()=>{tableRangeRef.current=scopedSelection();}}
              onKeyDown={()=>{tableRangeRef.current=scopedSelection()||tableRangeRef.current;}}
            >
              <TableIcon className="w-4 h-4" />
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-64 bg-slate-800 border-slate-700">
            <div className="space-y-3">
              <h4 className="font-medium text-sm text-slate-100">Configurar Tabela</h4>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label className="text-xs text-slate-400">Linhas</Label>
                  <Input
                    type="number"
                    min={1}
                    max={10}
                    value={tableRows}
                    onChange={(e) => setTableRows(parseInt(e.target.value) || 2)}
                    className="bg-slate-900 border-slate-700 h-8"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-xs text-slate-400">Colunas</Label>
                  <Input
                    type="number"
                    min={1}
                    max={10}
                    value={tableCols}
                    onChange={(e) => setTableCols(parseInt(e.target.value) || 2)}
                    className="bg-slate-900 border-slate-700 h-8"
                  />
                </div>
              </div>
              {/* Visual preview */}
              <div className="flex justify-center py-2">
                <div className="grid gap-0.5" style={{ gridTemplateColumns: `repeat(${Math.min(tableCols, 5)}, 1fr)` }}>
                  {Array.from({ length: Math.min(tableRows, 4) * Math.min(tableCols, 5) }).map((_, i) => (
                    <div 
                      key={i} 
                      className={`w-4 h-3 border border-slate-600 ${i < Math.min(tableCols, 5) ? 'bg-slate-600' : 'bg-slate-700'}`}
                    />
                  ))}
                </div>
              </div>
              <Button onClick={insertTable} size="sm" type="button" className="w-full">
                <Grid3X3 className="w-4 h-4 mr-2" />
                Inserir Tabela
              </Button>
            </div>
          </PopoverContent>
        </Popover>
      </div>

      {showAIPrompt && (
        <section id={aiTextPanelId} aria-label="Geração de texto com IA" className="space-y-3 border-b border-slate-700 bg-slate-800 p-4">
          <h4 className="font-medium text-sm">Descreva o que deseja gerar</h4>
          <Textarea
            value={aiPrompt}
            onChange={(e) => {setAIPrompt(e.target.value);setAITextError('');setAITextPreview('');setAITextRecovery(false);setAITextNew(false);}}
            placeholder="Ex: Crie um texto explicando os benefícios de..."
            aria-label="Pedido para gerar texto"
            maxLength={4000}
            disabled={textBusy}
            className="bg-slate-900 border-slate-700 min-h-[80px]"
          />
          <p className="text-xs text-slate-300">Gerar envia um pedido de texto à IA e pode consumir créditos. Só inserir altera o rascunho.</p>
          {textBusy && <p role="status" className="text-xs text-slate-300">{aiTextRecovery?'Consultando o pedido anterior, sem nova geração…':'Aguardando a proposta de texto. O pedido não será repetido automaticamente.'}</p>}
          {aiTextError && <p role="alert" className="text-sm text-red-300">{aiTextError}</p>}
          {aiTextPreview && <div className="space-y-2">
            <p className="text-xs text-slate-300">Prévia do texto gerado</p>
            <div aria-label="Prévia do texto gerado" className="max-h-52 overflow-auto rounded border p-3 text-sm"
              dangerouslySetInnerHTML={{__html:aiTextPreview}} />
            <Button type="button" onClick={insertAIText}>Inserir ao final do rascunho</Button>
          </div>}
          <div className="flex flex-wrap gap-2">
            <Button onClick={handleAIGenerate} disabled={aiPrompt.trim().length < 3 || textBusy || Boolean(aiTextPreview)}
              type="button" className="bg-purple-600 hover:bg-purple-700">
              {textBusy ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Sparkles className="w-4 h-4 mr-2" />}
              {textBusy ? 'Aguardando…' : aiTextRecovery ? 'Consultar resultado — sem gerar' : aiTextNew ? 'Gerar novo pedido' : 'Gerar'}
            </Button>
            {aiTextRecovery&&!textBusy&&<Button type="button" variant="outline" onClick={()=>{setAITextNew(true);setAITextRecovery(false);setAITextError('Um novo pedido é outra tentativa e pode consumir créditos. Nada foi enviado ainda.');}}>Preparar outro pedido</Button>}
            <Button variant="ghost" type="button" onClick={closeAIText}>Fechar</Button>
          </div>
        </section>
      )}

      {showAIImagePrompt && (
        <section id={aiImagePanelId} aria-label="Geração de imagem com IA"
          className="space-y-3 border-b border-slate-700 bg-slate-800 p-4">
          {!aiImagePreview ? (
            <>
              <h4 className="font-medium text-sm">Gerar imagem com IA</h4>
              <Textarea
                value={aiImagePrompt}
                onChange={event => { setAIImagePrompt(event.target.value); setAIImageError(''); }}
                placeholder="Ex.: Uma ilustração de duas pessoas colaborando no trabalho"
                aria-label="Descrição da imagem"
                disabled={imageBusy}
                className="bg-slate-900 border-slate-700 min-h-[80px]"
                data-testid="ai-image-prompt-input"
              />
              <p className="text-xs text-slate-300">Gerar imagem envia um novo pedido e pode consumir créditos.</p>
              {imageBusy && <p role="status" className="text-sm text-slate-300">Gerando a imagem…</p>}
              {aiImageError && <p role="alert" className="text-sm text-red-300">{aiImageError}</p>}
              <Button onClick={handleAIImageGenerate} disabled={!aiImagePrompt.trim() || imageBusy}
                type="button" className="bg-cyan-600 hover:bg-cyan-700" data-testid="ai-image-generate-btn">
                {imageBusy ? 'Gerando…' : 'Gerar imagem'}
              </Button>
            </>
          ) : (
            <>
              <h4 className="font-medium text-sm">Prévia da imagem</h4>
              {aiImageLoad === 'loading' && <p role="status" className="text-sm text-slate-300">Carregando a imagem já gerada…</p>}
              {aiImageLoad === 'error' ? (
                <p role="alert" className="text-sm text-amber-300">
                  A imagem foi retornada, mas não pôde ser exibida. Recarregar a prévia não gera outra imagem.
                </p>
              ) : (
                <div className="rounded-lg overflow-hidden bg-slate-900 border border-slate-700">
                  <img key={aiImageRetry} src={aiImageSource} alt="Imagem gerada com IA"
                    className="w-full h-auto max-h-64 object-contain"
                    data-testid="ai-image-preview"
                    onLoad={() => setAIImageLoad('ready')}
                    onError={handleAIImageLoadError} />
                </div>
              )}
              <div className="flex flex-wrap gap-2">
                <Button type="button" onClick={handleInsertAIImage} disabled={aiImageLoad !== 'ready' || aiImageGalleryStatus === 'saving'}
                  data-testid="ai-image-use-btn">
                  Inserir imagem no rascunho
                </Button>
                {onSaveAIImageToGallery && aiImagePreview.assetId && (
                  <Button type="button" variant="outline" onClick={handleSaveAIImageToGallery}
                    disabled={aiImageLoad !== 'ready' || ['saving', 'saved'].includes(aiImageGalleryStatus)}>
                    {aiImageGalleryStatus === 'saving' ? 'Salvando na Galeria…'
                      : aiImageGalleryStatus === 'saved' ? 'Salva na Galeria' : 'Salvar na Galeria'}
                  </Button>
                )}
                {aiImageLoad === 'error' && (
                  <Button type="button" variant="outline" onClick={reloadAIImagePreview}>
                    Recarregar prévia — sem gerar
                  </Button>
                )}
                <Button type="button" variant="ghost" onClick={prepareAnotherAIImage}
                  disabled={aiImageGalleryStatus === 'saving'} data-testid="ai-image-edit-btn">
                  Preparar outro pedido
                </Button>
              </div>
              {aiImageGalleryStatus === 'saved' && <p role="status" className="text-sm text-emerald-300">Imagem guardada na Galeria, sem inserir no slide.</p>}
              {aiImageGalleryStatus === 'error' && <p role="alert" className="text-sm text-amber-300">Não foi possível confirmar o salvamento na Galeria. Você pode tentar salvar a mesma imagem novamente, sem gerar outra.</p>}
            </>
          )}
          <Button type="button" variant="ghost" onClick={() => setShowAIImagePrompt(false)}>
            Ocultar painel de imagem
          </Button>
        </section>
      )}

      {fontSizeNotice&&<p role="status" className="px-4 py-2 text-xs text-amber-300">{fontSizeNotice}</p>}
      {toolbarNotice&&<p role="alert" className="px-4 py-2 text-xs text-amber-300">{toolbarNotice}</p>}
      {savedAssetId && (
        <div className="flex flex-wrap items-center gap-2 px-4 py-2">
          <Button type="button" variant="outline" onClick={handleSaveSelectedImage}
            disabled={savedImageGallery?.status === 'saving' ||
              (savedImageGallery?.id === savedAssetId && savedImageGallery.status === 'saved')}>
            {savedImageGallery?.id === savedAssetId && savedImageGallery.status === 'saved'
              ? 'Imagem selecionada salva na Galeria' : 'Salvar imagem selecionada na Galeria'}
          </Button>
          {savedImageGallery?.id === savedAssetId && savedImageGallery.status === 'error' &&
            <p role="alert" className="text-sm text-amber-300">Não foi possível guardar esta imagem do bloco salvo na Galeria.</p>}
        </div>
      )}
      <p className="px-4 py-1 text-[11px] text-slate-400">Selecione o trecho para alterar o tamanho. Os pixels são do slide; o zoom do canvas pode reduzir sua aparência na tela.</p>
      {/* Editor Content */}
      <div className="relative">
        <div
          ref={editorRef}
          contentEditable="true"
          aria-label="Conteúdo do texto formatado"
          onInput={handleInput}
          onPaste={handlePaste}
          onClick={handleEditorClick}
          onMouseDown={(e) => {
            const img = e.target.closest('img.selected-image');
            if (img && selectedImage === img) {
              const rect = img.getBoundingClientRect();
              const x = e.clientX - rect.left;
              const y = e.clientY - rect.top;
              
              // Check if in bottom-right corner (resize zone - 20px)
              if (x > rect.width - 20 && y > rect.height - 20) {
                handleResizeStart(e, 'corner');
              } 
              // Check if it's a floating image - allow drag
              else if (img.classList.contains('floating-image')) {
                handleDragStart(e);
              }
            }
          }}
          className="rich-text-editor p-4 min-h-[300px] outline-none text-slate-100 relative"
          style={{ fontSize: '14px', lineHeight: '1.6', position: 'relative', backgroundColor: 'transparent' }}
          data-placeholder={placeholder}
          suppressContentEditableWarning={true}
        />

        {/* Image Controls Overlay - shown when image is selected */}
        {selectedImage && !isResizing && imageControlsPosition.width > 0 && (
          <div 
            className="absolute pointer-events-none"
            style={{
              top: imageControlsPosition.top,
              left: imageControlsPosition.left,
              width: imageControlsPosition.width,
              height: imageControlsPosition.height
            }}
          >
            {/* Delete Button */}
            <button
              type="button"
              onClick={(e) => {
                e.preventDefault();
                e.stopPropagation();
                deleteSelectedImage();
              }}
              className="absolute -top-3 -right-3 w-7 h-7 bg-red-500 hover:bg-red-600 rounded-full flex items-center justify-center shadow-lg transition-colors pointer-events-auto z-50"
              title="Excluir imagem"
              data-testid="rtf-image-delete-btn"
            >
              <Trash2 className="w-4 h-4 text-white" />
            </button>

            {/* Resize Handle - Bottom Right Corner */}
            <div
              onMouseDown={(e) => {
                e.preventDefault();
                e.stopPropagation();
                handleResizeStart(e, 'corner');
              }}
              className="absolute -bottom-2 -right-2 w-5 h-5 bg-cyan-500 hover:bg-cyan-400 rounded-sm cursor-nwse-resize flex items-center justify-center shadow-lg pointer-events-auto z-50"
              title="Redimensionar"
              data-testid="rtf-image-resize-handle"
            >
              <Maximize2 className="w-3 h-3 text-white" />
            </div>

            {/* Move Indicator for floating images */}
            {selectedImage?.classList?.contains('floating-image') && (
              <div
                onMouseDown={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  handleDragStart(e);
                }}
                className="absolute -top-3 left-1/2 -translate-x-1/2 w-7 h-7 bg-slate-600 hover:bg-slate-500 rounded-full flex items-center justify-center shadow-lg cursor-move pointer-events-auto z-50"
                title="Mover imagem"
                data-testid="rtf-image-move-handle"
              >
                <Move className="w-4 h-4 text-white" />
              </div>
            )}
            
            {/* Alignment/Wrap Controls - Toolbar below image */}
            <div 
              className="absolute -bottom-12 left-1/2 -translate-x-1/2 flex items-center gap-1 bg-slate-800 rounded-lg p-1 shadow-lg pointer-events-auto z-50 border border-slate-700"
            >
              <button
                type="button"
                onClick={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  changeImageAlignment('left');
                }}
                className="w-8 h-8 flex items-center justify-center rounded hover:bg-slate-700 transition-colors"
                title="Alinhar à esquerda (Text Wrap)"
                data-testid="rtf-image-align-left"
              >
                <AlignLeft className="w-4 h-4 text-cyan-400" />
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  changeImageAlignment('center');
                }}
                className="w-8 h-8 flex items-center justify-center rounded hover:bg-slate-700 transition-colors"
                title="Centralizar"
                data-testid="rtf-image-align-center"
              >
                <AlignCenter className="w-4 h-4 text-cyan-400" />
              </button>
              <button
                type="button"
                onClick={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  changeImageAlignment('right');
                }}
                className="w-8 h-8 flex items-center justify-center rounded hover:bg-slate-700 transition-colors"
                title="Alinhar à direita (Text Wrap)"
                data-testid="rtf-image-align-right"
              >
                <AlignRight className="w-4 h-4 text-cyan-400" />
              </button>
              <div className="w-px h-6 bg-slate-600 mx-1" />
              <button
                type="button"
                onClick={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  changeImageAlignment('inline');
                }}
                className="w-8 h-8 flex items-center justify-center rounded hover:bg-slate-700 transition-colors"
                title="Imagem em bloco (sem wrap)"
                data-testid="rtf-image-inline"
              >
                <ImageIcon className="w-4 h-4 text-slate-400" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Custom styles */}
      <style>{`
        .rich-text-editor {
          background-color: transparent !important;
        }
        .rich-text-editor:empty:before {
          content: attr(data-placeholder);
          color: #64748b;
          pointer-events: none;
        }
        .rich-text-editor *,
        .rich-text-editor p,
        .rich-text-editor span,
        .rich-text-editor div,
        .rich-text-editor font,
        .rich-text-editor b,
        .rich-text-editor i,
        .rich-text-editor u,
        .rich-text-editor strong,
        .rich-text-editor em {
          background-color: transparent !important;
          background: transparent !important;
        }
        .rich-text-editor h1 {
          font-size: 1.5rem;
          font-weight: bold;
          margin-bottom: 1rem;
          color: #f1f5f9;
        }
        .rich-text-editor h2 {
          font-size: 1.25rem;
          font-weight: bold;
          margin-bottom: 0.75rem;
          color: #f1f5f9;
        }
        .rich-text-editor h3 {
          font-size: 1.1rem;
          font-weight: bold;
          margin-bottom: 0.5rem;
          color: #f1f5f9;
        }
        .rich-text-editor p {
          margin-bottom: 0.75rem;
        }
        .rich-text-editor ul {
          list-style: disc;
          padding-left: 1.5rem;
          margin-bottom: 0.75rem;
        }
        .rich-text-editor ol {
          list-style: decimal;
          padding-left: 1.5rem;
          margin-bottom: 0.75rem;
        }
        .rich-text-editor li {
          margin-bottom: 0.25rem;
        }
        .rich-text-editor a {
          color: #22d3ee;
          text-decoration: underline;
        }
        .rich-text-editor img {
          max-width: 100%;
          border-radius: 0.25rem;
          margin: 0.5rem 0;
          cursor: pointer;
          transition: box-shadow 0.2s, outline 0.2s;
        }
        .rich-text-editor img:hover {
          outline: 2px dashed #64748b;
          outline-offset: 2px;
        }
        .rich-text-editor img.selected-image {
          outline: 3px solid #22d3ee;
          outline-offset: 2px;
          box-shadow: 0 0 0 4px rgba(34, 211, 238, 0.2);
          cursor: nwse-resize;
        }
        /* Float Left Image - text wraps on right */
        .rich-text-editor img.rtf-image-float-left {
          float: left;
          clear: left;
          margin: 0 16px 12px 0;
          max-width: 45%;
          shape-outside: margin-box;
        }
        .rich-text-editor img.rtf-image-float-left:hover {
          outline: 2px dashed #22d3ee;
          outline-offset: 2px;
        }
        /* Float Right Image - text wraps on left */
        .rich-text-editor img.rtf-image-float-right {
          float: right;
          clear: right;
          margin: 0 0 12px 16px;
          max-width: 45%;
          shape-outside: margin-box;
        }
        .rich-text-editor img.rtf-image-float-right:hover {
          outline: 2px dashed #22d3ee;
          outline-offset: 2px;
        }
        /* Center Image - full width block */
        .rich-text-editor img.rtf-image-center {
          display: inline-block;
          max-width: 80%;
        }
        .rich-text-editor img.rtf-image-center:hover {
          outline: 2px dashed #22d3ee;
          outline-offset: 2px;
        }
        /* Inline Image */
        .rich-text-editor img.rtf-image-inline {
          display: block;
          max-width: 100%;
          margin: 8px 0;
        }
        /* Floating image styles (legacy - absolute positioned) */
        .rich-text-editor img.floating-image {
          position: absolute;
          cursor: move;
          z-index: 10;
          box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
        }
        .rich-text-editor img.floating-image:hover {
          outline: 2px dashed #22d3ee;
          outline-offset: 2px;
        }
        .rich-text-editor img.floating-image.selected-image {
          outline: 3px solid #22d3ee;
          outline-offset: 2px;
          box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3), 0 0 0 4px rgba(34, 211, 238, 0.2);
          cursor: move;
        }
        /* Clear float after floated images */
        .rich-text-editor::after {
          content: '';
          display: table;
          clear: both;
        }
        /* Enhanced Table Styles */
        .rich-text-editor table,
        .rich-text-editor table.rtf-table {
          border-collapse: separate;
          border-spacing: 0;
          width: 100%;
          margin: 1rem 0;
          border-radius: 8px;
          overflow: hidden;
          box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.3), 0 2px 4px -1px rgba(0, 0, 0, 0.2);
        }
        .rich-text-editor th {
          background: linear-gradient(to bottom, #475569, #334155);
          border: none;
          border-bottom: 2px solid #22d3ee;
          padding: 0.75rem 1rem;
          font-weight: 600;
          text-align: left;
          color: #f1f5f9;
          font-size: 0.875rem;
          text-transform: uppercase;
          letter-spacing: 0.05em;
        }
        .rich-text-editor th:first-child {
          border-top-left-radius: 8px;
        }
        .rich-text-editor th:last-child {
          border-top-right-radius: 8px;
        }
        .rich-text-editor td {
          border: none;
          border-bottom: 1px solid #334155;
          padding: 0.75rem 1rem;
          background: #1e293b;
          color: #e2e8f0;
          transition: background-color 0.2s;
        }
        .rich-text-editor tr:hover td {
          background: #263347;
        }
        .rich-text-editor tr:last-child td {
          border-bottom: none;
        }
        .rich-text-editor tr:last-child td:first-child {
          border-bottom-left-radius: 8px;
        }
        .rich-text-editor tr:last-child td:last-child {
          border-bottom-right-radius: 8px;
        }
        .rich-text-editor tr:nth-child(even) td {
          background: #1a2433;
        }
        .rich-text-editor tr:nth-child(even):hover td {
          background: #243247;
        }
        .rich-text-editor strong {
          font-weight: bold;
        }
        .rich-text-editor em {
          font-style: italic;
        }
      `}</style>
    </div>
  );
};

export default RichTextEditor;
