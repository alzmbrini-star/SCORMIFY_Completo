import React, { useEffect, useState } from 'react';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from '../../../components/ui/dialog';
import { Button } from '../../../components/ui/button';
import { Switch } from '../../../components/ui/switch';
import { Download, Film } from 'lucide-react';

export function ExportDialog({
  open, onOpenChange, resetExportDialog,
  downloadUrl, downloadFilename, exportLoading,
  videoExportJobId, videoExportProgress, videoExportMessage,
  handleExport, handleExportHTML, handleExportVideo,
  htmlRecovery,recoverHtmlExport,
  currentProject,
}) {
  const [singlePage,setSinglePage]=useState(!!currentProject?.singlePageMode);
  const [includeVlibras,setIncludeVlibras]=useState(currentProject?.enableVlibras!==false);
  const guided=!!currentProject?.course?.metadata?.guidedPath;
  useEffect(()=>{
    if(open){setSinglePage(!!currentProject?.singlePageMode);setIncludeVlibras(currentProject?.enableVlibras!==false);}
  },[open,currentProject?.id,currentProject?.singlePageMode,currentProject?.enableVlibras]);
  const options={singlePage:singlePage&&!guided,enableVlibras:includeVlibras};
  const failed=videoExportMessage?.startsWith('Falha');
  const [progressClock,setProgressClock]=useState({started:0,stage:0,now:0});
  const documentBusy=open&&exportLoading&&!videoExportJobId&&!downloadUrl;
  useEffect(()=>{
    if(!documentBusy){setProgressClock({started:0,stage:0,now:0});return;}
    const started=Date.now();
    setProgressClock({started,stage:started,now:started});
    const timer=setInterval(()=>setProgressClock(clock=>({...clock,now:Date.now()})),1000);
    return ()=>clearInterval(timer);
  },[documentBusy]);
  useEffect(()=>{
    if(documentBusy)setProgressClock(clock=>({...clock,stage:Date.now(),now:Date.now()}));
  },[documentBusy,videoExportMessage]);
  const duration=(from)=>{
    const seconds=Math.max(0,Math.floor((progressClock.now-from)/1000));
    return `${Math.floor(seconds/60)}min ${String(seconds%60).padStart(2,'0')}s`;
  };
  return (
    <Dialog open={open} onOpenChange={(o) => {
      onOpenChange(o);
      if (!o) resetExportDialog();
    }}>
      <DialogContent className="max-w-md max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Exportar Curso</DialogTitle>
          <DialogDescription>Escolha o formato de exportação do seu curso.</DialogDescription>
        </DialogHeader>
        <div className="py-4 space-y-4">
          {downloadUrl ? (
            <div className="text-center">
              <div className="w-16 h-16 rounded-full bg-green-500/20 flex items-center justify-center mx-auto mb-4">
                <Download className="w-8 h-8 text-green-500" />
              </div>
              <p className="mb-4">Seu arquivo está pronto!</p>
              <Button
                asChild
                className="w-full"
              >
                <a
                  data-testid="download-export-btn"
                  href={downloadUrl}
                  download={downloadUrl.startsWith('blob:') ? downloadFilename || 'video.webm' : undefined}
                >Baixar Arquivo</a>
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex items-center justify-between p-3 border rounded-lg bg-muted/30">
                <div className="flex items-center gap-2">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M7 11v8a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-8"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/><path d="M14 11h3a1 1 0 0 1 1 1v1a2 2 0 0 1-2 2h-2"/><path d="M14 15v5a1 1 0 0 1-1 1h-2a1 1 0 0 1-1-1v-5"/></svg>
                  <div>
                    <span className="text-sm font-medium">Plugin LIBRAS (VLibras)</span>
                    <p className="text-[10px] text-muted-foreground">Avatar de acessibilidade em Língua de Sinais</p>
                  </div>
                </div>
                <Switch
                  data-testid="vlibras-toggle"
                  aria-label="Incluir VLibras nesta exportação"
                  checked={includeVlibras}
                  disabled={exportLoading}
                  onCheckedChange={setIncludeVlibras}
                />
              </div>

              <div className="flex items-center justify-between p-3 border rounded-lg bg-muted/30" data-testid="single-page-toggle-row">
                <div className="flex items-center gap-2">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>
                  <div>
                    <span className="text-sm font-medium">Página Única (scroll vertical)</span>
                    <p className="text-[10px] text-muted-foreground">{currentProject?.course?.metadata?.guidedPath ? 'Percurso guiado usa slides para preservar etapas e regras de conclusão; página única não se aplica.' : 'Conteúdo em rolagem com seta gated por interações. Aplica a SCORM e HTML.'}</p>
                  </div>
                </div>
                <Switch
                  data-testid="single-page-toggle"
                  aria-label="Página Única nesta exportação"
                  checked={!guided&&singlePage}
                  disabled={guided||exportLoading}
                  onCheckedChange={setSinglePage}
                />
              </div>

              <p className="text-xs text-muted-foreground">Estas opções valem apenas para este arquivo; não alteram o curso salvo. Formato: <strong>{options.singlePage?'Página Única':'Slides'}</strong>.</p>
              {htmlRecovery&&!exportLoading&&<section className="rounded border p-3 space-y-2" aria-label="Recuperação da exportação HTML">
                <p className="text-sm break-words">Última tarefa HTML: {htmlRecovery.id}</p>
                <p className="text-xs">{htmlRecovery.message}</p>
                <p className="text-xs">Reutiliza as mídias salvas, sem gerar imagens, perguntas ou alterar o curso. Tarefas antigas usam a versão salva atual em Slides, sem VLibras; tarefas novas mantêm as opções originais. Se o curso foi editado, uma nova exportação será necessária.</p>
                <Button variant="outline" size="sm" onClick={recoverHtmlExport}>
                  {htmlRecovery.status==='completed'?'Abrir HTML já pronto':htmlRecovery.recoverable?'Recuperar HTML — sem gerar mídias':'Acompanhar tarefa HTML existente'}
                </Button>
              </section>}
              {exportLoading&&!videoExportJobId&&<div role="status" className="rounded border p-3 space-y-2" data-testid="document-export-progress">
                <p className="text-sm break-words">{videoExportMessage||'Preparando exportação…'}</p>
                <progress className="w-full" max="100" value={Math.max(0,Math.min(100,videoExportProgress||0))} aria-label="Progresso da exportação"/>
                <p className="text-xs" data-testid="document-export-timing">Andamento estimado: {Math.round(Math.max(0,Math.min(100,videoExportProgress||0)))}% · Tempo nesta tela: {progressClock.started?duration(progressClock.started):'0min 00s'}</p>
                <p className="text-xs text-muted-foreground">Etapa atual há {progressClock.stage?duration(progressClock.stage):'0min 00s'}. A primeira preparação das imagens pode demorar; cópias prontas são reaproveitadas conforme o perfil do curso. O percentual não é uma previsão de tempo restante.</p>
                <p className="text-xs text-muted-foreground">Aguarde a tarefa atual; não é necessário clicar novamente.</p>
              </div>}
              {!exportLoading&&failed&&<p role="alert" className="rounded border border-red-500 p-3 text-sm break-words">{videoExportMessage}</p>}

              <div className="p-4 border rounded-lg hover:border-primary/50 transition-colors">
                <div className="flex items-start gap-3">
                  <div className="w-10 h-10 rounded-lg bg-purple-500/20 flex items-center justify-center shrink-0">
                    <span className="text-xl">📦</span>
                  </div>
                  <div className="flex-1">
                    <h4 className="font-medium mb-1">SCORM 1.2</h4>
                    <p className="text-sm text-muted-foreground mb-3">Pacote compatível com LMS (Moodle, Blackboard, etc.)</p>
                    <Button onClick={()=>handleExport(options)} disabled={exportLoading} className="w-full gap-2" size="sm" data-testid="generate-scorm-btn">
                      <Download className="w-4 h-4" /> Gerar SCORM
                    </Button>
                  </div>
                </div>
              </div>

              <div className="p-4 border rounded-lg hover:border-primary/50 transition-colors">
                <div className="flex items-start gap-3">
                  <div className="w-10 h-10 rounded-lg bg-cyan-500/20 flex items-center justify-center shrink-0">
                    <span className="text-xl">🌐</span>
                  </div>
                  <div className="flex-1">
                    <h4 className="font-medium mb-1">HTML Standalone</h4>
                    <p className="text-sm text-muted-foreground mb-3">Arquivo único para visualizar em qualquer navegador</p>
                    <Button onClick={()=>handleExportHTML(options)} disabled={exportLoading} variant="outline" className="w-full gap-2" size="sm" data-testid="generate-html-btn">
                      <Download className="w-4 h-4" /> Gerar HTML
                    </Button>
                  </div>
                </div>
              </div>

              <div className="p-4 border rounded-lg hover:border-primary/50 transition-colors">
                <div className="flex items-start gap-3">
                  <div className="w-10 h-10 rounded-lg bg-red-500/20 flex items-center justify-center shrink-0">
                    <Film className="w-5 h-5 text-red-400" />
                  </div>
                  <div className="flex-1">
                    <h4 className="font-medium mb-1">Vídeo</h4>
                    <p className="text-sm text-muted-foreground mb-3">Exportar como vídeo com narrações e vídeos HeyGen/YouTube</p>
                    {videoExportJobId ? (
                      <div data-testid="video-export-progress">
                        <div className="w-full bg-muted rounded-full h-2 mb-2">
                          <div className="bg-red-500 h-2 rounded-full transition-all duration-500" style={{ width: `${videoExportProgress}%` }} />
                        </div>
                        <p className="text-xs text-muted-foreground">{videoExportMessage}</p>
                      </div>
                    ) : (
                      <div>
                        <Button onClick={() => handleExportVideo()} disabled={exportLoading} variant="outline" className="w-full gap-2 border-red-500/30 text-red-400 hover:bg-red-500/10" size="sm" data-testid="generate-video-btn">
                          <Film className="w-4 h-4" /> Gerar Video
                        </Button>
                        <p className="text-[10px] text-muted-foreground mt-1.5 text-center">MP4 ou WebM — gerado no navegador</p>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
