import React, { useState } from 'react';
import {
  Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter,
} from '../../../components/ui/dialog';
import { Button } from '../../../components/ui/button';
import { Input } from '../../../components/ui/input';
import { ScrollArea } from '../../../components/ui/scroll-area';
import {
  Loader2, Plus, RefreshCw, Video, Trash2, Clock, Film, FileText, Play, Check, X,
} from 'lucide-react';
import { formatDuration, formatDateTime, getStatusBadge } from '../utils';
import MusicLibraryAudio from '../../../components/MusicLibraryAudio';

export function VideoLibraryDialog({
  open, onOpenChange,
  videoLibraryItems, videoLibraryLoading, refreshingVideoId,
  loadVideoLibrary, refreshVideoStatus,
  recoverLibraryVideo, existingHeygenLink, canRecoverAvatar,
  handleAddLibraryVideoToSlide, handleDeleteLibraryVideo,
  handleUseLibraryAudio,
}) {
  const [provider, setProvider] = useState('all');
  const [search, setSearch] = useState('');
  const [mediaType,setMediaType]=useState('all');
  const filtered = videoLibraryItems.filter(v => (mediaType==='all'||(v.media_type||'video')===mediaType) && (provider === 'all' || v.provider === provider) && `${v.title || ''} ${v.script || ''} ${v.project_title || ''}`.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-4xl max-h-[85vh] overflow-hidden flex flex-col">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Film className="w-5 h-5 text-cyan-500" />
            Biblioteca de Vídeos e Áudios
          </DialogTitle>
          <DialogDescription>Vídeos dos projetos permitidos e suas músicas ElevenLabs. Ouça, baixe e reutilize mídias prontas sem nova geração. Inserir áudio abre a escolha de destino, sem substituir conteúdos automaticamente.</DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap gap-2">
          <Input aria-label="Buscar vídeos" value={search} onChange={e => setSearch(e.target.value)} placeholder="Buscar título, roteiro ou projeto…" className="flex-1 min-w-[180px]" />
          <select aria-label="Tipo de mídia" value={mediaType} onChange={e=>setMediaType(e.target.value)} className="rounded border bg-background p-2"><option value="all">Vídeos e áudios</option><option value="video">Vídeos</option><option value="audio">Áudios</option></select>
          <select aria-label="Provedor de vídeo" value={provider} onChange={e => setProvider(e.target.value)} className="rounded border bg-background p-2"><option value="all">Todos os provedores</option>{['educational_film','heygen','runway','kling','heygem','eleven_music'].map(p => <option key={p} value={p}>{({educational_film:'Filme educativo',heygen:'HeyGen',runway:'Runway',kling:'Kling',heygem:'HeyGem',eleven_music:'ElevenLabs · Música'})[p]}</option>)}</select>
        </div>

        <div className="flex-1 overflow-hidden">
          {videoLibraryLoading ? (
            <div className="flex items-center justify-center h-64">
              <Loader2 className="w-8 h-8 animate-spin text-cyan-500" />
            </div>
          ) : filtered.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-64 text-center">
              <Film className="w-16 h-16 text-muted-foreground/30 mb-4" />
              <h3 className="text-lg font-medium text-muted-foreground">Nenhuma mídia encontrada</h3>
              <p className="text-sm text-muted-foreground mt-1">Revise os filtros ou crie uma música em Músicas IA, ou um vídeo em Adicionar Vídeo.</p>
            </div>
          ) : (
            <ScrollArea className="h-[calc(85vh-200px)]">
              <div className="space-y-3 p-1 pr-4">
                {filtered.map((video) => {
                  const canRecover = canRecoverAvatar && video.can_preserve;
                  const relink = canRecover && existingHeygenLink(video);
                  return (
                  <div key={video.library_id || video.video_id}
                    className={`group border rounded-lg overflow-hidden transition-all hover:border-cyan-500/50 hover:shadow-md ${video.status !== 'completed' ? 'opacity-80' : video.provider === 'heygen' ? '' : 'cursor-pointer'}`}
                    onClick={() => video.provider !== 'heygen' && video.media_type!=='audio' && video.status === 'completed' && handleAddLibraryVideoToSlide(video)}>
                    <div className="flex gap-4 p-4">
                      <div className="flex-shrink-0 w-32 h-20 bg-muted rounded overflow-hidden relative">
                        {video.thumbnail_url ? (
                          <img src={video.thumbnail_url} alt={video.title} className="w-full h-full object-cover" />
                        ) : (
                          <div className="w-full h-full flex items-center justify-center">{video.media_type==='audio'?<span role="img" aria-label="Áudio" className="text-3xl">🎵</span>:<Video className="w-8 h-8 text-muted-foreground/30" />}</div>
                        )}
                        {video.duration && (
                          <div className="absolute bottom-1 right-1 px-1.5 py-0.5 bg-black/70 rounded text-[10px] text-white font-mono">{formatDuration(video.duration)}</div>
                        )}
                      </div>
                      <div className="flex-1 min-w-0">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <h4 className="font-medium truncate">{video.title || 'Sem título'}</h4>
                            <p className="text-xs text-cyan-400">{({educational_film:'Filme educativo',heygen:'HeyGen',runway:'Runway',kling:'Kling',heygem:'HeyGem',eleven_music:'ElevenLabs · Áudio'})[video.provider] || 'HeyGen'}{video.narrated && ' · Narração PT-BR'}{video.music && ' · Trilha sonora'}{video.project_title && ` · ${video.project_title}`}</p>
                            <div className="flex items-center gap-2 mt-1">
                              {getStatusBadge(video.status)}
                              <span className="text-xs text-muted-foreground flex items-center gap-1"><Clock className="w-3 h-3" />{formatDateTime(video.created_at)}</span>
                            </div>
                          </div>
                          <div className="flex flex-wrap justify-end items-center gap-1">
                            {(relink || canRecover && !video.preserved) && (
                              <Button variant="outline" size="sm" className="h-8 px-2"
                                onClick={(e) => { e.stopPropagation(); recoverLibraryVideo(video, Boolean(relink)); }}
                                disabled={Boolean(refreshingVideoId)}>
                                {refreshingVideoId === video.library_id && <Loader2 className="w-4 h-4 mr-1 animate-spin" />}
                                {relink ? 'Recuperar vídeo deste slide' : 'Salvar cópia do original'}
                              </Button>
                            )}
                            {video.can_refresh && (
                              <Button variant="ghost" size="sm" className="h-8 px-2"
                                onClick={(e) => { e.stopPropagation(); refreshVideoStatus(video); }}
                                disabled={refreshingVideoId === video.library_id} data-testid={`refresh-video-${video.video_id}`}>
                                {refreshingVideoId === video.library_id ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
                                <span className="ml-1 text-xs">Atualizar</span>
                              </Button>
                            )}
                            {video.media_type!=='audio' && video.status === 'completed' && (
                              <Button variant="ghost" size="sm" className="h-8 px-2 text-cyan-600 hover:text-cyan-700 hover:bg-cyan-50"
                                disabled={Boolean(refreshingVideoId)} onClick={(e) => { e.stopPropagation(); handleAddLibraryVideoToSlide(video); }} data-testid={`add-video-${video.video_id}`}>
                                <Plus className="w-4 h-4" /><span className="ml-1 text-xs">Adicionar</span>
                              </Button>
                            )}
                            {video.can_delete && <Button variant="ghost" size="sm" className="h-8 px-2 text-red-500 hover:text-red-600 hover:bg-red-50"
                              onClick={(e) => { e.stopPropagation(); handleDeleteLibraryVideo(video); }} data-testid={`delete-video-${video.video_id}`}>
                              <Trash2 className="w-4 h-4" /><span className="ml-1 text-xs">Excluir</span>
                            </Button>}
                          </div>
                        </div>
                        {video.script && (
                          <div className="mt-2 p-2 bg-muted/50 rounded text-xs text-muted-foreground max-h-16 overflow-hidden relative">
                            <div className="flex items-start gap-1.5"><FileText className="w-3 h-3 flex-shrink-0 mt-0.5" /><p className="line-clamp-2">{video.script}</p></div>
                            <div className="absolute bottom-0 left-0 right-0 h-4 bg-gradient-to-t from-muted/50 to-transparent" />
                          </div>
                        )}
                        {video.error && <p role="status" className="mt-2 text-xs text-amber-400">{video.error}</p>}
                        {video.preserved && <p className="text-xs text-emerald-400 mt-1">Cópia persistente salva</p>}
                      </div>
                    </div>
                    {video.media_type==='audio'&&video.status==='completed'&&<MusicLibraryAudio item={video} onUseAudio={handleUseLibraryAudio}/>}
                    {video.media_type!=='audio' && video.status === 'completed' && video.video_url && (
                      <div className="hidden group-hover:block border-t bg-black" onClick={(e) => e.stopPropagation()}>
                        <video src={video.video_url} controls className="w-full max-h-48" preload="none" />
                      </div>
                    )}
                  </div>
                ); })}
              </div>
            </ScrollArea>
          )}
        </div>

        <DialogFooter className="gap-2 mt-4">
          <Button variant="outline" onClick={loadVideoLibrary} disabled={videoLibraryLoading}>
            {videoLibraryLoading ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <RefreshCw className="w-4 h-4 mr-2" />}
            Atualizar Lista
          </Button>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Fechar</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
