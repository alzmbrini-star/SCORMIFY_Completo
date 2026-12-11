import React, { useState, useEffect, useRef, useCallback } from 'react';
import motion from '../../lib/timelineMotion';
import usePreviewPlayback from '../../lib/usePreviewPlayback';
import {syncLessonBlockMotion} from '../../utils/lessonBlockMotion';
import NativeTextBlocks from './NativeTextBlocks';
import {withEditorFontLink,readyTimelineFonts} from '../../lib/timelineFonts';
import {ensureTimelineFonts} from '../../lib/timelineFonts';
import GuidedPathPreview from './GuidedPathPreview';
import PracticePausePreview from './PracticePausePreview';
import { imageShadowStyle } from '../../utils/imageShadow';
import { assessmentFrameDocument, assessmentFrameSandbox, assessmentFrameAllow } from '../assessment/assessmentFrame';
import axios from 'axios';
import { Button } from '../ui/button';
import { ScrollArea } from '../ui/scroll-area';
import { Slider } from '../ui/slider';
import {
  X,
  ChevronLeft,
  ChevronRight,
  Menu,
  Volume2,
  VolumeX,
  Play,
  Pause,
  SkipBack,
  Maximize,
  Minimize,
  Check,
  Trophy,
  AlertCircle,
  RotateCcw,
  CheckCircle,
  XCircle,
} from 'lucide-react';
import QuizPlayer from '../quiz/QuizPlayer';
import ScenarioPlayer from '../scenario/ScenarioPlayer';
import { sanitizeHtmlForDisplay, getRtfContentStyles, wrapInteractiveFullbleed, fitGameElementToSlide } from '../../utils/htmlUtils';

import { getApiUrl } from '../../utils/apiUrl';
import { resolveHtmlAssetUrls } from '../../utils/htmlAssetUrls';
import { videoQuizSnapshot } from '../../utils/videoQuizDraft';
import { fluidVideoQuizSlide, withVideoQuizPreviewTimeline, readVideoQuizPreviewClock, controlVideoQuizPreview } from '../../utils/videoQuizPreview';
import { hostedVideoQuizConfig } from '../../utils/videoQuizHostedDocument';
const API_URL = getApiUrl();

// Helper to get full asset URL
const getAssetUrl = (src, projectId) => {
  if (!src) return '';
  
  // Replace old domain with current domain for assets
  if (src.startsWith('http')) {
    // Check if it's an asset URL from an old/different domain
    const assetMatch = src.match(/https?:\/\/[^/]+\/api\/projects\/([^/]+)\/assets\/(.+)/);
    if (assetMatch) {
      // Redirect to current server
      return `${API_URL}/api/projects/${assetMatch[1]}/assets/${assetMatch[2]}`;
    }
    return src;
  }
  
  if (src.startsWith('/api/')) return `${API_URL}${src}`;
  // For relative paths stored in course data
  if (src.startsWith('assets/')) return `${API_URL}/api/projects/${projectId}/assets/${src.replace('assets/', '')}`;
  return src;
};

// Ensure embed URLs always have autoplay and correct audio params
const ensureEmbedAutoplay = (url) => {
  if (!url) return url;
  // Never mutate Bunny URLs. Secure embeds may contain a signed token/expires
  // pair and must reach the iframe exactly as supplied by Bunny.
  if (url.includes('iframe.mediadelivery.net/')) return url;
  // YouTube
  if (url.includes('youtube.com/embed/') || url.includes('youtu.be/')) {
    if (!url.includes('autoplay=')) {
      url += (url.includes('?') ? '&' : '?') + 'autoplay=1';
    }
  }
  // Vimeo
  if (url.includes('player.vimeo.com/')) {
    if (!url.includes('autoplay=')) {
      url += (url.includes('?') ? '&' : '?') + 'autoplay=1';
    }
    // Fix muted=1 to muted=0
    url = url.replace('muted=1', 'muted=0');
  }
  return url;
};

// Helper to process HTML content and fix image URLs
const processHtmlContent = (htmlContent, projectId) => {
  if (!htmlContent || typeof htmlContent !== 'string') return '<p>HTML</p>';
  
  // Fix image src URLs
  let processed = resolveHtmlAssetUrls(htmlContent, API_URL);
  
  // Replace old domain URLs for global assets (/api/assets/)
  processed = processed.replace(
    /src="(https?:\/\/[^"]+\/api\/assets\/[^"]+)"/g,
    (match, url) => {
      const assetMatch = url.match(/https?:\/\/[^/]+\/api\/assets\/(.+)/);
      if (assetMatch) {
        return `src="${API_URL}/api/assets/${assetMatch[1]}"`;
      }
      return match;
    }
  );
  
  // Replace old domain URLs for project assets
  processed = processed.replace(
    /src="(https?:\/\/[^"]+\/api\/projects\/[^"]+\/assets\/[^"]+)"/g,
    (match, url) => {
      const assetMatch = url.match(/https?:\/\/[^/]+\/api\/projects\/([^/]+)\/assets\/(.+)/);
      if (assetMatch) {
        return `src="${API_URL}/api/projects/${assetMatch[1]}/assets/${assetMatch[2]}"`;
      }
      return match;
    }
  );
  
  // Replace relative /api/assets/ URLs with full API_URL
  processed = processed.replace(/src="(\/api\/assets\/[^"]+)"/g, `src="${API_URL}$1"`);
  
  // Replace relative /api/projects/ URLs with full API_URL  
  processed = processed.replace(/src="(\/api\/projects\/[^"]+)"/g, `src="${API_URL}$1"`);
  
  // Replace assets/ URLs
  processed = processed.replace(
    /src="(assets\/[^"]+)"/g, 
    (match, path) => `src="${API_URL}/api/projects/${projectId}/assets/${path.replace('assets/', '')}"`
  );
  
  // Sanitize: remove Tailwind CSS variables and editor artifacts
  processed = processed.replace(/--tw-[^;:]+:[^;]*;?\s*/g, '');
  processed = processed.replace(/outline-style:\s*dashed\s*;?\s*/g, '');
  processed = processed.replace(/outline-width:\s*[^;]+;?\s*/g, '');
  processed = processed.replace(/style="\s*;?\s*"/g, '');
  processed = processed.replace(/style='\s*;?\s*'/g, '');
  
  return withEditorFontLink(processed);
};

// Quiz Preview Player - loads questions and renders quiz
const QuizPreviewPlayer = ({ quizConfig, projectId }) => {
  const [questions, setQuestions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let isMounted = true;
    
    const loadQuestions = async () => {
      if (!quizConfig?.questionIds?.length) {
        if (isMounted) {
          setLoading(false);
        }
        return;
      }
      
      try {
        // Load questions by IDs instead of project_id to support cross-project question sharing
        // First try to get questions from the current project
        let allQuestions = [];
        
        try {
          const response = await axios.get(`${API_URL}/api/questions`, {
            params: { project_id: projectId }
          });
          allQuestions = response.data || [];
        } catch (e) {
          console.warn('Failed to load questions by project_id:', e);
        }
        
        // Filter to only selected question IDs
        let selectedQuestions = allQuestions.filter(q => 
          quizConfig.questionIds.includes(q.id)
        );
        
        // If no questions found, try loading all questions (for cross-project questions)
        if (selectedQuestions.length === 0 && quizConfig.questionIds.length > 0) {
          try {
            const allQuestionsResponse = await axios.get(`${API_URL}/api/questions`);
            const allAvailableQuestions = allQuestionsResponse.data || [];
            selectedQuestions = allAvailableQuestions.filter(q => 
              quizConfig.questionIds.includes(q.id)
            );
          } catch (e) {
            console.warn('Failed to load all questions:', e);
          }
        }
        
        if (!isMounted) return;
        
        setQuestions(selectedQuestions);
      } catch (err) {
        console.error('Failed to load quiz questions:', err);
        if (isMounted) {
          setError(err.message);
        }
      } finally {
        if (isMounted) {
          setLoading(false);
        }
      }
    };

    loadQuestions();
    
    return () => {
      isMounted = false;
    };
  }, [quizConfig, projectId]);

  const handleQuizComplete = async (results) => {
    console.log('Quiz completed:', results);
    // In preview mode, we just log. In SCORM export, this will call the SCORM API
  };

  // Always render a container div to maintain stable DOM structure
  const isTransparent = quizConfig?.transparentBackground === true;
  return (
    <div className={`w-full h-full ${isTransparent ? 'bg-transparent' : 'bg-slate-800'}`}>
      {loading ? (
        <div className="w-full h-full flex items-center justify-center">
          <div className="animate-spin w-8 h-8 border-4 border-cyan-500 border-t-transparent rounded-full" />
        </div>
      ) : questions.length === 0 ? (
        <div className="w-full h-full flex flex-col items-center justify-center text-white">
          <AlertCircle className="w-12 h-12 mb-4 text-amber-500" />
          <p>Nenhuma questão encontrada para este quiz</p>
        </div>
      ) : (
        <QuizPlayer
          quizConfig={quizConfig}
          questions={questions}
          onComplete={handleQuizComplete}
          embedded={true}
          darkMode={true}
          transparentBackground={isTransparent}
        />
      )}
    </div>
  );
};

const CoursePreview = ({ course, projectId, onClose }) => {
  useEffect(()=>{ensureTimelineFonts().catch(()=>{});},[]);
  const [currentSlideIndex, setCurrentSlideIndex] = useState(0);
  const [showSidebar, setShowSidebar] = useState(false);
  const [volume, setVolume] = useState(0.7);
  const [isMuted, setIsMuted] = useState(false);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [mediaDuration, setMediaDuration] = useState(0);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [slideScale, setSlideScale] = useState(1);
  const [viewport, setViewport] = useState({width:960,height:540});
  
  const containerRef = useRef(null);
  const globalAudioRef = useRef(null);
  const slideAudiosRef = useRef([]);
  const slideContainerRef = useRef(null);
  const slideWrapperRef = useRef(null);
  
  const slides = course?.slides || [];
  const currentSlide = slides[currentSlideIndex];
  useEffect(()=>syncLessonBlockMotion(slideWrapperRef.current,currentTime,isPlaying),[currentTime,isPlaying,currentSlideIndex]);
  useEffect(()=>{if(currentSlide)readyTimelineFonts([currentSlide]).catch(()=>{});},[currentSlide]);
  const slideDuration = currentSlide?.duration || 10;

  // The avatar's own player owns time while its questions are in progress.
  // Never let a five-second slide timer remove a longer interactive video.
  const hasVideoQuiz = currentSlide?.elements?.some(el => Boolean(videoQuizSnapshot(el)));
  const hasSlideKiln = currentSlide?.elements?.some(el => el.source === 'slidekiln');
  const timelineDuration = hasVideoQuiz ? Math.max(slideDuration, mediaDuration) : slideDuration;
  const fluidVideo = fluidVideoQuizSlide(currentSlide) || (currentSlide?.elements?.length === 1 && currentSlide.elements[0].source === 'slidekiln');
  useEffect(() => {
    setMediaDuration(0);
    const receive = event => {
      const clock = readVideoQuizPreviewClock(event, slideWrapperRef.current, currentSlide);
      if (clock) { setCurrentTime(clock.time); setIsPlaying(clock.playing); setMediaDuration(clock.duration); }
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, [currentSlide]);
  
  // Calculate slide scale to fit in the available space
  const calculateScale = useCallback(() => {
    if (!slideWrapperRef.current || !currentSlide) return;
    
    const wrapper = slideWrapperRef.current;
    const wrapperRect = wrapper.getBoundingClientRect();
    const slideWidth = currentSlide.width || 960;
    const slideHeight = currentSlide.height || 540;
    
    // Account for padding
    const availableWidth = wrapperRect.width - 48; // p-6 = 24px * 2
    const availableHeight = wrapperRect.height - 48;
    if (fluidVideo) {
      setViewport({width:Math.max(1,availableWidth),height:Math.max(1,availableHeight)});
      setSlideScale(1);
      return;
    }
    
    const scaleX = availableWidth / slideWidth;
    const scaleY = availableHeight / slideHeight;
    const scale = Math.min(scaleX, scaleY, 1);
    
    setSlideScale(scale);
  }, [currentSlide, fluidVideo]);
  
  // Update scale on mount, resize, and slide change
  useEffect(() => {
    calculateScale();
    window.addEventListener('resize', calculateScale);
    const observer=typeof ResizeObserver!=='undefined'?new ResizeObserver(calculateScale):null;
    if(observer && slideWrapperRef.current)observer.observe(slideWrapperRef.current);
    return () => {window.removeEventListener('resize', calculateScale);observer?.disconnect();};
  }, [calculateScale, currentSlideIndex]);
  
  // Initialize global audio
  useEffect(() => {
    if (course?.globalAudio?.src) {
      const audioUrl = getAssetUrl(course.globalAudio.src, projectId);
      globalAudioRef.current = new Audio(audioUrl);
      globalAudioRef.current.loop = true;
      globalAudioRef.current.volume = (course.globalAudio.volume || 0.5) * volume;
    }
    
    return () => {
      if (globalAudioRef.current) {
        globalAudioRef.current.pause();
        globalAudioRef.current = null;
      }
    };
  }, [course?.globalAudio, projectId, volume]);
  
  // Update global audio volume when volume changes
  useEffect(() => {
    if (globalAudioRef.current) {
      globalAudioRef.current.volume = isMuted ? 0 : (course?.globalAudio?.volume || 0.5) * volume;
    }
    slideAudiosRef.current.forEach(audio => {
      if (audio) {
        audio.volume = isMuted ? 0 : volume;
      }
    });
  }, [volume, isMuted, course?.globalAudio?.volume]);
  
  // Handle slide change - stop audio and clear timeline
  const prevSlideIndexRef = useRef(currentSlideIndex);
  useEffect(() => {
    // Only run on actual slide change, not initial mount
    if (prevSlideIndexRef.current !== currentSlideIndex) {
      prevSlideIndexRef.current = currentSlideIndex;
      
      // Stop all slide audios
      slideAudiosRef.current.forEach(audio => {
        if (audio) {
          audio.pause();
          audio.currentTime = 0;
        }
      });
      slideAudiosRef.current = [];
      
    }
  }, [currentSlideIndex]);

  // Initialize slide audios when slide changes
  useEffect(() => {
    if (currentSlide?.audio && currentSlide.audio.length > 0) {
      // Create audio elements for this slide
      const audios = currentSlide.audio.map(audioData => {
        if (audioData.src) {
          const audioUrl = getAssetUrl(audioData.src, projectId);
          const audio = new Audio(audioUrl);
          audio.volume = isMuted ? 0 : (audioData.volume || 1) * volume;
          audio.preload = 'auto';
          // Store the startTime for this audio
          audio.dataset.startTime = audioData.startTime || 0;
          return audio;
        }
        return null;
      }).filter(Boolean);
      
      slideAudiosRef.current = audios;
    }
    
    return () => {
      // Cleanup audios when slide changes
      slideAudiosRef.current.forEach(audio => {
        if (audio) {
          audio.pause();
          audio.src = '';
        }
      });
    };
  }, [currentSlide?.audio, projectId, volume, isMuted]);
  
  usePreviewPlayback({playing:isPlaying, externalClock:hasVideoQuiz || hasSlideKiln,
    slideKey:currentSlideIndex, duration:slideDuration, time:currentTime, onTime:setCurrentTime,
    onComplete:() => {
      if(currentSlide?.elements?.some(e=>e.practicePause)){setCurrentTime(Math.max(0,slideDuration-.001));setIsPlaying(false);return;}
      setCurrentTime(0);
      if (currentSlideIndex < slides.length - 1) setCurrentSlideIndex(currentSlideIndex + 1);
      else setIsPlaying(false);
    }});

  // Audio follows the same elapsed clock without restarting it on each frame.
  useEffect(() => {
    if (isPlaying && !hasVideoQuiz && !hasSlideKiln) {
      // Start slide audios based on their startTime
      slideAudiosRef.current.forEach(audio => {
        if (audio && !audio.playing) {
          const audioStartTime = parseFloat(audio.dataset.startTime || 0);
          if (currentTime >= audioStartTime && audio.paused && !audio.ended && !audio.dataset.previewPlayPending) {
            audio.currentTime = currentTime - audioStartTime;
            audio.dataset.previewPlayPending = '1';
            audio.play().catch(() => {}).finally(() => { delete audio.dataset.previewPlayPending; });
          }
        }
      });
    } else {
      // Pause all slide audios when not playing
      slideAudiosRef.current.forEach(audio => {
        if (audio) {
          audio.pause();
        }
      });
    }
    
  }, [isPlaying, slideDuration, currentSlideIndex, slides.length, currentTime, hasVideoQuiz, hasSlideKiln]);
  
  // Start/stop global audio with playback
  useEffect(() => {
    if (globalAudioRef.current) {
      if (isPlaying) {
        globalAudioRef.current.play().catch(() => {});
      } else {
        globalAudioRef.current.pause();
      }
    }
  }, [isPlaying]);
  
  const goToSlide = (index) => {
    if (index >= 0 && index < slides.length) {
      setCurrentSlideIndex(index);
      setCurrentTime(0);
      setIsPlaying(false);
    }
  };
  
  const prevSlide = () => goToSlide(currentSlideIndex - 1);
  const nextSlide = () => goToSlide(currentSlideIndex + 1);
  
  const toggleFullscreen = () => {
    if (!document.fullscreenElement) {
      containerRef.current?.requestFullscreen();
      setIsFullscreen(true);
    } else {
      document.exitFullscreen();
      setIsFullscreen(false);
    }
  };
  
  // Listen for fullscreen changes
  useEffect(() => {
    const handleFullscreenChange = () => {
      setIsFullscreen(!!document.fullscreenElement);
    };
    document.addEventListener('fullscreenchange', handleFullscreenChange);
    return () => document.removeEventListener('fullscreenchange', handleFullscreenChange);
  }, []);
  
  // Keyboard navigation
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'ArrowLeft') {
        setCurrentSlideIndex(prev => Math.max(0, prev - 1));
        setCurrentTime(0);
        setIsPlaying(false);
      } else if (e.key === 'ArrowRight') {
        setCurrentSlideIndex(prev => Math.min(slides.length - 1, prev + 1));
        setCurrentTime(0);
        setIsPlaying(false);
      } else if (e.key === 'Escape') {
        onClose();
      } else if (e.key === ' ') {
        e.preventDefault();
        setIsPlaying(prev => !prev);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [slides.length, onClose]);
  
  // Check if element should be visible based on timeline
  const isElementVisible = (element) => {
    if (videoQuizSnapshot(element)) return true;
    const startTime = element.startTime != null ? element.startTime : 0;
    const endTime = element.endTime != null ? element.endTime : slideDuration;
    const isVisible = currentTime >= startTime - 0.05 && currentTime <= endTime + 0.05;
    return isVisible;
  };
  
  // Get animation styles for element based on current time
  const getElementAnimationStyle = (element) => {
    if (motion.enabled(element)) return motion.style(element,currentTime,slideDuration,window.matchMedia?.('(prefers-reduced-motion: reduce)').matches);
    if (videoQuizSnapshot(element)) return {};
    const startTime = element.startTime != null ? element.startTime : 0;
    const endTime = element.endTime != null ? element.endTime : slideDuration;
    const entranceAnim = element.animation?.entrance;
    const exitAnim = element.animation?.exit;
    const animDuration = 0.5; // Animation duration in seconds
    
    let animStyle = {};
    
    // Entrance animation (first 0.5s after startTime)
    if (entranceAnim && currentTime >= startTime && currentTime < startTime + animDuration) {
      const progress = (currentTime - startTime) / animDuration;
      switch (entranceAnim) {
        case 'fadeIn':
          animStyle = { opacity: progress };
          break;
        case 'slideFromLeft':
          animStyle = { transform: `translateX(${(1 - progress) * -100}%)`, opacity: progress };
          break;
        case 'slideFromRight':
          animStyle = { transform: `translateX(${(1 - progress) * 100}%)`, opacity: progress };
          break;
        case 'slideFromTop':
          animStyle = { transform: `translateY(${(1 - progress) * -100}%)`, opacity: progress };
          break;
        case 'slideFromBottom':
          animStyle = { transform: `translateY(${(1 - progress) * 100}%)`, opacity: progress };
          break;
        case 'zoomIn':
          animStyle = { transform: `scale(${0.5 + progress * 0.5})`, opacity: progress };
          break;
        default:
          break;
      }
    }
    // Exit animation (last 0.5s before endTime)
    else if (exitAnim && currentTime > endTime - animDuration && currentTime <= endTime) {
      const progress = (endTime - currentTime) / animDuration;
      switch (exitAnim) {
        case 'fadeOut':
          animStyle = { opacity: progress };
          break;
        case 'slideToLeft':
          animStyle = { transform: `translateX(${(1 - progress) * -100}%)`, opacity: progress };
          break;
        case 'slideToRight':
          animStyle = { transform: `translateX(${(1 - progress) * 100}%)`, opacity: progress };
          break;
        case 'slideToTop':
          animStyle = { transform: `translateY(${(1 - progress) * -100}%)`, opacity: progress };
          break;
        case 'slideToBottom':
          animStyle = { transform: `translateY(${(1 - progress) * 100}%)`, opacity: progress };
          break;
        case 'zoomOut':
          animStyle = { transform: `scale(${0.5 + progress * 0.5})`, opacity: progress };
          break;
        default:
          break;
      }
    }
    
    return animStyle;
  };
  
  if (!course || !currentSlide) {
    return (
      <div className="fixed inset-0 z-[9999] bg-black flex items-center justify-center">
        <p className="text-white">Nenhum curso para visualizar</p>
        <Button variant="ghost" className="absolute top-4 right-4 text-white" onClick={onClose}>
          <X className="w-6 h-6" />
        </Button>
      </div>
    );
  }
  
  const slideWidth = currentSlide.width || 960;
  const slideHeight = currentSlide.height || 540;
  
  return (
    <div 
      ref={containerRef}
      className="fixed inset-0 z-[9999] bg-gradient-to-br from-slate-900 via-slate-800 to-slate-900 flex flex-col"
      data-testid="course-preview"
    >
      {/* Header */}
      <div className="h-12 bg-black/50 backdrop-blur-sm flex items-center justify-between px-4 border-b border-white/10">
        <div className="flex items-center gap-3">
          <Button
            variant="ghost"
            size="icon"
            className="text-white/80 hover:text-white hover:bg-white/10"
            onClick={() => setShowSidebar(!showSidebar)}
          >
            <Menu className="w-5 h-5" />
          </Button>
          <h2 className="text-white font-medium truncate max-w-[300px]">
            {course.metadata?.title || 'Visualização do Curso'}
          </h2>
        </div>
        
        <div className="flex items-center gap-2">
          <span className="text-white/60 text-sm">
            Slide {currentSlideIndex + 1} de {slides.length}
          </span>
          <Button
            variant="ghost"
            size="icon"
            className="text-white/80 hover:text-white hover:bg-white/10"
            onClick={toggleFullscreen}
          >
            {isFullscreen ? <Minimize className="w-5 h-5" /> : <Maximize className="w-5 h-5" />}
          </Button>
          <Button
            variant="ghost"
            size="icon"
            className="text-white/80 hover:text-white hover:bg-white/10"
            onClick={onClose}
          >
            <X className="w-5 h-5" />
          </Button>
        </div>
      </div>
      
      <div className="flex-1 flex overflow-hidden">
        {/* Sidebar */}
        <div className={`
          ${showSidebar ? 'w-64' : 'w-0'} 
          transition-all duration-300 overflow-hidden
          bg-black/30 backdrop-blur-sm border-r border-white/10
        `}>
          <ScrollArea className="h-full">
            <div className="p-3 space-y-2">
              <h3 className="text-white/60 text-xs uppercase tracking-wider mb-3">Navegação</h3>
              {slides.map((slide, index) => (
                <div
                  key={slide.id}
                  className={`
                    relative rounded-lg overflow-hidden cursor-pointer
                    transition-all duration-200 group
                    ${index === currentSlideIndex 
                      ? 'ring-2 ring-cyan-500 ring-offset-2 ring-offset-slate-900' 
                      : 'hover:ring-2 hover:ring-white/30'}
                  `}
                  onClick={() => goToSlide(index)}
                >
                  <div 
                    className="aspect-video bg-slate-800"
                    style={{
                      background: slide.background || '#fff',
                      ...(slide.backgroundImage?{backgroundImage:`url(${getAssetUrl(slide.backgroundImage, projectId)})`}:{}),
                      backgroundSize: 'cover',
                      backgroundPosition: 'center',
                    }}
                  />
                  <div className="absolute inset-0 flex items-end p-2 bg-gradient-to-t from-black/70 to-transparent">
                    <div className="flex items-center gap-2 w-full">
                      <span className={`
                        w-5 h-5 rounded-full flex items-center justify-center text-xs font-bold
                        ${index === currentSlideIndex 
                          ? 'bg-cyan-500 text-white' 
                          : index < currentSlideIndex 
                            ? 'bg-green-500 text-white' 
                            : 'bg-white/20 text-white/60'}
                      `}>
                        {index < currentSlideIndex ? '✓' : index + 1}
                      </span>
                      <span className="text-white text-xs truncate flex-1">
                        {slide.title || `Slide ${index + 1}`}
                      </span>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </ScrollArea>
        </div>
        
        {/* Main Slide Area */}
        <div 
          ref={slideWrapperRef}
          className="flex-1 flex items-center justify-center p-6 overflow-hidden"
        >
          <div 
            ref={slideContainerRef}
            data-testid="course-preview-stage"
            className="relative shadow-2xl rounded-lg overflow-hidden"
            style={{
              width: fluidVideo ? viewport.width : currentSlide?.width || 960,
              height: fluidVideo ? viewport.height : currentSlide?.height || 540,
              flexShrink: 0,
              background: currentSlide?.background || '#FFFFFF',
              transform: `scale(${slideScale})`,
              transformOrigin: 'center center',
            }}
          >
            {/* Background Image */}
            {currentSlide?.backgroundImage && (
              <img
                src={getAssetUrl(currentSlide.backgroundImage, projectId)}
                alt=""
                className="absolute inset-0 w-full h-full"
                style={{ zIndex: 0, objectFit: 'fill', opacity: currentSlide.backgroundImageOpacity != null ? currentSlide.backgroundImageOpacity : 1 }}
              />
            )}

            {/* Background Image Overlay/Scrim (Aesthetic Analyzer).
                Suppressed when the image came from the Brand Library —
                author already made an intentional choice. See SlideCanvas
                for the full rationale. */}
            {currentSlide?.backgroundImage && currentSlide?.backgroundImageOverlay && (
              currentSlide?.backgroundImageSource !== 'brand_library' || currentSlide?.backgroundImageOverlayForce
            ) && (
              <div
                className="absolute inset-0 pointer-events-none"
                style={{
                  zIndex: 1,
                  background:
                    currentSlide.backgroundImageOverlay === 'dark'
                      ? 'linear-gradient(180deg,rgba(0,0,0,0.45),rgba(0,0,0,0.65))'
                      : currentSlide.backgroundImageOverlay === 'light'
                      ? 'linear-gradient(180deg,rgba(255,255,255,0.55),rgba(255,255,255,0.75))'
                      : currentSlide.backgroundImageOverlay,
                }}
              />
            )}
            
            {/* Elements - positioned absolutely within slide dimensions */}
            {currentSlide?.elements?.filter(el => el.visible !== false && isElementVisible(el)).map((element) => {
              const animStyle = getElementAnimationStyle(element);
              const slideWidth = currentSlide?.width || 960;
              const slideHeight = currentSlide?.height || 540;
              const displayElement = fluidVideo ? {...element,x:0,y:0,width:viewport.width,height:viewport.height} : fitGameElementToSlide(element, slideWidth, slideHeight);
              // Use element opacity only if > 0, otherwise default to 1
              const elementOpacity = element.style?.opacity != null && element.style.opacity > 0 
                ? element.style.opacity 
                : 1;
              
              // Check if element is truly fullscreen (covers most of the slide area)
              const isElementFullscreen = displayElement.objectFit === 'cover' && 
                displayElement.width >= slideWidth * 0.95 && 
                displayElement.height >= slideHeight * 0.95 &&
                displayElement.x <= slideWidth * 0.05 &&
                displayElement.y <= slideHeight * 0.05;
              
              return (
              <div
                key={element.id}
                className="absolute transition-all duration-100"
                style={{
                  left: `${displayElement.x || 0}px`,
                  top: `${displayElement.y || 0}px`,
                  width: `${displayElement.width || 100}px`,
                  height: `${displayElement.height || 100}px`,
                  zIndex: (element.zIndex || 0) + 1,
                  opacity: animStyle.opacity ?? elementOpacity,
                  transform: animStyle.transform || (element.rotation ? `rotate(${element.rotation}deg)` : undefined),
                  transition: motion.enabled(element)?'none':undefined,
                }}
              >
                {/* Text */}
                {element.type === 'text' && (
                  <div
                    className="w-full h-full p-2 whitespace-pre-wrap overflow-hidden"
                    style={{
                      fontSize: element.style?.fontSize || 16,
                      fontFamily: element.style?.fontFamily || 'inherit',
                      fontWeight: element.style?.fontWeight || 'normal',
                      color: element.style?.fontColor || '#000000',
                      textAlign: element.style?.textAlign || 'left',
                      backgroundColor: element.style?.transparentBackground ? 'transparent' : (element.style?.textBackgroundColor || element.style?.backgroundColor || 'rgba(255,255,255,0.9)'),
                      padding: element.style?.padding,
                      borderRadius: element.style?.borderRadius || 4,
                      textShadow: element.style?.textShadow,
                    }}
                  >
                    <NativeTextBlocks element={element} time={currentTime}/>
                  </div>
                )}
                
                {/* Image */}
                {element.type === 'image' && (
                  <img
                    src={getAssetUrl(element.src || element.imageUrl, projectId)}
                    alt=""
                    style={{ 
                      width: '100%', 
                      height: '100%', 
                      objectFit: element.objectFit || 'contain',
                      display: 'block',
                      ...imageShadowStyle(element.imageShadow),
                    }}
                  />
                )}
                
                {/* Shape */}
                {element.type === 'shape' && (
                  <div
                    className="w-full h-full flex items-center justify-center"
                    style={{
                      backgroundColor: element.style?.fill || '#7C3AED',
                      border: element.style?.stroke ? `2px solid ${element.style.stroke}` : 'none',
                      borderRadius: element.shapeType === 'ellipse' ? '50%' : 
                                    element.shapeType === 'rounded_rectangle' ? 8 : 0,
                    }}
                  >
                    {element.content && (
                      <span style={{ color: element.style?.fontColor || '#fff', fontSize: element.style?.fontSize || 14 }}>
                        {element.content}
                      </span>
                    )}
                  </div>
                )}
                
                {/* Video */}
                {element.type === 'video' && (
                  <div 
                    className="w-full h-full rounded overflow-hidden"
                    style={{ background: 'transparent' }}
                  >
                    {element.embedUrl ? (
                      <iframe
                        src={ensureEmbedAutoplay(getAssetUrl(element.embedUrl, projectId))}
                        className="w-full h-full border-0"
                        style={{ background: 'transparent' }}
                        allow="autoplay; fullscreen; encrypted-media"
                        allowFullScreen
                        loading="lazy"
                        referrerPolicy={element.embedUrl.includes('iframe.mediadelivery.net') ? 'no-referrer' : 'strict-origin-when-cross-origin'}
                        title="Video"
                      />
                    ) : element.src ? (
                      <video
                        src={getAssetUrl(element.src, projectId)}
                        autoPlay
                        loop
                        muted={isMuted}
                        playsInline
                        className="w-full h-full"
                        style={{ 
                          objectFit: element.objectFit || 'contain', 
                          background: 'transparent',
                          backgroundColor: 'transparent'
                        }}
                      />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center text-white">
                        Vídeo
                      </div>
                    )}
                  </div>
                )}
                
                {/* Button */}
                {element.type === 'button' && (
                  <a
                    href={getAssetUrl(element.buttonUrl, projectId)}
                    target={element.openInNewTab ? '_blank' : '_self'}
                    rel="noopener noreferrer"
                    className="w-full h-full flex items-center justify-center"
                  >
                    <button
                      className={`px-6 py-3 rounded-lg font-semibold flex items-center gap-2 transition-all ${
                        element.buttonStyle === 'primary' 
                          ? 'bg-gradient-to-r from-purple-600 to-cyan-500 text-white' 
                          : element.buttonStyle === 'secondary'
                          ? 'bg-gray-600 text-white'
                          : element.buttonStyle === 'outline'
                          ? 'border-2 border-purple-600 text-purple-600 bg-transparent'
                          : 'bg-transparent text-gray-700'
                      }`}
                      style={{ fontSize: element.style?.fontSize || 16 }}
                    >
                      {element.buttonIcon && <span>{element.buttonIcon}</span>}
                      {element.buttonText || 'Clique aqui'}
                    </button>
                  </a>
                )}
                
                {/* HTML */}
                {element.type === 'html' && (
                  <iframe
                    data-lesson-block-motion={element.lessonBlockMotion?.version===1?'1':undefined}
                    onLoad={()=>syncLessonBlockMotion(slideWrapperRef.current,currentTime,isPlaying)}
                    data-guided-id={element.guidedActivity?.id}
                    srcDoc={(() => {
                      if (element.assessmentConfig) return wrapInteractiveFullbleed(assessmentFrameDocument(element), element.htmlDisplayMode || 'fit');
                      const raw = processHtmlContent(element.htmlContent, projectId);
                      const isFullDoc = /<!doctype\s+html|<html[\s>]/i.test(raw);
                      if (isFullDoc || hostedVideoQuizConfig(element)) return withVideoQuizPreviewTimeline(wrapInteractiveFullbleed(raw, element.htmlDisplayMode || 'page'));
                      return `
                      <html>
                        <head>
                          <style>
                            ${getRtfContentStyles({ textColor: '#f1f5f9', backgroundColor: 'transparent' })}
                            /* CoursePreview-specific overrides */
                            body {
                              padding: ${element.objectFit === 'cover' ? '0' : '8px'};
                              overflow: ${element.objectFit === 'cover' ? 'hidden' : 'auto'};
                              ${element.style?.textShadow ? `text-shadow: ${element.style.textShadow};` : ''}
                              ${element.objectFit === 'cover' ? 'width: 100%; height: 100%;' : ''}
                            }
                            html {
                              ${element.objectFit === 'cover' ? 'width: 100%; height: 100%;' : ''}
                            }
                            html, body, .content-wrapper { background: transparent !important; }
                            /* Hide scrollbar but allow scrolling */
                            html, body {
                              scrollbar-width: none; /* Firefox */
                              -ms-overflow-style: none; /* IE/Edge */
                            }
                            ::-webkit-scrollbar { 
                              display: none; /* Chrome/Safari/Opera */
                              width: 0;
                              height: 0;
                            }
                            
                            ${isElementFullscreen ? `
                            /* FULLSCREEN MODE - image fills entire container */
                            html, body { width: 100% !important; height: 100% !important; overflow: hidden !important; margin: 0 !important; padding: 0 !important; }
                            body > *, body div, body p, body span { width: 100% !important; height: 100% !important; margin: 0 !important; padding: 0 !important; text-align: center !important; position: relative !important; }
                            img, body img { 
                              width: 100% !important; 
                              height: 100% !important; 
                              max-width: none !important; 
                              max-height: none !important;
                              min-width: 100% !important;
                              min-height: 100% !important;
                              object-fit: cover !important; 
                              display: block !important;
                              margin: 0 !important;
                              padding: 0 !important;
                              border: none !important;
                              border-radius: 0 !important;
                              float: none !important;
                              position: absolute !important;
                              top: 0 !important;
                              left: 0 !important;
                            }
                            ` : ``}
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
                              padding: 0.75rem 1rem;
                              color: #f1f5f9;
                            }
                            td {
                              border-bottom: 1px solid #334155;
                              padding: 0.75rem 1rem;
                              background: #1e293b;
                              color: #e2e8f0;
                            }
                            tr:nth-child(even) td { background: #1a2433; }
                            a { color: #22d3ee; }
                          </style>
                        </head>
                        <body>${raw}</body>
                      </html>`;
                    })()}
                    className="w-full h-full border-0 rounded"
                    style={{ 
                      background: 'transparent', 
                      overflow: isElementFullscreen ? 'hidden' : 'auto',
                      position: isElementFullscreen ? 'relative' : 'static',
                      scrollbarWidth: 'none',
                      msOverflowStyle: 'none'
                    }}
                    sandbox={element.assessmentConfig ? assessmentFrameSandbox : hostedVideoQuizConfig(element) ? 'allow-scripts allow-same-origin' : 'allow-scripts'}
                    allow={element.assessmentConfig ? assessmentFrameAllow : videoQuizSnapshot(element) ? 'autoplay; fullscreen; picture-in-picture' : undefined}
                    data-video-quiz-key={videoQuizSnapshot(element)?.key}
                    allowFullScreen={Boolean(element.assessmentConfig)}
                    title="HTML Content"
                  />
                )}
                
                {/* Flipbook */}
                {element.type === 'flipbook' && element.pdfDisplay === 'pages' && element.pdfPages?.length > 0 ? (
                  <div className="w-full h-full overflow-auto" style={{ background: 'transparent' }}>
                    {element.pdfPages.map((p, i) => (
                      <img key={i} src={getAssetUrl(p, projectId)} alt={`Página ${i + 1}`} className="w-full h-auto block" style={{ marginBottom: 8, borderRadius: 6 }} />
                    ))}
                  </div>
                ) : element.type === 'flipbook' && element.flipbookUrl ? (
                  <iframe
                    src={getAssetUrl(element.flipbookUrl, projectId) + (element.pdfDisplay === 'clean' ? '#toolbar=0&navpanes=0&scrollbar=0' : '')}
                    className="w-full h-full border-0 bg-gray-100 rounded"
                    allow="fullscreen"
                    title="Flipbook"
                  />
                ) : null}
                
                {/* Quiz - Interactive in preview */}
                {element.type === 'quiz' && element.quizConfig && (
                  <div className="w-full h-full" key={`quiz-wrapper-${element.id}`}>
                    <QuizPreviewPlayer
                      key={`quiz-player-${element.id}`}
                      quizConfig={element.quizConfig}
                      projectId={projectId}
                    />
                  </div>
                )}

                {/* Scenario - Interactive in preview */}
                {element.type === 'scenario' && element.scenarioData && (
                  <div className="w-full h-full" key={`scenario-wrapper-${element.id}`}>
                    <ScenarioPlayer
                      key={`scenario-player-${element.id}`}
                      scenarioData={element.scenarioData}
                    />
                  </div>
                )}
              </div>
            );
            })}
            
            {/* Annotations */}
            <svg
              className="absolute inset-0 pointer-events-none"
              style={{ width: '100%', height: '100%', zIndex: 100 }}
              viewBox={`0 0 ${slideWidth} ${slideHeight}`}
              preserveAspectRatio="none"
            >
              {currentSlide.annotations?.filter(a => {
                const startTime = a.startTime || 0;
                const endTime = a.endTime ?? slideDuration;
                return currentTime >= startTime && currentTime < endTime;
              }).map((annotation) => (
                <g key={annotation.id} data-testid={'preview-annotation-'+annotation.id} style={motion.enabled(annotation)?motion.style(annotation,currentTime,slideDuration,window.matchMedia?.('(prefers-reduced-motion: reduce)').matches):undefined}>
                  {annotation.type === 'freehand' && annotation.points?.length > 0 && (
                    <path
                      d={`M ${annotation.points[0].x} ${annotation.points[0].y} ${annotation.points.slice(1).map(p => `L ${p.x} ${p.y}`).join(' ')}`}
                      stroke={annotation.color || '#EF4444'}
                      strokeWidth={annotation.strokeWidth || 3}
                      fill="none"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  )}
                  {annotation.type === 'arrow' && annotation.points?.length >= 2 && (
                    <>
                      <defs>
                        <marker
                          id={`preview-arrow-${annotation.id}`}
                          markerWidth="10"
                          markerHeight="7"
                          refX="9"
                          refY="3.5"
                          orient="auto"
                        >
                          <polygon points="0 0, 10 3.5, 0 7" fill={annotation.color || '#EF4444'} />
                        </marker>
                      </defs>
                      <line
                        x1={annotation.points[0].x}
                        y1={annotation.points[0].y}
                        x2={annotation.points[1].x}
                        y2={annotation.points[1].y}
                        stroke={annotation.color || '#EF4444'}
                        strokeWidth={annotation.strokeWidth || 3}
                        markerEnd={`url(#preview-arrow-${annotation.id})`}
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
                        stroke={annotation.color || '#EF4444'}
                        strokeWidth={annotation.strokeWidth || 3}
                        fill={motion.annotationFill(annotation)}
                      />
                    );
                  })()}
                  {annotation.type === 'rectangle' && annotation.points?.length >= 2 && (
                    <rect
                      x={Math.min(annotation.points[0].x, annotation.points[1].x)}
                      y={Math.min(annotation.points[0].y, annotation.points[1].y)}
                      width={Math.abs(annotation.points[1].x - annotation.points[0].x)}
                      height={Math.abs(annotation.points[1].y - annotation.points[0].y)}
                      stroke={annotation.color || '#EF4444'}
                      strokeWidth={annotation.strokeWidth || 3}
                      fill={motion.annotationFill(annotation)}
                    />
                  )}
                </g>
              ))}
            </svg>
          </div>
        </div>
      </div>
      
      {/* Controls Bar */}
      <GuidedPathPreview course={course} index={currentSlideIndex} onNavigate={goToSlide}/>
      <PracticePausePreview course={course}/>
      <div className="h-20 bg-black/50 backdrop-blur-sm border-t border-white/10 flex flex-col">
        {/* Progress Bar */}
        <div data-testid="preview-timeline" className="h-1 bg-white/10 relative cursor-pointer" onClick={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const x = e.clientX - rect.left;
          const percent = x / rect.width;
          const time = Math.max(0, Math.min(1, percent)) * timelineDuration;
          if (hasVideoQuiz) controlVideoQuizPreview(slideWrapperRef.current, 'seek', time);
          else setCurrentTime(time);
        }}>
          <div 
            className="h-full bg-gradient-to-r from-purple-500 to-cyan-500 transition-all"
            style={{ width: `${Math.min(100, currentTime / timelineDuration * 100)}%` }}
          />
        </div>
        
        <div className="flex-1 min-w-0 flex items-center justify-between gap-2 px-2 md:px-6">
          {/* Left controls */}
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="icon"
              className="text-white/80 hover:text-white hover:bg-white/10"
              aria-label="Voltar ao início"
              onClick={() => { if (hasVideoQuiz) controlVideoQuizPreview(slideWrapperRef.current, 'seek', 0); else { setCurrentTime(0); setIsPlaying(false); } }}
            >
              <SkipBack className="w-5 h-5" />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="text-white/80 hover:text-white hover:bg-white/10 w-12 h-12"
              aria-label={isPlaying ? 'Pausar' : 'Reproduzir'}
              onClick={() => hasVideoQuiz ? controlVideoQuizPreview(slideWrapperRef.current, isPlaying ? 'pause' : 'play') : setIsPlaying(!isPlaying)}
            >
              {isPlaying ? <Pause className="w-6 h-6" /> : <Play className="w-6 h-6" />}
            </Button>
            <span className="hidden md:inline text-white/60 text-sm font-mono min-w-[80px]">
              {currentTime.toFixed(1)}s / {timelineDuration}s
            </span>
          </div>
          
          {/* Center - Navigation */}
          <div className="flex min-w-0 shrink-0 items-center gap-2 md:gap-4">
            <Button
              variant="outline"
              className="border-white/20 text-white hover:bg-white/10"
              onClick={prevSlide}
              disabled={currentSlideIndex === 0}
              aria-label="Slide anterior"
            >
              <ChevronLeft className="w-4 h-4 mr-1" />
              <span className="hidden sm:inline">Anterior</span>
            </Button>
            <div className="flex items-center gap-2">
              {slides.length <= 9 ? slides.map((_, index) => (
                <button
                  key={index}
                  className={`w-2.5 h-2.5 rounded-full transition-all ${
                    index === currentSlideIndex 
                      ? 'bg-cyan-500 scale-125' 
                      : 'bg-white/30 hover:bg-white/50'
                  }`}
                  onClick={() => goToSlide(index)}
                  aria-label={`Ir ao slide ${index + 1}`}
                  aria-current={index === currentSlideIndex ? 'step' : undefined}
                />
              )) : <span className="whitespace-nowrap text-sm text-white/80" aria-label={`Slide ${currentSlideIndex + 1} de ${slides.length}`}>{currentSlideIndex + 1} / {slides.length}</span>}
            </div>
            <Button
              variant="outline"
              className="border-white/20 text-white hover:bg-white/10"
              onClick={nextSlide}
              disabled={currentSlideIndex === slides.length - 1}
              aria-label="Próximo slide"
            >
              <span className="hidden sm:inline">Próximo</span>
              <ChevronRight className="w-4 h-4 ml-1" />
            </Button>
          </div>
          
          {/* Right - Volume */}
          <div className="flex items-center gap-3">
            <Button
              variant="ghost"
              size="icon"
              className="text-white/80 hover:text-white hover:bg-white/10"
              onClick={() => setIsMuted(!isMuted)}
            >
              {isMuted ? <VolumeX className="w-5 h-5" /> : <Volume2 className="w-5 h-5" />}
            </Button>
            <Slider
              value={[isMuted ? 0 : volume * 100]}
              min={0}
              max={100}
              step={1}
              onValueChange={(v) => { setVolume(v[0] / 100); setIsMuted(false); }}
              className="hidden lg:block w-24"
            />
          </div>
        </div>
      </div>
    </div>
  );
};

export default CoursePreview;
