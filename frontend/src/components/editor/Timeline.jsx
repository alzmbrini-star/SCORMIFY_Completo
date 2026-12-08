import React, { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import { getApiUrl } from '../../utils/apiUrl';
import TimelineEffects from './TimelineEffects';
import motion from '../../lib/timelineMotion';
import { Button } from '../ui/button';
import { Slider } from '../ui/slider';
import { Input } from '../ui/input';
import {
  Play,
  Pause,
  SkipBack,
  Volume2,
  VolumeX,
  GripHorizontal,
  Clock,
  Type,
  Image,
  Square,
  Video,
  Music,
  Circle,
  ArrowRight,
  Pencil,
  Maximize2,
  ChevronDown,
} from 'lucide-react';
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '../ui/tooltip';

const Timeline = ({ 
  slide, 
  onUpdateSlide, 
  onUpdateElement,
  onUpdateAnnotation,
  onUpdateAudio,
  currentTime: externalTime,
  isPlaying: externalIsPlaying,
  onTimeChange,
  onPlayPause,
  expanded = false,
  onExpand,
  onToggle,
}) => {
  const [localTime, setLocalTime] = useState(0);
  const [effectElementId,setEffectElementId] = useState('');
  const [effectsOpen,setEffectsOpen] = useState(false);
  const [localIsPlaying, setLocalIsPlaying] = useState(false);
  const [isMuted, setIsMuted] = useState(false);
  const [isDraggingClip, setIsDraggingClip] = useState(null);
  const [dragType, setDragType] = useState(null); // 'move', 'start', 'end'
  const [dragItemType, setDragItemType] = useState(null); // 'element', 'annotation', or 'audio'
  const [dragStartX, setDragStartX] = useState(0);
  const [dragStartTime, setDragStartTime] = useState({ start: 0, end: 0 });
  const [dragPreview, setDragPreview] = useState(null);
  const [isScrubbing, setIsScrubbing] = useState(false);
  const [scrubTime, setScrubTime] = useState(0);
  const timelineRef = useRef(null);
  const tracksRef = useRef(null);
  const animationRef = useRef(null);
  const audioRefs = useRef({});
  const throttleRef = useRef(null);
  const dragAnimationRef = useRef(null);
  const dragPreviewRef = useRef(null);

  // Use external time/play state if provided, otherwise use local state
  const currentTime = isScrubbing ? scrubTime : (externalTime !== undefined ? externalTime : localTime);
  const isPlaying = externalIsPlaying !== undefined ? externalIsPlaying : localIsPlaying;
  const setCurrentTime = onTimeChange || setLocalTime;
  const setIsPlaying = onPlayPause || setLocalIsPlaying;

  const duration = slide?.duration || 10;
  const elements = useMemo(() => slide?.elements || [], [slide?.elements]);
  const annotations = useMemo(() => slide?.annotations || [], [slide?.annotations]);
  const audioList = useMemo(() => slide?.audio || [], [slide?.audio]);

  // Animation loop
  useEffect(() => {
    if (isPlaying) {
      const startTime = Date.now() - currentTime * 1000;
      
      const animate = () => {
        const elapsed = (Date.now() - startTime) / 1000;
        if (elapsed >= duration) {
          setCurrentTime(0);
          setIsPlaying(false);
        } else {
          setCurrentTime(elapsed);
          animationRef.current = requestAnimationFrame(animate);
        }
      };
      
      animationRef.current = requestAnimationFrame(animate);
    }
    
    return () => {
      if (animationRef.current) {
        cancelAnimationFrame(animationRef.current);
      }
    };
  }, [isPlaying, duration]); // eslint-disable-line react-hooks/exhaustive-deps

  // Handle audio playback
  useEffect(() => {
    if (!isMuted && audioList.length > 0) {
      audioList.forEach((audio) => {
        const audioElement = audioRefs.current[audio.id];
        if (!audioElement) return;

        const audioStart = audio.startTime || 0;
        const audioDuration = audio.duration || duration;
        const audioEnd = audioStart + audioDuration;

        if (isPlaying && currentTime >= audioStart && currentTime < audioEnd) {
          if (audioElement.paused) {
            audioElement.currentTime = currentTime - audioStart;
            audioElement.volume = audio.volume || 1;
            audioElement.play().catch(() => {});
          }
        } else {
          if (!audioElement.paused) {
            audioElement.pause();
          }
        }
      });
    } else {
      // Pause all audio when muted or not playing
      Object.values(audioRefs.current).forEach(audio => {
        if (audio && !audio.paused) {
          audio.pause();
        }
      });
    }
  }, [isPlaying, currentTime, isMuted, audioList, duration]); // eslint-disable-line react-hooks/exhaustive-deps

  // Cleanup audio on unmount
  useEffect(() => {
    const refs = audioRefs.current;
    return () => {
      Object.values(refs).forEach(audio => {
        if (audio) {
          audio.pause();
          audio.src = '';
        }
      });
    };
  }, []);

  // Cleanup throttle on unmount
  useEffect(() => {
    return () => {
      if (throttleRef.current) {
        cancelAnimationFrame(throttleRef.current);
      }
      if (dragAnimationRef.current) {
        cancelAnimationFrame(dragAnimationRef.current);
      }
    };
  }, []);

  const handlePlayPause = () => {
    setIsPlaying(!isPlaying);
  };

  const handleReset = () => {
    setCurrentTime(0);
    setIsPlaying(false);
  };

  const handleSeek = (value) => {
    const newTime = value[0];
    // Use local scrub state for smooth visual feedback
    setIsScrubbing(true);
    setScrubTime(newTime);

    if (isPlaying) {
      setIsPlaying(false);
    }

    // Throttle parent updates to avoid cascading re-renders
    if (throttleRef.current) {
      cancelAnimationFrame(throttleRef.current);
    }
    throttleRef.current = requestAnimationFrame(() => {
      setCurrentTime(newTime);
    });
  };

  const handleSeekCommit = (value) => {
    const newTime = value[0];
    setIsScrubbing(false);
    if (throttleRef.current) {
      cancelAnimationFrame(throttleRef.current);
      throttleRef.current = null;
    }
    setCurrentTime(newTime);
  };

  const formatTime = (seconds) => {
    const mins = Math.floor(seconds / 60);
    const secs = Math.floor(seconds % 60);
    const ms = Math.floor((seconds % 1) * 10);
    return `${mins}:${secs.toString().padStart(2, '0')}.${ms}`;
  };

  const getDisplayTiming = (itemId, itemType, startTime, endTime) => {
    if (
      dragPreview
      && dragPreview.id === itemId
      && dragPreview.itemType === itemType
    ) {
      return {
        startTime: dragPreview.startTime,
        endTime: dragPreview.endTime,
      };
    }
    return { startTime, endTime };
  };

  const getTimeFromX = useCallback((clientX) => {
    if (!tracksRef.current) return 0;
    const rect = tracksRef.current.getBoundingClientRect();
    const x = clientX - rect.left;
    const percentage = Math.max(0, Math.min(1, x / rect.width));
    return percentage * duration;
  }, [duration]);

  const handleTrackClick = (e) => {
    if (isDraggingClip) return;
    const newTime = getTimeFromX(e.clientX);
    setCurrentTime(Math.max(0, Math.min(duration, newTime)));
    if (isPlaying) {
      setIsPlaying(false);
    }
  };

  // Clip dragging handlers
  const handleClipMouseDown = (e, item, type, itemType = 'element') => {
    e.stopPropagation();
    e.preventDefault();
    if (isPlaying) {
      setIsPlaying(false);
    }
    const initialPreview = {
      id: item.id,
      itemType,
      startTime: item.startTime || 0,
      endTime: item.endTime ?? duration,
    };
    dragPreviewRef.current = initialPreview;
    setDragPreview(initialPreview);
    setIsDraggingClip(item.id);
    setDragType(type);
    setDragItemType(itemType);
    setDragStartX(e.clientX);
    setDragStartTime({
      start: initialPreview.startTime,
      end: initialPreview.endTime,
    });
  };

  const handleMouseMove = useCallback((e) => {
    if (!isDraggingClip || !tracksRef.current) return;

    const rect = tracksRef.current.getBoundingClientRect();
    const deltaX = e.clientX - dragStartX;
    const deltaTime = (deltaX / rect.width) * duration;

    const minDuration = 0.5; // Minimum clip duration

    let newStartTime = dragStartTime.start;
    let newEndTime = dragStartTime.end;

    if (dragType === 'move') {
      const clipDuration = dragStartTime.end - dragStartTime.start;
      newStartTime = Math.max(0, Math.min(duration - clipDuration, dragStartTime.start + deltaTime));
      newEndTime = newStartTime + clipDuration;
    } else if (dragType === 'start') {
      newStartTime = Math.max(0, Math.min(dragStartTime.end - minDuration, dragStartTime.start + deltaTime));
    } else if (dragType === 'end') {
      newEndTime = Math.max(dragStartTime.start + minDuration, Math.min(duration, dragStartTime.end + deltaTime));
    }

    // Keep drag feedback local. Persisting every mouse move allows slower API
    // responses to arrive out of order and visually roll the clip backwards.
    const nextPreview = {
      id: isDraggingClip,
      itemType: dragItemType,
      startTime: newStartTime,
      endTime: newEndTime,
    };
    dragPreviewRef.current = nextPreview;

    if (dragAnimationRef.current) {
      cancelAnimationFrame(dragAnimationRef.current);
    }
    dragAnimationRef.current = requestAnimationFrame(() => {
      setDragPreview(dragPreviewRef.current);
      dragAnimationRef.current = null;
    });
  }, [isDraggingClip, dragType, dragItemType, dragStartX, dragStartTime, duration]);

  const handleMouseUp = useCallback(() => {
    if (dragAnimationRef.current) {
      cancelAnimationFrame(dragAnimationRef.current);
      dragAnimationRef.current = null;
    }

    const finalPreview = dragPreviewRef.current;
    const timingChanged = finalPreview && (
      Math.abs(finalPreview.startTime - dragStartTime.start) > 0.0001
      || Math.abs(finalPreview.endTime - dragStartTime.end) > 0.0001
    );

    if (timingChanged) {
      const startTime = parseFloat(finalPreview.startTime.toFixed(2));
      const endTime = parseFloat(finalPreview.endTime.toFixed(2));
      const pendingPreview = {
        ...finalPreview,
        startTime,
        endTime,
        saving: true,
      };
      let updatePromise;

      // Keep the clip at its final position until the server response updates
      // the project state. Otherwise it briefly jumps back to the stored value.
      setDragPreview(pendingPreview);

      if (finalPreview.itemType === 'annotation' && onUpdateAnnotation) {
        updatePromise = onUpdateAnnotation(finalPreview.id, { startTime, endTime });
      } else if (finalPreview.itemType === 'audio' && onUpdateAudio) {
        updatePromise = onUpdateAudio(finalPreview.id, {
          startTime,
          duration: parseFloat((endTime - startTime).toFixed(2)),
        });
      } else if (onUpdateElement) {
        updatePromise = onUpdateElement(finalPreview.id, { startTime, endTime });
      }

      if (updatePromise && typeof updatePromise.catch === 'function') {
        updatePromise
          .catch((error) => {
            console.error('Failed to save timeline position:', error);
          })
          .finally(() => {
            setDragPreview((currentPreview) => (
              currentPreview === pendingPreview ? null : currentPreview
            ));
          });
      } else {
        setDragPreview(null);
      }
    } else {
      setDragPreview(null);
    }

    dragPreviewRef.current = null;
    setIsDraggingClip(null);
    setDragType(null);
    setDragItemType(null);
  }, [
    dragStartTime,
    onUpdateElement,
    onUpdateAnnotation,
    onUpdateAudio,
  ]);

  useEffect(() => {
    if (isDraggingClip) {
      const previousUserSelect = document.body.style.userSelect;
      document.body.style.userSelect = 'none';
      window.addEventListener('mousemove', handleMouseMove);
      window.addEventListener('mouseup', handleMouseUp);
      return () => {
        document.body.style.userSelect = previousUserSelect;
        window.removeEventListener('mousemove', handleMouseMove);
        window.removeEventListener('mouseup', handleMouseUp);
      };
    }
  }, [isDraggingClip, handleMouseMove, handleMouseUp]);

  const getElementIcon = (type, shapeType) => {
    switch (type) {
      case 'text': return <Type className="w-3 h-3" />;
      case 'image': return <Image className="w-3 h-3" />;
      case 'shape': return <Square className="w-3 h-3" />;
      case 'video': return <Video className="w-3 h-3" />;
      // Annotation types
      case 'arrow': return <ArrowRight className="w-3 h-3" />;
      case 'circle': return <Circle className="w-3 h-3" />;
      case 'rectangle': return <Square className="w-3 h-3" />;
      case 'freehand': return <Pencil className="w-3 h-3" />;
      default: return <Square className="w-3 h-3" />;
    }
  };

  const getClipColor = (type, isAnnotation = false) => {
    if (isAnnotation) {
      switch (type) {
        case 'arrow': return 'bg-red-500/40 border-red-500/60';
        case 'circle': return 'bg-orange-500/40 border-orange-500/60';
        case 'rectangle': return 'bg-yellow-500/40 border-yellow-500/60';
        case 'freehand': return 'bg-pink-500/40 border-pink-500/60';
        default: return 'bg-red-500/40 border-red-500/60';
      }
    }
    switch (type) {
      case 'text': return 'bg-blue-500/40 border-blue-500/60';
      case 'image': return 'bg-purple-500/40 border-purple-500/60';
      case 'shape': return 'bg-amber-500/40 border-amber-500/60';
      case 'video': return 'bg-rose-500/40 border-rose-500/60';
      default: return 'bg-slate-500/40 border-slate-500/60';
    }
  };

  const getAnnotationLabel = (type) => {
    switch (type) {
      case 'arrow': return 'Seta';
      case 'circle': return 'Círculo';
      case 'rectangle': return 'Retângulo';
      case 'freehand': return 'Desenho';
      default: return 'Anotação';
    }
  };

  // Mirror the labelling logic from SortableLayerItem so the Timeline rows
  // show the SAME friendly name the author sees in the Layers panel — e.g.
  // a whiteboard with Título "Aula 1" reads "Aula 1" in both places instead
  // of the generic "Image 2". Falls back to a localized type label + index
  // when no `name` is set (legacy elements, plain images, etc.).
  const getElementLabel = (element, index) => {
    const userName = element.name && String(element.name).trim();
    if (userName) return userName;
    const fallback =
      element.type === 'button' ? (element.buttonText || 'Botão') :
      element.type === 'html' ? 'HTML' :
      element.type === 'flipbook' ? 'Flipbook' :
      element.type === 'video' ? 'Vídeo' :
      element.type === 'image' ? 'Imagem' :
      element.type === 'text' ? 'Texto' :
      element.type === 'shape' ? 'Forma' :
      element.type;
    return `${fallback} ${index + 1}`;
  };

  // Update slide duration
  const handleDurationChange = (e) => {
    const newDuration = parseFloat(e.target.value) || 5;
    if (onUpdateSlide && newDuration >= 1 && newDuration <= 300) {
      onUpdateSlide({ duration: newDuration });
    }
  };

  return (
    <div 
      className={`border-t border-border bg-card flex flex-col ${expanded ? 'h-full' : effectsOpen ? 'h-[420px]' : 'h-52'}`} 
      data-testid="timeline"
    >
      {/* Timeline Controls */}
      <div className={`border-b border-border flex items-center px-4 gap-3 flex-shrink-0 ${expanded ? 'h-14' : 'h-10'}`}>
        <Button
          variant="ghost"
          size="icon"
          className="h-7 w-7"
          onClick={handleReset}
          data-testid="timeline-reset-btn"
        >
          <SkipBack className="w-4 h-4" />
        </Button>
        <Button
          variant={isPlaying ? 'secondary' : 'ghost'}
          size="icon"
          className="h-7 w-7"
          onClick={handlePlayPause}
          data-testid="timeline-play-btn"
        >
          {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
        </Button>

        <span className="text-xs font-mono text-muted-foreground min-w-[80px]">
          {formatTime(currentTime)} / {formatTime(duration)}
        </span>

        <div className="flex-1 mx-4">
          <Slider
            value={[currentTime]}
            max={duration}
            step={0.1}
            onValueChange={handleSeek}
            onValueCommit={handleSeekCommit}
            className="cursor-pointer"
            data-testid="timeline-scrubber"
          />
        </div>

        <Button
          variant={isMuted ? 'destructive' : 'ghost'}
          size="icon"
          className="h-7 w-7"
          onClick={() => setIsMuted(!isMuted)}
          data-testid="timeline-mute-btn"
        >
          {isMuted ? <VolumeX className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}
        </Button>

        <div className="flex items-center gap-1 ml-2">
          <Clock className="w-3 h-3 text-muted-foreground" />
          <Input
            type="number"
            value={duration}
            onChange={handleDurationChange}
            className="w-16 h-7 text-xs"
            min={1}
            max={300}
            step={1}
            data-testid="timeline-duration-input"
          />
          <span className="text-xs text-muted-foreground">s</span>
        </div>

        {/* Expand/Collapse buttons */}
        {!expanded && (
          <div className="ml-auto flex items-center gap-1">
            {onExpand && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7"
                    onClick={onExpand}
                    data-testid="expand-timeline-btn"
                  >
                    <Maximize2 className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Expandir Timeline</TooltipContent>
              </Tooltip>
            )}
            {onToggle && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7"
                    onClick={onToggle}
                    data-testid="toggle-timeline-btn"
                  >
                    <ChevronDown className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Ocultar Timeline</TooltipContent>
              </Tooltip>
            )}
          </div>
        )}
      </div>

      {(onUpdateElement||onUpdateAnnotation)&&<details className="px-3 py-1 border-b border-border text-xs max-h-56 overflow-auto flex-shrink-0" onToggle={e=>setEffectsOpen(e.currentTarget.open)}>
        <summary className="cursor-pointer">Animar texto, imagem ou forma / fontes especiais</summary>
        <select aria-label="Elemento para animar na timeline" className="bg-background border rounded p-1 my-1" value={effectElementId} onChange={e=>setEffectElementId(e.target.value)}>
          <option value="">Selecione um elemento</option>{elements.map((e,i)=>motion.supports(e)&&onUpdateElement?<option key={'element:'+e.id} value={'element:'+e.id}>{getElementLabel(e,i)}</option>:null)}
          {annotations.map((a,i)=>motion.annotationShape(a)&&onUpdateAnnotation?<option key={'annotation:'+a.id} value={'annotation:'+a.id}>{a.name||getAnnotationLabel(a.type)+' '+(i+1)}</option>:null)}
        </select>
        {(elements.length>0||annotations.length>0)&&!elements.some(motion.supports)&&!annotations.some(motion.annotationShape)&&<p className="text-muted-foreground">Nenhum texto, imagem ou forma compatível neste slide. Avaliações e HTML interativo permanecem protegidos.</p>}
        <TimelineEffects element={effectElementId.startsWith('annotation:')?annotations.find(a=>'annotation:'+a.id===effectElementId):elements.find(e=>'element:'+e.id===effectElementId)} slideDuration={duration} onUpdate={patch=>{if(effectElementId.startsWith('annotation:'))onUpdateAnnotation(effectElementId.slice(11),patch);else onUpdateElement(effectElementId.slice(8),patch);}}/>
      </details>}
      {/* Timeline Tracks */}
      <div className="flex-1 overflow-auto flex">
        {/* Track Labels */}
        <div className={`flex-shrink-0 border-r border-border bg-muted/30 ${expanded ? 'w-36' : 'w-28'}`}>
          {/* Audio Track Labels */}
          {audioList.map((audio, index) => (
            <div key={audio.id} className={`flex items-center px-2 border-b border-border/50 ${expanded ? 'h-14' : 'h-10'}`}>
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground truncate">
                <Music className={`text-green-500 flex-shrink-0 ${expanded ? 'w-4 h-4' : 'w-3 h-3'}`} />
                <span className="truncate">{audio.type === 'narration' ? 'Narração' : 'Áudio'}</span>
              </div>
            </div>
          ))}
          
          {/* Element Track Labels */}
          {elements.map((element, index) => (
            <div key={element.id} className={`flex items-center px-2 border-b border-border/50 ${expanded ? 'h-14' : 'h-10'}`}>
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground truncate">
                {getElementIcon(element.type)}
                <span className="truncate" title={getElementLabel(element, index)}>
                  {getElementLabel(element, index)}
                </span>
              </div>
            </div>
          ))}

          {/* Annotation Track Labels */}
          {annotations.map((annotation, index) => (
            <div key={annotation.id} className={`flex items-center px-2 border-b border-border/50 ${expanded ? 'h-14' : 'h-10'}`}>
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground truncate">
                {getElementIcon(annotation.shapeType || annotation.type)}
                <span className="truncate">
                  {getAnnotationLabel(annotation.shapeType || annotation.type)} {index + 1}
                </span>
              </div>
            </div>
          ))}

          {/* Empty state */}
          {elements.length === 0 && annotations.length === 0 && audioList.length === 0 && (
            <div className={`flex items-center px-2 text-xs text-muted-foreground ${expanded ? 'h-14' : 'h-10'}`}>
              Sem elementos
            </div>
          )}
        </div>

        {/* Tracks Area */}
        <div 
          ref={tracksRef}
          className="flex-1 relative overflow-x-auto"
          onClick={handleTrackClick}
          data-testid="timeline-tracks"
        >
          {/* Time ruler */}
          <div className="h-5 border-b border-border bg-muted/20 flex sticky top-0 z-10">
            {Array.from({ length: Math.ceil(duration) + 1 }).map((_, i) => (
              <div 
                key={i} 
                className="flex-shrink-0 text-[10px] text-muted-foreground border-l border-border/30 pl-1"
                style={{ width: `${100 / duration}%` }}
              >
                {i}s
              </div>
            ))}
          </div>

          {/* Audio Tracks */}
          {audioList.map((audio) => {
            const storedStartTime = audio.startTime || 0;
            const storedEndTime = storedStartTime + (audio.duration || duration);
            const {
              startTime,
              endTime,
            } = getDisplayTiming(audio.id, 'audio', storedStartTime, storedEndTime);
            const clipDuration = endTime - startTime;
            const startPercent = (startTime / duration) * 100;
            const widthPercent = Math.min((clipDuration / duration) * 100, 100 - startPercent);
            const isActive = currentTime >= startTime && currentTime < endTime;
            const isDragging = isDraggingClip === audio.id;
            const trackHeight = expanded ? 'h-14' : 'h-10';
            const clipHeight = expanded ? 'h-10' : 'h-7';
            const clipTop = expanded ? 'top-2' : 'top-1.5';
            
            return (
              <div key={audio.id} className={`${trackHeight} relative border-b border-border/30`}>
                <Tooltip>
                  <TooltipTrigger asChild>
                    <div
                      className={`absolute ${clipHeight} ${clipTop} bg-green-500/30 border border-green-500/50 rounded flex items-center group ${
                        isActive ? 'ring-2 ring-cyan-400 ring-offset-1' : ''
                      } ${isDragging ? 'opacity-75' : ''}`}
                      style={{
                        left: `${startPercent}%`,
                        width: `${widthPercent}%`,
                        minWidth: '40px',
                        cursor: isDragging ? 'grabbing' : 'grab',
                      }}
                      onMouseDown={(e) => handleClipMouseDown(e, { ...audio, endTime }, 'move', 'audio')}
                      data-testid={`timeline-audio-${audio.id}`}
                    >
                      {/* Start handle */}
                      <div
                        className="absolute left-0 top-0 bottom-0 w-3 cursor-ew-resize hover:bg-white/40 rounded-l flex items-center justify-center z-10"
                        onMouseDown={(e) => handleClipMouseDown(e, { ...audio, endTime }, 'start', 'audio')}
                      >
                        <div className="w-0.5 h-4 bg-green-600 opacity-70" />
                      </div>

                      {/* Content */}
                      <div className="flex-1 flex items-center px-4 min-w-0">
                        <Music className="w-3 h-3 text-green-600 flex-shrink-0" />
                        <span className="text-[10px] ml-1 truncate text-green-800 dark:text-green-200">
                          {audio.filename?.slice(0, 12) || (audio.type === 'narration' ? 'Narração' : 'Áudio')}
                        </span>
                      </div>

                      {/* End handle */}
                      <div
                        className="absolute right-0 top-0 bottom-0 w-3 cursor-ew-resize hover:bg-white/40 rounded-r flex items-center justify-center z-10"
                        onMouseDown={(e) => handleClipMouseDown(e, { ...audio, endTime }, 'end', 'audio')}
                      >
                        <div className="w-0.5 h-4 bg-green-600 opacity-70" />
                      </div>
                    </div>
                  </TooltipTrigger>
                  <TooltipContent side="top">
                    <p className="text-xs">
                      {formatTime(startTime)} → {formatTime(endTime)}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Arraste para mover • Bordas para ajustar duração
                    </p>
                    {clipDuration < (audio.originalDuration || clipDuration) && (
                      <p className="text-xs text-amber-500">
                        ⚠️ Áudio cortado ({formatTime(clipDuration)} de {formatTime(audio.originalDuration)})
                      </p>
                    )}
                  </TooltipContent>
                </Tooltip>
                
                {/* Hidden audio element for playback */}
                <audio
                  ref={el => audioRefs.current[audio.id] = el}
                  src={(() => {
                    const rawSrc = audio.src || audio.url || '';
                    if (!rawSrc) return '';
                    if (rawSrc.startsWith('http') || rawSrc.startsWith('data:') || rawSrc.startsWith('blob:')) return rawSrc;
                    return `${getApiUrl()}${rawSrc}`;
                  })()}
                  preload="auto"
                />
              </div>
            );
          })}

          {/* Element Tracks */}
          {elements.map((element, elemIndex) => {
            const {
              startTime,
              endTime,
            } = getDisplayTiming(
              element.id,
              'element',
              element.startTime || 0,
              element.endTime ?? duration,
            );
            const startPercent = (startTime / duration) * 100;
            const widthPercent = ((endTime - startTime) / duration) * 100;
            const isActive = currentTime >= startTime && currentTime < endTime;
            const isDragging = isDraggingClip === element.id;
            const trackHeight = expanded ? 'h-14' : 'h-10';
            const clipHeight = expanded ? 'h-10' : 'h-7';
            const clipTop = expanded ? 'top-2' : 'top-1.5';
            // For text elements we prefer the actual typed content as the
            // clip caption (it's more informative). Everything else falls
            // back to the shared Layers label so Whiteboard "Aula 1"
            // shows up on the clip too.
            const clipLabel = element.type === 'text'
              ? (element.content?.slice(0, 16) || getElementLabel(element, elemIndex))
              : getElementLabel(element, elemIndex);

            return (
              <div key={element.id} className={`${trackHeight} relative border-b border-border/30`}>
                {/* Element clip */}
                <Tooltip>
                  <TooltipTrigger asChild>
                    <div
                      className={`absolute ${clipHeight} ${clipTop} rounded border flex items-center group ${getClipColor(element.type)} ${
                        isActive ? 'ring-2 ring-cyan-400 ring-offset-1' : ''
                      } ${isDragging ? 'opacity-75' : ''}`}
                      style={{
                        left: `${startPercent}%`,
                        width: `${widthPercent}%`,
                        minWidth: '30px',
                        cursor: isDragging ? 'grabbing' : 'grab',
                      }}
                      onMouseDown={(e) => handleClipMouseDown(e, element, 'move')}
                      data-testid={`timeline-clip-${element.id}`}
                    >
                      {/* Start handle */}
                      <div
                        className="absolute left-0 top-0 bottom-0 w-3 cursor-ew-resize hover:bg-white/40 rounded-l flex items-center justify-center z-10"
                        onMouseDown={(e) => handleClipMouseDown(e, element, 'start')}
                      >
                        <div className="w-0.5 h-4 bg-current opacity-70" />
                      </div>

                      {/* Content */}
                      <div className="flex-1 flex items-center px-4 min-w-0">
                        {getElementIcon(element.type)}
                        <span className="text-[10px] ml-1 truncate" title={clipLabel}>
                          {clipLabel}
                        </span>
                      </div>

                      {/* End handle */}
                      <div
                        className="absolute right-0 top-0 bottom-0 w-3 cursor-ew-resize hover:bg-white/40 rounded-r flex items-center justify-center z-10"
                        onMouseDown={(e) => handleClipMouseDown(e, element, 'end')}
                      >
                        <div className="w-0.5 h-4 bg-current opacity-70" />
                      </div>
                    </div>
                  </TooltipTrigger>
                  <TooltipContent side="top">
                    <p className="text-xs">
                      {formatTime(startTime)} → {formatTime(endTime)}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Arraste para mover • Bordas para ajustar
                    </p>
                  </TooltipContent>
                </Tooltip>
              </div>
            );
          })}

          {/* Annotation Tracks */}
          {annotations.map((annotation) => {
            const {
              startTime,
              endTime,
            } = getDisplayTiming(
              annotation.id,
              'annotation',
              annotation.startTime || 0,
              annotation.endTime ?? duration,
            );
            const startPercent = (startTime / duration) * 100;
            const widthPercent = ((endTime - startTime) / duration) * 100;
            const isActive = currentTime >= startTime && currentTime < endTime;
            const isDragging = isDraggingClip === annotation.id;
            const shapeType = annotation.shapeType || annotation.type;
            const trackHeight = expanded ? 'h-14' : 'h-10';
            const clipHeight = expanded ? 'h-10' : 'h-7';
            const clipTop = expanded ? 'top-2' : 'top-1.5';

            return (
              <div key={annotation.id} className={`${trackHeight} relative border-b border-border/30`}>
                {/* Annotation clip */}
                <Tooltip>
                  <TooltipTrigger asChild>
                    <div
                      className={`absolute ${clipHeight} ${clipTop} rounded border flex items-center group ${getClipColor(shapeType, true)} ${
                        isActive ? 'ring-2 ring-cyan-400 ring-offset-1' : ''
                      } ${isDragging ? 'opacity-75' : ''}`}
                      style={{
                        left: `${startPercent}%`,
                        width: `${widthPercent}%`,
                        minWidth: '30px',
                        cursor: isDragging ? 'grabbing' : 'grab',
                      }}
                      onMouseDown={(e) => handleClipMouseDown(e, annotation, 'move', 'annotation')}
                      data-testid={`timeline-annotation-${annotation.id}`}
                    >
                      {/* Start handle */}
                      <div
                        className="absolute left-0 top-0 bottom-0 w-3 cursor-ew-resize hover:bg-white/40 rounded-l flex items-center justify-center z-10"
                        onMouseDown={(e) => handleClipMouseDown(e, annotation, 'start', 'annotation')}
                      >
                        <div className="w-0.5 h-4 bg-current opacity-70" />
                      </div>

                      {/* Content */}
                      <div className="flex-1 flex items-center px-4 min-w-0">
                        {getElementIcon(shapeType)}
                        <span className="text-[10px] ml-1 truncate">
                          {getAnnotationLabel(shapeType)}
                        </span>
                      </div>

                      {/* End handle */}
                      <div
                        className="absolute right-0 top-0 bottom-0 w-3 cursor-ew-resize hover:bg-white/40 rounded-r flex items-center justify-center z-10"
                        onMouseDown={(e) => handleClipMouseDown(e, annotation, 'end', 'annotation')}
                      >
                        <div className="w-0.5 h-4 bg-current opacity-70" />
                      </div>
                    </div>
                  </TooltipTrigger>
                  <TooltipContent side="top">
                    <p className="text-xs">
                      {formatTime(startTime)} → {formatTime(endTime)}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Arraste para mover • Bordas para ajustar
                    </p>
                  </TooltipContent>
                </Tooltip>
              </div>
            );
          })}

          {/* Empty state tracks area */}
          {elements.length === 0 && annotations.length === 0 && audioList.length === 0 && (
            <div className="h-20 flex items-center justify-center text-muted-foreground text-sm">
              Adicione elementos para ver na timeline
            </div>
          )}

          {/* Playhead */}
          <div
            className="absolute top-0 bottom-0 w-0.5 bg-cyan-500 pointer-events-none z-20"
            style={{
              left: `${(currentTime / duration) * 100}%`,
              transition: isPlaying ? 'none' : 'left 0.1s',
            }}
          >
            <div className="absolute -top-1 left-1/2 -translate-x-1/2 w-3 h-3 bg-cyan-500 rotate-45" />
          </div>
        </div>
      </div>

      {/* Info bar */}
      <div className="h-6 border-t border-border flex items-center px-4 gap-4 text-[10px] text-muted-foreground bg-muted/20 flex-shrink-0">
        <span>Dica: Arraste os clipes para definir quando cada elemento aparece</span>
        <span className="ml-auto">
          {elements.length} elemento{elements.length !== 1 ? 's' : ''} • {annotations.length} anotaç{annotations.length !== 1 ? 'ões' : 'ão'} • {audioList.length} áudio{audioList.length !== 1 ? 's' : ''}
        </span>
      </div>
    </div>
  );
};

export default Timeline;
