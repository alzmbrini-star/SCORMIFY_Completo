import React, { useEffect, useState, useCallback, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import axios from 'axios';
import { useProject } from '../contexts/ProjectContext';
import { useTheme } from '../contexts/ThemeContext';
import { authHeaders, useAuth } from '../contexts/AuthContext';
import { isSimulatorRequest } from '../utils/simulatorPermission';
import useCreatorHelpNavigation from '../hooks/useCreatorHelpNavigation';
import { resolveAssetUrls } from '../utils/htmlUtils';
import { isSlideSimulator, upgradeSimulatorSlide } from '../utils/simulatorSlide';
import { refreshSimulatorPresentation, simulatorEditPatch, simulatorPreferences } from '../utils/simulatorEditing';
import { refinementModel, objectImageCount } from '../utils/refinementModel';
import { generateHtmlJob } from '../utils/htmlGenerationJob';
import { fetchHtmlDiagnostic } from '../utils/htmlDiagnostic';
import { getApiUrl } from '../utils/apiUrl';
import { mergeRunwayProject } from './Editor/utils/runwayJobs';
import LayoutRecoveryNotice from '../components/editor/LayoutRecoveryNotice';
import FilmStudioDialog from '../components/FilmStudioDialog';
import MusicStudioDialog from '../components/MusicStudioDialog';
import AstryxPrototypeDialog from '../components/AstryxPrototypeDialog';
import AstryxAppearanceDialog from '../components/AstryxAppearanceDialog';
import AstryxRevisionDialog from '../components/AstryxRevisionDialog';
import AstryxInsertDialog from '../components/editor/AstryxInsertDialog';
import QualityReviewDialog from '../components/QualityReviewDialog';
import ComicReaderDialog from '../components/ComicReaderDialog';
import PilotContinuationDialog from '../components/PilotContinuationDialog';
import GammaRefreshDialog from '../components/GammaRefreshDialog';
import { Button } from '../components/ui/button';
import { Input } from '../components/ui/input';
import { ScrollArea } from '../components/ui/scroll-area';
import { Separator } from '../components/ui/separator';
import { Slider } from '../components/ui/slider';
import { Switch } from '../components/ui/switch';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '../components/ui/tabs';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '../components/ui/dialog';
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetDescription,
} from '../components/ui/sheet';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '../components/ui/dropdown-menu';
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '../components/ui/tooltip';
import { toast } from 'sonner';
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
} from '@dnd-kit/core';
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  verticalListSortingStrategy,
} from '@dnd-kit/sortable';
import {
  ArrowLeft,
  Sun,
  Moon,
  Save,
  Download,
  Play,
  Plus,
  Copy,
  Clipboard,
  Trash2,
  Type,
  Image,
  Square,
  Circle,
  Video,
  Music,
  Mic,
  MicOff,
  Pencil,
  ArrowUpRight,
  ArrowRight,
  Minus,
  MousePointer,
  Undo2,
  Redo2,
  Layers,
  Settings,
  ChevronUp,
  ChevronDown,
  Link,
  Loader2,
  Pause,
  StopCircle,
  Volume2,
  ExternalLink,
  Code,
  BookOpen,
  User,
  Sparkles,
  Eye,
  X,
  ChevronLeft,
  ChevronRight,
  SkipBack,
  Menu,
  Check,
  Film,
  Clock,
  FileText,
  HelpCircle,
  Maximize2,
  Palette,
  Presentation,
  AlertTriangle,
  GitBranch,
  Trophy,
  Wrench,
  Wand2,
  FileImage,
  MessageSquare,
  Gamepad2,
} from 'lucide-react';
import SlideCanvas from '../components/editor/SlideCanvas';
import OriginalSlidesRecovery from '../components/editor/OriginalSlidesRecovery';
import SourceVisualComposition from '../components/editor/SourceVisualComposition';
import Timeline from '../components/editor/Timeline';
import AnnotationToolbar from '../components/editor/AnnotationToolbar';
import CoursePreview from '../components/editor/CoursePreview';
import SplitPreview from '../components/editor/SplitPreview';
import {SlideLayoutButton} from '../components/SlideLayoutDialog';
import RichTextEditor from '../components/RichTextEditor';
import QuizGenerator from '../components/quiz/QuizGenerator';
import AssessmentBuilder from '../components/assessment/AssessmentBuilder';
import GuidedActivityDialog from './Editor/dialogs/GuidedActivityDialog';
import ScenarioCreator from '../components/scenario/ScenarioCreator';
import GamificationPanel from '../components/editor/GamificationPanel';
import LeonardoPanel from './Agent/components/LeonardoPanel';
import KreaPanel from './Agent/components/KreaPanel';
import SinglePagePreviewDialog from './Editor/dialogs/SinglePagePreviewDialog';
import AestheticsPanel from '../components/editor/AestheticsPanel';
import EditorChat from '../components/editor/EditorChat';
import EducationalGameDialog from '../components/games/EducationalGameDialog';

// Extracted components and hooks
import { getThumbAssetUrl, formatDuration, formatDateTime, formatTime, getStatusBadge } from './Editor/utils';
import SortableSlideItem from './Editor/components/SortableSlideItem';
import SortableLayerItem from './Editor/components/SortableLayerItem';
import { ElementProperties } from './Editor/components/ElementProperties';
import TimelineEffects from '../components/editor/TimelineEffects';
import { SlideProperties } from './Editor/components/SlideProperties';
import { useHeygenIntegration } from './Editor/hooks/useHeygenIntegration';
import { useEditorExport } from './Editor/hooks/useEditorExport';
import { useEditorTTS } from './Editor/hooks/useEditorTTS';
import { useEditorAudio } from './Editor/hooks/useEditorAudio';
import { useEditorAI } from './Editor/hooks/useEditorAI';

// Extracted dialogs
import {
  ExportDialog, HeygenDialog, SlideVideoDialog, VideoLibraryDialog,
  TTSDialog, MediaDialog, AudioDialog, ButtonDialog, HtmlDialog,
  BulkTextColorDialog, DesignTemplateDialog, ImageGalleryDialog,
  FlipbookDialog, PdfDialog, RichTextDialog, WhiteboardDialog,
} from './Editor/dialogs';

export default function Editor() {
  const { canCreateSimulators, user: editorUser } = useAuth();
  const canUseAstryx = [...(editorUser?.roles || []), editorUser?.role].some(r => ['editor','company_admin','super_admin'].includes(r));
  const { projectId } = useParams();
  const navigate = useNavigate();
  const { theme, toggleTheme } = useTheme();
  const {
    currentProject,
    currentSlideIndex,
    currentSlide,
    selectedElementId,
    selectedElement,
    loading,
    setCurrentSlideIndex,
    setSelectedElementId,
    setCurrentProject,
    fetchProject,
    saveCourse,
    addSlide,
    updateSlide,
    applySlideBackground,
    deleteSlide,
    duplicateSlide,
    reorderSlides,
    addElement,
    updateElement,
    deleteElement,
    uploadMedia,
    uploadSlideAudio,
    setGlobalAudio,
    removeGlobalAudio,
    updateGlobalAudioVolume,
    removeSlideAudio,
    updateSlideAudioVolume,
    updateSlideAudioTiming,
    updateAnnotation,
    deleteAnnotation,
    exportScorm,
  } = useProject();

  // ── Extracted Hooks ──
  const exportHook = useEditorExport({ currentProject, exportScorm, fetchProject });
  const {
    showExportDialog, setShowExportDialog, exportLoading, downloadUrl, downloadFilename,
    videoExportJobId, videoExportProgress, videoExportMessage,
    handleExport, handleExportHTML, handleExportVideo, resetExportDialog,
    htmlRecovery,recoverHtmlExport,
  } = exportHook;

  const heygenHook = useHeygenIntegration({ currentProject, currentSlide, projectId, addElement, setCurrentProject });
  const {
    showHeygenDialog, setShowHeygenDialog,
    heygenAvatars, heygenVoices, heygenLoading, heygenCreditsLoading, heygenGenerating,
    heygenVideoId, heygenVideoStatus, heygenVideoUrl, heygenElapsedTime, heygenCredits, savingHeygenAsset,
    heygenAvatarGenderFilter, setHeygenAvatarGenderFilter,
    heygenVoiceLanguageFilter, setHeygenVoiceLanguageFilter,
    heygenVoiceGenderFilter, setHeygenVoiceGenderFilter,
    heygenAvailableGenders, heygenAvailableLanguages,
    heygenConfig, setHeygenConfig,
    loadHeygenData, reloadHeygenAvatars, reloadHeygenVoices,
    handleOpenHeygenDialog, handleGenerateHeygenVideo,
    handleAddHeygenVideoToSlide, handleAddLibraryVideoToSlide,
    handleDeleteLibraryVideo, handleOpenVideoLibrary,
    scriptMode, setScriptMode,
    aiScriptTopic, setAiScriptTopic,
    aiScriptStyle, setAiScriptStyle,
    aiScriptDuration, setAiScriptDuration,
    aiGeneratingScript, handleGenerateAiScript,
    heygenOcrLoading, heygenOcrOptions, heygenOcrStyle, setHeygenOcrStyle,
    handleHeygenOcrGenerate, handleSelectHeygenOcrOption,
    showVideoLibrary, setShowVideoLibrary,
    videoLibraryItems, videoLibraryLoading, refreshingVideoId,
    loadVideoLibrary, refreshVideoStatus, recoverLibraryVideo, existingHeygenLink,
    showSlideVideoDialog, setShowSlideVideoDialog,
    slideVideoScripts, setSlideVideoScripts,
    slideVideoGenerating, slideVideoScriptsLoading,
    slideVideoBatchId, slideVideoBatchPolling,
    avatarGenderFilter, setAvatarGenderFilter,
    avatarSearch, setAvatarSearch,
    voiceGenderFilter, setVoiceGenderFilter,
    voiceLanguageFilter, setVoiceLanguageFilter,
    slideVideoStep, setSlideVideoStep,
    handleOpenSlideVideoDialog, handleGenerateAllScripts, handleGenerateBatchSlideVideos,
  } = heygenHook;

  const ttsHook = useEditorTTS({ currentProject, currentSlide, fetchProject, updateSlide });
  const {
    showTTSDialog, setShowTTSDialog,
    ttsVoices, ttsLoading, ttsGenerating,
    ttsGenderFilter, ttsSelectedVoice, setTTSSelectedVoice,
    ttsText, setTTSText,
    ttsPreviewUrl, ttsAudioUrl,
    aiNarrationLoading, aiNarrationOptions, aiNarrationStyle, setAiNarrationStyle,
    showAiNarrationOptions, setShowAiNarrationOptions, setAiNarrationOptions,
    handleOpenTTSDialog, handleTTSGenderFilterChange,
    handleGenerateTTS, handleAddTTSToSlide, handlePlayTTSPreview,
    handleGenerateAiNarration, handleSelectAiNarration,
  } = ttsHook;

  const audioHook = useEditorAudio({
    currentProject, currentSlide, currentSlideIndex,
    uploadSlideAudio, setGlobalAudio, removeGlobalAudio, removeSlideAudio,
    updateGlobalAudioVolume, updateSlideAudioVolume,
  });
  const {
    isRecording, recordingTime,
    showAudioDialog, setShowAudioDialog,
    audioFile, setAudioFile, audioTarget, setAudioTarget,
    audioType, setAudioType,
    playingAudioId, globalAudioVolume, slideAudioVolumes,
    getAudioUrl, playAudio, stopAudio,
    handleStartRecording, handleStopRecording,
    handleAudioUpload, handleRemoveGlobalAudio, handleRemoveSlideAudio,
    handleGlobalVolumeChange, handleGlobalVolumeCommit,
    handleSlideAudioVolumeChange, handleSlideAudioVolumeCommit,
  } = audioHook;

  const aiHook = useEditorAI({ currentProject, currentSlide, addElement, updateElement, fetchProject });
  const {
    showRichTextDialog, setShowRichTextDialog,
    richTextContent, setRichTextContent,
    richTextGenerating, richTextImageGenerating, richTextSaving,
    editingHtmlElementId, editingHtmlSlideId, rtfSaveFailed,
    generateTextWithAI, generateImageWithAI, saveEditorImageToGallery,
    handleAddRichTextToSlide, handleEditHtmlElement,
    handleOpenRichText, handleCloseRichText,
  } = aiHook;

  // ── Local State ──
  const [showMediaDialog, setShowMediaDialog] = useState(false);
  const [showFilmStudio,setShowFilmStudio]=useState(false);
  const [showMusicStudio,setShowMusicStudio]=useState(false);
  const [showAstryxPrototype,setShowAstryxPrototype]=useState(false);
  const [showAstryxAppearance,setShowAstryxAppearance]=useState(false);
  const [showAstryxRevision,setShowAstryxRevision]=useState(false);
  const [showAstryxInsert,setShowAstryxInsert]=useState(false);
  const [showQualityReview,setShowQualityReview]=useState(false);
  const [showComicReader,setShowComicReader]=useState(false);
  const [showPilotContinuation,setShowPilotContinuation]=useState(false);
  // Background opacity slider: local draft + debounced save. Without this
  // every 1% tick fired a PUT and any failure (e.g. project deleted in
  // another tab) surfaced as an uncaught runtime error overlay.
  const [bgOpacityDraft, setBgOpacityDraft] = useState(null); // { slideId, value }
  const bgOpacityTimer = useRef(null);
  const klingCompletionRef = useRef({ projectId: null, completed: 0 });
  const klingErrorToastRef = useRef('');
  const [mediaType, setMediaType] = useState('image');
  const [videoUrl, setVideoUrl] = useState('');
  const [annotationMode, setAnnotationMode] = useState(null);
  const [annotationColor, setAnnotationColor] = useState('#EF4444');
  const [annotationStrokeWidth, setAnnotationStrokeWidth] = useState(2);
  const [selectedAnnotationId, setSelectedAnnotationId] = useState(null);
  const selectedGeometricAnnotation=currentSlide?.annotations?.find(a=>a.id===selectedAnnotationId&&['circle','rectangle'].includes(a.type));
  const [showTimeline, setShowTimeline] = useState(true);
  const [showTimelineExpanded, setShowTimelineExpanded] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [showPreview, setShowPreview] = useState(false);
  const [showSplitPreview, setShowSplitPreview] = useState(false);
  const [showButtonDialog, setShowButtonDialog] = useState(false);
  const [showHtmlDialog, setShowHtmlDialog] = useState(false);
  const [showFlipbookDialog, setShowFlipbookDialog] = useState(false);
  const [showPdfDialog, setShowPdfDialog] = useState(false);
  const [pdfUploading, setPdfUploading] = useState(false);
  // Whiteboard / Hand-writer dialog (2026-06-15 — self-hosted feature)
  const [showWhiteboardDialog, setShowWhiteboardDialog] = useState(false);
  const [showBulkTextColorDialog, setShowBulkTextColorDialog] = useState(false);
  const [bulkTextColor, setBulkTextColor] = useState('#ffffff');
  const [bulkFontFamily, setBulkFontFamily] = useState('');
  const [bulkFontSize, setBulkFontSize] = useState('');
  const [buttonConfig, setButtonConfig] = useState({
    text: 'Clique aqui', url: '', icon: '', style: 'primary', openInNewTab: true,
  });
  const [htmlConfig, setHtmlConfig] = useState({ content: '' });
  const [simulatorEditTarget, setSimulatorEditTarget] = useState(null);
  const [aiHtmlPrompt, setAiHtmlPrompt] = useState('');
  const [simulatorOptions, setSimulatorOptions] = useState({ complexity: 'guided', visualStyle: 'illustrated', objectImages: true });
  const [aiHtmlResult, setAiHtmlResult] = useState('');
  const [aiHtmlLoading, setAiHtmlLoading] = useState(false);
  const [aiHtmlProgress, setAiHtmlProgress] = useState('');
  const [htmlDialogTab, setHtmlDialogTab] = useState('paste');
  const [flipbookConfig, setFlipbookConfig] = useState({ type: 'external', url: '', pages: [] });
  const [timelineTime, setTimelineTime] = useState(0);
  const [timelineIsPlaying, setTimelineIsPlaying] = useState(false);
  const [showQuizDialog, setShowQuizDialog] = useState(false);
  const [showAssessmentDialog, setShowAssessmentDialog] = useState(false);
  const [guidedEditTarget,setGuidedEditTarget]=useState(null);
  const [showEducationalGameDialog, setShowEducationalGameDialog] = useState(false);
  const [showScenarioDialog, setShowScenarioDialog] = useState(false);
  const [showGamificationPanel, setShowGamificationPanel] = useState(false);
  const [showDesignTemplateDialog, setShowDesignTemplateDialog] = useState(false);
  const [designTemplates, setDesignTemplates] = useState([]);
  const [applyingTemplate, setApplyingTemplate] = useState(false);
  const [showEditorGallery, setShowEditorGallery] = useState(false);
  const [galleryImages, setGalleryImages] = useState([]);
  const [galleryLoading, setGalleryLoading] = useState(false);
  const [gallerySearch, setGallerySearch] = useState('');
  const [copiedElement, setCopiedElement] = useState(null);
  const [showLeonardoPanel, setShowLeonardoPanel] = useState(false);
  const [showKreaPanel, setShowKreaPanel] = useState(false);
  const [showAestheticsPanel, setShowAestheticsPanel] = useState(false);
  const [aestheticsExpanded, setAestheticsExpanded] = useState(false);
  const [showEditorChat, setShowEditorChat] = useState(false);
  const [editorChatExpanded, setEditorChatExpanded] = useState(false);
  const [showSinglePagePreview, setShowSinglePagePreview] = useState(false);
  const [klingEditorStatus, setKlingEditorStatus] = useState(null);

  const fileInputRef = useRef(null);
  const API_URL = getApiUrl();
  const slides = currentProject?.course?.slides || [];

  // DnD sensors
  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: {
        distance: 8,
      },
    }),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  // Handle drag end for slide reordering
  const handleDragEnd = useCallback(async (event) => {
    const { active, over } = event;
    
    if (!over || active.id === over.id) return;
    
    const slides = currentProject?.course?.slides || [];
    const oldIndex = slides.findIndex(s => s.id === active.id);
    const newIndex = slides.findIndex(s => s.id === over.id);
    
    if (oldIndex === -1 || newIndex === -1) return;
    
    // Create new order
    const newSlides = arrayMove(slides, oldIndex, newIndex);
    const newSlideIds = newSlides.map(s => s.id);
    
    try {
      await reorderSlides(newSlideIds);
      // Update current slide index if needed
      if (currentSlideIndex === oldIndex) {
        setCurrentSlideIndex(newIndex);
      } else if (currentSlideIndex > oldIndex && currentSlideIndex <= newIndex) {
        setCurrentSlideIndex(currentSlideIndex - 1);
      } else if (currentSlideIndex < oldIndex && currentSlideIndex >= newIndex) {
        setCurrentSlideIndex(currentSlideIndex + 1);
      }
      toast.success('Slides reordenados');
    } catch (err) {
      toast.error('Erro ao reordenar slides');
    }
  }, [currentProject, currentSlideIndex, reorderSlides, setCurrentSlideIndex]);

  // Copy element handler
  const handleCopyElement = useCallback((element) => {
    if (!element) return;
    // Store a deep copy of the element (without id)
    const { id, ...elementData } = element;
    setCopiedElement({
      ...elementData,
      // Store original slide reference for cross-slide paste
      sourceSlideId: currentSlide?.id
    });
    toast.success('Elemento copiado! Use Ctrl+V para colar');
  }, [currentSlide?.id]);

  // Paste element handler
  const handlePasteElement = useCallback(async () => {
    if (!copiedElement || !currentSlide?.id) return;
    
    try {
      // Create new element with offset position
      const newElement = {
        ...copiedElement,
        // Offset position slightly so pasted element is visible
        x: Math.min((copiedElement.x || 0) + 20, 900),
        y: Math.min((copiedElement.y || 0) + 20, 500),
        // Remove source reference
        sourceSlideId: undefined,
      };
      
      // Call API to create new element
      const response = await axios.post(
        `${API_URL}/api/projects/${currentProject?.id}/slides/${currentSlide.id}/elements`,
        newElement
      );
      
      if (response.data) {
        // Refresh project to get updated elements
        await fetchProject(currentProject?.id);
        setSelectedElementId(response.data.id);
        toast.success('Elemento colado!');
      }
    } catch (err) {
      console.error('Paste error:', err);
      toast.error('Erro ao colar elemento');
    }
  }, [copiedElement, currentSlide?.id, currentProject?.id, API_URL, fetchProject, setSelectedElementId]);

  // Handle layer reordering (zIndex)
  const handleLayerDragEnd = useCallback(async (event) => {
    const { active, over } = event;
    
    if (!over || active.id === over.id || !currentSlide) return;
    
    const elements = currentSlide.elements || [];
    // Sort by zIndex descending (top to bottom in UI)
    const sortedElements = [...elements].sort((a, b) => (b.zIndex || 0) - (a.zIndex || 0));
    
    const oldIndex = sortedElements.findIndex(e => e.id === active.id);
    const newIndex = sortedElements.findIndex(e => e.id === over.id);
    
    if (oldIndex === -1 || newIndex === -1) return;
    
    // Reorder the array
    const reorderedElements = arrayMove(sortedElements, oldIndex, newIndex);
    
    // Assign new zIndex values (higher index = lower in list = lower zIndex)
    const updates = reorderedElements.map((el, idx) => ({
      id: el.id,
      zIndex: reorderedElements.length - idx // Top item gets highest zIndex
    }));
    
    // Update each element's zIndex
    try {
      for (const update of updates) {
        await updateElement(currentSlide.id, update.id, { zIndex: update.zIndex });
      }
      toast.success('Camadas reordenadas');
    } catch (err) {
      toast.error('Erro ao reordenar camadas');
    }
  }, [currentSlide, updateElement]);

  useEffect(() => {
    if (projectId) {
      fetchProject(projectId);
    }
  }, [projectId, fetchProject]);

  // Kling scenes are asynchronous. Keep advancing their durable backend jobs
  // while the author is in the Editor as well as on the Agent result screen.
  // Previously leaving the Agent stopped polling and left this placeholder in
  // the slide forever, even after Kling had finished the video.
  useEffect(() => {
    if (!currentProject?.id) return undefined;
    const hasKlingPlaceholder = (currentProject.course?.slides || []).some(slide =>
      (slide.elements || []).some(element =>
        (element.htmlContent || '').includes('data-kling-slide=')
      )
    );
    if (!hasKlingPlaceholder) return undefined;

    if (klingCompletionRef.current.projectId !== currentProject.id) {
      klingCompletionRef.current = { projectId: currentProject.id, completed: 0 };
    }

    let cancelled = false;
    let refreshing = false;
    let interval;
    const pollKling = async () => {
      if (cancelled || refreshing) return;
      refreshing = true;
      try {
        const response = await fetch(
          `${API_URL}/api/kling/projects/${currentProject.id}/status`,
          { headers: authHeaders() }
        );
        if (!response.ok) return;
        const status = await response.json();
        if (!cancelled) setKlingEditorStatus(status);
        const failedScene = (status.videos || []).find(video => video.status === 'failed');
        const failureMessage = failedScene?.error || failedScene?.providerMessage || '';
        if (failureMessage && klingErrorToastRef.current !== failureMessage) {
          klingErrorToastRef.current = failureMessage;
          toast.error(`Falha na cena Kling: ${failureMessage}`, { duration: 15000 });
        }
        const completed = Number(status.completed || 0);
        if (completed > klingCompletionRef.current.completed) {
          klingCompletionRef.current.completed = completed;
          // Silent refresh: do not activate the Editor's full-screen loading
          // state and do not reset the selected slide/layer.
          const projectResponse = await axios.get(`${API_URL}/api/projects/${currentProject.id}`);
          if (!cancelled) setCurrentProject(previous => {
            if (previous?.id !== currentProject.id) return previous;
            const latest = projectResponse.data;
            return {...previous, klingPending:latest.klingPending, course:{...previous.course,
              slides:previous.course.slides.map(slide => {
                const saved = latest.course?.slides?.find(s => s.id === slide.id);
                if (!saved) return slide;
                return {...slide, elements:(slide.elements || []).map(element => {
                  if (!(element.htmlContent || '').includes('data-kling-slide=')) return element;
                  const replacement = (saved.elements || []).find(el => el.id === element.id);
                  if (replacement?.provider === 'kling') return {...replacement,x:element.x,y:element.y,width:element.width,height:element.height};
                  if (replacement) return element;
                  const originalPosition = (slide.elements || []).findIndex(el => el.id === element.id);
                  const video = saved.elements?.[originalPosition];
                  return video?.provider === 'kling' ? {...video, x:element.x,y:element.y,width:element.width,height:element.height} : element;
                })};
              })}};
          });
        }
        if (status.status === 'all_done' || status.status === 'completed_with_errors') {
          window.clearInterval(interval);
        }
      } catch {
        // A later poll can recover from transient network/Render wake-up errors.
      } finally {
        refreshing = false;
      }
    };
    pollKling();
    interval = window.setInterval(pollKling, 12000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [currentProject?.id, currentProject?.course?.slides, API_URL, setCurrentProject]);

  // Apply design template to current project
  const refreshRunway = useCallback(async () => {
    if (!currentProject?.id) return {videos:[]};
    const target = currentProject.id;
    const {data} = await axios.get(`${API_URL}/api/runway/projects/${target}/status`, {headers:authHeaders()});
    const saved = await axios.get(`${API_URL}/api/projects/${target}`, {headers:authHeaders()});
    setCurrentProject(previous => previous?.id === target ? mergeRunwayProject(previous, saved.data) : previous);
    return data;
  }, [currentProject?.id, API_URL, setCurrentProject]);

  const hasActiveRunway = (currentProject?.runwayPending || []).some(job => !['failed','completed','unknown'].includes(job.status));
  useEffect(() => {
    if (!hasActiveRunway) return undefined;
    let stopped = false, running = false;
    const poll = async () => {
      if (stopped || running) return;
      running = true;
      try { await refreshRunway(); } catch (_) { /* Recover the same task on the next poll. */ }
      finally { running = false; }
    };
    poll();
    const timer = window.setInterval(poll, 15000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [hasActiveRunway, refreshRunway]);

  const handleApplyDesignTemplate = async (templateId) => {
    if (!currentProject?.id || !templateId) return;
    setApplyingTemplate(true);
    try {
      const res = await axios.post(`${API_URL}/api/projects/${currentProject.id}/apply-design-template`, {
        designTemplateId: templateId,
      });
      if (res.data?.status === 'ok') {
        toast.success(`Tema "${res.data.templateName}" aplicado a ${res.data.updatedSlides} slides!`);
        await fetchProject(currentProject.id);
        setShowDesignTemplateDialog(false);
      }
    } catch (e) {
      toast.error('Erro ao aplicar template: ' + (e.response?.data?.detail || e.message));
    } finally {
      setApplyingTemplate(false);
    }
  };

  // Open gallery and load images
  const handleOpenGallery = async () => {
    setShowEditorGallery(true);
    setGalleryLoading(true);
    try {
      const res = await axios.get(`${API_URL}/api/gallery/images`);
      setGalleryImages(res.data?.images || []);
    } catch (e) {
      toast.error('Erro ao carregar galeria');
    } finally {
      setGalleryLoading(false);
    }
  };

  // Add gallery image to current slide
  const handleSelectGalleryImage = async (img) => {
    if (!currentSlide) {
      toast.error('Selecione um slide primeiro');
      return;
    }
    try {
      const slideWidth = currentSlide?.width || 960;
      const slideHeight = currentSlide?.height || 540;
      await addElement(currentSlide.id, {
        type: 'image',
        x: Math.round(slideWidth * 0.55),
        y: Math.round(slideHeight * 0.1),
        width: Math.round(slideWidth * 0.4),
        height: Math.round(slideHeight * 0.5),
        src: img.imageUrl,
        objectFit: 'contain',
        style: { borderRadius: '12px' },
      });
      setShowEditorGallery(false);
      toast.success('Imagem da galeria adicionada ao slide!');
    } catch (e) {
      toast.error('Erro ao adicionar imagem: ' + e.message);
    }
  };

  // Reset timeline when slide changes
  useEffect(() => {
    setTimelineTime(0);
    setTimelineIsPlaying(false);
  }, [currentSlideIndex]);

  // (Volume sync and audio cleanup now in useEditorAudio hook)

  const handleSave = async () => {
    try {
      setIsSaving(true);
      await saveCourse();
      toast.success('Project saved!');
    } catch (err) {
      toast.error('Failed to save project');
    } finally {
      setIsSaving(false);
    }
  };

  const [repairingPdfImages, setRepairingPdfImages] = useState(false);
  const handleRepairPdfImages = async () => {
    if (!currentProject?.id) return;
    setRepairingPdfImages(true);
    try {
      const res = await fetch(`${API_URL}/api/projects/${currentProject.id}/repair-pdf-images`, {
        method: 'POST',
        headers: authHeaders(),
        credentials: 'include',
      });
      const data = await res.json();
      if (!res.ok) {
        toast.error(data.detail || 'Erro ao recuperar imagens do PDF');
        return;
      }
      if (data.status === 'noop') {
        toast.info(data.message || 'Este curso nao foi criado a partir de PDF com imagens.');
        return;
      }
      toast.success(`${data.imagesInserted} imagens recuperadas do PDF (${data.excluded} excluidas pelo usuario)`);
      window.location.reload();
    } catch (err) {
      toast.error('Erro ao conectar com o servidor');
    } finally {
      setRepairingPdfImages(false);
    }
  };

  const handleAddSlide = async () => {
    try {
      await addSlide();
      toast.success('Slide added');
    } catch (err) {
      toast.error('Failed to add slide');
    }
  };

  const handleAstryxInserted = ({slide,updatedAt}) => {
    const openId=currentProject?.id;
    if(!openId||openId!==projectId)return;
    const existingIndex=slides.findIndex(s=>s.id===slide.id);
    setCurrentProject(previous=>{
      if(previous?.id!==openId)return previous;
      const saved=previous.course.slides||[];
      if(saved.some(s=>s.id===slide.id))return previous;
      return {...previous,updatedAt,course:{...previous.course,slides:[...saved,slide]}};
    });
    setSelectedElementId(null);
    setCurrentSlideIndex(existingIndex===-1?slides.length:existingIndex);
    toast.success('Slide Astryx inserido neste curso.');
  };

  const handleDeleteSlide = async (slideId) => {
    if (currentProject?.course?.slides?.length <= 1) {
      toast.error('Cannot delete the last slide');
      return;
    }
    try {
      await deleteSlide(slideId);
      toast.success('Slide deleted');
    } catch (err) {
      toast.error('Failed to delete slide');
    }
  };

  const handleDuplicateSlide = async (slideId) => {
    try {
      await duplicateSlide(slideId);
      toast.success('Slide duplicated');
    } catch (err) {
      toast.error('Failed to duplicate slide');
    }
  };

  const handleDeleteAnnotation = async (annotationId) => {
    if (!currentSlide) return;
    try {
      await deleteAnnotation(currentSlide.id, annotationId);
      setSelectedAnnotationId(null);
      toast.success('Anotação excluída');
    } catch (err) {
      toast.error('Falha ao excluir anotação');
    }
  };

  const handleDeleteElement = async (elementId) => {
    if (!currentSlide) return;
    
    // First, clear the selection to prevent React from trying to reconcile removed DOM nodes
    setSelectedElementId(null);
    
    // Use requestAnimationFrame to ensure the selection update is processed first
    requestAnimationFrame(async () => {
      try {
        await deleteElement(currentSlide.id, elementId);
        toast.success('Elemento excluído');
      } catch (err) {
        toast.error('Falha ao excluir elemento');
      }
    });
  };

  const handleAddElement = async (type) => {
    if (!currentSlide) return;
    
    const elementData = {
      type,
      x: 100,
      y: 100,
      width: type === 'text' ? 300 : 200,
      height: type === 'text' ? 100 : 200,
      content: type === 'text' ? 'Double-click to edit' : null,
    };

    if (type === 'shape') {
      elementData.shapeType = 'rectangle';
      elementData.style = { fill: '#7C3AED', stroke: '#5B21B6' };
    }

    try {
      const element = await addElement(currentSlide.id, elementData);
      setSelectedElementId(element.id);
    } catch (err) {
      toast.error('Failed to add element');
    }
  };

  const handleGenerateKling = async (options) => {
    const targetProject = currentProject?.id;
    const targetSlide = currentSlide?.id;
    if (!targetProject || !targetSlide) throw new Error('Abra um slide antes de gerar o vídeo.');
    if ((currentSlide.elements || []).some(el => (el.htmlContent || '').includes('data-kling-slide='))) {
      throw new Error('Este slide já tem um marcador Kling. Aguarde a geração atual ou remova o marcador de uma tentativa encerrada antes de criar outra.');
    }
    try {
      const response = await axios.post(`${API_URL}/api/kling/generate`, {
        ...options, projectId:targetProject, slideId:targetSlide,
        title:currentSlide.title || 'Vídeo Kling do Editor', insertPlaceholder:true,
      }, { headers:authHeaders() });
      const placeholder = response.data.placeholder;
      if (!placeholder) throw new Error('A geração foi enviada, mas o marcador não foi recebido. Reabra o projeto para acompanhar; não envie outra geração.');
      klingCompletionRef.current = {projectId:targetProject, completed:0};
      klingErrorToastRef.current = '';
      setCurrentProject(previous => previous?.id !== targetProject ? previous : ({
        ...previous, course:{...previous.course, slides:previous.course.slides.map(slide => slide.id !== targetSlide ? slide : ({
          ...slide, duration:Math.max(Number(slide.duration || 5), options.duration),
          elements:slide.elements.some(el => el.id === placeholder.id) ? slide.elements : [...slide.elements, placeholder],
        }))},
      }));
      setShowMediaDialog(false);
      toast.success('Geração Kling iniciada. O vídeo será inserido neste slide quando estiver pronto.');
    } catch (err) {
      // A request may have reached the provider even if the browser lost the
      // response. Refresh durable state once; never automatically resubmit.
      try {
        const latest = await axios.get(`${API_URL}/api/projects/${targetProject}`, {headers:authHeaders()});
        setCurrentProject(previous => previous?.id === targetProject ? {...previous, klingPending:latest.data.klingPending,
          course:{...previous.course, slides:previous.course.slides.map(slide => {
            const saved = latest.data.course?.slides?.find(s => s.id === slide.id);
            const slots = (saved?.elements || []).filter(el => (el.htmlContent || '').includes('data-kling-editor-job='));
            return slots.length ? {...slide, elements:[...(slide.elements || []), ...slots.filter(slot => !(slide.elements || []).some(el => el.id === slot.id))]} : slide;
          })}} : previous);
      } catch (_) { /* Keep the current course; show the original error. */ }
      if (!err.response) throw new Error('Não foi possível confirmar a resposta do Kling. A solicitação pode ter sido enviada; acompanhe o status ou reabra o projeto antes de tentar novamente, para evitar outra cobrança.');
      throw err;
    }
  };

  const handleGenerateRunway = async (options) => {
    const target = currentProject?.id, slideId = currentSlide?.id;
    if (!target || !slideId) throw new Error('Abra um slide antes de gerar.');
    try {
      const {data} = await axios.post(`${API_URL}/api/runway/generate`, {
        ...options, projectId:target, slideId, title:currentSlide.title || 'Vídeo Runway',
      }, {headers:authHeaders()});
      if (!data.placeholder) throw new Error('Envio sem confirmação. Reabra o projeto antes de tentar novamente.');
      setCurrentProject(previous => previous?.id !== target ? previous : ({...previous,
        runwayPending:[...(previous.runwayPending || []), {id:data.placeholder.id, slideId, status:data.status, error:data.error}],
        course:{...previous.course, slides:previous.course.slides.map(slide => slide.id !== slideId ? slide : ({...slide,
          duration:Math.max(Number(slide.duration || 5), options.duration),
          elements:[...(slide.elements || []).filter(el => el.id !== data.placeholder.id), data.placeholder],
        }))}}));
      if (data.error) throw new Error(data.error);
      setShowMediaDialog(false);
      toast.success('Geração Runway iniciada. Acompanhe também em Adicionar Vídeo → Criar com Runway.');
    } catch (err) {
      if (!err.response && !err.message?.includes('Runway')) {
        throw new Error('Não foi possível confirmar o envio à Runway. Reabra o projeto e consulte as tarefas antes de gerar novamente, para evitar outra cobrança.');
      }
      throw err;
    }
  };

  const handleUseRunwayVideo = async (job) => {
    if (!currentSlide || !job.videoUrl || job.status !== 'completed') return;
    await addElement(currentSlide.id, {type:'video', src:job.videoUrl, provider:'runway',
      x:40, y:40, width:currentSlide.width ? currentSlide.width * .8 : 768,
      height:currentSlide.height ? currentSlide.height * .8 : 432, duration:job.durationActual || job.duration || 5,
      startTime:0, controls:true, autoplay:false, objectFit:'contain'});
    const finalDuration = Number(job.durationActual || job.duration || 5);
    if (finalDuration > Number(currentSlide.duration || 5)) await updateSlide(currentSlide.id, {duration:finalDuration});
    setShowMediaDialog(false);
  };

  const handleAddMedia = async () => {
    if (mediaType === 'video') {
      if (!videoUrl.trim()) {
        toast.error('Please enter a video URL');
        return;
      }
      
      let embedUrl = videoUrl.trim();
      let embedType = 'youtube';

      // If user pasted a full <iframe ...> snippet (Bunny/Vimeo dashboards give this),
      // extract just the src URL so the downstream regexes match cleanly. HTML snippets
      // encode query separators as &amp;, which must be decoded before storing the URL.
      const iframeSrcMatch = videoUrl.match(/<iframe[^>]+src=["']([^"']+)["']/i);
      const parsedUrl = (iframeSrcMatch ? iframeSrcMatch[1] : videoUrl)
        .trim()
        .replace(/&amp;/gi, '&');
      embedUrl = parsedUrl;

      // Parse YouTube URL
      const youtubeMatch = parsedUrl.match(/(?:youtube\.com\/watch\?v=|youtu\.be\/)([^&]+)/);
      if (youtubeMatch) {
        embedUrl = `https://www.youtube.com/embed/${youtubeMatch[1]}?autoplay=1&rel=0`;
        embedType = 'youtube';
      }

      // Parse Vimeo URL
      const vimeoMatch = parsedUrl.match(/vimeo\.com\/(\d+)/);
      if (vimeoMatch) {
        embedUrl = `https://player.vimeo.com/video/${vimeoMatch[1]}?autoplay=1`;
        embedType = 'vimeo';
      }

      // Parse Bunny Stream URL
      // Accepts: https://iframe.mediadelivery.net/embed/{lib}/{guid}
      //          https://iframe.mediadelivery.net/play/{lib}/{guid}
      //          <iframe src="https://iframe.mediadelivery.net/embed/{lib}/{guid}?..." ...>
      const bunnyMatch = parsedUrl.match(/iframe\.mediadelivery\.net\/(?:embed|play)\/(\d+)\/([a-f0-9-]+)/i);
      if (bunnyMatch) {
        // Keep the exact Bunny URL supplied by the user. Protected Bunny embeds carry
        // short-lived `token` and `expires` query parameters; rebuilding the URL here
        // removed them and caused the Bunny player to answer with HTTP 403.
        embedUrl = parsedUrl;
        embedType = 'bunny';
      }

      // Get slide dimensions - video fills 100% of slide
      const slideWidth = currentSlide?.width || 960;
      const slideHeight = currentSlide?.height || 540;

      try {
        await addElement(currentSlide.id, {
          type: 'video',
          x: 0,
          y: 0,
          width: slideWidth,
          height: slideHeight,
          embedUrl,
          embedType,
        });
        setShowMediaDialog(false);
        setVideoUrl('');
        toast.success('Vídeo adicionado (100% do slide)');
      } catch (err) {
        toast.error('Failed to add video');
      }
    }
  };

  const handleImageUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    try {
      console.log('Starting image upload for slide:', currentSlide?.id);
      const media = await uploadMedia(file);
      console.log('Upload successful:', media);
      
      // Get slide dimensions for full coverage
      const slideWidth = currentSlide?.width || 960;
      const slideHeight = currentSlide?.height || 540;
      
      // Add image element that covers 100% of the slide
      // Using actual pixel dimensions (same as slide) for proper drag/resize support
      await addElement(currentSlide.id, {
        type: 'image',
        x: 0,
        y: 0,
        width: slideWidth,
        height: slideHeight,
        src: media.url,  // Store relative URL to prevent broken links after forks
        objectFit: 'contain', // Maintain aspect ratio within the container
      });
      toast.success('Imagem adicionada (100% do slide)');
    } catch (err) {
      console.error('Image upload error:', err);
      toast.error('Falha ao enviar imagem: ' + (err.response?.data?.detail || err.message));
    }
  };

  // Add Button element
  const handleAddButton = async () => {
    if (!buttonConfig.url) {
      toast.error('Por favor, insira uma URL para o botão');
      return;
    }

    try {
      await addElement(currentSlide.id, {
        type: 'button',
        x: 100,
        y: 100,
        width: 200,
        height: 50,
        buttonText: buttonConfig.text || 'Clique aqui',
        buttonIcon: buttonConfig.icon,
        buttonStyle: buttonConfig.style,
        buttonUrl: buttonConfig.url,
        openInNewTab: buttonConfig.openInNewTab,
        style: {
          fontSize: 16,
          fontWeight: 'bold',
          borderRadius: 8,
        },
      });
      setShowButtonDialog(false);
      setButtonConfig({
        text: 'Clique aqui',
        url: '',
        icon: '',
        style: 'primary',
        openInNewTab: true,
      });
      toast.success('Botão adicionado');
    } catch (err) {
      toast.error('Falha ao adicionar botão');
    }
  };

  // Add HTML element
  const openSimulatorEdit = element => {
    if (aiHtmlLoading) return;
    if(element?.guidedActivity){setGuidedEditTarget({slideId:currentSlide.id,element});return;}
    if (!isSlideSimulator(element?.htmlContent)) { handleEditHtmlElement(element); return; }
    try {
      const html=refreshSimulatorPresentation(element.htmlContent);
      setSimulatorOptions(simulatorPreferences(html));
      setSimulatorEditTarget({slideId:currentSlide.id,elementId:element.id,source:element.htmlContent});
      setHtmlConfig({content:html});setAiHtmlResult(html);setAiHtmlPrompt('');setAiHtmlProgress('Edição do simulador existente. Confira a prévia; só Salvar alterações modifica o slide.');
      setHtmlDialogTab('ai');setShowHtmlDialog(true);
    } catch(err) { toast.error(err.message); }
  };
  const saveSimulatorEdit = async html => {
    try {
      const patch=simulatorEditPatch(currentProject,simulatorEditTarget,html);
      await updateElement(simulatorEditTarget.slideId,simulatorEditTarget.elementId,patch);
      setShowHtmlDialog(false);setSimulatorEditTarget(null);setAiHtmlResult('');setHtmlConfig({content:''});
      toast.success('Simulador atualizado no mesmo elemento; posição e tamanho preservados.');
    } catch(err) { toast.error(err.message || 'Falha ao salvar. O rascunho continua aberto.'); }
  };
  const downloadSimulatorHtml = content => {
    const html=content || aiHtmlResult || htmlConfig.content;
    if (!html) return;
    const url=URL.createObjectURL(new Blob([html],{type:'text/html;charset=utf-8'}));
    const link=document.createElement('a');link.href=url;link.download='simulador.html';link.click();setTimeout(()=>URL.revokeObjectURL(url),0);
  };
  const loadSimulatorHtml = async file => {
    if (!file || aiHtmlLoading) return;
    try {
      if (file.size>2000000) throw new Error('O HTML deve ter até 2 MB.');
      const html=refreshSimulatorPresentation(await file.text());
      setHtmlConfig({content:html});setAiHtmlResult(html);setSimulatorOptions(simulatorPreferences(html));setHtmlDialogTab('ai');
      setAiHtmlProgress('Arquivo carregado somente na prévia. Confira antes de salvar no slide.');
    } catch(err) { toast.error(err.message || 'Não foi possível abrir o HTML. O original foi preservado.'); }
  };
  const handleAddHtml = async () => {
    if (!canCreateSimulators && !simulatorEditTarget && isSlideSimulator(htmlConfig.content)) {
      toast.error('A criação de simuladores não está habilitada para seu usuário.');return;
    }
    if (!htmlConfig.content) {
      toast.error('Por favor, insira o código HTML');
      return;
    }

    if (simulatorEditTarget) { await saveSimulatorEdit(htmlConfig.content); return; }
    try {
      await addElement(currentSlide.id, {
        type: 'html',
        x: 50,
        y: 50,
        width: 400,
        height: 300,
        ...(isSlideSimulator(htmlConfig.content) ? { x: 0, y: 0, width: Number(currentSlide?.width) || 1920, height: Number(currentSlide?.height) || 820 } : {}),
        htmlContent: upgradeSimulatorSlide(htmlConfig.content),
        htmlDisplayMode: 'page',
      });
      setShowHtmlDialog(false);
      setHtmlConfig({ content: '' });
      setAiHtmlPrompt('');
      setAiHtmlResult('');
      setHtmlDialogTab('paste');
      toast.success('Elemento HTML adicionado');
    } catch (err) {
      toast.error('Falha ao adicionar HTML');
    }
  };

  const handleDownloadHtmlDiagnostic = async () => {
    try {
      const diagnostic = await fetchHtmlDiagnostic(API_URL, currentProject?.id || projectId || '', authHeaders());
      const url = URL.createObjectURL(new Blob([JSON.stringify(diagnostic, null, 2)], { type: 'application/json' }));
      const link = document.createElement('a'); link.href = url; link.download = 'scormify-diagnostico-simulador.json';
      document.body.appendChild(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      toast.error(err.message || 'Não foi possível baixar o diagnóstico.');
    }
  };

  // Generate HTML with AI
  const handleGenerateHtmlAI = async (visualSource = '', generation = {}) => {
    if (aiHtmlLoading) return;
    const imagesOnly = generation.objectImagesOnly === true;
    const wantsImages = imagesOnly || (simulatorOptions.objectImages === true && isSimulatorRequest(aiHtmlPrompt, simulatorOptions.activityType, typeof visualSource === 'string' ? visualSource : ''));
    if (!canCreateSimulators && isSimulatorRequest(aiHtmlPrompt, simulatorOptions.activityType, typeof visualSource === 'string' ? visualSource : '')) {
      toast.error('A criação de simuladores não está habilitada para seu usuário. Solicite à Administração.');
      return;
    }
    const refining = typeof visualSource === 'string' && !!visualSource.trim();
    let sourceSimulator = '';
    if (refining) {
      try {
        sourceSimulator = refinementModel(visualSource, imagesOnly);
      } catch {
        toast.error('O refino visual está disponível para simuladores do motor de regras. O HTML original não foi alterado.');
        return;
      }
    }
    if (!aiHtmlPrompt.trim() && !refining) {
      toast.error('Digite uma descrição do que deseja gerar');
      return;
    }
    setAiHtmlLoading(true);
    setAiHtmlProgress('Enviando pedido de geração…');
    if (!refining) setAiHtmlResult('');
    else { setAiHtmlResult(visualSource); setHtmlDialogTab('ai'); }
    try {
      const slideContext = (currentSlide?.elements || [])
        .map((element) => element.content || element.text || element.htmlContent || '')
        .filter(Boolean)
        .map((value) => String(value)
          .replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, ' ')
          .replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim())
        .filter(Boolean)
        .join(' | ');
      const courseContext = [
        `Curso: ${currentProject?.name || currentProject?.title || ''}`,
        `Slide atual: ${currentSlide?.title || ''}`,
        `Conteúdo atual: ${slideContext.slice(0, 3000)}`,
        `Configuração pedagógica: ${JSON.stringify(currentProject?.agentConfig || {}).slice(0, 1200)}`,
        'Conteúdo e sequência do curso:',
        ...slides.map(slide => {
          const text = (slide.elements || []).map(element => element.content || element.text || '')
            .filter(value => typeof value === 'string').join(' ')
            .replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, ' ')
            .replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
          return `${slide.moduleName || ''} / ${slide.title || ''}: ${(slide.narrationScript || text).slice(0, 350)}`;
        }),
      ].filter(Boolean).join(' — ').slice(0, 8000);
      const html = await generateHtmlJob(API_URL, {
        prompt: aiHtmlPrompt.trim() || 'Refine apenas a composição visual didática deste simulador, preservando todas as regras e o tema descrito no modelo.', courseContext, projectId: currentProject?.id || projectId || '',
        simulatorComplexity: simulatorOptions.complexity, simulatorVisualStyle: simulatorOptions.visualStyle,
        simulatorActivityType: simulatorOptions.activityType || 'simulation',
        simulatorObjectImages: wantsImages,
        ...(imagesOnly ? { objectImagesOnly: true, objectImageLimit: generation.objectImageLimit || 8 } : {}),
        ...(refining ? { sourceSimulator } : {}),
      }, authHeaders({ 'Content-Type': 'application/json' }), { onProgress: setAiHtmlProgress });
      setAiHtmlResult(html);
      if (wantsImages) {
        const count = objectImageCount(html);
        const message = count ? `${count} imagem(ns) das peças aplicada(s). Confira a prévia e salve para atualizar o slide.` : 'Nenhuma imagem das peças foi aplicada. Confira o aviso na prévia; o refino não gerou as imagens solicitadas.';
        setAiHtmlProgress(message);
        if (count) toast.success(message); else toast.warning(message);
        return;
      }
      setAiHtmlProgress(refining ? 'Refino visual concluído. Confira a prévia antes de inserir; as regras foram preservadas.' : 'Geração concluída. Confira a prévia antes de inserir.');
      toast.success(refining ? 'Cenário refinado; regras e resultados preservados.' : 'HTML gerado com sucesso!');
    } catch (err) {
      setAiHtmlProgress(err.message || 'Erro ao gerar HTML');
      toast.error(err.message || 'Erro ao gerar HTML');
    } finally {
      setAiHtmlLoading(false);
    }
  };

  // Insert AI-generated HTML
  const handleInsertAiHtml = async () => {
    if (!canCreateSimulators && !simulatorEditTarget && isSlideSimulator(aiHtmlResult)) {
      toast.error('A criação de simuladores não está habilitada para seu usuário.');return;
    }
    if (!aiHtmlResult) {
      toast.error('Nenhum HTML gerado para inserir');
      return;
    }
    if (simulatorEditTarget) { await saveSimulatorEdit(aiHtmlResult); return; }
    setHtmlConfig({ content: aiHtmlResult });
    try {
      await addElement(currentSlide.id, {
        type: 'html',
        x: 50,
        y: 50,
        width: 400,
        height: 300,
        ...(isSlideSimulator(aiHtmlResult) ? { x: 0, y: 0, width: Number(currentSlide?.width) || 1920, height: Number(currentSlide?.height) || 820 } : {}),
        htmlContent: upgradeSimulatorSlide(aiHtmlResult),
        htmlDisplayMode: 'page',
      });
      setShowHtmlDialog(false);
      setHtmlConfig({ content: '' });
      setAiHtmlPrompt('');
      setAiHtmlResult('');
      setHtmlDialogTab('paste');
      toast.success('Elemento HTML adicionado');
    } catch (err) {
      toast.error('Falha ao adicionar HTML');
    }
  };

  // Add Flipbook element

  const handleBulkTextColorChange = async () => {
    if (!bulkTextColor && !bulkFontFamily && !bulkFontSize) return;
    const fontSizeNum = bulkFontSize ? parseFloat(bulkFontSize) : null;
    try {
      const updatedSlides = slides.map(slide => ({
        ...slide,
        elements: slide.elements.map(el => {
          if (el.type === 'text' || el.type === 'html') {
            const newStyle = { ...el.style };
            if (bulkTextColor) newStyle.color = bulkTextColor;
            if (bulkFontFamily) newStyle.fontFamily = bulkFontFamily;
            if (fontSizeNum) newStyle.fontSize = fontSizeNum;
            let newHtmlContent = el.htmlContent || '';
            if (newHtmlContent) {
              if (bulkTextColor) {
                newHtmlContent = newHtmlContent.replace(/color:\s*#[a-fA-F0-9]{3,8}/g, `color:${bulkTextColor}`);
                newHtmlContent = newHtmlContent.replace(/color:\s*rgba?\([^)]+\)/g, `color:${bulkTextColor}`);
              }
              if (bulkFontFamily) {
                newHtmlContent = newHtmlContent.replace(/font-family:\s*[^;}"]+/g, `font-family:${bulkFontFamily}`);
              }
              if (bulkFontSize) {
                newHtmlContent = newHtmlContent.replace(/font-size:\s*[^;}"]+/g, `font-size:${bulkFontSize}`);
              }
            }
            return { ...el, style: newStyle, htmlContent: newHtmlContent };
          }
          return el;
        }),
      }));
      for (const slide of updatedSlides) {
        for (const el of slide.elements) {
          const origEl = slides.find(s => s.id === slide.id)?.elements.find(e => e.id === el.id);
          if (origEl && (origEl.style?.color !== el.style?.color || origEl.style?.fontFamily !== el.style?.fontFamily || origEl.style?.fontSize !== el.style?.fontSize || origEl.htmlContent !== el.htmlContent)) {
            await updateElement(slide.id, el.id, { style: el.style, htmlContent: el.htmlContent });
          }
        }
      }
      const changes = [bulkTextColor && `cor ${bulkTextColor}`, bulkFontFamily && `fonte ${bulkFontFamily}`, bulkFontSize && `tamanho ${bulkFontSize}`].filter(Boolean).join(', ');
      toast.success(`Texto alterado (${changes}) em todos os slides`);
      setShowBulkTextColorDialog(false);
    } catch (err) {
      toast.error('Erro ao alterar texto: ' + err.message);
    }
  };


  const handleAddFlipbook = async () => {
    if (flipbookConfig.type === 'external' && !flipbookConfig.url) {
      toast.error('Por favor, insira a URL do flipbook');
      return;
    }

    try {
      await addElement(currentSlide.id, {
        type: 'flipbook',
        x: 50,
        y: 50,
        width: 600,
        height: 400,
        flipbookType: flipbookConfig.type,
        flipbookUrl: flipbookConfig.url,
        flipbookPages: flipbookConfig.pages,
      });
      setShowFlipbookDialog(false);
      setFlipbookConfig({ type: 'external', url: '', pages: [] });
      toast.success('Flipbook adicionado');
    } catch (err) {
      toast.error('Falha ao adicionar flipbook');
    }
  };

  const handleAddPdf = async (file, options = {}) => {
    if (!file) return;
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      toast.error('Selecione um arquivo PDF válido');
      return;
    }
    const display = options.display || 'full';
    setPdfUploading(true);
    try {
      const media = await uploadMedia(file);
      let pdfPages = [];
      if (display === 'pages') {
        const resp = await axios.post(
          `${API_URL}/api/projects/${currentProject.id}/pdf-pages`,
          { filename: media.filename, pages: options.pages || 'all' }
        );
        pdfPages = (resp.data.pages || []).map((p) => p.url);
        if (pdfPages.length === 0) throw new Error('Nenhuma página convertida');
      }
      const sw = currentSlide?.width || 1920;
      const sh = currentSlide?.height || 820;
      // Pages mode: place on the left half, leaving room for text beside it
      const isPages = display === 'pages';
      await addElement(currentSlide.id, {
        type: 'flipbook',
        x: Math.round(sw * (isPages ? 0.04 : 0.2)),
        y: Math.round(sh * 0.06),
        width: Math.round(sw * (isPages ? 0.45 : 0.6)),
        height: Math.round(sh * 0.88),
        flipbookType: 'pdf',
        flipbookUrl: media.url,
        flipbookPages: [],
        pdfDisplay: display,
        pdfPages,
      });
      setShowPdfDialog(false);
      toast.success(isPages ? `PDF adicionado (${pdfPages.length} página${pdfPages.length > 1 ? 's' : ''} como imagem)` : 'PDF adicionado ao slide');
    } catch (err) {
      toast.error('Falha ao enviar PDF: ' + (err.response?.data?.detail || err.message));
    } finally {
      setPdfUploading(false);
    }
  };

  // Add Quiz element
  const handleQuizCreated = async (quizData) => {
    try {
      await addElement(currentSlide.id, quizData);
      toast.success('Quiz adicionado ao slide!');
    } catch (err) {
      console.error('Failed to add quiz:', err);
      toast.error('Falha ao adicionar quiz');
    }
  };

  // An assessment is stored as a self-contained HTML snapshot.  It keeps the
  // rich interaction and attached material intact in the Editor, standalone
  // HTML and SCORM packages even when the question bank changes later.
  const handleAssessmentCreated = async (assessmentData) => {
    if (!currentSlide) throw new Error('Selecione um slide antes de inserir a avaliação.');
    const slideWidth = Number(currentSlide.width) || 960;
    const slideHeight = Number(currentSlide.height) || 540;
    try {
      await addElement(currentSlide.id, {
        ...assessmentData,
        x: 0, y: 0, width: slideWidth, height: slideHeight,
        htmlDisplayMode: 'fit', objectFit: 'cover',
      });
    } catch (err) {
      console.error('Failed to add assessment:', err);
      throw err;
    }
  };

  // Add a self-contained educational game. Its question snapshot is embedded
  // in the HTML so both HTML and SCORM exports keep working offline.
  const handleEducationalGameCreated = async (gameData) => {
    if (!currentSlide) return;
    try {
      // Slides without explicit dimensions use the Editor's logical 960x540
      // canvas. Falling back to 1920x1080 made the game element twice as large
      // as the slide, so only its upper-left quadrant remained visible.
      const slideWidth = Number(currentSlide?.width) || 960;
      const slideHeight = Number(currentSlide?.height) || 540;
      const marginX = Math.round(slideWidth * 0.02);
      const marginY = Math.round(slideHeight * 0.025);
      await addElement(currentSlide.id, {
        ...gameData,
        x: marginX,
        y: marginY,
        width: slideWidth - (marginX * 2),
        height: slideHeight - (marginY * 2),
        // Educational games are fixed 16:9 stages, not scrolling web pages.
        // Fit mode scales and centers the complete stage in Editor, preview,
        // standalone HTML and SCORM players.
        htmlDisplayMode: 'fit',
        objectFit: 'cover',
        startTime: 0,
      });
      toast.success('Jogo educativo adicionado ao slide!');
    } catch (err) {
      console.error('Failed to add educational game:', err);
      toast.error('Falha ao adicionar o jogo educativo');
    }
  };

  // Add Scenario element
  const handleScenarioCreated = async (scenario) => {
    if (!currentSlide) return;
    try {
      const slideWidth = currentSlide?.width || 1920;
      const slideHeight = currentSlide?.height || 820;
      await addElement(currentSlide.id, {
        type: 'scenario',
        x: 0,
        y: 0,
        width: slideWidth,
        height: slideHeight,
        content: scenario.id,
        scenarioData: scenario,
      });
      toast.success('Cenário adicionado ao slide!');
    } catch (err) {
      console.error('Failed to add scenario:', err);
      toast.error('Falha ao adicionar cenário');
    }
  };

  useCreatorHelpNavigation({
    export:()=>setShowExportDialog(true), video:()=>{setMediaType('video');setShowMediaDialog(true);},
    assessment:()=>setShowAssessmentDialog(true), games:()=>setShowEducationalGameDialog(true),
    html:()=>{setSimulatorEditTarget(null);setShowHtmlDialog(true);}, 'text-colors':()=>setShowBulkTextColorDialog(true),
    template:()=>setShowDesignTemplateDialog(true), preview:()=>setShowSplitPreview(true),
    astryx:()=>{if(canUseAstryx)setShowAstryxPrototype(true);},
    tts:()=>setShowTTSDialog(true),
    scenario:()=>setShowScenarioDialog(true), whiteboard:()=>setShowWhiteboardDialog(true),pdf:()=>setShowPdfDialog(true),
  },!loading&&!!currentSlide);

  if (loading) {
    return (
      <div className="h-screen flex items-center justify-center bg-background">
        <Loader2 className="w-8 h-8 animate-spin text-primary" />
      </div>
    );
  }

  return (
    <TooltipProvider>
      <FilmStudioDialog open={showFilmStudio} onOpenChange={setShowFilmStudio} sourceProjectId={currentProject?.id} sourceTitle={currentProject?.name}/>
      <MusicStudioDialog open={showMusicStudio} onOpenChange={setShowMusicStudio} sourceProjectId={currentProject?.id} onUseAudio={file=>{setAudioFile(file);setAudioTarget('slide');setAudioType('narration');setShowAudioDialog(true);}}/>
      {canUseAstryx&&<AstryxPrototypeDialog open={showAstryxPrototype} onOpenChange={setShowAstryxPrototype} sourceProjectId={currentProject?.id}/>}
      {canUseAstryx&&showAstryxAppearance&&currentProject?.id&&<AstryxAppearanceDialog projectId={currentProject.id} onClose={()=>setShowAstryxAppearance(false)} onSaved={()=>fetchProject(currentProject.id)}/>}
      {canUseAstryx&&showAstryxRevision&&currentProject?.id&&<AstryxRevisionDialog projectId={currentProject.id} onClose={()=>setShowAstryxRevision(false)} onCreated={id=>{setShowAstryxRevision(false);navigate(`/editor/${id}`);}}/>}
      {canUseAstryx&&showAstryxInsert&&currentProject?.id===projectId&&<AstryxInsertDialog key={projectId} projectId={projectId}
        onClose={()=>setShowAstryxInsert(false)} onInserted={handleAstryxInserted}/>}
      {showQualityReview && currentProject?.id && <QualityReviewDialog projectId={currentProject.id} onClose={()=>setShowQualityReview(false)} onSaved={()=>fetchProject(currentProject.id)}/>}
      {showComicReader && currentProject?.id && <ComicReaderDialog projectId={currentProject.id} onClose={()=>setShowComicReader(false)} onBeforeReview={saveCourse} onSaved={()=>fetchProject(currentProject.id)}/>}
      {showPilotContinuation && currentProject?.id && <PilotContinuationDialog projectId={currentProject.id} onClose={()=>setShowPilotContinuation(false)} onBeforeReview={saveCourse} onSaved={()=>fetchProject(currentProject.id)}/>}
      {/* Course Preview Modal */}
      {showPreview && (
        <CoursePreview
          course={currentProject?.course}
          projectId={currentProject?.id}
          onClose={() => setShowPreview(false)}
        />
      )}
      
      <div className="h-screen w-screen overflow-hidden flex flex-col bg-background">
        <LayoutRecoveryNotice project={currentProject} onRecovered={fetchProject} />
        {/* Header */}
        <header className="h-16 border-b border-border bg-card flex items-center px-4 justify-between z-50">
          <div className="flex items-center gap-4">
            <Button variant="ghost" size="icon" onClick={() => navigate('/')} data-testid="back-btn">
              <ArrowLeft className="w-5 h-5" />
            </Button>
            <Separator orientation="vertical" className="h-8" />
            <img 
              src="/didaxis-logo.png" 
              alt="Didaxis" 
              className="h-12 object-contain"
            />
            <span className="text-sm font-medium text-muted-foreground">Scormify</span>
            <Separator orientation="vertical" className="h-8" />
            <h1 className="font-semibold truncate max-w-[200px]">
              {currentProject?.name || 'Loading...'}
            </h1>
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={handleSave}
              disabled={isSaving}
              className="gap-2"
              data-testid="save-btn"
            >
              {isSaving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
              Save
            </Button>
            <Button
              variant="ghost"
              size="icon"
              onClick={toggleTheme}
              data-testid="theme-toggle-editor"
            >
              {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </Button>
            <Button 
              variant={showSplitPreview ? "secondary" : "outline"}
              className="gap-2" 
              onClick={() => setShowSplitPreview(!showSplitPreview)}
              data-testid="preview-btn"
            >
              <Eye className="w-4 h-4" />
              Visualizar
            </Button>
            <Button className="gap-2 btn-primary" onClick={() => setShowExportDialog(true)} data-testid="export-btn">
              <Download className="w-4 h-4" />
              Exportar
            </Button>
            <GammaRefreshDialog project={currentProject} saveCourse={saveCourse} onApplied={async pid => {
              await fetchProject(pid);
              toast.success('Imagens atualizadas do Gamma. Interações preservadas. Confira o alinhamento e reexporte o curso.');
            }} />
            <Button
              variant="outline"
              className="gap-2 border-cyan-700/50 text-cyan-300 hover:bg-cyan-900/20"
              onClick={() => navigate(`/agent?editMedia=${projectId}`)}
              data-testid="edit-media-btn"
            >
              <Settings className="w-4 h-4" />
              Editar Mídia
            </Button>
            <Button
              variant="outline"
              className="gap-2 border-amber-700/50 text-amber-300 hover:bg-amber-900/20"
              onClick={() => setShowBulkTextColorDialog(true)}
              data-testid="bulk-text-color-btn"
            >
              <Type className="w-4 h-4" />
              Cor do Texto
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="outline"
                  className="gap-2 border-slate-600/50 text-slate-300 hover:bg-slate-800/40"
                  data-testid="tools-menu-btn"
                >
                  <Wrench className="w-4 h-4" />
                  Ferramentas
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={()=>setShowQualityReview(true)}>Revisar qualidade do curso</DropdownMenuItem>
                <DropdownMenuItem onClick={()=>setShowComicReader(true)}>HQ · leitura em etapas e versão leve</DropdownMenuItem>
                <DropdownMenuItem onClick={()=>setShowPilotContinuation(true)} disabled={!currentProject?.agentSessionId}>Módulos e trilhas · continuar piloto</DropdownMenuItem>
                {canUseAstryx&&<DropdownMenuItem onClick={()=>setShowAstryxInsert(true)}>Inserir slide Astryx</DropdownMenuItem>}
                {canUseAstryx&&<DropdownMenuItem onClick={()=>setShowAstryxPrototype(true)} data-testid="editor-astryx-prototype">Astryx — laboratório de slides</DropdownMenuItem>}
                {canUseAstryx&&<DropdownMenuItem onClick={()=>setShowAstryxAppearance(true)}>Astryx — estilos, cores e legendas</DropdownMenuItem>}
                {canUseAstryx&&<DropdownMenuItem onClick={()=>setShowAstryxRevision(true)}>Aplicar design Astryx — criar cópia para revisão</DropdownMenuItem>}
                <DropdownMenuItem
                  onClick={handleRepairPdfImages}
                  disabled={repairingPdfImages}
                  data-testid="repair-pdf-images-btn"
                >
                  {repairingPdfImages ? (
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                  ) : (
                    <FileImage className="w-4 h-4 mr-2" />
                  )}
                  {repairingPdfImages ? 'Recuperando...' : 'Recuperar Imagens do PDF'}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <ExportDialog
              open={showExportDialog}
              onOpenChange={setShowExportDialog}
              resetExportDialog={resetExportDialog}
              downloadUrl={downloadUrl}
              downloadFilename={downloadFilename}
              exportLoading={exportLoading}
              videoExportJobId={videoExportJobId}
              videoExportProgress={videoExportProgress}
              videoExportMessage={videoExportMessage}
              handleExport={handleExport}
              handleExportHTML={handleExportHTML}
              htmlRecovery={htmlRecovery}
              recoverHtmlExport={recoverHtmlExport}
              handleExportVideo={handleExportVideo}
              currentProject={currentProject}
              fetchProject={fetchProject}
            />
          </div>
        </header>
        {klingEditorStatus?.videos?.length > 0 && (
          <div className={`px-4 py-2 text-xs flex items-center justify-between gap-3 border-b z-40 ${
            klingEditorStatus.failed > 0
              ? 'bg-red-950/90 border-red-800 text-red-200'
              : klingEditorStatus.status === 'all_done'
                ? 'bg-emerald-950/90 border-emerald-800 text-emerald-200'
                : 'bg-sky-950/90 border-sky-800 text-sky-200'
          }`} data-testid="editor-kling-status">
            <span>
              {klingEditorStatus.failed > 0
                ? `Kling: ${klingEditorStatus.failed} cena(s) falharam — ${klingEditorStatus.videos.find(v => v.status === 'failed')?.error || klingEditorStatus.videos.find(v => v.status === 'failed')?.providerMessage || 'consulte o detalhe da tarefa'}`
                : klingEditorStatus.status === 'all_done'
                  ? 'Kling: todas as cenas foram concluídas e inseridas.'
                  : `Kling: processando ${klingEditorStatus.total - klingEditorStatus.completed} cena(s).`}
            </span>
            <Button
              variant="ghost"
              size="sm"
              className="h-6 px-2 text-xs"
              onClick={() => setKlingEditorStatus(null)}
            >
              Ocultar
            </Button>
          </div>
        )}

        <div className="flex-1 flex overflow-hidden">
          {/* Left Sidebar - Slides (collapsible when split preview is active) */}
          <div className={`${showSplitPreview ? 'w-12' : 'w-64'} border-r border-border bg-card flex flex-col transition-all duration-300 shrink-0`}>
            {showSplitPreview ? (
              <>
                <div className="p-1.5 border-b border-border flex items-center justify-center">
                  <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => setShowSplitPreview(false)} data-testid="expand-slides-btn">
                    <ChevronRight className="w-4 h-4" />
                  </Button>
                </div>
                <ScrollArea className="flex-1">
                  <div className="py-1 space-y-1 flex flex-col items-center">
                    {slides.map((slide, index) => (
                      <button
                        key={slide.id}
                        className={`w-8 h-8 rounded text-xs font-medium transition-all ${
                          index === currentSlideIndex
                            ? 'bg-primary text-primary-foreground'
                            : 'text-muted-foreground hover:bg-muted'
                        }`}
                        onClick={() => setCurrentSlideIndex(index)}
                        data-testid={`collapsed-slide-${index}`}
                      >
                        {index + 1}
                      </button>
                    ))}
                  </div>
                </ScrollArea>
              </>
            ) : (
              <>
                <div className="p-3 border-b border-border flex items-center justify-between">
                  <span className="text-sm font-medium">Slides</span>
                  <Button variant="ghost" size="icon" className="h-7 w-7" onClick={handleAddSlide} data-testid="add-slide-btn">
                    <Plus className="w-4 h-4" />
                  </Button>
                </div>
                {canUseAstryx&&currentProject?.id===projectId&&<div className="px-3 py-2 border-b border-border">
                  <Button type="button" variant="outline" size="sm" className="w-full justify-start gap-2" onClick={()=>setShowAstryxInsert(true)}>
                    <Sparkles className="w-4 h-4" aria-hidden="true"/> Inserir slide Astryx
                  </Button>
                </div>}
                <ScrollArea className="flex-1">
                  <div className="p-3 space-y-2">
                    <DndContext
                      sensors={sensors}
                      collisionDetection={closestCenter}
                      onDragEnd={handleDragEnd}
                    >
                      <SortableContext
                        items={slides.map(s => s.id)}
                        strategy={verticalListSortingStrategy}
                      >
                        {slides.map((slide, index) => (
                          <SortableSlideItem
                            key={slide.id}
                            slide={slide}
                            index={index}
                            isActive={index === currentSlideIndex}
                            onClick={() => setCurrentSlideIndex(index)}
                            onDuplicate={handleDuplicateSlide}
                            onDelete={handleDeleteSlide}
                          />
                        ))}
                      </SortableContext>
                    </DndContext>
                  </div>
                </ScrollArea>
              </>
            )}
          </div>

          {/* Main Canvas Area */}
          <div className={`${showSplitPreview ? 'w-1/2 min-w-0' : 'flex-1 min-w-0'} flex flex-col overflow-hidden`}>
            {/* Toolbar */}
            <div className="h-12 border-b border-border bg-card/50 flex items-center px-4 gap-2">
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant={annotationMode === null ? 'secondary' : 'ghost'}
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => setAnnotationMode(null)}
                  >
                    <MousePointer className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Select</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-blue-500/15 to-indigo-500/15 hover:from-blue-500/30 hover:to-indigo-500/30"
                    onClick={() => setShowAssessmentDialog(true)}
                    data-testid="add-assessment-btn"
                  >
                    <Check className="w-4 h-4 text-blue-300" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Criar Avaliação</TooltipContent>
              </Tooltip>

              <Separator orientation="vertical" className="h-6" />

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => handleAddElement('text')}
                    data-testid="add-text-btn"
                  >
                    <Type className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Add Text</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 text-purple-400 hover:text-purple-300"
                    onClick={handleOpenRichText}
                    data-testid="add-rich-text-btn"
                  >
                    <Sparkles className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Texto com IA</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => fileInputRef.current?.click()}
                    data-testid="add-image-btn"
                  >
                    <Image className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Add Image</TooltipContent>
              </Tooltip>
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={handleImageUpload}
              />

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => handleAddElement('shape')}
                    data-testid="add-shape-btn"
                  >
                    <Square className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Add Shape</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => {
                      setMediaType('video');
                      setShowMediaDialog(true);
                    }}
                    data-testid="add-video-btn"
                  >
                    <Video className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Add Video</TooltipContent>
              </Tooltip>

              <Separator orientation="vertical" className="h-6" />

              {/* New Elements: Button, HTML, Flipbook */}
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => setShowButtonDialog(true)}
                    data-testid="add-button-btn"
                  >
                    <ExternalLink className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Adicionar Botão/Link</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => { setSimulatorEditTarget(null);setShowHtmlDialog(true); }}
                    disabled={aiHtmlLoading}
                    data-testid="add-html-btn"
                  >
                    <Code className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Adicionar HTML</TooltipContent>
              </Tooltip>
              {isSlideSimulator(selectedElement?.htmlContent) && <Button variant="outline" size="sm" disabled={aiHtmlLoading} onClick={() => openSimulatorEdit(selectedElement)} data-testid="edit-simulator-btn">Editar simulador</Button>}

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    onClick={() => setShowFlipbookDialog(true)}
                    data-testid="add-flipbook-btn"
                  >
                    <BookOpen className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Adicionar Flipbook</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 text-red-400 hover:text-red-300"
                    onClick={() => setShowPdfDialog(true)}
                    data-testid="add-pdf-btn"
                  >
                    <FileText className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Adicionar PDF</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-amber-500/10 to-orange-500/10 hover:from-amber-500/20 hover:to-orange-500/20"
                    onClick={() => {
                      if (designTemplates.length === 0) {
                        fetch(`${API_URL}/api/agent/design-templates`)
                          .then(r => r.json())
                          .then(setDesignTemplates)
                          .catch(() => toast.error('Erro ao carregar templates'));
                      }
                      setShowDesignTemplateDialog(true);
                    }}
                    data-testid="apply-template-btn"
                  >
                    <Palette className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Aplicar Tema Visual</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-yellow-500/10 to-amber-500/10 hover:from-yellow-500/20 hover:to-amber-500/20"
                    onClick={handleOpenGallery}
                    data-testid="gallery-btn"
                  >
                    <Image className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Galeria de Imagens IA</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-violet-500/10 to-fuchsia-500/10 hover:from-violet-500/20 hover:to-fuchsia-500/20"
                    onClick={() => setShowLeonardoPanel(true)}
                    data-testid="leonardo-ai-btn"
                  >
                    <Wand2 className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Leonardo AI (Gerar Imagens)</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-pink-500/10 to-rose-500/10 hover:from-pink-500/20 hover:to-rose-500/20"
                    onClick={() => setShowKreaPanel(true)}
                    data-testid="krea-ai-btn"
                  >
                    <Sparkles className="w-4 h-4 text-pink-400" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Krea AI (11 modelos: Flux, Imagen 4, Nano Banana…)</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-pink-500/10 to-violet-500/10 hover:from-pink-500/20 hover:to-violet-500/20"
                    onClick={() => setShowAestheticsPanel(!showAestheticsPanel)}
                    data-testid="aesthetics-btn"
                  >
                    <Sparkles className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Analisador de Estetica</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-violet-500/10 to-emerald-500/10 hover:from-violet-500/20 hover:to-emerald-500/20"
                    onClick={() => setShowEditorChat(!showEditorChat)}
                    data-testid="editor-chat-btn"
                  >
                    <MessageSquare className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Chat com Agente IA</TooltipContent>
              </Tooltip>

              {/* Live Preview do Single Page export */}
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-amber-500/10 to-orange-500/10 hover:from-amber-500/20 hover:to-orange-500/20"
                    onClick={() => setShowSinglePagePreview(true)}
                    data-testid="singlepage-preview-btn"
                  >
                    <Eye className="w-4 h-4 text-amber-400" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Preview Página Única</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-green-500/10 to-cyan-500/10 hover:from-green-500/20 hover:to-cyan-500/20"
                    onClick={() => setShowQuizDialog(true)}
                    data-testid="add-quiz-btn"
                  >
                    <HelpCircle className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Adicionar Quiz</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-cyan-500/15 to-violet-500/15 hover:from-cyan-500/30 hover:to-violet-500/30"
                    onClick={() => setShowEducationalGameDialog(true)}
                    data-testid="add-educational-game-btn"
                  >
                    <Gamepad2 className="w-4 h-4 text-cyan-400" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Adicionar Jogo Educativo</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-cyan-500/10 to-blue-500/10 hover:from-cyan-500/20 hover:to-blue-500/20"
                    onClick={() => setShowScenarioDialog(true)}
                    data-testid="add-scenario-btn"
                  >
                    <GitBranch className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Cenário Interativo (IA)</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-yellow-500/10 to-orange-500/10 hover:from-yellow-500/20 hover:to-orange-500/20"
                    onClick={() => setShowGamificationPanel(true)}
                    data-testid="gamification-btn"
                  >
                    <Trophy className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Gamificação (Badges e Feedback)</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-purple-500/10 to-cyan-500/10 hover:from-purple-500/20 hover:to-cyan-500/20"
                    onClick={handleOpenHeygenDialog}
                    data-testid="add-avatar-btn"
                  >
                    <User className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>🎭 Criar Vídeo com Avatar (HeyGen)</TooltipContent>
              </Tooltip>
              <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="sm" className="h-8 text-xs" onClick={()=>setShowFilmStudio(true)} data-testid="editor-film-studio">Filme educativo</Button></TooltipTrigger><TooltipContent>Filme educativo em desenho animado — storyboard e orçamento aprovados antes das mídias</TooltipContent></Tooltip>
              <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="sm" className="h-8 text-xs" onClick={()=>setShowMusicStudio(true)} data-testid="editor-music-studio">Músicas IA</Button></TooltipTrigger><TooltipContent>Trilhas e músicas educativas PT-BR — orçamento em reais antes de gerar</TooltipContent></Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-amber-500/10 to-rose-500/10 hover:from-amber-500/20 hover:to-rose-500/20"
                    onClick={handleOpenSlideVideoDialog}
                    data-testid="slide-video-btn"
                  >
                    <Presentation className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>Slides para Vídeo com Avatar</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-cyan-500/10 to-green-500/10 hover:from-cyan-500/20 hover:to-green-500/20"
                    onClick={handleOpenVideoLibrary}
                    data-testid="video-library-btn"
                  >
                    <Film className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>📹 Biblioteca de Vídeos</TooltipContent>
              </Tooltip>

              {/* Whiteboard / Hand Writer — self-hosted MP4 generator. */}
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-amber-500/10 to-yellow-500/10 hover:from-amber-500/20 hover:to-yellow-500/20"
                    onClick={() => setShowWhiteboardDialog(true)}
                    data-testid="whiteboard-btn"
                  >
                    <Pencil className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>✍️ Whiteboard (Hand Writer)</TooltipContent>
              </Tooltip>

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8 bg-gradient-to-r from-orange-500/10 to-amber-500/10 hover:from-orange-500/20 hover:to-amber-500/20"
                    onClick={handleOpenTTSDialog}
                    data-testid="tts-btn"
                  >
                    <Volume2 className="w-4 h-4" />
                  </Button>
                </TooltipTrigger>
                <TooltipContent>🔊 Text-to-Speech (ElevenLabs)</TooltipContent>
              </Tooltip>

              <Separator orientation="vertical" className="h-6" />

              <AnnotationToolbar
                annotationMode={annotationMode}
                setAnnotationMode={setAnnotationMode}
                annotationColor={annotationColor}
                setAnnotationColor={setAnnotationColor}
                strokeWidth={annotationStrokeWidth}
                setStrokeWidth={setAnnotationStrokeWidth}
              />

              <Separator orientation="vertical" className="h-6" />

              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant={isRecording ? 'destructive' : 'ghost'}
                    size="icon"
                    className="h-8 w-8"
                    onClick={isRecording ? handleStopRecording : handleStartRecording}
                    data-testid="record-btn"
                  >
                    {isRecording ? <StopCircle className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
                  </Button>
                </TooltipTrigger>
                <TooltipContent>{isRecording ? 'Stop Recording' : 'Record Narration'}</TooltipContent>
              </Tooltip>
              
              {isRecording && (
                <span className="text-sm text-destructive font-mono animate-pulse">
                  {formatTime(recordingTime)}
                </span>
              )}
            </div>

            {/* Canvas */}
            {currentProject?.originalSlidesRecovery && !currentProject.sourceVisualComposition && !!currentProject.course?.slides?.length &&
              <SourceVisualComposition project={currentProject} onSaved={() => fetchProject(currentProject.id)} />}
            {currentProject && !(currentProject.course?.slides || []).length && <OriginalSlidesRecovery
              projectId={currentProject.id} onRecovered={() => fetchProject(currentProject.id)} />}
            <div className={`flex-1 bg-muted/30 overflow-auto flex items-center justify-center ${showSplitPreview ? 'p-2' : 'p-8'}`}>
              <SlideCanvas
                slide={currentSlide}
                selectedElementId={selectedElementId}
                onSelectElement={id=>{setSelectedElementId(id);if(id)setSelectedAnnotationId(null);}}
                onSelectAnnotation={setSelectedAnnotationId}
                selectedAnnotationId={selectedAnnotationId}
                onUpdateElement={(elementId, data) => {
                  if (currentSlide?.id) {
                    updateElement(currentSlide.id, elementId, data);
                  } else {
                    console.error('Cannot update element: currentSlide.id is undefined');
                  }
                }}
                onDeleteElement={(elementId) => {
                  handleDeleteElement(elementId);
                }}
                onCopyElement={handleCopyElement}
                onPasteElement={handlePasteElement}
                copiedElement={copiedElement}
                annotationMode={annotationMode}
                annotationColor={annotationColor}
                annotationStrokeWidth={annotationStrokeWidth}
                timelineTime={timelineTime}
                timelineIsPlaying={timelineIsPlaying}
                onEditHtmlElement={openSimulatorEdit}
              />
            </div>

            {/* Timeline */}
            {showTimeline && (
              <Timeline
                slide={currentSlide}
                onUpdateSlide={(data) => updateSlide(currentSlide?.id, data)}
                onUpdateElement={(elementId, data) => updateElement(currentSlide?.id, elementId, data)}
                onUpdateAnnotation={(annotationId, data) => updateAnnotation(currentSlide?.id, annotationId, data)}
                onUpdateAudio={(audioId, data) => updateSlideAudioTiming(currentSlide?.id, audioId, data)}
                currentTime={timelineTime}
                isPlaying={timelineIsPlaying}
                onTimeChange={setTimelineTime}
                onPlayPause={setTimelineIsPlaying}
                onExpand={() => setShowTimelineExpanded(true)}
                onToggle={() => setShowTimeline(false)}
              />
            )}
            
            {/* Collapsed Timeline Bar */}
            {!showTimeline && (
              <div className="h-8 border-t border-border bg-card flex items-center px-4">
                <span className="text-xs text-muted-foreground">Timeline (oculta)</span>
                <Button
                  variant="ghost"
                  size="sm"
                  className="ml-auto h-6"
                  onClick={() => setShowTimeline(true)}
                >
                  <ChevronUp className="w-4 h-4 mr-1" />
                  Mostrar
                </Button>
              </div>
            )}
          </div>

          {/* Right Panel - Properties or Split Preview */}
          {showSplitPreview ? (
            <div className="w-1/2 min-w-0 border-l border-border flex flex-col">
              <SplitPreview
                course={currentProject?.course}
                projectId={currentProject?.id}
                currentSlideIndex={currentSlideIndex}
                onSlideChange={setCurrentSlideIndex}
                onExpandFullscreen={() => { setShowSplitPreview(false); setShowPreview(true); }}
                onClose={() => setShowSplitPreview(false)}
              />
            </div>
          ) : (
          <div data-testid="editor-properties-panel" className="w-72 min-w-0 shrink-0 border-l border-border bg-card flex flex-col">
            <Tabs defaultValue="properties" className="flex-1 min-h-0 min-w-0 flex flex-col">
              <TabsList className="w-full justify-start rounded-none border-b h-10 bg-transparent p-0">
                <TabsTrigger value="properties" className="rounded-none border-b-2 border-transparent data-[state=active]:border-primary">
                  Properties
                </TabsTrigger>
                <TabsTrigger value="layers" className="rounded-none border-b-2 border-transparent data-[state=active]:border-primary">
                  Layers
                </TabsTrigger>
                <TabsTrigger value="media" className="rounded-none border-b-2 border-transparent data-[state=active]:border-primary">
                  Media
                </TabsTrigger>
              </TabsList>

              <TabsContent value="properties" className="flex-1 min-h-0 min-w-0 mt-0 overflow-hidden">
                <div data-testid="editor-properties-scroll" className="h-full w-full min-w-0 overflow-y-auto overflow-x-hidden scrollbar-thin">
                  {canUseAstryx&&<div className="p-3 border-b"><SlideLayoutButton projectId={currentProject?.id} currentSlideId={currentSlide?.id} beforePreview={saveCourse} onSaved={()=>fetchProject(currentProject.id)}/></div>}
                  {selectedElement ? (
                    <ElementProperties
                      element={selectedElement}
                      onEditText={handleEditHtmlElement}
                      onUpdate={(data) => updateElement(currentSlide?.id, selectedElement.id, data)}
                      slideWidth={currentSlide?.width || 960}
                      slideHeight={currentSlide?.height || 540}
                      slideDuration={currentSlide?.duration ?? 10}
                      projectId={currentProject?.id}
                    />
                  ) : selectedGeometricAnnotation ? (
                    <div className="p-4 min-w-0 space-y-3"><h4 className="text-sm font-medium">Forma geométrica</h4><TimelineEffects element={selectedGeometricAnnotation} slideDuration={currentSlide?.duration??10} onUpdate={patch=>updateAnnotation(currentSlide.id,selectedGeometricAnnotation.id,patch)}/></div>
                  ) : currentSlide ? (
                    <SlideProperties
                      slide={currentSlide}
                      onBeforeMotionPreview={saveCourse}
                      onMotionApplied={()=>fetchProject(currentProject.id)}
                      onUpdate={(data) => updateSlide(currentSlide.id, data)}
                      onApplyBackground={settings=>applySlideBackground({...settings,slideId:currentSlide.id,expectedSlideIds:(currentProject.course.slides||[]).map(s=>s.id)})}
                      project={currentProject}
                      onApplyShadowToAllSlides={(shadowValue) => {
                        // Bulk-apply shadow to every text-carrying element in
                        // every slide of the course. Preserves elements with
                        // their own explicit textShadow. Silent on failure.
                        // Handles BOTH `text` (plain) and `html` (RichText/RTF)
                        // element types — the latter is heavily used by
                        // AI/PPT-imported slides.
                        const allSlides = currentProject?.course?.slides || [];
                        allSlides.forEach((s) => {
                          const nextElements = (s.elements || []).map((el) => {
                            if (el.type !== 'text' && el.type !== 'html') return el;
                            const st = el.style || {};
                            const hasExplicit = st.textShadow && st.textShadow !== '' && st.textShadow !== 'none';
                            if (hasExplicit && shadowValue) return el;   // keep explicit shadows
                            return { ...el, style: { ...st, textShadow: shadowValue || '' } };
                          });
                          updateSlide(s.id, {
                            textShadowDefault: shadowValue || '',
                            elements: nextElements,
                          });
                        });
                        toast.success(shadowValue
                          ? `Sombra aplicada em ${allSlides.length} slide(s)`
                          : `Sombra removida de ${allSlides.length} slide(s)`);
                      }}
                    />
                  ) : (
                    <div className="p-4 text-center text-muted-foreground">
                      Select a slide or element
                    </div>
                  )}
                </div>
              </TabsContent>

              <TabsContent value="layers" className="flex-1 mt-0 overflow-hidden">
                <ScrollArea className="h-[calc(100vh-200px)]">
                  {(currentSlide?.elements?.length > 0 || currentSlide?.annotations?.length > 0 || currentSlide?.backgroundImage) ? (
                    <div className="p-2 space-y-1">
                      {/* Background Image Layer - Opacity Control */}
                      {currentSlide?.backgroundImage && (() => {
                        const effOpacity = (bgOpacityDraft && bgOpacityDraft.slideId === currentSlide.id)
                          ? bgOpacityDraft.value
                          : (currentSlide.backgroundImageOpacity != null ? currentSlide.backgroundImageOpacity : 1);
                        return (
                        <div className="mb-3">
                          <div className="text-xs font-medium text-muted-foreground px-2 py-1">Imagem de Fundo</div>
                          <div className="flex items-center gap-2 p-2 rounded bg-muted/50 border border-border/50">
                            <Image className="w-4 h-4 text-blue-400 shrink-0" />
                            <div className="flex-1 min-w-0">
                              <div className="flex items-center justify-between mb-1">
                                <span className="text-sm truncate">Background</span>
                                <span className="text-[10px] text-muted-foreground font-mono" data-testid="bg-opacity-value">
                                  {Math.round(effOpacity * 100)}%
                                </span>
                              </div>
                              <div className="flex items-center gap-2">
                                <span className="text-[10px] text-muted-foreground">Transparencia</span>
                                <input
                                  type="range"
                                  min="0"
                                  max="100"
                                  value={Math.round(effOpacity * 100)}
                                  onChange={(e) => {
                                    const opacity = parseInt(e.target.value) / 100;
                                    const slideId = currentSlide.id;
                                    setBgOpacityDraft({ slideId, value: opacity });
                                    clearTimeout(bgOpacityTimer.current);
                                    bgOpacityTimer.current = setTimeout(() => {
                                      updateSlide(slideId, { backgroundImageOpacity: opacity })
                                        .catch((err) => {
                                          const st = err?.response?.status;
                                          toast.error(st === 404
                                            ? 'Projeto ou slide não encontrado — ele pode ter sido excluído ou substituído. Volte ao Dashboard e reabra o curso.'
                                            : 'Erro ao salvar a transparência do fundo. Tente novamente.');
                                        })
                                        .finally(() => setBgOpacityDraft(null));
                                    }, 400);
                                  }}
                                  className="flex-1 h-1.5 accent-blue-500 cursor-pointer"
                                  data-testid="bg-opacity-slider"
                                />
                              </div>
                              {/* Overlay scrim control — the AI wizard may add a
                                  light/dark veil for text contrast; authors can
                                  remove or change it here per-slide. */}
                              <div className="flex items-center gap-1 mt-1.5">
                                <span className="text-[10px] text-muted-foreground shrink-0">Overlay</span>
                                {['none', 'dark', 'light'].map((o) => (
                                  <button
                                    key={o}
                                    onClick={() => {
                                      updateSlide(currentSlide.id, {
                                        backgroundImageOverlay: o === 'none' ? null : o,
                                        backgroundImageOverlayForce: o !== 'none',
                                      }).then(() => {
                                        toast.success(o === 'none' ? 'Overlay removido — somente a imagem' : `Overlay "${o === 'dark' ? 'escurecer' : 'clarear'}" aplicado`);
                                      }).catch(() => toast.error('Erro ao salvar o overlay do fundo'));
                                    }}
                                    className={`flex-1 text-[10px] h-6 rounded border transition-colors ${((currentSlide.backgroundImageOverlay || 'none') === o) ? 'bg-blue-600/30 text-blue-400 border-blue-500/50' : 'bg-muted text-muted-foreground hover:text-foreground border-border'}`}
                                    data-testid={`editor-bg-overlay-${o}`}
                                  >
                                    {o === 'none' ? 'Sem overlay' : o === 'dark' ? 'Escurecer' : 'Clarear'}
                                  </button>
                                ))}
                              </div>
                            </div>
                          </div>
                        </div>
                        );
                      })()}
                      
                      {/* Elements - Sortable */}
                      {currentSlide.elements?.length > 0 && (
                        <div className="mb-2">
                          <div className="text-xs font-medium text-muted-foreground px-2 py-1 flex items-center justify-between">
                            <span>Elementos</span>
                            <span className="text-[10px] opacity-60">Arraste para reordenar</span>
                          </div>
                          <DndContext
                            sensors={sensors}
                            collisionDetection={closestCenter}
                            onDragEnd={handleLayerDragEnd}
                          >
                            <SortableContext
                              items={[...currentSlide.elements].sort((a, b) => (b.zIndex || 0) - (a.zIndex || 0)).map(e => e.id)}
                              strategy={verticalListSortingStrategy}
                            >
                              {[...currentSlide.elements]
                                .sort((a, b) => (b.zIndex || 0) - (a.zIndex || 0))
                                .map((element, index) => (
                                  <SortableLayerItem
                                    key={element.id}
                                    element={element}
                                    index={index}
                                    isSelected={selectedElementId === element.id}
                                    onClick={() => setSelectedElementId(element.id)}
                                    onDelete={() => handleDeleteElement(element.id)}
                                    onUpdateOpacity={(elId, opacity) => updateElement(currentSlide.id, elId, { style: { ...(currentSlide.elements.find(e => e.id === elId)?.style || {}), opacity } })}
                                  />
                                ))}
                            </SortableContext>
                          </DndContext>
                        </div>
                      )}
                      
                      {/* Annotations */}
                      {currentSlide.annotations?.length > 0 && (
                        <div>
                          <div className="text-xs font-medium text-muted-foreground px-2 py-1">Anotações</div>
                          {currentSlide.annotations.map((annotation, idx) => (
                            <div
                              key={annotation.id}
                              className={`flex items-center gap-2 p-2 rounded cursor-pointer group ${
                                selectedAnnotationId === annotation.id ? 'bg-primary/10' : 'hover:bg-muted'
                              }`}
                              onClick={() => {setSelectedElementId(null);setSelectedAnnotationId(annotation.id);}}
                            >
                              {annotation.type === 'arrow' && <ArrowRight className="w-4 h-4 text-orange-500" />}
                              {annotation.type === 'circle' && <Circle className="w-4 h-4 text-blue-500" />}
                              {annotation.type === 'rectangle' && <Square className="w-4 h-4 text-green-500" />}
                              {annotation.type === 'line' && <Minus className="w-4 h-4 text-purple-500" />}
                              {annotation.type === 'freehand' && <Pencil className="w-4 h-4 text-red-500" />}
                              <span className="text-sm truncate flex-1">
                                {annotation.type === 'arrow' ? 'Seta' :
                                 annotation.type === 'circle' ? 'Círculo' :
                                 annotation.type === 'rectangle' ? 'Retângulo' :
                                 annotation.type === 'line' ? 'Linha' :
                                 annotation.type === 'freehand' ? 'Desenho Livre' :
                                 `Anotação ${idx + 1}`}
                              </span>
                              <Button
                                variant="ghost"
                                size="icon"
                                className="h-6 w-6 opacity-0 group-hover:opacity-100"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleDeleteAnnotation(annotation.id);
                                }}
                              >
                                <Trash2 className="w-3 h-3 text-destructive" />
                              </Button>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="p-4 text-center text-muted-foreground">
                      Nenhum elemento ou anotação
                    </div>
                  )}
                </ScrollArea>
              </TabsContent>

              <TabsContent value="media" className="flex-1 mt-0 overflow-hidden">
                <ScrollArea className="h-[calc(100vh-200px)]">
                  <div className="p-4 space-y-4">
                    {/* Audio Upload Section */}
                    <div>
                      <label className="text-sm font-medium mb-2 block">Add Audio</label>
                      <div className="space-y-3">
                        {/* Upload audio file button */}
                        <label className="block">
                          <div className="border border-dashed rounded-lg p-4 text-center cursor-pointer hover:border-primary/50 hover:bg-primary/5 transition-colors">
                            <Music className="w-8 h-8 mx-auto text-muted-foreground mb-2" />
                            <span className="text-sm font-medium">Upload Audio File</span>
                            <p className="text-xs text-muted-foreground mt-1">MP3, WAV, OGG</p>
                          </div>
                          <input
                            type="file"
                            accept="audio/*"
                            className="hidden"
                            onChange={(e) => {
                              const file = e.target.files?.[0];
                              if (file) {
                                setAudioFile(file);
                                setShowAudioDialog(true);
                              }
                              e.target.value = '';
                            }}
                            data-testid="audio-upload-input"
                          />
                        </label>
                      </div>
                    </div>

                    <Separator />

                    {/* Global Soundtrack */}
                    <div>
                      <label className="text-sm font-medium mb-2 flex items-center gap-2">
                        <Music className="w-4 h-4 text-primary" />
                        Trilha Sonora Global
                      </label>
                      {currentProject?.course?.globalAudio ? (
                        <div className="p-3 bg-primary/10 border border-primary/30 rounded-lg space-y-3">
                          <div className="flex items-center gap-2">
                            {/* Play/Stop Button */}
                            <Button
                              variant="ghost"
                              size="icon"
                              className={`h-8 w-8 flex-shrink-0 rounded-full ${
                                playingAudioId === 'global' 
                                  ? 'bg-primary text-primary-foreground hover:bg-primary/90' 
                                  : 'bg-primary/20 hover:bg-primary/30'
                              }`}
                              onClick={() => playAudio(
                                getAudioUrl(currentProject.course.globalAudio),
                                'global'
                              )}
                              data-testid="play-global-audio"
                            >
                              {playingAudioId === 'global' ? (
                                <Square className="w-3 h-3" />
                              ) : (
                                <Play className="w-3 h-3 ml-0.5" />
                              )}
                            </Button>
                            <div className="flex-1 min-w-0 overflow-hidden">
                              <p className="text-sm font-medium truncate max-w-[120px]">
                                {currentProject.course.globalAudio.filename}
                              </p>
                              <p className="text-xs text-muted-foreground">
                                Toca em todos os slides
                              </p>
                            </div>
                            <Button
                              variant="ghost"
                              size="icon"
                              className="h-8 w-8 flex-shrink-0 text-destructive hover:text-destructive hover:bg-destructive/10"
                              onClick={handleRemoveGlobalAudio}
                              data-testid="remove-global-audio"
                            >
                              <Trash2 className="w-4 h-4" />
                            </Button>
                          </div>
                          
                          {/* Volume Control */}
                          <div className="space-y-1">
                            <div className="flex items-center justify-between">
                              <label className="text-xs text-muted-foreground flex items-center gap-1">
                                <Volume2 className="w-3 h-3" />
                                Volume
                              </label>
                              <span className="text-xs font-medium">
                                {Math.round(globalAudioVolume * 100)}%
                              </span>
                            </div>
                            <Slider
                              value={[globalAudioVolume]}
                              min={0}
                              max={1}
                              step={0.05}
                              onValueChange={handleGlobalVolumeChange}
                              onValueCommit={handleGlobalVolumeCommit}
                              className="w-full"
                              data-testid="global-audio-volume"
                            />
                            <p className="text-xs text-muted-foreground">
                              Reduza para não sobrepor a narração
                            </p>
                          </div>
                        </div>
                      ) : (
                        <p className="text-sm text-muted-foreground p-2 bg-muted/50 rounded">
                          Nenhuma trilha sonora definida
                        </p>
                      )}
                    </div>

                    <Separator />

                    {/* Current Slide Audio */}
                    <div>
                      <label className="text-sm font-medium mb-2 flex items-center gap-2">
                        <Mic className="w-4 h-4 text-slate-500" />
                        Áudio do Slide {currentSlideIndex + 1}
                      </label>
                      {currentSlide?.audio?.length > 0 ? (
                        <div className="space-y-3">
                          {currentSlide.audio.map((audio) => (
                            <div key={audio.id} className="p-3 bg-slate-500/10 border border-slate-500/30 rounded-lg space-y-2">
                              <div className="flex items-center gap-2">
                                {/* Play/Stop Button */}
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className={`h-8 w-8 flex-shrink-0 rounded-full ${
                                    playingAudioId === audio.id 
                                      ? 'bg-slate-500 text-white hover:bg-slate-600' 
                                      : 'bg-slate-500/20 hover:bg-slate-500/30'
                                  }`}
                                  onClick={() => playAudio(
                                    getAudioUrl(audio),
                                    audio.id
                                  )}
                                  data-testid={`play-slide-audio-${audio.id}`}
                                >
                                  {playingAudioId === audio.id ? (
                                    <Square className="w-3 h-3" />
                                  ) : (
                                    <Play className="w-3 h-3 ml-0.5" />
                                  )}
                                </Button>
                                <div className="flex-1 min-w-0 overflow-hidden">
                                  <p className="text-sm font-medium truncate max-w-[100px]">
                                    {audio.filename || audio.type}
                                  </p>
                                  <p className="text-xs text-muted-foreground">
                                    {audio.type === 'narration' ? 'Narração' : 'Música de fundo'}
                                  </p>
                                </div>
                                <Button
                                  variant="ghost"
                                  size="icon"
                                  className="h-8 w-8 flex-shrink-0 text-destructive hover:text-destructive hover:bg-destructive/10"
                                  onClick={() => handleRemoveSlideAudio(audio.id)}
                                  data-testid={`remove-slide-audio-${audio.id}`}
                                >
                                  <Trash2 className="w-4 h-4" />
                                </Button>
                              </div>
                              
                              {/* Volume Control for Slide Audio */}
                              <div className="space-y-1">
                                <div className="flex items-center justify-between">
                                  <label className="text-xs text-muted-foreground flex items-center gap-1">
                                    <Volume2 className="w-3 h-3" />
                                    Volume
                                  </label>
                                  <span className="text-xs font-medium">
                                    {Math.round((slideAudioVolumes[audio.id] ?? audio.volume ?? 1) * 100)}%
                                  </span>
                                </div>
                                <Slider
                                  value={[slideAudioVolumes[audio.id] ?? audio.volume ?? 1]}
                                  min={0}
                                  max={1}
                                  step={0.05}
                                  onValueChange={(value) => handleSlideAudioVolumeChange(audio.id, value)}
                                  onValueCommit={(value) => handleSlideAudioVolumeCommit(audio.id, value)}
                                  className="w-full"
                                  data-testid={`slide-audio-volume-${audio.id}`}
                                />
                              </div>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p className="text-sm text-muted-foreground p-2 bg-muted/50 rounded">
                          Nenhum áudio neste slide
                        </p>
                      )}
                    </div>
                  </div>
                </ScrollArea>
              </TabsContent>
            </Tabs>
          </div>
          )}
        </div>

        <MediaDialog
          open={showMediaDialog} onOpenChange={setShowMediaDialog}
          videoUrl={videoUrl} setVideoUrl={setVideoUrl} handleAddMedia={handleAddMedia}
          handleGenerateKling={handleGenerateKling}
          handleGenerateRunway={handleGenerateRunway} handleUseRunwayVideo={handleUseRunwayVideo}
          refreshRunway={refreshRunway} projectId={currentProject?.id}
          klingContext={`Curso: ${currentProject?.name || ''}. Slide: ${currentSlide?.title || ''}. ${currentSlide?.notes || ''}`}
        />

        <AudioDialog
          open={showAudioDialog} onOpenChange={setShowAudioDialog}
          audioFile={audioFile} setAudioFile={setAudioFile}
          audioTarget={audioTarget} setAudioTarget={setAudioTarget}
          audioType={audioType} setAudioType={setAudioType}
          handleAudioUpload={handleAudioUpload}
        />

        <ButtonDialog
          open={showButtonDialog} onOpenChange={setShowButtonDialog}
          buttonConfig={buttonConfig} setButtonConfig={setButtonConfig}
          handleAddButton={handleAddButton}
        />

        <HtmlDialog
          canCreateSimulators={canCreateSimulators}
          open={showHtmlDialog} onOpenChange={open => { if (!aiHtmlLoading) setShowHtmlDialog(open); }}
          editingSimulator={!!simulatorEditTarget} onDownloadHtml={downloadSimulatorHtml} onLoadHtml={loadSimulatorHtml}
          htmlConfig={htmlConfig} setHtmlConfig={setHtmlConfig}
          htmlDialogTab={htmlDialogTab} setHtmlDialogTab={setHtmlDialogTab}
          aiHtmlPrompt={aiHtmlPrompt} setAiHtmlPrompt={setAiHtmlPrompt}
          aiHtmlResult={aiHtmlResult} setAiHtmlResult={setAiHtmlResult}
          aiHtmlLoading={aiHtmlLoading} aiHtmlProgress={aiHtmlProgress}
          handleDownloadHtmlDiagnostic={handleDownloadHtmlDiagnostic}
          simulatorOptions={simulatorOptions} onSimulatorOptionsChange={value => { setSimulatorOptions(value); setAiHtmlProgress('As opções serão aplicadas à próxima geração ou ao refinar o cenário.'); }}
          handleAddHtml={handleAddHtml} handleGenerateHtmlAI={handleGenerateHtmlAI} handleInsertAiHtml={handleInsertAiHtml}
        />

        <BulkTextColorDialog
          open={showBulkTextColorDialog} onOpenChange={setShowBulkTextColorDialog}
          bulkTextColor={bulkTextColor} setBulkTextColor={setBulkTextColor}
          bulkFontFamily={bulkFontFamily} setBulkFontFamily={setBulkFontFamily}
          bulkFontSize={bulkFontSize} setBulkFontSize={setBulkFontSize}
          slides={slides} handleBulkTextColorChange={handleBulkTextColorChange}
        />

        <DesignTemplateDialog
          open={showDesignTemplateDialog} onOpenChange={setShowDesignTemplateDialog}
          designTemplates={designTemplates} applyingTemplate={applyingTemplate}
          selectedDesignTemplateId={currentProject?.designTemplateId || ''}
          handleApplyDesignTemplate={handleApplyDesignTemplate}
        />

        <ImageGalleryDialog
          open={showEditorGallery} onOpenChange={setShowEditorGallery}
          galleryImages={galleryImages} galleryLoading={galleryLoading}
          gallerySearch={gallerySearch} setGallerySearch={setGallerySearch}
          handleSelectGalleryImage={handleSelectGalleryImage}
          API_URL={API_URL}
          onRefreshGallery={handleOpenGallery}
        />

        <FlipbookDialog
          open={showFlipbookDialog} onOpenChange={setShowFlipbookDialog}
          flipbookConfig={flipbookConfig} setFlipbookConfig={setFlipbookConfig}
          handleAddFlipbook={handleAddFlipbook}
        />

        <PdfDialog
          open={showPdfDialog} onOpenChange={setShowPdfDialog}
          pdfUploading={pdfUploading} handleAddPdf={handleAddPdf}
        />

        <WhiteboardDialog
          open={showWhiteboardDialog}
          onOpenChange={setShowWhiteboardDialog}
          projectId={currentProject?.id}
          slideId={currentSlide?.id}
          defaultTitle={currentSlide?.title || ''}
          defaultText={currentSlide?.notes || ''}
          onGenerated={() => { fetchProject(currentProject?.id); }}
        />

        <HeygenDialog
          onUseHeygemVideo={async (url) => {
            try {
              await addElement(currentSlide.id,{type:'video',src:url,provider:'heygem',
                x:0,y:0,width:currentSlide.width||1920,height:currentSlide.height||820,
                objectFit:'contain',autoplay:false,loop:false});
              setShowHeygenDialog(false);toast.success('Vídeo HeyGem adicionado ao slide.');
            } catch (_) { toast.error('Não foi possível inserir o vídeo. Ele continua na biblioteca HeyGem.'); }
          }}
          open={showHeygenDialog} onOpenChange={setShowHeygenDialog}
          heygenLoading={heygenLoading} heygenGenerating={heygenGenerating}
          heygenAvatars={heygenAvatars} heygenVoices={heygenVoices}
          heygenConfig={heygenConfig} setHeygenConfig={setHeygenConfig}
          heygenAvatarGenderFilter={heygenAvatarGenderFilter} setHeygenAvatarGenderFilter={setHeygenAvatarGenderFilter} reloadHeygenAvatars={reloadHeygenAvatars}
          heygenVoiceLanguageFilter={heygenVoiceLanguageFilter} setHeygenVoiceLanguageFilter={setHeygenVoiceLanguageFilter}
          heygenVoiceGenderFilter={heygenVoiceGenderFilter} setHeygenVoiceGenderFilter={setHeygenVoiceGenderFilter} reloadHeygenVoices={reloadHeygenVoices}
          heygenAvailableLanguages={heygenAvailableLanguages}
          heygenCredits={heygenCredits} heygenCreditsLoading={heygenCreditsLoading}
          heygenVideoUrl={heygenVideoUrl} heygenVideoStatus={heygenVideoStatus} heygenElapsedTime={heygenElapsedTime} savingHeygenAsset={savingHeygenAsset}
          scriptMode={scriptMode} setScriptMode={setScriptMode}
          aiScriptTopic={aiScriptTopic} setAiScriptTopic={setAiScriptTopic}
          aiScriptStyle={aiScriptStyle} setAiScriptStyle={setAiScriptStyle}
          aiScriptDuration={aiScriptDuration} setAiScriptDuration={setAiScriptDuration}
          aiGeneratingScript={aiGeneratingScript}
          heygenOcrStyle={heygenOcrStyle} setHeygenOcrStyle={setHeygenOcrStyle}
          heygenOcrLoading={heygenOcrLoading} heygenOcrOptions={heygenOcrOptions}
          handleGenerateHeygenVideo={handleGenerateHeygenVideo} handleAddHeygenVideoToSlide={handleAddHeygenVideoToSlide}
          handleGenerateAiScript={handleGenerateAiScript} handleHeygenOcrGenerate={handleHeygenOcrGenerate} handleSelectHeygenOcrOption={handleSelectHeygenOcrOption}
          formatTime={formatTime} currentSlide={currentSlide}
        />

        <SlideVideoDialog
          open={showSlideVideoDialog} onOpenChange={setShowSlideVideoDialog}
          heygenLoading={heygenLoading} heygenAvatars={heygenAvatars} heygenVoices={heygenVoices}
          heygenConfig={heygenConfig} setHeygenConfig={setHeygenConfig}
          heygenCredits={heygenCredits}
          slideVideoStep={slideVideoStep} setSlideVideoStep={setSlideVideoStep}
          slideVideoScripts={slideVideoScripts} setSlideVideoScripts={setSlideVideoScripts}
          slideVideoScriptsLoading={slideVideoScriptsLoading}
          slideVideoGenerating={slideVideoGenerating} slideVideoBatchId={slideVideoBatchId} slideVideoBatchPolling={slideVideoBatchPolling}
          avatarSearch={avatarSearch} setAvatarSearch={setAvatarSearch}
          avatarGenderFilter={avatarGenderFilter} setAvatarGenderFilter={setAvatarGenderFilter}
          voiceLanguageFilter={voiceLanguageFilter} setVoiceLanguageFilter={setVoiceLanguageFilter}
          voiceGenderFilter={voiceGenderFilter} setVoiceGenderFilter={setVoiceGenderFilter}
          handleGenerateAllScripts={handleGenerateAllScripts} handleGenerateBatchSlideVideos={handleGenerateBatchSlideVideos}
        />

        <VideoLibraryDialog
          open={showVideoLibrary} onOpenChange={setShowVideoLibrary}
          videoLibraryItems={videoLibraryItems} videoLibraryLoading={videoLibraryLoading} refreshingVideoId={refreshingVideoId}
          loadVideoLibrary={loadVideoLibrary} refreshVideoStatus={refreshVideoStatus}
          recoverLibraryVideo={recoverLibraryVideo} existingHeygenLink={existingHeygenLink} canRecoverAvatar={canUseAstryx}
          handleAddLibraryVideoToSlide={handleAddLibraryVideoToSlide} handleDeleteLibraryVideo={handleDeleteLibraryVideo}
          handleUseLibraryAudio={file=>{setShowVideoLibrary(false);setAudioFile(file);setAudioTarget('slide');setAudioType('narration');setShowAudioDialog(true);}}
        />

        <TTSDialog
          open={showTTSDialog} onOpenChange={setShowTTSDialog}
          ttsVoices={ttsVoices} ttsLoading={ttsLoading} ttsGenerating={ttsGenerating}
          ttsGenderFilter={ttsGenderFilter} ttsSelectedVoice={ttsSelectedVoice} setTTSSelectedVoice={setTTSSelectedVoice}
          ttsText={ttsText} setTTSText={setTTSText}
          ttsAudioUrl={ttsAudioUrl}
          aiNarrationLoading={aiNarrationLoading} aiNarrationOptions={aiNarrationOptions} aiNarrationStyle={aiNarrationStyle} setAiNarrationStyle={setAiNarrationStyle}
          showAiNarrationOptions={showAiNarrationOptions} setShowAiNarrationOptions={setShowAiNarrationOptions} setAiNarrationOptions={setAiNarrationOptions}
          handleTTSGenderFilterChange={handleTTSGenderFilterChange}
          handleGenerateTTS={handleGenerateTTS} handleAddTTSToSlide={handleAddTTSToSlide}
          handleGenerateAiNarration={handleGenerateAiNarration} handleSelectAiNarration={handleSelectAiNarration}
          currentSlide={currentSlide}
        />

        <RichTextDialog
          open={showRichTextDialog} onOpenChange={setShowRichTextDialog}
          richTextContent={richTextContent} setRichTextContent={setRichTextContent}
          richTextGenerating={richTextGenerating} richTextImageGenerating={richTextImageGenerating}
          richTextSaving={richTextSaving} rtfSaveFailed={rtfSaveFailed}
          editingHtmlElementId={editingHtmlElementId}
          generateTextWithAI={generateTextWithAI} generateImageWithAI={generateImageWithAI}
          saveEditorImageToGallery={saveEditorImageToGallery}
          handleAddRichTextToSlide={handleAddRichTextToSlide} handleCloseRichText={handleCloseRichText}
        />

        {/* Quiz Generator Dialog */}
        <QuizGenerator
          open={showQuizDialog}
          onOpenChange={setShowQuizDialog}
          projectId={currentProject?.id}
          onQuizCreated={handleQuizCreated}
        />

        <GuidedActivityDialog target={guidedEditTarget} projectId={currentProject?.id} uploadMedia={uploadMedia} onClose={()=>setGuidedEditTarget(null)} onApply={async patch=>{await updateElement(guidedEditTarget.slideId,guidedEditTarget.element.id,patch);toast.success('Recurso atualizado no slide. Salve o curso para manter as alterações.');}}/>
        <AssessmentBuilder
          open={showAssessmentDialog}
          onOpenChange={setShowAssessmentDialog}
          projectId={currentProject?.id}
          uploadMedia={uploadMedia}
          onCreated={handleAssessmentCreated}
        />

        <EducationalGameDialog
          open={showEducationalGameDialog}
          onOpenChange={setShowEducationalGameDialog}
          onGameCreated={handleEducationalGameCreated}
          projectId={currentProject?.id}
        />

        {/* Scenario Creator Dialog */}
        <ScenarioCreator
          open={showScenarioDialog}
          onOpenChange={setShowScenarioDialog}
          projectId={currentProject?.id}
          onScenarioCreated={handleScenarioCreated}
        />

        {/* Gamification Panel Dialog */}
        <Dialog open={showGamificationPanel} onOpenChange={setShowGamificationPanel}>
          <DialogContent className="max-w-3xl bg-slate-900 border-slate-700" aria-describedby={undefined}>
            <DialogHeader className="sr-only">
              <DialogTitle>Gamificacao</DialogTitle>
            </DialogHeader>
            <GamificationPanel 
              projectId={currentProject?.id}
              onClose={() => setShowGamificationPanel(false)}
            />
          </DialogContent>
        </Dialog>

        {/* Leonardo AI Panel Dialog */}
        <Dialog open={showLeonardoPanel} onOpenChange={setShowLeonardoPanel}>
          <DialogContent className="max-w-2xl bg-slate-900 border-slate-700 p-0">
            <DialogHeader className="sr-only">
              <DialogTitle>Leonardo AI</DialogTitle>
            </DialogHeader>
            <LeonardoPanel
              projectId={currentProject?.id}
              onClose={() => setShowLeonardoPanel(false)}
              onImageSaved={(url) => {
                if (!currentSlide) {
                  toast.error('Selecione um slide primeiro');
                  return;
                }
                const slideWidth = currentSlide?.width || 960;
                const slideHeight = currentSlide?.height || 540;
                addElement(currentSlide.id, {
                  type: 'image',
                  x: Math.round(slideWidth * 0.1),
                  y: Math.round(slideHeight * 0.1),
                  width: Math.round(slideWidth * 0.8),
                  height: Math.round(slideHeight * 0.8),
                  src: url,
                  objectFit: 'contain',
                  style: { borderRadius: '8px' },
                });
                setShowLeonardoPanel(false);
                toast.success('Imagem Leonardo AI adicionada ao slide!');
              }}
            />
          </DialogContent>
        </Dialog>

        {/* Single Page Live Preview Dialog */}
        <SinglePagePreviewDialog
          open={showSinglePagePreview}
          onOpenChange={setShowSinglePagePreview}
          projectId={currentProject?.id}
          projectName={currentProject?.name}
        />

        {/* Krea AI Panel Dialog */}
        <Dialog open={showKreaPanel} onOpenChange={setShowKreaPanel}>
          <DialogContent className="max-w-2xl bg-slate-900 border-slate-700 p-0 max-h-[90vh] overflow-y-auto">
            <DialogHeader className="sr-only">
              <DialogTitle>Krea AI</DialogTitle>
            </DialogHeader>
            <KreaPanel
              projectId={currentProject?.id}
              onClose={() => setShowKreaPanel(false)}
              onImageSaved={(url) => {
                if (!currentSlide) {
                  toast.error('Selecione um slide primeiro');
                  return;
                }
                const slideWidth = currentSlide?.width || 960;
                const slideHeight = currentSlide?.height || 540;
                addElement(currentSlide.id, {
                  type: 'image',
                  x: Math.round(slideWidth * 0.1),
                  y: Math.round(slideHeight * 0.1),
                  width: Math.round(slideWidth * 0.8),
                  height: Math.round(slideHeight * 0.8),
                  src: url,
                  objectFit: 'contain',
                  style: { borderRadius: '8px' },
                });
                setShowKreaPanel(false);
                toast.success('Imagem Krea AI adicionada ao slide!');
              }}
            />
          </DialogContent>
        </Dialog>

        {/* Aesthetics Panel - Side Sheet (resizes when expanded) */}
        <Sheet open={showAestheticsPanel} onOpenChange={(o) => { setShowAestheticsPanel(o); if (!o) setAestheticsExpanded(false); }}>
          <SheetContent
            side="right"
            className={`${aestheticsExpanded ? 'w-[97vw] max-w-[1600px]' : 'w-[380px]'} bg-slate-950 border-slate-800 p-4 flex flex-col transition-[width,max-width] duration-300`}
            aria-describedby={undefined}
          >
            <SheetHeader className="sr-only">
              <SheetTitle>Analisador de Estetica</SheetTitle>
            </SheetHeader>
            <AestheticsPanel
              projectId={currentProject?.id}
              expanded={aestheticsExpanded}
              onToggleExpand={() => setAestheticsExpanded((v) => !v)}
              onClose={() => { setShowAestheticsPanel(false); setAestheticsExpanded(false); }}
              onFixApplied={() => {
                fetchProject(currentProject?.id);
                toast.success('Projeto atualizado com correcoes esteticas!');
              }}
            />
          </SheetContent>
        </Sheet>

        {/* Editor Chat — conversational editing of the published course */}
        <Sheet open={showEditorChat} onOpenChange={setShowEditorChat}>
          <SheetContent
            side="right"
            className="bg-slate-950 border-slate-800 p-0 overflow-hidden"
            style={{width:editorChatExpanded?'100vw':'min(100vw, 760px)',maxWidth:'none'}}
            data-testid="editor-chat-sheet"
            aria-describedby={undefined}
          >
            <SheetHeader className="sr-only">
              <SheetTitle>Chat com Agente IA</SheetTitle>
            </SheetHeader>
            <EditorChat
              expanded={editorChatExpanded}
              onToggleExpanded={() => setEditorChatExpanded(value => !value)}
              projectId={currentProject?.id}
              currentSlideId={currentSlide?.id}
              selectedElementId={selectedElementId}
              beforePracticePrepare={saveCourse}
              courseState={currentProject?.course}
              onClose={() => setShowEditorChat(false)}
              onCourseUpdate={() => {
                fetchProject(currentProject?.id);
              }}
            />
          </SheetContent>
        </Sheet>

        {/* Timeline Expandida - Sheet from bottom */}
        <Sheet open={showTimelineExpanded} onOpenChange={setShowTimelineExpanded}>
          <SheetContent 
            side="bottom" 
            className="h-[70vh] p-0 flex flex-col"
            data-testid="timeline-expanded-sheet"
          >
            <SheetHeader className="px-6 py-4 border-b shrink-0">
              <div className="flex items-center justify-between">
                <div>
                  <SheetTitle className="flex items-center gap-2">
                    <Clock className="w-5 h-5" />
                    Timeline Expandida
                  </SheetTitle>
                  <SheetDescription>
                    Arraste os elementos para configurar quando aparecem no slide
                  </SheetDescription>
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setShowTimelineExpanded(false)}
                  data-testid="close-timeline-expanded-btn"
                >
                  <X className="w-4 h-4 mr-2" />
                  Fechar
                </Button>
              </div>
            </SheetHeader>
            <div className="flex-1 overflow-hidden">
              <Timeline
                slide={currentSlide}
                onUpdateSlide={(data) => updateSlide(currentSlide?.id, data)}
                onUpdateElement={(elementId, data) => updateElement(currentSlide?.id, elementId, data)}
                onUpdateAnnotation={(annotationId, data) => updateAnnotation(currentSlide?.id, annotationId, data)}
                onUpdateAudio={(audioId, data) => updateSlideAudioTiming(currentSlide?.id, audioId, data)}
                currentTime={timelineTime}
                isPlaying={timelineIsPlaying}
                onTimeChange={setTimelineTime}
                onPlayPause={setTimelineIsPlaying}
                expanded={true}
              />
            </div>
          </SheetContent>
        </Sheet>
      </div>
    </TooltipProvider>
  );
}

// ElementProperties and SlideProperties are now imported from ./Editor/components/
