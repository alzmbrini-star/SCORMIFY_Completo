import { useState, useRef, useCallback, useEffect } from 'react';
import axios from 'axios';
import { toast } from 'sonner';
import { getApiUrl } from '../../../utils/apiUrl';
import { generateVideoClientSide } from '../../../utils/clientVideoExport';

export function useEditorExport({ currentProject, exportScorm, fetchProject }) {
  const [showExportDialog, setShowExportDialog] = useState(false);
  const [exportLoading, setExportLoading] = useState(false);
  const [downloadUrl, setDownloadUrl] = useState(null);
  const [downloadFilename, setDownloadFilename] = useState('export');
  const [videoExportJobId, setVideoExportJobId] = useState(null);
  const [videoExportProgress, setVideoExportProgress] = useState(0);
  const [videoExportMessage, setVideoExportMessage] = useState('');
  const pollTimerRef = useRef(null);
  const htmlFlight = useRef(false);
  const [htmlRecovery,setHtmlRecovery]=useState(null);

  const API_URL = getApiUrl();

  const notifyExportReady = (format, modeLabel, payload = {}) => {
    const warnings = Array.isArray(payload.warnings) ? payload.warnings : [];
    const missing = warnings
      .filter((warning) => warning?.code === 'missing_whiteboards_omitted')
      .flatMap((warning) => warning.files || []);
    if (missing.length) {
      toast.warning(
        `${format} (${modeLabel}) pronto, mas ${missing.length} Whiteboard antigo foi omitido. Gere novamente no Editor: ${missing.join(', ')}`,
        { duration: 12000 },
      );
      return;
    }
    toast.success(`${format} (${modeLabel}) pronto!`);
  };

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  /**
   * Poll a job until it completes or fails. Returns the final result object.
   * Used by SCORM/HTML async-export endpoints which now return `{jobId}`
   * immediately and do the heavy work in the background. Polling keeps the
   * gateway/proxy timeout (~100s) from killing the user's request.
   */
  const pollJobUntilDone = useCallback(async (jobId, { intervalMs = 2000, timeoutMs = 1200000, onProgress, statusPath } = {}) => {
    const start = Date.now();
    return new Promise((resolve, reject) => {
      const tick = async () => {
        if (Date.now() - start > timeoutMs) {
          reject(new Error('Timeout aguardando exportacao'));
          return;
        }
        try {
          const r = await axios.get(`${API_URL}${statusPath||'/api/job/'+jobId}`);
          const data = r.data || {};
          if (typeof onProgress === 'function') onProgress(data);
          if (data.status === 'completed' || data.status === 'done') {
            resolve(data);
            return;
          }
          if (['failed','error','interrupted'].includes(data.status)) {
            reject(new Error(data.message || 'Falha na exportacao'));
            return;
          }
          // Still processing — schedule another poll.
          setTimeout(tick, intervalMs);
        } catch (e) {
          // Tolerate transient errors (proxy 502, network blips) for a few rounds.
          setTimeout(tick, intervalMs);
        }
      };
      tick();
    });
  }, [API_URL]);

  const loadHtmlRecovery = useCallback(async () => {
    if(!currentProject?.id)return;
    try {
      const r=await axios.get(`${API_URL}/api/course/${currentProject.id}/export-html/jobs/latest`);
      setHtmlRecovery(r.data||null);
    } catch (_) { /* Existing export controls remain usable if history is unavailable. */ }
  },[API_URL,currentProject?.id]);
  useEffect(()=>{setHtmlRecovery(null);},[currentProject?.id]);
  useEffect(()=>{if(showExportDialog)loadHtmlRecovery();},[showExportDialog,loadHtmlRecovery]);

  const handleExport = async (options = {}) => {
    let jobId='';
    try {
      setExportLoading(true);
      setVideoExportProgress(0);
      setVideoExportMessage('Iniciando exportacao SCORM...');
      const singlePage = typeof options.singlePage==='boolean'?options.singlePage:!!currentProject?.singlePageMode;
      const startResp = await exportScorm({ singlePage, ...(typeof options.enableVlibras==='boolean'?{enableVlibras:options.enableVlibras}:{}) });
      // Backwards compat: legacy synchronous response with downloadUrl
      if (startResp?.downloadUrl && !startResp.jobId) {
        setDownloadUrl(`${API_URL}${startResp.downloadUrl}`);
        const modeLabel = startResp?.mode === 'single_page' ? 'Página Única' : 'Tradicional';
        notifyExportReady('SCORM', modeLabel, startResp);
        return;
      }
      // New async-job pattern
      if (!startResp?.jobId) throw new Error('Resposta inesperada do servidor');
      jobId=startResp.jobId;
      const finalJob = await pollJobUntilDone(startResp.jobId, {
        onProgress: (j) => {
          if (j.progress != null) setVideoExportProgress(j.progress);
          if (j.message) setVideoExportMessage(`${j.message} · Tarefa ${jobId}`);
        },
      });
      const result = finalJob.result || {};
      if (!result.downloadUrl) throw new Error('Download URL ausente na resposta');
      setDownloadUrl(`${API_URL}${result.downloadUrl}`);
      const modeLabel = result?.mode === 'single_page' ? 'Página Única' : 'Tradicional';
      notifyExportReady('SCORM', modeLabel, result);
    } catch (err) {
      console.error('SCORM export error:', err);
      setVideoExportMessage(`Falha na exportação: ${err.message||'Erro desconhecido'}${jobId?' · Tarefa '+jobId:''}. O curso não foi alterado.`);
      toast.error('Falha na exportacao: ' + (err.message || 'Erro desconhecido'));
    } finally {
      setExportLoading(false);
    }
  };

  const handleExportHTML = async (options = {}) => {
    if(htmlFlight.current)return;
    htmlFlight.current=true;
    let jobId='';
    try {
      setExportLoading(true);
      setVideoExportProgress(0);
      setVideoExportMessage('Iniciando exportacao HTML...');
      const singlePage = typeof options.singlePage==='boolean'?options.singlePage:!!currentProject?.singlePageMode;
      const response = await axios.post(
        `${API_URL}/api/course/${currentProject.id}/export-html`,
        { singlePage, ...(typeof options.enableVlibras==='boolean'?{enableVlibras:options.enableVlibras}:{}) },
      );
      const startResp = response.data || {};
      // Backwards compat
      if (startResp.downloadUrl && !startResp.jobId) {
        setDownloadUrl(`${API_URL}${startResp.downloadUrl}`);
        const modeLabel = startResp?.mode === 'single_page' ? 'Página Única' : 'Tradicional';
        notifyExportReady('HTML', modeLabel, startResp);
        return;
      }
      if (!startResp.jobId) throw new Error('Resposta inesperada do servidor');
      jobId=startResp.jobId;
      const finalJob = await pollJobUntilDone(startResp.jobId, {
        statusPath:`/api/course/${currentProject.id}/export-html/jobs/${jobId}`,
        onProgress: (j) => {
          if (j.progress != null) setVideoExportProgress(j.progress);
          if (j.message) setVideoExportMessage(`${j.message} · Tarefa ${jobId}`);
        },
      });
      const result = finalJob.result || {};
      if (!result.downloadUrl) throw new Error('Download URL ausente na resposta');
      setDownloadUrl(`${API_URL}${result.downloadUrl}`);
      const modeLabel = result?.mode === 'single_page' ? 'Página Única' : 'Tradicional';
      notifyExportReady('HTML', modeLabel, result);
    } catch (err) {
      console.error('HTML export error:', err);
      setVideoExportMessage(`Falha na exportação: ${err.response?.data?.detail||err.message||'Erro desconhecido'}${jobId?' · Tarefa '+jobId:''}. O curso não foi alterado.`);
      toast.error('Falha na exportacao: ' + (err.response?.data?.detail || err.message));
    } finally {
      htmlFlight.current=false;
      setExportLoading(false);
      loadHtmlRecovery();
    }
  };

  const recoverHtmlExport = async () => {
    if(htmlFlight.current||!htmlRecovery?.id)return;
    htmlFlight.current=true;
    const jobId=htmlRecovery.id;
    setExportLoading(true);setDownloadUrl(null);setVideoExportJobId(null);
    setVideoExportMessage(`Consultando HTML · Tarefa ${jobId}`);
    try {
      const path=`/api/course/${currentProject.id}/export-html/jobs/${jobId}`;
      const r=htmlRecovery.recoverable
        ? await axios.post(`${API_URL}${path}/recover`,{confirm:true,useCurrentSavedVersion:true})
        : await axios.get(`${API_URL}${path}`);
      let job=r.data;
      if(job.status!=='completed') job=await pollJobUntilDone(jobId,{
        statusPath:path,onProgress:j=>{setVideoExportProgress(j.progress||0);setVideoExportMessage(`${j.message||'Preparando HTML'} · Tarefa ${jobId}`);}
      });
      if(!job.result?.downloadUrl)throw new Error('Arquivo HTML ainda indisponível.');
      setDownloadUrl(`${API_URL}${job.result.downloadUrl}`);
      notifyExportReady('HTML',job.result.mode==='single_page'?'Página Única':'Slides',job.result);
    } catch(err) {
      setVideoExportMessage(`Falha na recuperação: ${err.response?.data?.detail||err.message} · Tarefa ${jobId}. O curso não foi alterado.`);
      toast.error('Não foi possível recuperar o HTML. Confira a mensagem da tarefa.');
    } finally {htmlFlight.current=false;setExportLoading(false);loadHtmlRecovery();}
  };

  const handleExportVideo = async () => {
    try {
      setExportLoading(true);
      setVideoExportProgress(0);
      setVideoExportMessage('Preparando exportacao de video...');
      setVideoExportJobId('client-side');

      const { blob, filename } = await generateVideoClientSide({
        apiUrl: API_URL,
        projectId: currentProject.id,
        defaultDuration: 5.0,
        onProgress: (progress, message) => {
          setVideoExportProgress(progress);
          setVideoExportMessage(message);
        },
      });

      const blobUrl = URL.createObjectURL(blob);
      setDownloadUrl(blobUrl);
      setDownloadFilename(filename);
      setVideoExportJobId(null);
      setExportLoading(false);
      const ext = filename.split('.').pop()?.toUpperCase() || 'Video';
      toast.success(`Video ${ext} exportado com sucesso!`);

      // Auto-trigger download
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);

    } catch (err) {
      console.error('Video export error:', err);
      toast.error('Falha na exportacao: ' + (err.message || 'Erro desconhecido'));
      setVideoExportJobId(null);
      setExportLoading(false);
    }
  };

  const resetExportDialog = () => {
    stopPolling();
    if (downloadUrl && downloadUrl.startsWith('blob:')) {
      URL.revokeObjectURL(downloadUrl);
    }
    setDownloadUrl(null);
    setDownloadFilename('export');
    setVideoExportJobId(null);
    setVideoExportProgress(0);
    setVideoExportMessage('');
  };

  return {
    showExportDialog, setShowExportDialog,
    exportLoading, downloadUrl, downloadFilename,
    videoExportJobId, videoExportProgress, videoExportMessage,
    handleExport, handleExportHTML, handleExportVideo,
    htmlRecovery,recoverHtmlExport,
    resetExportDialog,
  };
}
