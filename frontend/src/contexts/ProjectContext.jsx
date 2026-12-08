import React, { createContext, useContext, useState, useCallback, useEffect } from 'react';
import axios from 'axios';

import { getApiUrl } from '../utils/apiUrl';
const API_URL = `${getApiUrl()}/api`;
const TOKEN_KEY = 'scormify_auth_token';

// Configure axios to include auth token and handle errors
axios.interceptors.request.use(config => {
  const token = localStorage.getItem(TOKEN_KEY);
  if (token) {
    config.headers = config.headers || {};
    config.headers['Authorization'] = `Bearer ${token}`;
  }
  // Note: withCredentials removed — auth uses Bearer token, not cookies.
  // withCredentials + Cloudflare bot detection causes 403 on polling requests.
  return config;
});

axios.interceptors.response.use(
  response => response,
  error => {
    if (error.response?.status === 404) {
      console.warn('Resource not found (404):', error.config?.url);
    }
    return Promise.reject(error);
  }
);

const ProjectContext = createContext();

export const useProject = () => {
  const context = useContext(ProjectContext);
  if (!context) {
    throw new Error('useProject must be used within ProjectProvider');
  }
  return context;
};

export const ProjectProvider = ({ children }) => {
  const [projects, setProjects] = useState([]);
  const [currentProject, setCurrentProject] = useState(null);
  const [currentSlideIndex, setCurrentSlideIndex] = useState(0);
  const [selectedElementId, setSelectedElementId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const fetchProjects = useCallback(async () => {
    try {
      setLoading(true);
      const response = await axios.get(`${API_URL}/projects`);
      setProjects(response.data);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  const fetchProject = useCallback(async (projectId) => {
    try {
      setLoading(true);
      const response = await axios.get(`${API_URL}/projects/${projectId}`);
      setCurrentProject(response.data);
      setCurrentSlideIndex(0);
      setSelectedElementId(null);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  const createProject = useCallback(async (name, description = '', companyId = null) => {
    try {
      setLoading(true);
      const payload = { name, description };
      if (companyId) payload.companyId = companyId;
      const response = await axios.post(`${API_URL}/projects`, payload);
      setProjects(prev => [response.data, ...prev]);
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  }, []);

  const updateProject = useCallback(async (projectId, data) => {
    try {
      const response = await axios.put(`${API_URL}/projects/${projectId}`, data);
      setProjects(prev => prev.map(p => p.id === projectId ? response.data : p));
      if (currentProject?.id === projectId) {
        setCurrentProject(response.data);
      }
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const deleteProject = useCallback(async (projectId) => {
    try {
      await axios.delete(`${API_URL}/projects/${projectId}`);
      setProjects(prev => prev.filter(p => p.id !== projectId));
      if (currentProject?.id === projectId) {
        setCurrentProject(null);
      }
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const uploadPPT = useCallback(async (file, projectName, companyId = null) => {
    try {
      setLoading(true);
      const CHUNK_SIZE = 5 * 1024 * 1024; // 5MB chunks
      
      // For small files (<5MB), use direct upload
      if (file.size < CHUNK_SIZE) {
        const formData = new FormData();
        formData.append('file', file);
        if (projectName) formData.append('project_name', projectName);
        if (companyId) formData.append('company_id', companyId);
        const response = await axios.post(`${API_URL}/ppt/upload`, formData);
        return response.data;
      }
      
      // For large files, use chunked upload with retry
      const doChunkedUpload = async (retryCount = 0) => {
        // Step 1: Init (passes companyId for super_admin company override)
        const initRes = await axios.post(`${API_URL}/ppt/upload/init`, {
          filename: file.name,
          totalSize: file.size,
          ...(companyId ? { companyId } : {}),
        });
        const uploadId = initRes.data.uploadId;
        
        // Step 2: Upload chunks
        const totalChunks = Math.ceil(file.size / CHUNK_SIZE);
        for (let i = 0; i < totalChunks; i++) {
          const start = i * CHUNK_SIZE;
          const end = Math.min(start + CHUNK_SIZE, file.size);
          const chunk = file.slice(start, end);
          
          const chunkForm = new FormData();
          chunkForm.append('chunk', chunk, `chunk_${i}`);
          try {
            await axios.post(`${API_URL}/ppt/upload/chunk/${uploadId}?chunk_index=${i}`, chunkForm);
          } catch (chunkErr) {
            const status = chunkErr.response?.status;
            if ((status === 404 || status === 410) && retryCount < 2) {
              console.warn(`Chunk upload failed (${status}), retrying upload from scratch (attempt ${retryCount + 1})`);
              return doChunkedUpload(retryCount + 1);
            }
            throw chunkErr;
          }
        }
        
        // Step 3: Complete
        const completeRes = await axios.post(`${API_URL}/ppt/upload/complete/${uploadId}`, null, {
          params: { project_name: projectName || undefined },
        });
        return completeRes.data;
      };
      
      return await doChunkedUpload();
    } catch (err) {
      setError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  }, []);

  const checkJobStatus = useCallback(async (jobId) => {
    try {
      const response = await axios.get(`${API_URL}/job/${jobId}`);
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, []);

  const saveCourse = useCallback(async () => {
    if (!currentProject) return;
    try {
      await axios.post(`${API_URL}/course/${currentProject.id}/save`, currentProject.course);
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const addSlide = useCallback(async (slideData = {}) => {
    if (!currentProject) return;
    try {
      // Read first-slide dimensions; PPT-imported projects sometimes have
      // these as strings or floats which the backend's strict int field
      // would reject — coerce defensively to a clean positive integer.
      const firstSlide = currentProject.course?.slides?.[0];
      const toInt = (v, fallback) => {
        const n = parseInt(v, 10);
        return Number.isFinite(n) && n > 0 ? n : fallback;
      };
      const defaultWidth = toInt(firstSlide?.width, 1280);
      const defaultHeight = toInt(firstSlide?.height, 720);

      const response = await axios.post(
        `${API_URL}/projects/${currentProject.id}/slides`,
        {
          title: slideData.title || 'New Slide',
          background: slideData.background || '#FFFFFF',
          width: toInt(slideData.width, defaultWidth),
          height: toInt(slideData.height, defaultHeight),
        }
      );
      setCurrentProject(prev => ({
        ...prev,
        course: {
          ...prev.course,
          slides: [...(prev.course.slides || []), response.data]
        }
      }));
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const applySlideBackground = useCallback(async (data) => {
    if (!currentProject) throw new Error('Curso indisponível.');
    const id=currentProject.id;
    const response=await axios.put(`${API_URL}/projects/${id}/slide-backgrounds`,data);
    const targets=new Set(response.data.slideIds);
    setCurrentProject(prev=>prev?.id===id?{...prev,course:{...prev.course,slides:prev.course.slides.map(s=>targets.has(s.id)?{...s,background:response.data.background}:s)}}:prev);
    return response.data;
  }, [currentProject]);

  const updateSlide = useCallback(async (slideId, data) => {
    if (!currentProject) return;
    try {
      const response = await axios.put(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}`,
        data
      );
      setCurrentProject(prev => ({
        ...prev,
        course: {
          ...prev.course,
          slides: prev.course.slides.map(s => s.id === slideId ? response.data : s)
        }
      }));
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const deleteSlide = useCallback(async (slideId) => {
    if (!currentProject) return;
    try {
      await axios.delete(`${API_URL}/projects/${currentProject.id}/slides/${slideId}`);
      setCurrentProject(prev => {
        const newSlides = prev.course.slides.filter(s => s.id !== slideId);
        return {
          ...prev,
          course: { ...prev.course, slides: newSlides }
        };
      });
      if (currentSlideIndex >= currentProject.course.slides.length - 1) {
        setCurrentSlideIndex(Math.max(0, currentSlideIndex - 1));
      }
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject, currentSlideIndex]);

  const duplicateSlide = useCallback(async (slideId) => {
    if (!currentProject) return;
    try {
      const response = await axios.post(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/duplicate`
      );
      await fetchProject(currentProject.id);
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject, fetchProject]);

  const reorderSlides = useCallback(async (slideIds) => {
    if (!currentProject) return;
    try {
      await axios.post(
        `${API_URL}/projects/${currentProject.id}/slides/reorder`,
        { slideIds }
      );
      await fetchProject(currentProject.id);
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject, fetchProject]);

  const addElement = useCallback(async (slideId, elementData) => {
    if (!currentProject) {
      throw new Error('No project loaded');
    }
    if (!slideId) {
      throw new Error('Missing slideId');
    }
    try {
      const response = await axios.post(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/elements`,
        elementData
      );
      setCurrentProject(prev => ({
        ...prev,
        course: {
          ...prev.course,
          slides: prev.course.slides.map(s => 
            s.id === slideId 
              ? { ...s, elements: [...(s.elements || []), response.data] }
              : s
          )
        }
      }));
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const updateElement = useCallback(async (slideId, elementId, data) => {
    if (!currentProject) {
      console.error('updateElement: No current project');
      return;
    }
    if (!slideId) {
      console.error('updateElement: No slideId provided (ignoring)', { elementId, data });
      return;
    }
    if (!elementId) {
      console.error('updateElement: No elementId provided (ignoring)', { slideId, data });
      return;
    }
    try {
      const response = await axios.put(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/elements/${elementId}`,
        data
      );
      setCurrentProject(prev => ({
        ...prev,
        course: {
          ...prev.course,
          slides: prev.course.slides.map(s => 
            s.id === slideId 
              ? { ...s, elements: s.elements.map(e => e.id === elementId ? response.data : e) }
              : s
          )
        }
      }));
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const deleteElement = useCallback(async (slideId, elementId) => {
    if (!currentProject) {
      console.error('deleteElement: No current project');
      return;
    }
    if (!slideId) {
      console.error('deleteElement: No slideId provided');
      return;
    }
    if (!elementId) {
      console.error('deleteElement: No elementId provided');
      return;
    }
    try {
      console.log('deleteElement: Deleting element', { projectId: currentProject.id, slideId, elementId });
      await axios.delete(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/elements/${elementId}`
      );
      setCurrentProject(prev => ({
        ...prev,
        course: {
          ...prev.course,
          slides: prev.course.slides.map(s => 
            s.id === slideId 
              ? { ...s, elements: (s.elements || []).filter(e => e.id !== elementId) }
              : s
          )
        }
      }));
      setSelectedElementId(null);
      console.log('deleteElement: Element deleted successfully');
    } catch (err) {
      console.error('deleteElement: Error', err.response?.status, err.response?.data || err.message);
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const uploadMedia = useCallback(async (file) => {
    if (!currentProject) return;
    try {
      const formData = new FormData();
      formData.append('file', file);
      const response = await axios.post(
        `${API_URL}/projects/${currentProject.id}/media`,
        formData,
        { headers: { 'Content-Type': 'multipart/form-data' } }
      );
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const uploadSlideAudio = useCallback(async (slideId, file, audioType = 'narration') => {
    if (!currentProject) return;
    try {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('audio_type', audioType);
      const response = await axios.post(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/audio`,
        formData,
        { headers: { 'Content-Type': 'multipart/form-data' } }
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        const updatedSlides = prev.course.slides.map(slide => {
          if (slide.id === slideId) {
            return {
              ...slide,
              audio: [...(slide.audio || []), response.data]
            };
          }
          return slide;
        });
        return {
          ...prev,
          course: {
            ...prev.course,
            slides: updatedSlides
          }
        };
      });
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const setGlobalAudio = useCallback(async (file) => {
    if (!currentProject) return;
    try {
      const formData = new FormData();
      formData.append('file', file);
      const response = await axios.post(
        `${API_URL}/projects/${currentProject.id}/global-audio`,
        formData,
        { headers: { 'Content-Type': 'multipart/form-data' } }
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        return {
          ...prev,
          course: {
            ...prev.course,
            globalAudio: response.data
          }
        };
      });
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const removeGlobalAudio = useCallback(async () => {
    if (!currentProject) return;
    try {
      await axios.delete(`${API_URL}/projects/${currentProject.id}/global-audio`);
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        return {
          ...prev,
          course: {
            ...prev.course,
            globalAudio: null
          }
        };
      });
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const updateGlobalAudioVolume = useCallback(async (volume) => {
    if (!currentProject) return;
    try {
      const response = await axios.put(
        `${API_URL}/projects/${currentProject.id}/global-audio/volume`,
        null,
        { params: { volume } }
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        return {
          ...prev,
          course: {
            ...prev.course,
            globalAudio: {
              ...prev.course.globalAudio,
              volume
            }
          }
        };
      });
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const removeSlideAudio = useCallback(async (slideId, audioId) => {
    if (!currentProject) return;
    try {
      await axios.delete(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/audio/${audioId}`
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        const updatedSlides = prev.course.slides.map(slide => {
          if (slide.id === slideId) {
            return {
              ...slide,
              audio: (slide.audio || []).filter(a => a.id !== audioId)
            };
          }
          return slide;
        });
        return {
          ...prev,
          course: {
            ...prev.course,
            slides: updatedSlides
          }
        };
      });
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const updateSlideAudioVolume = useCallback(async (slideId, audioId, volume) => {
    if (!currentProject) return;
    try {
      const response = await axios.put(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/audio/${audioId}/volume`,
        null,
        { params: { volume } }
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        const updatedSlides = prev.course.slides.map(slide => {
          if (slide.id === slideId) {
            return {
              ...slide,
              audio: (slide.audio || []).map(a => 
                a.id === audioId ? { ...a, volume } : a
              )
            };
          }
          return slide;
        });
        return {
          ...prev,
          course: {
            ...prev.course,
            slides: updatedSlides
          }
        };
      });
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const updateSlideAudioTiming = useCallback(async (slideId, audioId, timingData) => {
    if (!currentProject) return;
    try {
      const response = await axios.put(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/audio/${audioId}/timing`,
        timingData
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        const updatedSlides = prev.course.slides.map(slide => {
          if (slide.id === slideId) {
            return {
              ...slide,
              audio: (slide.audio || []).map(a => 
                a.id === audioId ? { ...a, ...timingData } : a
              )
            };
          }
          return slide;
        });
        return {
          ...prev,
          course: {
            ...prev.course,
            slides: updatedSlides
          }
        };
      });
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const addAnnotation = useCallback(async (slideId, annotationData) => {
    if (!currentProject) return;
    try {
      const response = await axios.post(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/annotations`,
        annotationData
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        const updatedSlides = prev.course.slides.map(slide => {
          if (slide.id === slideId) {
            return {
              ...slide,
              annotations: [...(slide.annotations || []), response.data]
            };
          }
          return slide;
        });
        return {
          ...prev,
          course: {
            ...prev.course,
            slides: updatedSlides
          }
        };
      });
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const updateAnnotation = useCallback(async (slideId, annotationId, updateData) => {
    if (!currentProject) return;
    try {
      const response = await axios.put(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/annotations/${annotationId}`,
        updateData
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        const updatedSlides = prev.course.slides.map(slide => {
          if (slide.id === slideId) {
            return {
              ...slide,
              annotations: (slide.annotations || []).map(a => 
                a.id === annotationId ? { ...a, ...updateData } : a
              )
            };
          }
          return slide;
        });
        return {
          ...prev,
          course: {
            ...prev.course,
            slides: updatedSlides
          }
        };
      });
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const deleteAnnotation = useCallback(async (slideId, annotationId) => {
    if (!currentProject) return;
    try {
      await axios.delete(
        `${API_URL}/projects/${currentProject.id}/slides/${slideId}/annotations/${annotationId}`
      );
      // Update local state without resetting slide index
      setCurrentProject(prev => {
        if (!prev) return prev;
        const updatedSlides = prev.course.slides.map(slide => {
          if (slide.id === slideId) {
            return {
              ...slide,
              annotations: (slide.annotations || []).filter(a => a.id !== annotationId)
            };
          }
          return slide;
        });
        return {
          ...prev,
          course: {
            ...prev.course,
            slides: updatedSlides
          }
        };
      });
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const exportScorm = useCallback(async (options = {}) => {
    if (!currentProject) return;
    try {
      // The export hook owns progress. Global loading unmounts the Editor's
      // dialog and resets its local options while this request is pending.
      const body = {};
      if (typeof options.singlePage === 'boolean') body.singlePage = options.singlePage;
      if (typeof options.enableVlibras === 'boolean') body.enableVlibras = options.enableVlibras;
      const response = await axios.post(`${API_URL}/course/${currentProject.id}/export-scorm`, body);
      return response.data;
    } catch (err) {
      setError(err.message);
      throw err;
    }
  }, [currentProject]);

  const currentSlide = currentProject?.course?.slides?.[currentSlideIndex] || null;
  const selectedElement = currentSlide?.elements?.find(e => e.id === selectedElementId) || null;

  const value = {
    projects,
    currentProject,
    currentSlideIndex,
    currentSlide,
    selectedElementId,
    selectedElement,
    loading,
    error,
    setCurrentSlideIndex,
    setSelectedElementId,
    setCurrentProject,
    fetchProjects,
    fetchProject,
    createProject,
    updateProject,
    deleteProject,
    uploadPPT,
    checkJobStatus,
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
    addAnnotation,
    updateAnnotation,
    deleteAnnotation,
    exportScorm,
    clearError: () => setError(null)
  };

  return (
    <ProjectContext.Provider value={value}>
      {children}
    </ProjectContext.Provider>
  );
};
