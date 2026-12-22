import React, { useRef, useState, useEffect, useCallback } from 'react';
import motion from '../../lib/timelineMotion';
import NativeTextBlocks from './NativeTextBlocks';
import useAnnotationMovement from './useAnnotationMovement';
import {readyTimelineFonts} from '../../lib/timelineFonts';
import { assessmentFrameDocument, assessmentFrameSandbox, assessmentFrameAllow } from '../assessment/assessmentFrame';
import { useProject } from '../../contexts/ProjectContext';
import { Trash2, Move, RotateCw } from 'lucide-react';
import { sanitizeHtmlForDisplay, getRtfContentStyles, wrapInteractiveFullbleed } from '../../utils/htmlUtils';
import { withEditorialColorProbe } from '../../utils/editorialColorProbe';
import ScenarioPlayer from '../scenario/ScenarioPlayer';
import { getAnimationInitialStyle, getAnimationFinalStyle, getAnimationTransition } from '../../lib/animations';

import { getApiUrl } from '../../utils/apiUrl';
import { resolveHtmlAssetUrls, resolveSlideAssetUrl } from '../../utils/htmlAssetUrls';
import { fitPptxElement } from '../../utils/didacticPptxViewport';
import { hostedVideoQuizConfig } from '../../utils/videoQuizHostedDocument';
import { imageShadowStyle } from '../../utils/imageShadow';
const API_URL = getApiUrl();

const getAssetUrl = (src) => resolveSlideAssetUrl(src, API_URL);

// Helper to resolve all asset URLs in HTML content
const resolveHtmlContentUrls = (htmlContent) => {
  return resolveHtmlAssetUrls(htmlContent, API_URL);
};

// Debounce helper
const debounce = (func, wait) => {
  let timeout;
  return (...args) => {
    clearTimeout(timeout);
    timeout = setTimeout(() => func(...args), wait);
  };
};

const SlideCanvas = ({
  slide,
  selectedElementId,
  onSelectElement,
  onSelectAnnotation,
  selectedAnnotationId: selectedAnnotationIdProp,
  onUpdateElement,
  onDeleteElement,
  onCopyElement,
  onPasteElement,
  copiedElement,
  annotationMode,
  annotationColor = '#EF4444',
  annotationStrokeWidth = 2,
  timelineTime = 0,
  timelineIsPlaying = false,
  onEditHtmlElement, // New prop for editing HTML elements
}) => {
  const canvasRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);
  const [isResizing, setIsResizing] = useState(false);
  const [resizeHandle, setResizeHandle] = useState(null);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [elementStart, setElementStart] = useState({ x: 0, y: 0, width: 0, height: 0 });
  const [isDrawing, setIsDrawing] = useState(false);
  const [annotationPoints, setAnnotationPoints] = useState([]);
  // Track pending update for final save
  const pendingUpdateRef = useRef(null);
  // Pointer-up must stop the interaction synchronously. Persisting the final
  // coordinates can take a moment, and React state alone leaves a window in
  // which later pointermove events keep dragging the element after release.
  const interactionActiveRef = useRef(false);
  const interactionSequenceRef = useRef(0);
  const activeElementIdRef = useRef(null);
  const interactionStartRef = useRef(null);
  // HTML elements render inside iframes. Native pointer capture keeps the
  // editor receiving move/up events even when the cursor crosses that iframe.
  const capturedPointerRef = useRef({ target: null, pointerId: null });
  const [editingElementId, setEditingElementId] = useState(null);
  const [editingText, setEditingText] = useState('');
  const textareaRef = useRef(null);
  const [scale, setScale] = useState(1);
  const [localSelectedAnnotationId, setLocalSelectedAnnotationId] = useState(null);
  const selectedAnnotationId=selectedAnnotationIdProp===undefined?localSelectedAnnotationId:selectedAnnotationIdProp;
  const setSelectedAnnotationId=useCallback(id=>{setLocalSelectedAnnotationId(id);onSelectAnnotation?.(id);},[onSelectAnnotation]);
  
  // Local state for element positions during drag/resize (optimistic updates)
  const [localElementUpdates, setLocalElementUpdates] = useState({});

  const { addAnnotation, deleteAnnotation, updateAnnotation } = useProject();

  const canvasWidth = slide?.width || 960;
  const canvasHeight = slide?.height || 540;
  const isComicReader = !!slide?.elements?.some(element => element.type === 'html' &&
    (Number(element.comicCourseVersion) >= 4 || element.htmlContent?.includes('data-comic-reader="v4"')));
  const [fittedComicWidth,setFittedComicWidth] = useState(null);
  useEffect(() => {
    if (!isComicReader) { setFittedComicWidth(null); return; }
    const viewport=canvasRef.current?.parentElement;
    if (!viewport) return;
    const fit=()=>{
      const css=getComputedStyle(viewport),n=value=>parseFloat(value)||0;
      const width=viewport.clientWidth-n(css.paddingLeft)-n(css.paddingRight);
      const height=viewport.clientHeight-n(css.paddingTop)-n(css.paddingBottom);
      if (width>0&&height>0) setFittedComicWidth(Math.min(Number(canvasWidth),width,height*canvasWidth/canvasHeight));
    };
    fit();const observer=new ResizeObserver(fit);observer.observe(viewport);
    window.addEventListener('resize',fit);
    return ()=>{observer.disconnect();window.removeEventListener('resize',fit);};
  },[isComicReader,canvasWidth,canvasHeight]);
  useEffect(()=>{if(slide)readyTimelineFonts([slide]).catch(()=>{});},[slide]);

  // Calculate scale when canvas size changes
  useEffect(() => {
    const updateScale = () => {
      if (canvasRef.current) {
        const rect = canvasRef.current.getBoundingClientRect();
        if (rect.width > 0) setScale(rect.width / canvasWidth);
      }
    };
    updateScale();
    window.addEventListener('resize', updateScale);
    const observer = new ResizeObserver(updateScale);
    if (canvasRef.current) observer.observe(canvasRef.current);
    return () => {
      window.removeEventListener('resize', updateScale);
      observer.disconnect();
    };
  }, [canvasWidth,canvasHeight,fittedComicWidth]);

  // Focus textarea and place cursor at end when editing starts
  useEffect(() => {
    if (editingElementId && textareaRef.current) {
      const ta = textareaRef.current;
      ta.focus();
      const len = ta.value.length;
      ta.setSelectionRange(len, len);
    }
  }, [editingElementId]);

  const getCanvasCoords = useCallback((e) => {
    if (!canvasRef.current) return { x: 0, y: 0 };
    const rect = canvasRef.current.getBoundingClientRect();
    // Calculate scale dynamically for accurate coordinates
    const currentScale = rect.width / canvasWidth;
    return {
      x: (e.clientX - rect.left) / currentScale,
      y: (e.clientY - rect.top) / currentScale,
    };
  }, [canvasWidth]);

  const shapeMovement=useAnnotationMovement({slide,annotationMode,timelineIsPlaying,getCanvasCoords,onSelectElement,onSelectAnnotation:setSelectedAnnotationId,save:updateAnnotation});

  const capturePointer = useCallback((e) => {
    if (typeof e.pointerId !== 'number' || !e.currentTarget?.setPointerCapture) return;

    try {
      e.currentTarget.setPointerCapture(e.pointerId);
      capturedPointerRef.current = {
        target: e.currentTarget,
        pointerId: e.pointerId,
      };
    } catch {
      // Some embedded browsers do not implement pointer capture completely.
      // The window listeners below remain as a safe fallback.
      capturedPointerRef.current = { target: null, pointerId: null };
    }
  }, []);

  const releaseCapturedPointer = useCallback(() => {
    const { target, pointerId } = capturedPointerRef.current;
    capturedPointerRef.current = { target: null, pointerId: null };

    if (target && typeof pointerId === 'number' && target.releasePointerCapture) {
      try {
        if (!target.hasPointerCapture || target.hasPointerCapture(pointerId)) {
          target.releasePointerCapture(pointerId);
        }
      } catch {
        // Pointer capture may already have been released automatically.
      }
    }
  }, []);

  const handleElementPointerDown = useCallback((e, element) => {
    if (annotationMode || element.locked) return;
    if (typeof e.button === 'number' && e.button !== 0) return;
    
    e.stopPropagation();
    // Do not cancel a mouse pointerdown: canceling it suppresses the browser's
    // native click/double-click sequence, which text elements use to enter
    // editing mode. Touch and pen still need preventDefault to avoid scrolling.
    if (e.pointerType !== 'mouse') e.preventDefault();
    capturePointer(e);
    
    onSelectElement(element.id);
    setSelectedAnnotationId(null);
    
    const coords = getCanvasCoords(e);
    interactionSequenceRef.current += 1;
    interactionActiveRef.current = true;
    activeElementIdRef.current = element.id;
    interactionStartRef.current = {
      dragStart: coords,
      elementStart: {
        x: element.x,
        y: element.y,
        width: element.width,
        height: element.height,
      },
      resizeHandle: null,
    };
    pendingUpdateRef.current = null;
    setIsDragging(true);
    setIsResizing(false);
    setResizeHandle(null);
    setDragStart(coords);
    setElementStart({
      x: element.x,
      y: element.y,
      width: element.width,
      height: element.height,
    });
  }, [annotationMode, capturePointer, getCanvasCoords, onSelectElement]);

  const handleResizePointerDown = useCallback((e, element, handle) => {
    if (typeof e.button === 'number' && e.button !== 0) return;
    e.stopPropagation();
    e.preventDefault();
    capturePointer(e);
    
    const coords = getCanvasCoords(e);
    interactionSequenceRef.current += 1;
    interactionActiveRef.current = true;
    activeElementIdRef.current = element.id;
    interactionStartRef.current = {
      dragStart: coords,
      elementStart: {
        x: element.x,
        y: element.y,
        width: element.width,
        height: element.height,
      },
      resizeHandle: handle,
    };
    pendingUpdateRef.current = null;
    setIsDragging(false);
    setIsResizing(true);
    setResizeHandle(handle);
    setDragStart(coords);
    setElementStart({
      x: element.x,
      y: element.y,
      width: element.width,
      height: element.height,
    });
  }, [capturePointer, getCanvasCoords]);

  const handlePointerMove = useCallback((e) => {
    if (!canvasRef.current) return;

    const activePointerId = capturedPointerRef.current.pointerId;
    if (
      typeof activePointerId === 'number'
      && typeof e.pointerId === 'number'
      && e.pointerId !== activePointerId
    ) return;

    // Ignore every move received after pointer-up, even while the asynchronous
    // save from the previous interaction is still pending.
    if ((isDragging || isResizing || isDrawing) && !interactionActiveRef.current) return;
    
    const coords = getCanvasCoords(e);

    // Drawing annotations
    if (isDrawing && annotationMode) {
      if (annotationMode === 'freehand') {
        // For freehand, collect all points
        setAnnotationPoints(prev => [...prev, coords]);
      } else {
        // For shapes (arrow, circle, rectangle), just update end point
        setAnnotationPoints(prev => {
          if (prev.length === 0) return [coords];
          return [prev[0], coords];
        });
      }
      return;
    }

    // Dragging element - use local state only, API call happens on mouseUp
    const activeElementId = activeElementIdRef.current || selectedElementId;
    const activeDragStart = interactionStartRef.current?.dragStart || dragStart;
    const activeElementStart = interactionStartRef.current?.elementStart || elementStart;
    const activeResizeHandle = interactionStartRef.current?.resizeHandle || resizeHandle;

    if (isDragging && activeElementId) {
      const deltaX = coords.x - activeDragStart.x;
      const deltaY = coords.y - activeDragStart.y;
      
      const newX = Math.max(0, Math.min(canvasWidth - activeElementStart.width, activeElementStart.x + deltaX));
      const newY = Math.max(0, Math.min(canvasHeight - activeElementStart.height, activeElementStart.y + deltaY));
      
      // Store pending update for mouseUp and update local state immediately (no API call)
      pendingUpdateRef.current = { x: newX, y: newY };
      setLocalElementUpdates(prev => ({
        ...prev,
        [activeElementId]: { ...prev[activeElementId], x: newX, y: newY }
      }));
    }

    // Resizing element - use local state only, API call happens on mouseUp
    if (isResizing && activeElementId) {
      const deltaX = coords.x - activeDragStart.x;
      const deltaY = coords.y - activeDragStart.y;
      const minSize = 30;

      let newX = activeElementStart.x;
      let newY = activeElementStart.y;
      let newWidth = activeElementStart.width;
      let newHeight = activeElementStart.height;

      switch (activeResizeHandle) {
        case 'se':
          newWidth = Math.max(minSize, activeElementStart.width + deltaX);
          newHeight = Math.max(minSize, activeElementStart.height + deltaY);
          break;
        case 'sw':
          newX = Math.min(activeElementStart.x + activeElementStart.width - minSize, activeElementStart.x + deltaX);
          newWidth = Math.max(minSize, activeElementStart.width - deltaX);
          newHeight = Math.max(minSize, activeElementStart.height + deltaY);
          break;
        case 'ne':
          newY = Math.min(activeElementStart.y + activeElementStart.height - minSize, activeElementStart.y + deltaY);
          newWidth = Math.max(minSize, activeElementStart.width + deltaX);
          newHeight = Math.max(minSize, activeElementStart.height - deltaY);
          break;
        case 'nw':
          newX = Math.min(activeElementStart.x + activeElementStart.width - minSize, activeElementStart.x + deltaX);
          newY = Math.min(activeElementStart.y + activeElementStart.height - minSize, activeElementStart.y + deltaY);
          newWidth = Math.max(minSize, activeElementStart.width - deltaX);
          newHeight = Math.max(minSize, activeElementStart.height - deltaY);
          break;
        case 'n':
          newY = Math.min(activeElementStart.y + activeElementStart.height - minSize, activeElementStart.y + deltaY);
          newHeight = Math.max(minSize, activeElementStart.height - deltaY);
          break;
        case 's':
          newHeight = Math.max(minSize, activeElementStart.height + deltaY);
          break;
        case 'e':
          newWidth = Math.max(minSize, activeElementStart.width + deltaX);
          break;
        case 'w':
          newX = Math.min(activeElementStart.x + activeElementStart.width - minSize, activeElementStart.x + deltaX);
          newWidth = Math.max(minSize, activeElementStart.width - deltaX);
          break;
        default:
          break;
      }

      // Constrain to canvas bounds
      newX = Math.max(0, newX);
      newY = Math.max(0, newY);
      newWidth = Math.min(newWidth, canvasWidth - newX);
      newHeight = Math.min(newHeight, canvasHeight - newY);

      // Store pending update for mouseUp and update local state immediately (no API call)
      pendingUpdateRef.current = {
        x: newX,
        y: newY,
        width: newWidth,
        height: newHeight,
      };
      setLocalElementUpdates(prev => ({
        ...prev,
        [activeElementId]: { ...prev[activeElementId], ...pendingUpdateRef.current }
      }));
    }
  }, [
    isDrawing, annotationMode, isDragging, isResizing, selectedElementId,
    dragStart, elementStart, canvasWidth, canvasHeight, resizeHandle,
    getCanvasCoords
  ]);

  const handlePointerUp = useCallback(async (e) => {
    const activePointerId = capturedPointerRef.current.pointerId;
    if (
      interactionActiveRef.current
      && typeof activePointerId === 'number'
      && typeof e?.pointerId === 'number'
      && e.pointerId !== activePointerId
    ) return;

    const endedSequence = interactionSequenceRef.current;
    const endedElementId = activeElementIdRef.current || selectedElementId;
    const finalElementUpdate = pendingUpdateRef.current;
    const shouldSaveElement = (
      interactionActiveRef.current
      && (isDragging || isResizing)
      && endedElementId
      && finalElementUpdate
    );
    const shouldSaveAnnotation = (
      isDrawing
      && interactionActiveRef.current
      && annotationMode
      && annotationPoints.length >= (annotationMode === 'freehand' ? 3 : 2)
      && slide
    );
    const finalAnnotationPoints = annotationPoints;

    // End locally before awaiting the API. This is the essential ordering:
    // the element must stop following the cursor the instant the button is
    // released, regardless of network latency or a failed save.
    interactionActiveRef.current = false;
    activeElementIdRef.current = null;
    interactionStartRef.current = null;
    pendingUpdateRef.current = null;
    setIsDragging(false);
    setIsResizing(false);
    setResizeHandle(null);
    setIsDrawing(false);
    setAnnotationPoints([]);
    releaseCapturedPointer();

    // Ensure final position is saved when drag/resize ends - only ONE API call here
    if (shouldSaveElement) {
      // Force a final save with the last known position
      try {
        await onUpdateElement(endedElementId, finalElementUpdate);
        console.log('Final position saved:', finalElementUpdate);
      } catch (err) {
        console.error('Failed to save final position:', err);
      } finally {
        // Do not erase the optimistic coordinates of a newer interaction that
        // began while this save was in flight.
        if (interactionSequenceRef.current === endedSequence && !interactionActiveRef.current) {
          setLocalElementUpdates(prev => {
            const newState = { ...prev };
            delete newState[endedElementId];
            return newState;
          });
        }
      }
    }
    
    // Save annotation when drawing ends
    if (shouldSaveAnnotation) {
      try {
        await addAnnotation(slide.id, {
          type: annotationMode,
          points: finalAnnotationPoints,
          color: annotationColor,
          strokeWidth: annotationStrokeWidth,
          includeInExport: true,
        });
        console.log('Annotation saved:', annotationMode, finalAnnotationPoints.length, 'points');
      } catch (err) {
        console.error('Failed to save annotation:', err);
      }
    }
  }, [isDragging, isResizing, isDrawing, annotationMode, annotationColor, annotationStrokeWidth, annotationPoints, slide, addAnnotation, selectedElementId, onUpdateElement, releaseCapturedPointer]);

  const handleCanvasPointerDown = useCallback((e) => {
    if (annotationMode) {
      if (typeof e.button === 'number' && e.button !== 0) return;
      capturePointer(e);
      const coords = getCanvasCoords(e);
      interactionSequenceRef.current += 1;
      interactionActiveRef.current = true;
      activeElementIdRef.current = null;
      interactionStartRef.current = null;
      setIsDrawing(true);
      setAnnotationPoints([coords]);
    } else {
      onSelectElement(null);
      setEditingElementId(null);
      setSelectedAnnotationId(null); // Deselect annotation when clicking on canvas
    }
  }, [annotationMode, capturePointer, getCanvasCoords, onSelectElement]);

  const handleDoubleClick = useCallback((e, element) => {
    e.stopPropagation();
    if (element.type === 'text') {
      setEditingText(element.content || '');
      setEditingElementId(element.id);
    } else if (element.type === 'html' && onEditHtmlElement) {
      onEditHtmlElement(element);
    }
  }, [onEditHtmlElement]);

  const handleTextChange = useCallback((e) => {
    setEditingText(e.target.value);
  }, []);

  const handleTextBlur = useCallback(() => {
    if (editingElementId && editingText !== undefined) {
      const editedElement = slide?.elements?.find(el => el.id === editingElementId);
      if (editedElement && editedElement.content !== editingText) {
        onUpdateElement(editingElementId, { content: editingText });
      }
    }
    setEditingElementId(null);
    setEditingText('');
  }, [editingElementId, editingText, slide?.elements, onUpdateElement]);

  const handleDeleteElement = useCallback((e, elementId) => {
    e.stopPropagation();
    if (!elementId) {
      console.error('handleDeleteElement: No elementId provided');
      return;
    }
    console.log('handleDeleteElement: Deleting element', elementId);
    onDeleteElement(elementId);
  }, [onDeleteElement]);

  const handleKeyDown = useCallback((e) => {
    // BUGFIX (2026-02): when focus is inside a form field (e.g. the
    // WhiteboardDialog AI-prompt textarea, slide title input, any modal
    // input), DO NOT intercept Ctrl+C/V/D, Delete, arrows. Otherwise
    // pasting the OS clipboard into the prompt would instead paste the
    // last copied canvas element, and Backspace would delete the
    // selected canvas element while the user is editing text. The
    // `editingElementId` guard only covers inline-canvas text editing —
    // it does not protect inputs that live in portaled dialogs.
    const ae = typeof document !== 'undefined' ? document.activeElement : null;
    const eventTarget = e.target instanceof Element ? e.target : ae;
    const openModal = typeof document !== 'undefined'
      ? document.querySelector('[role="dialog"][data-state="open"], [aria-modal="true"]')
      : null;

    // Portaled dialogs live outside SlideCanvas, while this keyboard handler
    // is registered globally on `window`. Once the user clicks a dialog
    // button (for example "Gerar plano preciso"), the active element is a
    // BUTTON rather than the prompt textarea. The old editable-field-only
    // guard therefore allowed Backspace/Delete to remove the selected canvas
    // element behind the Whiteboard dialog. A modal owns the keyboard while
    // it is open; Radix handles Escape itself.
    if (openModal || eventTarget?.closest?.('[role="dialog"], [aria-modal="true"]')) {
      return;
    }
    if (ae) {
      const tag = (ae.tagName || '').toLowerCase();
      const isEditable = tag === 'input' || tag === 'textarea' || tag === 'select' || ae.isContentEditable;
      if (isEditable) {
        // Still honour Escape so users can deselect even with focus in a field.
        if (e.key === 'Escape') {
          onSelectElement(null);
          setEditingElementId(null);
          setSelectedAnnotationId(null);
        }
        return;
      }
    }

    // Copy element (Ctrl+C / Cmd+C)
    if ((e.ctrlKey || e.metaKey) && e.key === 'c' && selectedElementId && !editingElementId) {
      e.preventDefault();
      const element = slide?.elements?.find(el => el.id === selectedElementId);
      if (element && onCopyElement) {
        onCopyElement(element);
      }
    }
    // Paste element (Ctrl+V / Cmd+V)
    if ((e.ctrlKey || e.metaKey) && e.key === 'v' && copiedElement && !editingElementId) {
      e.preventDefault();
      if (onPasteElement) {
        onPasteElement();
      }
    }
    // Duplicate element (Ctrl+D / Cmd+D)
    if ((e.ctrlKey || e.metaKey) && e.key === 'd' && selectedElementId && !editingElementId) {
      e.preventDefault();
      const element = slide?.elements?.find(el => el.id === selectedElementId);
      if (element && onCopyElement && onPasteElement) {
        onCopyElement(element);
        setTimeout(() => onPasteElement(), 50);
      }
    }
    if ((e.key === 'Delete' || e.key === 'Backspace') && selectedElementId && editingElementId !== selectedElementId) {
      e.preventDefault();
      onDeleteElement(selectedElementId);
    }
    // Delete selected annotation with Delete/Backspace key
    if ((e.key === 'Delete' || e.key === 'Backspace') && selectedAnnotationId && !selectedElementId) {
      e.preventDefault();
      deleteAnnotation(slide.id, selectedAnnotationId);
      setSelectedAnnotationId(null);
    }
    if (e.key === 'Escape') {
      onSelectElement(null);
      setEditingElementId(null);
      setSelectedAnnotationId(null);
    }
    // Arrow key movement
    if (selectedElementId && !editingElementId) {
      const step = e.shiftKey ? 10 : 1;
      const element = slide?.elements?.find(el => el.id === selectedElementId);
      if (element) {
        switch (e.key) {
          case 'ArrowUp':
            e.preventDefault();
            onUpdateElement(selectedElementId, { y: Math.max(0, element.y - step) });
            break;
          case 'ArrowDown':
            e.preventDefault();
            onUpdateElement(selectedElementId, { y: Math.min(canvasHeight - element.height, element.y + step) });
            break;
          case 'ArrowLeft':
            e.preventDefault();
            onUpdateElement(selectedElementId, { x: Math.max(0, element.x - step) });
            break;
          case 'ArrowRight':
            e.preventDefault();
            onUpdateElement(selectedElementId, { x: Math.min(canvasWidth - element.width, element.x + step) });
            break;
          default:
            break;
        }
      }
    }
  }, [selectedElementId, editingElementId, selectedAnnotationId, slide, canvasWidth, canvasHeight, onDeleteElement, onSelectElement, onUpdateElement, deleteAnnotation, setSelectedAnnotationId, onCopyElement, onPasteElement, copiedElement]);

  useEffect(() => {
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [handleKeyDown]);

  useEffect(() => {
    window.addEventListener('pointerup', handlePointerUp);
    window.addEventListener('pointercancel', handlePointerUp);
    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('blur', handlePointerUp);
    return () => {
      window.removeEventListener('pointerup', handlePointerUp);
      window.removeEventListener('pointercancel', handlePointerUp);
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('blur', handlePointerUp);
    };
  }, [handlePointerUp, handlePointerMove]);

  useEffect(() => () => {
    interactionActiveRef.current = false;
    activeElementIdRef.current = null;
    interactionStartRef.current = null;
    releaseCapturedPointer();
  }, [releaseCapturedPointer]);

  if (!slide) {
    return (
      <div className="flex items-center justify-center w-full h-full text-muted-foreground">
        No slide selected
      </div>
    );
  }

  const selectedElement = slide.elements?.find(el => el.id === selectedElementId);

  return (
    <div
      ref={canvasRef}
      className="relative isolate shadow-2xl overflow-hidden"
      style={{
        width: isComicReader && fittedComicWidth ? fittedComicWidth : canvasWidth,
        height: 'auto',
        maxWidth: '100%',
        maxHeight: isComicReader ? '100%' : 'calc(100vh - 200px)',
        aspectRatio: `${canvasWidth} / ${canvasHeight}`,
        ...(slide.background?.includes?.('gradient')
          ? { background: slide.background }
          : { backgroundColor: slide.background || '#FFFFFF' }),
        cursor: annotationMode ? 'crosshair' : 'default',
      }}
      onPointerDown={handleCanvasPointerDown}
      data-testid="slide-canvas"
    >
      {/* Background Image Layer */}
      {slide.backgroundImage && (
        <img
          src={getAssetUrl(slide.backgroundImage)}
          alt=""
          className="absolute inset-0 w-full h-full pointer-events-none select-none"
          style={{
            zIndex: 0,
            opacity: slide.backgroundImageOpacity != null ? slide.backgroundImageOpacity : 1,
            // 2026-05-25: honor `backgroundImageFit` per slide. Modo Fiel
            // sets `"contain"` to show the whole PDF page. Other slides
            // default to `contain` here too (editor convention) — change
            // to `slide.backgroundImageFit || 'cover'` if you want the
            // editor to match the SCORM `cover` default.
            objectFit: slide.backgroundImageFit || 'contain',
          }}
          draggable={false}
        />
      )}

      {/* Background Image Overlay/Scrim — added by Aesthetic Analyzer to
          improve text contrast on busy backgrounds. We SKIP this overlay
          when the author explicitly picked the image from the Brand
          Library (backgroundImageSource === 'brand_library') because in
          that case the author already made an intentional design choice
          — a stale "dark" overlay from a previous Aesthetic Analyzer run
          would unexpectedly darken the brand image. Override-friendly:
          if the user EXPLICITLY sets backgroundImageOverlayForce=true,
          the scrim still renders. */}
      {slide.backgroundImage && slide.backgroundImageOverlay && (
        slide.backgroundImageSource !== 'brand_library' || slide.backgroundImageOverlayForce
      ) && (
        <div
          className="absolute inset-0 pointer-events-none"
          style={{
            zIndex: 1,
            background:
              slide.backgroundImageOverlay === 'dark'
                ? 'linear-gradient(180deg,rgba(0,0,0,0.45),rgba(0,0,0,0.65))'
                : slide.backgroundImageOverlay === 'light'
                ? 'linear-gradient(180deg,rgba(255,255,255,0.55),rgba(255,255,255,0.75))'
                : slide.backgroundImageOverlay,
          }}
          data-testid="slide-bg-overlay"
        />
      )}
      
      {/* Elements */}
      {slide.elements?.filter(el => {
        // During timeline playback, filter by time and visibility
        if (timelineIsPlaying) {
          if (el.visible === false) return false;
          const startTime = el.startTime || 0;
          const endTime = el.endTime ?? (slide.duration || 10);
          return timelineTime >= startTime && timelineTime < endTime;
        }
        
        // When not playing, show all elements (even invisible ones for editing)
        return true;
      }).map((element) => {
        const isSelected = selectedElementId === element.id;
        const isEditing = editingElementId === element.id;
        
        // Merge local updates with element data during drag/resize (optimistic UI)
        const localUpdate = localElementUpdates[element.id];
        const displayElement = fitPptxElement(localUpdate
          ? { ...element, ...localUpdate }
          : element,canvasWidth,canvasHeight);
        
        // Handle percentage or pixel values for dimensions
        const getScaledValue = (value, slideSize) => {
          if (typeof value === 'string' && value.endsWith('%')) {
            return value; // Keep percentage as-is
          }
          return (value || 0) * scale;
        };
        
        const getPositionValue = (value) => {
          if (typeof value === 'string' && value.endsWith('%')) {
            return value;
          }
          return (value || 0) * scale;
        };
        
        const elementWidth = typeof displayElement.width === 'string' && displayElement.width.endsWith('%') 
          ? displayElement.width 
          : (displayElement.width || 100) * scale;
        const elementHeight = typeof displayElement.height === 'string' && displayElement.height.endsWith('%')
          ? displayElement.height
          : (displayElement.height || 100) * scale;
        const elementX = typeof displayElement.x === 'string' && displayElement.x.endsWith('%')
          ? displayElement.x
          : (displayElement.x || 0) * scale;
        const elementY = typeof displayElement.y === 'string' && displayElement.y.endsWith('%')
          ? displayElement.y
          : (displayElement.y || 0) * scale;

        // The editor accepts both legacy percentage dimensions ("100%") and
        // numeric canvas dimensions.  The iframe itself must always receive a
        // logical pixel viewport before the canvas zoom is applied.  Appending
        // `px` directly to a percentage produced invalid values such as
        // `100%px`; browsers then fell back to the small default iframe size,
        // compressing otherwise intact slides into the top-left corner.
        const toLogicalPixels = (value, slideSize, fallback) => {
          if (typeof value === 'string') {
            const trimmed = value.trim();
            if (trimmed.endsWith('%')) {
              const percentage = Number.parseFloat(trimmed);
              return Number.isFinite(percentage)
                ? (percentage / 100) * slideSize
                : fallback;
            }
            const numeric = Number.parseFloat(trimmed);
            return Number.isFinite(numeric) ? numeric : fallback;
          }
          return Number.isFinite(value) && value > 0 ? value : fallback;
        };
        const htmlViewportWidth = toLogicalPixels(displayElement.width, canvasWidth, 100);
        const htmlViewportHeight = toLogicalPixels(displayElement.height, canvasHeight, 100);
        
        // Compute animation style during timeline playback
        const elemAnim = element.animation || (element.animations?.[0]);
        const animEffect = elemAnim?.effect || elemAnim?.type || '';
        let animStyle = {};
        let animTransition = '';
        if (animEffect && timelineIsPlaying && !motion.enabled(element)) {
          const elStart = element.startTime || 0;
          const animDur = elemAnim?.duration || 0.5;
          const elapsed = timelineTime - elStart;
          if (elapsed < 0) {
            animStyle = getAnimationInitialStyle(animEffect);
          } else if (elapsed < animDur) {
            animStyle = getAnimationFinalStyle(animEffect);
            animTransition = getAnimationTransition(animEffect, animDur);
          } else {
            animStyle = getAnimationFinalStyle(animEffect);
          }
        }
        if (motion.enabled(element) && (timelineIsPlaying || timelineTime>0)) animStyle=motion.style(element,timelineTime,slide.duration,window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
        
        return (
          <div
            key={element.id}
            className={`absolute group ${isSelected ? 'ring-2 ring-cyan-500 ring-offset-1' : ''} ${element.visible === false ? 'border border-dashed border-yellow-500' : ''}`}
            style={{
              left: elementX,
              top: elementY,
              width: elementWidth,
              height: elementHeight,
              transform: displayElement.rotation ? `rotate(${displayElement.rotation}deg)` : undefined,
              zIndex: (displayElement.zIndex || 0) + 1,
              opacity: displayElement.visible === false ? Math.max(0.3, displayElement.style?.opacity ?? 1) : (displayElement.style?.opacity ?? 1),
              cursor: isDragging && isSelected ? 'grabbing' : 'grab',
              touchAction: 'none',
              userSelect: isEditing ? 'text' : 'none',
              ...animStyle,
              transition: animTransition || undefined,
            }}
            onPointerDown={(e) => handleElementPointerDown(e, displayElement)}
            onDoubleClick={(e) => handleDoubleClick(e, element)}
            data-testid={`element-${element.id}`}
          >
            {/* Drag indicator showing position */}
            {isDragging && isSelected && (
              <div className="absolute -top-8 left-0 px-2 py-1 bg-cyan-600 text-white text-xs rounded shadow-lg pointer-events-none z-50 whitespace-nowrap">
                X: {Math.round(displayElement.x)} | Y: {Math.round(displayElement.y)}
              </div>
            )}
            
            {/* Move hint on hover */}
            {isSelected && !isDragging && !isResizing && (
              <div className="absolute -top-8 left-1/2 -translate-x-1/2 px-2 py-1 bg-slate-700 text-white text-xs rounded opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none whitespace-nowrap">
                ✥ Arraste para mover
              </div>
            )}
            
            {/* Element Content */}
            <div className={`w-full h-full ${element.type === 'image' ? 'overflow-visible' : 'overflow-hidden'}`}>
              {/* Text Element */}
              {element.type === 'text' && (
                isEditing ? (
                  <textarea
                    ref={textareaRef}
                    className="w-full h-full p-2 resize-none outline-none border-2 border-cyan-500 rounded"
                    style={{
                      fontSize: element.style?.fontSize || 16,
                      fontFamily: element.style?.fontFamily || 'inherit',
                      fontWeight: element.style?.fontWeight || 'normal',
                      color: element.style?.fontColor || '#000000',
                      textAlign: element.style?.textAlign || 'left',
                      backgroundColor: element.style?.transparentBackground ? 'transparent' : (element.style?.textBackgroundColor || element.style?.backgroundColor || 'rgba(255,255,255,0.9)'),
                      padding: element.style?.padding,
                      borderRadius: element.style?.borderRadius,
                      textShadow: element.style?.textShadow,
                      cursor: 'text',
                    }}
                    value={editingText}
                    onChange={handleTextChange}
                    onBlur={handleTextBlur}
                    onPointerDown={(e) => e.stopPropagation()}
                    onPointerMove={(e) => e.stopPropagation()}
                    onPointerUp={(e) => e.stopPropagation()}
                    onClick={(e) => e.stopPropagation()}
                    onKeyDown={(e) => {
                      e.stopPropagation();
                      if (e.key === 'Escape') {
                        e.target.blur();
                      }
                    }}
                  />
                ) : (
                  <div
                    className="w-full h-full p-2 whitespace-pre-wrap overflow-hidden rounded"
                    style={{
                      fontSize: element.style?.fontSize || 16,
                      fontFamily: element.style?.fontFamily || 'inherit',
                      fontWeight: element.style?.fontWeight || 'normal',
                      color: element.style?.fontColor || '#000000',
                      textAlign: element.style?.textAlign || 'left',
                      backgroundColor: element.style?.transparentBackground ? 'transparent' : (element.style?.textBackgroundColor || element.style?.backgroundColor || 'rgba(255,255,255,0.8)'),
                      padding: element.style?.padding,
                      borderRadius: element.style?.borderRadius,
                      textShadow: element.style?.textShadow,
                    }}
                  >
                    {element.content?<NativeTextBlocks element={element} time={timelineTime} preview={timelineIsPlaying||timelineTime>0}/>: 'Double-click to edit'}
                  </div>
                )
              )}

              {/* Image Element */}
              {element.type === 'image' && (
                <img
                  src={getAssetUrl(element.src || element.imageUrl)}
                  alt=""
                  className="w-full h-full pointer-events-none select-none"
                  style={{
                    objectFit: element.objectFit || 'contain',
                    ...imageShadowStyle(element.imageShadow),
                  }}
                  draggable={false}
                />
              )}

              {/* Shape Element */}
              {element.type === 'shape' && (
                <div
                  className="w-full h-full flex items-center justify-center"
                  style={{
                    backgroundColor: element.style?.fill || '#7C3AED',
                    border: element.style?.stroke ? `2px solid ${element.style.stroke}` : 'none',
                    borderRadius: element.shapeType === 'ellipse' || element.shapeType === 'oval' ? '50%' : 
                                  element.shapeType === 'rounded_rectangle' ? '8px' : '0',
                  }}
                >
                  {element.content && (
                    <span
                      className="text-center px-2"
                      style={{
                        fontSize: element.style?.fontSize || 14,
                        color: element.style?.fontColor || '#FFFFFF',
                      }}
                    >
                      {element.content}
                    </span>
                  )}
                </div>
              )}

              {/* Video Element */}
              {element.type === 'video' && (
                <div className="relative w-full h-full">
                  {element.embedUrl ? (
                    (() => {
                      // Extract video ID for YouTube thumbnail
                      const isYouTube = element.embedUrl.includes('youtube') || element.embedUrl.includes('youtu.be');
                      const isBunny = element.embedUrl.includes('iframe.mediadelivery.net');
                      const ytMatch = element.embedUrl.match(/(?:embed\/|v=|youtu\.be\/)([^?&"'>]+)/);
                      const videoId = ytMatch ? ytMatch[1] : null;
                      
                      // For YouTube in editor, show thumbnail preview (more reliable, no embed restrictions)
                      if (isYouTube && videoId) {
                        return (
                          <div className="w-full h-full bg-black relative">
                            <img 
                              src={`https://img.youtube.com/vi/${videoId}/maxresdefault.jpg`}
                              onError={(e) => { e.target.src = `https://img.youtube.com/vi/${videoId}/hqdefault.jpg`; }}
                              alt="YouTube Video"
                              className="w-full h-full object-cover"
                            />
                            {/* YouTube Play Button */}
                            <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                              <div className="bg-red-600 rounded-xl px-4 py-3 flex items-center justify-center shadow-lg">
                                <svg className="w-8 h-8 text-white ml-1" fill="currentColor" viewBox="0 0 24 24">
                                  <path d="M8 5v14l11-7z"/>
                                </svg>
                              </div>
                            </div>
                          </div>
                        );
                      }
                      
                      // For Vimeo or other embeds, use iframe
                      return (
                        <iframe
                          src={element.embedUrl}
                          className="w-full h-full border-0"
                          allow="accelerometer; gyroscope; autoplay; encrypted-media; picture-in-picture; fullscreen"
                          allowFullScreen
                          loading="lazy"
                          referrerPolicy={isBunny ? 'no-referrer' : 'strict-origin-when-cross-origin'}
                          title="Video"
                          style={{ pointerEvents: 'none', objectFit: element.objectFit || 'contain' }}
                        />
                      );
                    })()
                  ) : element.src ? (
                    <video 
                      src={getAssetUrl(element.src)} 
                      controls={false}
                      className="w-full h-full"
                      style={{ 
                        pointerEvents: 'none',
                        objectFit: element.objectFit || 'contain'
                      }}
                    />
                  ) : (
                    <div className="w-full h-full bg-gray-800 flex items-center justify-center text-white">
                      Video
                    </div>
                  )}
                  {/* Overlay to capture all mouse events */}
                  <div 
                    className="absolute inset-0 bg-transparent"
                    style={{ zIndex: 1, cursor: isSelected ? 'grab' : 'pointer' }}
                  />
                  {/* Video indicator badge - hide when fullscreen */}
                  {element.objectFit !== 'cover' && (
                    <div className="absolute top-2 left-2 px-2 py-1 bg-black/70 text-white text-xs rounded flex items-center gap-1 pointer-events-none">
                      <svg className="w-3 h-3" fill="currentColor" viewBox="0 0 24 24">
                        <path d="M8 5v14l11-7z"/>
                      </svg>
                      {element.embedType === 'youtube' ? 'YouTube' : element.embedType === 'vimeo' ? 'Vimeo' : element.embedType === 'bunny' ? 'Bunny' : 'Video'}
                    </div>
                  )}
                  {/* Selected state info */}
                  {isSelected && (
                    <div className="absolute bottom-2 left-2 px-2 py-1 bg-slate-500/90 text-white text-xs rounded pointer-events-none">
                      Double-click to play • Drag corners to resize
                    </div>
                  )}
                </div>
              )}

              {/* Button Element */}
              {element.type === 'button' && (
                <div className="w-full h-full flex items-center justify-center relative">
                  <button
                    className={`px-6 py-3 rounded-lg font-semibold flex items-center gap-2 transition-all ${
                      element.buttonStyle === 'primary' 
                        ? 'bg-gradient-to-r from-purple-600 to-cyan-500 text-white hover:opacity-90' 
                        : element.buttonStyle === 'secondary'
                        ? 'bg-gray-600 text-white hover:bg-gray-700'
                        : element.buttonStyle === 'outline'
                        ? 'border-2 border-purple-600 text-purple-600 bg-transparent hover:bg-purple-50'
                        : 'bg-transparent text-gray-700 hover:bg-gray-100'
                    }`}
                    style={{
                      fontSize: element.style?.fontSize || 16,
                      borderRadius: element.style?.borderRadius || 8,
                      pointerEvents: 'none',
                    }}
                  >
                    {element.buttonIcon && <span>{element.buttonIcon}</span>}
                    {element.buttonText || 'Clique aqui'}
                  </button>
                  {/* Overlay to capture mouse events for drag/resize */}
                  <div 
                    className="absolute inset-0 bg-transparent"
                    style={{ zIndex: 1, cursor: isSelected ? 'grab' : 'pointer' }}
                  />
                  {isSelected && (
                    <div className="absolute bottom-2 left-2 px-2 py-1 bg-purple-600/90 text-white text-xs rounded pointer-events-none z-10">
                      Link: {element.buttonUrl?.slice(0, 30)}...
                    </div>
                  )}
                </div>
              )}

              {/* HTML Element */}
              {element.type === 'html' && (
                <div className={`w-full h-full relative ${element.objectFit === 'cover' ? '' : 'rounded'}`} style={{ background: 'transparent', overflow: 'hidden', contain: 'strict', isolation: 'isolate' }}>
                  <iframe
                    srcDoc={withEditorialColorProbe((() => {
                      if (element.assessmentConfig) return wrapInteractiveFullbleed(assessmentFrameDocument(element), element.htmlDisplayMode || 'fit');
                      const raw = sanitizeHtmlForDisplay(resolveHtmlContentUrls(element.htmlContent)) || '<p>HTML Content</p>';
                      const isFullDoc = /<!doctype\s+html|<html[\s>]/i.test(raw);
                      if (isFullDoc || hostedVideoQuizConfig(element)) {
                        return wrapInteractiveFullbleed(raw, element.htmlDisplayMode || 'page');
                      }
                      // Choose default text color based on slide background luminance.
                      // Without this, <h3>/<p>/<li> tags WITHOUT inline color inherit
                      // the fallback `#f1f5f9` (light gray) and become invisible on
                      // light slides — exactly the user's recurring complaint about
                      // "textos em cinza claro" after the Aesthetic Analyzer ran.
                      const slideBg = (slide.background || '#ffffff').toString();
                      let defaultTextColor = '#f1f5f9'; // dark-bg fallback
                      const m = slideBg.match(/^#([0-9a-f]{6})$/i);
                      if (m) {
                        const r = parseInt(m[1].slice(0, 2), 16);
                        const g = parseInt(m[1].slice(2, 4), 16);
                        const b = parseInt(m[1].slice(4, 6), 16);
                        // Relative luminance (sRGB)
                        const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
                        defaultTextColor = lum > 0.55 ? '#0f172a' : '#f1f5f9';
                      } else if (/^(#fff|#FFFFFF|white)/i.test(slideBg)) {
                        defaultTextColor = '#0f172a';
                      }
                      return `
                      <html>
                        <head>
                          <style>
                            ${getRtfContentStyles({ textColor: defaultTextColor, backgroundColor: 'transparent' })}
                            /* SlideCanvas-specific overrides */
                            html, body { 
                              overflow: hidden;
                              background: transparent !important;
                              ${element.style?.textShadow ? `text-shadow: ${element.style.textShadow};` : ''}
                              ${element.objectFit === 'cover' ? 'display: flex; align-items: center; justify-content: center;' : ''}
                            }
                            .content-wrapper {
                              padding: ${element.objectFit === 'cover' ? '0' : '12px'};
                              background: transparent !important;
                            }
                            img {
                              ${element.objectFit === 'cover' ? 'width: 100% !important; height: 100% !important; object-fit: cover !important; max-width: none !important;' : ''}
                            }
                            /* Dark theme table styles */
                            table {
                              border-collapse: separate;
                              border-spacing: 0;
                              border-radius: 8px;
                              overflow: hidden;
                              box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.3);
                            }
                            th {
                              background: linear-gradient(to bottom, #475569, #334155);
                              border-bottom: 2px solid #22d3ee;
                              color: #f1f5f9;
                            }
                            td {
                              border-bottom: 1px solid #334155;
                              background: #1e293b;
                              color: #e2e8f0;
                            }
                            tr:nth-child(even) td { background: #1a2433; }
                            a { color: #22d3ee; }
                          </style>
                        </head>
                        <body><div class="content-wrapper">${raw}</div></body>
                      </html>`;
                    })())}
                    className="border-0"
                    sandbox={element.assessmentConfig ? assessmentFrameSandbox : hostedVideoQuizConfig(element) ? 'allow-scripts allow-same-origin' : 'allow-scripts allow-forms'}
                    allow={element.assessmentConfig ? assessmentFrameAllow : /video-quiz-data/.test(element.htmlContent || '') ? 'autoplay; fullscreen; encrypted-media; picture-in-picture' : undefined}
                    allowFullScreen={Boolean(element.assessmentConfig)}
                    title="Página HTML interativa"
                    style={{
                      width: `${htmlViewportWidth}px`,
                      height: `${htmlViewportHeight}px`,
                      transform: `scale(${scale})`,
                      transformOrigin: 'top left',
                      pointerEvents: isSelected ? 'auto' : 'none',
                      background: 'transparent',
                    }}
                  />
                  {/* Overlay to capture mouse events for drag/resize */}
                  <div 
                    className="absolute inset-0 bg-transparent"
                    style={{
                      zIndex: 1,
                      cursor: 'pointer',
                      pointerEvents: isSelected ? 'none' : 'auto',
                    }}
                  />
                  {isSelected && element.objectFit !== 'cover' && (
                    <div className="absolute top-2 left-2 px-2 py-1 bg-blue-600/90 text-white text-xs rounded flex items-center gap-1 pointer-events-none z-10">
                      <span className="font-mono">&lt;/&gt;</span>
                      {element.htmlDisplayMode === 'fit' ? 'HTML ajustado' : 'Página HTML · role para navegar'}
                    </div>
                  )}
                </div>
              )}

              {/* Flipbook Element */}
              {element.type === 'flipbook' && (
                <div className="w-full h-full bg-gray-100 rounded overflow-hidden relative">
                  {element.flipbookType === 'external' && element.flipbookUrl ? (
                    <iframe
                      src={element.flipbookUrl}
                      className="w-full h-full border-0"
                      allow="fullscreen"
                      title="Flipbook"
                      style={{ pointerEvents: 'none' }}
                    />
                  ) : element.flipbookType === 'pdf' && element.pdfDisplay === 'pages' && element.pdfPages?.length > 0 ? (
                    <div className="w-full h-full overflow-auto" style={{ pointerEvents: 'none', background: 'transparent' }} data-testid={`pdf-pages-${element.id}`}>
                      {element.pdfPages.map((p, i) => (
                        <img key={i} src={getAssetUrl(p)} alt={`Página ${i + 1}`} className="w-full h-auto block" style={{ marginBottom: 8, borderRadius: 6 }} />
                      ))}
                    </div>
                  ) : element.flipbookType === 'pdf' && element.flipbookUrl ? (
                    <iframe
                      src={getAssetUrl(element.flipbookUrl) + (element.pdfDisplay === 'clean' ? '#toolbar=0&navpanes=0&scrollbar=0' : '')}
                      className="w-full h-full border-0"
                      title="PDF Viewer"
                      style={{ pointerEvents: 'none' }}
                    />
                  ) : element.flipbookType === 'images' && element.flipbookPages?.length > 0 ? (
                    <div className="w-full h-full flex items-center justify-center bg-gray-800 text-white">
                      <span className="text-sm">Flipbook ({element.flipbookPages.length} páginas)</span>
                    </div>
                  ) : (
                    <div className="w-full h-full flex items-center justify-center bg-gray-200 text-gray-600">
                      <span className="text-sm">Flipbook</span>
                    </div>
                  )}
                  {/* Overlay to capture mouse events for drag/resize */}
                  <div 
                    className="absolute inset-0 bg-transparent"
                    style={{ zIndex: 1, cursor: isSelected ? 'grab' : 'pointer' }}
                  />
                  {isSelected && (
                    <div className="absolute top-2 left-2 px-2 py-1 bg-green-600/90 text-white text-xs rounded flex items-center gap-1 pointer-events-none z-10">
                      📖 Flipbook
                    </div>
                  )}
                </div>
              )}

              {/* Quiz Element */}
              {element.type === 'quiz' && (() => {
                const isTransparent = element.quizConfig?.transparentBackground === true;
                const containerBg = isTransparent
                  ? 'bg-transparent'
                  : 'bg-gradient-to-br from-slate-800 to-slate-900';
                const borderCls = element.objectFit === 'cover'
                  ? ''
                  : (isTransparent ? 'rounded-lg border-2 border-cyan-500/30 border-dashed' : 'rounded-lg border-2 border-cyan-500/30');
                return (
                <div className={`w-full h-full ${containerBg} overflow-hidden relative ${borderCls}`}>
                  <div className={`w-full h-full flex flex-col items-center justify-center ${element.objectFit === 'cover' ? 'p-0' : 'p-6'}`}>
                    <div className="text-6xl mb-4">📝</div>
                    <h3 className={`text-xl font-bold mb-2 ${isTransparent ? 'text-cyan-200 drop-shadow-[0_1px_2px_rgba(0,0,0,0.6)]' : 'text-white'}`}>
                      {element.quizConfig?.title || 'Quiz'}
                    </h3>
                    <p className={`text-sm text-center mb-4 ${isTransparent ? 'text-cyan-100/90 drop-shadow-[0_1px_2px_rgba(0,0,0,0.6)]' : 'text-slate-400'}`}>
                      {element.quizConfig?.questionIds?.length || 0} questões selecionadas
                    </p>
                    <div className="flex flex-wrap gap-2 justify-center">
                      {element.quizConfig?.shuffleQuestions && (
                        <span className="px-2 py-1 text-xs bg-cyan-500/20 text-cyan-400 rounded-full">
                          Embaralhar questões
                        </span>
                      )}
                      {element.quizConfig?.shuffleAlternatives && (
                        <span className="px-2 py-1 text-xs bg-purple-500/20 text-purple-400 rounded-full">
                          Embaralhar alternativas
                        </span>
                      )}
                      {element.quizConfig?.showFeedback && (
                        <span className="px-2 py-1 text-xs bg-green-500/20 text-green-400 rounded-full">
                          Feedback ativo
                        </span>
                      )}
                      {isTransparent && (
                        <span className="px-2 py-1 text-xs bg-amber-500/20 text-amber-300 rounded-full">
                          Fundo transparente
                        </span>
                      )}
                    </div>
                    <div className={`mt-4 text-xs ${isTransparent ? 'text-cyan-100/80 drop-shadow-[0_1px_2px_rgba(0,0,0,0.6)]' : 'text-slate-500'}`}>
                      Nota mínima: {element.quizConfig?.passingScore || 60}%
                    </div>
                  </div>
                  {/* Overlay to capture mouse events for drag/resize */}
                  <div 
                    className="absolute inset-0 bg-transparent"
                    style={{ zIndex: 1, cursor: isSelected ? 'grab' : 'pointer' }}
                  />
                  {isSelected && element.objectFit !== 'cover' && (
                    <div className="absolute top-2 left-2 px-2 py-1 bg-cyan-600/90 text-white text-xs rounded flex items-center gap-1 pointer-events-none z-10">
                      📝 Quiz
                    </div>
                  )}
                </div>
                );
              })()}

              {/* Scenario Element */}
              {element.type === 'scenario' && element.scenarioData && (
                <div className="w-full h-full pointer-events-none" aria-label="Prévia do cenário; use Visualizar para interagir">
                  <ScenarioPlayer scenarioData={element.scenarioData} />
                </div>
              )}
              {element.type === 'scenario' && !element.scenarioData && (
                <div className={`w-full h-full bg-gradient-to-br from-slate-900 via-cyan-950/30 to-slate-900 overflow-hidden relative ${element.objectFit === 'cover' ? '' : 'rounded-lg border-2 border-cyan-500/30'}`}>
                  <div className={`w-full h-full flex flex-col items-center justify-center ${element.objectFit === 'cover' ? 'p-0' : 'p-6'}`}>
                    <svg className="w-16 h-16 text-cyan-400 mb-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5">
                      <path d="M6 3v12" /><circle cx="18" cy="6" r="3" /><circle cx="6" cy="18" r="3" /><path d="M18 9a9 9 0 0 1-9 9" />
                    </svg>
                    <h3 className="text-xl font-bold text-white mb-2">
                      {element.scenarioData?.title || 'Cenário Interativo'}
                    </h3>
                    <p className="text-slate-400 text-sm text-center mb-4 max-w-md">
                      {element.scenarioData?.description || 'Simulação de tomada de decisão'}
                    </p>
                    <div className="flex flex-wrap gap-2 justify-center">
                      <span className="px-2 py-1 text-xs bg-cyan-500/20 text-cyan-400 rounded-full">
                        {element.scenarioData?.nodes?.length || 0} cenas
                      </span>
                      <span className="px-2 py-1 text-xs bg-purple-500/20 text-purple-400 rounded-full">
                        {element.scenarioData?.characters?.length || 0} personagens
                      </span>
                      {element.scenarioData?.config?.complexity && (
                        <span className="px-2 py-1 text-xs bg-amber-500/20 text-amber-400 rounded-full">
                          {element.scenarioData.config.complexity === 'beginner' ? 'Iniciante' :
                           element.scenarioData.config.complexity === 'advanced' ? 'Avançado' : 'Intermediário'}
                        </span>
                      )}
                    </div>
                  </div>
                  <div 
                    className="absolute inset-0 bg-transparent"
                    style={{ zIndex: 1, cursor: isSelected ? 'grab' : 'pointer' }}
                  />
                  {isSelected && element.objectFit !== 'cover' && (
                    <div className="absolute top-2 left-2 px-2 py-1 bg-cyan-600/90 text-white text-xs rounded flex items-center gap-1 pointer-events-none z-10">
                      Cenário Interativo
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Selection Controls - Only show when selected */}
            {isSelected && !isEditing && !annotationMode && (
              <>
                {/* Delete Button */}
                <button
                  className="absolute -top-10 right-0 w-8 h-8 bg-red-500 hover:bg-red-600 rounded-full flex items-center justify-center text-white shadow-lg transition-colors z-50"
                  onPointerDown={(e) => e.stopPropagation()}
                  onClick={(e) => handleDeleteElement(e, element.id)}
                  title="Delete element (Del)"
                  data-testid={`delete-element-${element.id}`}
                >
                  <Trash2 className="w-4 h-4" />
                </button>

                {/* Move indicator */}
                <div
                  className="absolute -top-10 left-0 px-2 py-1 bg-slate-500 text-white text-xs rounded flex items-center gap-1 z-50 cursor-move select-none"
                  onPointerDown={(e) => handleElementPointerDown(e, displayElement)}
                  data-testid={`move-handle-${element.id}`}
                >
                  <Move className="w-3 h-3" />
                  Arraste para mover
                </div>

                {/* Corner Resize Handles - Larger and easier to grab */}
                <div
                  className="absolute -top-2 -left-2 w-4 h-4 bg-slate-500 rounded-full cursor-nw-resize border-2 border-white shadow-lg hover:bg-slate-400 hover:scale-125 transition-transform z-50"
                  onPointerDown={(e) => handleResizePointerDown(e, displayElement, 'nw')}
                  data-testid={`resize-nw-${element.id}`}
                />
                <div
                  className="absolute -top-2 -right-2 w-4 h-4 bg-slate-500 rounded-full cursor-ne-resize border-2 border-white shadow-lg hover:bg-slate-400 hover:scale-125 transition-transform z-50"
                  onPointerDown={(e) => handleResizePointerDown(e, displayElement, 'ne')}
                  data-testid={`resize-ne-${element.id}`}
                />
                <div
                  className="absolute -bottom-2 -left-2 w-4 h-4 bg-slate-500 rounded-full cursor-sw-resize border-2 border-white shadow-lg hover:bg-slate-400 hover:scale-125 transition-transform z-50"
                  onPointerDown={(e) => handleResizePointerDown(e, displayElement, 'sw')}
                  data-testid={`resize-sw-${element.id}`}
                />
                <div
                  className="absolute -bottom-2 -right-2 w-4 h-4 bg-slate-500 rounded-full cursor-se-resize border-2 border-white shadow-lg hover:bg-slate-400 hover:scale-125 transition-transform z-50"
                  onPointerDown={(e) => handleResizePointerDown(e, displayElement, 'se')}
                  data-testid={`resize-se-${element.id}`}
                />

                {/* Edge Resize Handles - Larger */}
                <div
                  className="absolute -top-1.5 left-1/2 -translate-x-1/2 w-8 h-3 bg-slate-500 rounded cursor-n-resize border border-white shadow-lg hover:bg-slate-400 z-50"
                  onPointerDown={(e) => handleResizePointerDown(e, displayElement, 'n')}
                  data-testid={`resize-n-${element.id}`}
                />
                <div
                  className="absolute -bottom-1.5 left-1/2 -translate-x-1/2 w-8 h-3 bg-slate-500 rounded cursor-s-resize border border-white shadow-lg hover:bg-slate-400 z-50"
                  onPointerDown={(e) => handleResizePointerDown(e, displayElement, 's')}
                  data-testid={`resize-s-${element.id}`}
                />
                <div
                  className="absolute top-1/2 -left-1.5 -translate-y-1/2 w-3 h-8 bg-slate-500 rounded cursor-w-resize border border-white shadow-lg hover:bg-slate-400 z-50"
                  onPointerDown={(e) => handleResizePointerDown(e, displayElement, 'w')}
                  data-testid={`resize-w-${element.id}`}
                />
                <div
                  className="absolute top-1/2 -right-1.5 -translate-y-1/2 w-3 h-8 bg-slate-500 rounded cursor-e-resize border border-white shadow-lg hover:bg-slate-400 z-50"
                  onPointerDown={(e) => handleResizePointerDown(e, displayElement, 'e')}
                  data-testid={`resize-e-${element.id}`}
                />
              </>
            )}
          </div>
        );
      })}

      {/* Annotations SVG Layer */}
      <svg
        className="absolute inset-0"
        style={{ width: '100%', height: '100%', zIndex: 10, pointerEvents: 'none' }}
        viewBox={`0 0 ${canvasWidth} ${canvasHeight}`}
        preserveAspectRatio="none"
      >
        {/* Existing annotations - filter by timeline when playing */}
        {slide.annotations?.filter(annotation => {
          // During timeline playback, filter by time
          if (timelineIsPlaying) {
            const startTime = annotation.startTime || 0;
            const endTime = annotation.endTime ?? (slide.duration || 10);
            return timelineTime >= startTime && timelineTime < endTime;
          }
          // When not playing, show all annotations
          return true;
        }).map((savedAnnotation) => {
          const annotation=shapeMovement.positions[savedAnnotation.id]?{...savedAnnotation,points:shapeMovement.positions[savedAnnotation.id]}:savedAnnotation;
          const isSelected = selectedAnnotationId === annotation.id;
          
          // Calculate bounding box for selection highlight
          let bounds = { minX: 0, minY: 0, maxX: 0, maxY: 0 };
          if (annotation.points?.length >= 2) {
            bounds.minX = Math.min(...annotation.points.map(p => p.x));
            bounds.minY = Math.min(...annotation.points.map(p => p.y));
            bounds.maxX = Math.max(...annotation.points.map(p => p.x));
            bounds.maxY = Math.max(...annotation.points.map(p => p.y));
          }
          
          return (
          <g 
            key={annotation.id}
            data-testid={'annotation-shape-'+annotation.id}
            style={{ cursor: annotationMode ? 'default' : shapeMovement.canMove(annotation)?'move':'pointer', touchAction:shapeMovement.canMove(annotation)?'none':undefined, pointerEvents: annotationMode ? 'none' : 'all',...(motion.enabled(annotation)&&(timelineIsPlaying||(timelineTime>0&&!isSelected))?motion.style(annotation,timelineTime,slide.duration,window.matchMedia?.('(prefers-reduced-motion: reduce)').matches):{}) }}
            tabIndex={shapeMovement.canMove(annotation)?0:undefined}
            role={shapeMovement.canMove(annotation)?'button':undefined}
            aria-label={shapeMovement.canMove(annotation)?`Mover ${annotation.type==='circle'?'círculo':'retângulo ou quadrado'}: arraste ou use as setas` :undefined}
            onPointerDown={e=>shapeMovement.start(e,annotation)}
            onKeyDown={e=>shapeMovement.nudge(e,annotation)}
            onFocus={()=>{if(shapeMovement.canMove(annotation)){setSelectedAnnotationId(annotation.id);onSelectElement(null);}}}
            onClick={(e) => {
              if (annotationMode) return;
              e.stopPropagation();
              setSelectedAnnotationId(motion.annotationShape(annotation)?annotation.id:isSelected ? null : annotation.id);
              onSelectElement(null); // Deselect any element
            }}
          >
            {/* Invisible hit area for click detection */}
            <rect
              x={bounds.minX - 10}
              y={bounds.minY - 10}
              width={bounds.maxX - bounds.minX + 20}
              height={bounds.maxY - bounds.minY + 20}
              fill="transparent"
              stroke="none"
            />
            {annotation.type === 'freehand' && (
              <path
                d={annotation.points?.length > 0
                  ? `M ${annotation.points[0].x} ${annotation.points[0].y} ${annotation.points.slice(1).map(p => `L ${p.x} ${p.y}`).join(' ')}`
                  : ''
                }
                stroke={annotation.color}
                strokeWidth={annotation.strokeWidth}
                fill="none"
                strokeLinecap="round"
                strokeLinejoin="round"
                style={{ pointerEvents: 'none' }}
              />
            )}
            {annotation.type === 'arrow' && annotation.points?.length >= 2 && (
              <>
                <defs>
                  <marker
                    id={`arrowhead-${annotation.id}`}
                    markerWidth="10"
                    markerHeight="7"
                    refX="9"
                    refY="3.5"
                    orient="auto"
                  >
                    <polygon
                      points="0 0, 10 3.5, 0 7"
                      fill={annotation.color}
                    />
                  </marker>
                </defs>
                <line
                  x1={annotation.points[0].x}
                  y1={annotation.points[0].y}
                  x2={annotation.points[1].x}
                  y2={annotation.points[1].y}
                  stroke={annotation.color}
                  strokeWidth={annotation.strokeWidth}
                  markerEnd={`url(#arrowhead-${annotation.id})`}
                  style={{ pointerEvents: 'none' }}
                />
              </>
            )}
            {annotation.type === 'circle' && annotation.points?.length >= 2 && (() => {
              const cx = (annotation.points[0].x + annotation.points[1].x) / 2;
              const cy = (annotation.points[0].y + annotation.points[1].y) / 2;
              const rx = Math.abs(annotation.points[1].x - annotation.points[0].x) / 2;
              const ry = Math.abs(annotation.points[1].y - annotation.points[0].y) / 2;
              return (
                <ellipse
                  cx={cx}
                  cy={cy}
                  rx={rx}
                  ry={ry}
                  stroke={annotation.color}
                  strokeWidth={annotation.strokeWidth}
                  fill={motion.annotationFill(annotation)}
                  style={{ pointerEvents: 'none' }}
                />
              );
            })()}
            {annotation.type === 'rectangle' && annotation.points?.length >= 2 && (
              <rect
                x={Math.min(annotation.points[0].x, annotation.points[1].x)}
                y={Math.min(annotation.points[0].y, annotation.points[1].y)}
                width={Math.abs(annotation.points[1].x - annotation.points[0].x)}
                height={Math.abs(annotation.points[1].y - annotation.points[0].y)}
                stroke={annotation.color}
                strokeWidth={annotation.strokeWidth}
                fill={motion.annotationFill(annotation)}
                style={{ pointerEvents: 'none' }}
              />
            )}
            
            {/* Selection highlight */}
            {isSelected && (
              <rect
                x={bounds.minX - 5}
                y={bounds.minY - 5}
                width={bounds.maxX - bounds.minX + 10}
                height={bounds.maxY - bounds.minY + 10}
                stroke="#3B82F6"
                strokeWidth={2}
                strokeDasharray="5,5"
                fill="none"
                style={{ pointerEvents: 'none' }}
              />
            )}
          </g>
        );
        })}

        {/* Current drawing preview */}
        {isDrawing && annotationPoints.length > 0 && (
          <g>
            {annotationMode === 'freehand' && (
              <path
                d={`M ${annotationPoints[0].x} ${annotationPoints[0].y} ${annotationPoints.slice(1).map(p => `L ${p.x} ${p.y}`).join(' ')}`}
                stroke={annotationColor}
                strokeWidth={annotationStrokeWidth}
                fill="none"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            )}
            {annotationMode === 'arrow' && annotationPoints.length >= 2 && (
              <>
                <defs>
                  <marker
                    id="arrowhead-preview"
                    markerWidth="10"
                    markerHeight="7"
                    refX="9"
                    refY="3.5"
                    orient="auto"
                  >
                    <polygon points="0 0, 10 3.5, 0 7" fill={annotationColor} />
                  </marker>
                </defs>
                <line
                  x1={annotationPoints[0].x}
                  y1={annotationPoints[0].y}
                  x2={annotationPoints[1].x}
                  y2={annotationPoints[1].y}
                  stroke={annotationColor}
                  strokeWidth={annotationStrokeWidth}
                  markerEnd="url(#arrowhead-preview)"
                />
              </>
            )}
            {annotationMode === 'circle' && annotationPoints.length >= 2 && (() => {
              const cx = (annotationPoints[0].x + annotationPoints[1].x) / 2;
              const cy = (annotationPoints[0].y + annotationPoints[1].y) / 2;
              const rx = Math.abs(annotationPoints[1].x - annotationPoints[0].x) / 2;
              const ry = Math.abs(annotationPoints[1].y - annotationPoints[0].y) / 2;
              return (
                <ellipse
                  cx={cx}
                  cy={cy}
                  rx={rx}
                  ry={ry}
                  stroke={annotationColor}
                  strokeWidth={annotationStrokeWidth}
                  fill="none"
                />
              );
            })()}
            {annotationMode === 'rectangle' && annotationPoints.length >= 2 && (
              <rect
                x={Math.min(annotationPoints[0].x, annotationPoints[1].x)}
                y={Math.min(annotationPoints[0].y, annotationPoints[1].y)}
                width={Math.abs(annotationPoints[1].x - annotationPoints[0].x)}
                height={Math.abs(annotationPoints[1].y - annotationPoints[0].y)}
                stroke={annotationColor}
                strokeWidth={annotationStrokeWidth}
                fill="none"
              />
            )}
          </g>
        )}
      </svg>

      {/* Delete button for selected annotation */}
      {selectedAnnotationId && slide.annotations && (() => {
        const annotation = slide.annotations.find(a => a.id === selectedAnnotationId);
        if (!annotation || !annotation.points?.length) return null;
        
        const points=shapeMovement.positions[annotation.id]||annotation.points;
        const minX = Math.min(...points.map(p => p.x));
        const minY = Math.min(...points.map(p => p.y));
        
        return (
          <button
            className="absolute bg-red-500 hover:bg-red-600 text-white rounded-full p-1.5 shadow-lg transition-colors z-50"
            style={{
              left: `${(minX - 15) * scale}px`,
              top: `${(minY - 15) * scale}px`,
            }}
            onPointerDown={(e) => {
              e.stopPropagation(); // Prevent canvas mousedown from deselecting
            }}
            onClick={async (e) => {
              e.stopPropagation();
              e.preventDefault();
              
              const annotationIdToDelete = selectedAnnotationId;
              const slideIdToUse = slide.id;
              
              if (!slideIdToUse || !annotationIdToDelete) {
                console.error('Missing slide.id or annotationId');
                return;
              }
              
              try {
                await deleteAnnotation(slideIdToUse, annotationIdToDelete);
                setSelectedAnnotationId(null);
              } catch (err) {
                console.error('Failed to delete annotation:', err);
              }
            }}
            title="Apagar anotação"
            data-testid="delete-annotation-btn"
          >
            <Trash2 className="w-4 h-4 pointer-events-none" />
          </button>
        );
      })()}

      {/* Instructions overlay when no elements */}
      {(!slide.elements || slide.elements.length === 0) && !slide.annotations?.length && !slide.backgroundImage && (
        <div className="absolute inset-0 flex items-center justify-center text-muted-foreground pointer-events-none">
          <div className="text-center">
            <p className="text-lg mb-2">Empty Slide</p>
            <p className="text-sm">Use the toolbar to add elements</p>
          </div>
        </div>
      )}
      {shapeMovement.error&&<div role="alert" className="absolute bottom-2 left-2 right-2 z-50 bg-red-950 text-white p-2 rounded text-sm">{shapeMovement.error}</div>}
    </div>
  );
};

export default SlideCanvas;
