import React, { useState } from 'react';
import { Input } from '../../../components/ui/input';
import { Button } from '../../../components/ui/button';
import { Maximize2, Sparkles, Scissors, RotateCcw } from 'lucide-react';
import { AnimPreviewButton } from '../../../components/AnimPreviewButton';
import RemoveBackgroundDialog from '../dialogs/RemoveBackgroundDialog';
import TextShadowControls from '../../../components/editor/TextShadowControls';
import InteractiveTextColorControls from '../../../components/editor/InteractiveTextColorControls';
import EditorialTextColorControls from '../../../components/editor/EditorialTextColorControls';
import VideoQuizDialog from '../../../components/editor/VideoQuizDialog';
import { videoQuizSnapshot } from '../../../utils/videoQuizDraft';
import ScenarioImagePicker from '../../../components/scenario/ScenarioImagePicker';
import AssessmentImageDialog from '../../../components/assessment/AssessmentImageDialog';
import HtmlSourceEditor from '../../../components/editor/HtmlSourceEditor';
import ImageShadowControls from '../../../components/editor/ImageShadowControls';
import TimelineEffects from '../../../components/editor/TimelineEffects';
import DurationControl from '../../../components/editor/DurationControl';
import AssessmentBankImages from '../../../components/assessment/AssessmentBankImages';
import { needsHtmlEditor } from '../../../utils/richTextSafety';

export function ElementProperties({ element, onUpdate, onEditText, slideWidth = 960, slideHeight = 540, slideDuration = 10, projectId }) {
  const style = element.style || {};
  const [bgRemovalTarget, setBgRemovalTarget] = useState(null);
  const [videoQuizOpen, setVideoQuizOpen] = useState(false);
  const [scenarioImageNode, setScenarioImageNode] = useState(null);
  const [scenarioImageTarget, setScenarioImageTarget] = useState(null);

  const handleStyleChange = (key, value) => {
    const newStyle = { ...style, [key]: value };
    onUpdate({ style: newStyle });
  };

  // Safe numeric input handler. The previous implementation piped
  // `parseFloat('')` straight into onUpdate, which writes NaN into the
  // element and visually "deletes" it (NaN x/y/width/height = nothing
  // renders). We now:
  //   - Ignore empty strings (keeps last valid value, lets the user type
  //     a replacement without losing the element).
  //   - Drop NaN / non-finite results.
  //   - Enforce a minimum of 10px on width/height so the element stays
  //     visible/selectable even at the smallest size.
  const handleNumericChange = (key, rawValue) => {
    if (rawValue === '' || rawValue == null) return; // user mid-edit
    const v = parseFloat(rawValue);
    if (!Number.isFinite(v)) return;
    let safe = v;
    if (key === 'width' || key === 'height') {
      safe = Math.max(10, v);
    }
    onUpdate({ [key]: safe });
  };

  // Recovery affordance: if an element ended up with NaN/zero/off-canvas
  // coords (e.g. a previous bug or accidental clear), one click puts it
  // back in a reasonable centered spot. Picks ~half the slide so big
  // assets (whiteboards) still fit and small ones remain manageable.
  const handleResetTransform = () => {
    const w = Math.round(slideWidth * 0.5);
    const h = Math.round(slideHeight * 0.5);
    onUpdate({
      x: Math.round((slideWidth - w) / 2),
      y: Math.round((slideHeight - h) / 2),
      width: w,
      height: h,
    });
  };

  return (
    <div className="p-4 space-y-4">
      {element.assessmentConfig && <AssessmentBankImages key={element.id} element={element} projectId={projectId} onUpdate={onUpdate} />}
      {(element.type==='quiz'||element.assessmentConfig) && <label className="panel-section flex items-start gap-2 text-sm"><input type="checkbox" aria-label="Avaliação adaptativa" checked={(element.type==='quiz'?element.quizConfig:element.assessmentConfig)?.adaptiveMode===true} onChange={e=>{const key=element.type==='quiz'?'quizConfig':'assessmentConfig';onUpdate({[key]:{...element[key],adaptiveMode:e.target.checked}});}}/><span>Avaliação adaptativa: dificuldade e reforço conforme as respostas. Desativada por padrão; não altera as perguntas. Requer níveis variados no banco para variar a dificuldade.</span></label>}
      <div className="panel-section">
        <h4 className="text-sm font-medium mb-3">Position & Size</h4>
        <div className="grid grid-cols-2 gap-2">
          <div>
            <label className="text-xs text-muted-foreground">X</label>
            <Input
              type="number"
              value={Number.isFinite(element.x) ? Math.round(element.x) : 0}
              onChange={(e) => handleNumericChange('x', e.target.value)}
              className="h-8"
              data-testid="prop-input-x"
            />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">Y</label>
            <Input
              type="number"
              value={Number.isFinite(element.y) ? Math.round(element.y) : 0}
              onChange={(e) => handleNumericChange('y', e.target.value)}
              className="h-8"
              data-testid="prop-input-y"
            />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">Width</label>
            <Input
              type="number"
              min={10}
              value={Number.isFinite(element.width) && element.width > 0 ? Math.round(element.width) : 0}
              onChange={(e) => handleNumericChange('width', e.target.value)}
              className="h-8"
              data-testid="prop-input-width"
            />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">Height</label>
            <Input
              type="number"
              min={10}
              value={Number.isFinite(element.height) && element.height > 0 ? Math.round(element.height) : 0}
              onChange={(e) => handleNumericChange('height', e.target.value)}
              className="h-8"
              data-testid="prop-input-height"
            />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2 mt-3">
          <Button
            variant="outline"
            size="sm"
            onClick={() => onUpdate({ x: 0, y: 0, width: slideWidth, height: slideHeight, objectFit: 'cover' })}
            className="gap-2"
            data-testid="element-fullscreen-btn"
          >
            <Maximize2 className="w-4 h-4" />
            Fullscreen
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={handleResetTransform}
            className="gap-2"
            title="Centraliza no slide com tamanho seguro — útil para recuperar elementos que sumiram após valores inválidos."
            data-testid="element-reset-transform-btn"
          >
            <RotateCcw className="w-4 h-4" />
            Resetar
          </Button>
        </div>
      </div>

      {(element.type === 'video' || videoQuizSnapshot(element)) && <div className="panel-section">
        <h4 className="text-sm font-medium mb-2">Vídeo interativo</h4>
        <Button className="w-full" onClick={() => setVideoQuizOpen(true)}>Perguntas durante o vídeo</Button>
        <p className="text-xs text-muted-foreground mt-2">Pausas, respostas e explicação no painel de perguntas.</p>
        <VideoQuizDialog open={videoQuizOpen} onOpenChange={setVideoQuizOpen} element={element} onApply={onUpdate} projectId={projectId} />
      </div>}

      {element.type === 'image' && (
        <div className="panel-section">
          <ImageShadowControls element={element} onUpdate={onUpdate} />
          <label>Imagem</label>
          <Button
            variant="outline"
            size="sm"
            onClick={() => setBgRemovalTarget({id: element.id, source: element.src || element.content || ''})}
            className="w-full border-slate-700 text-slate-200 hover:bg-slate-800 gap-2"
            data-testid="image-remove-bg-btn"
          >
            <Scissors className="w-4 h-4 text-emerald-400" />
            Remover Fundo
          </Button>
          <RemoveBackgroundDialog
            open={bgRemovalTarget?.id === element.id && bgRemovalTarget.source === (element.src || element.content || '')}
            imageUrl={element.src || element.content || ''}
            projectId={projectId}
            onApply={(newUrl) => onUpdate({ src: newUrl, content: newUrl })}
            onClose={() => setBgRemovalTarget(null)}
          />
        </div>
      )}

      {/* Text shadow for RichText (html) elements — AI/PPT-imported slides
          use type==='html' heavily, so the per-element control must be
          available for them too. Renders `text-shadow` inside the iframe. */}
      {element.type === 'html' && (
        <>
          {onEditText && !needsHtmlEditor(element) && (
            <Button type="button" variant="outline" size="sm" className="w-full"
              onClick={() => onEditText(element)} data-testid="edit-html-rich-text">
              Editar Texto
            </Button>
          )}
          <HtmlSourceEditor key={element.id} element={element} onUpdate={onUpdate} />
          <InteractiveTextColorControls element={element} onUpdate={onUpdate} />
          <EditorialTextColorControls element={element} onUpdate={onUpdate} />
          <div className="panel-section" data-testid="html-display-mode-section">
            <h4 className="text-sm font-medium mb-2">Exibição do HTML</h4>
            <div className="grid grid-cols-2 gap-2">
              <Button
                type="button"
                size="sm"
                variant={(element.htmlDisplayMode || 'page') === 'page' ? 'default' : 'outline'}
                onClick={() => onUpdate({ htmlDisplayMode: 'page' })}
                data-testid="html-display-page"
              >
                Página
              </Button>
              <Button
                type="button"
                size="sm"
                variant={element.htmlDisplayMode === 'fit' ? 'default' : 'outline'}
                onClick={() => onUpdate({ htmlDisplayMode: 'fit' })}
                data-testid="html-display-fit"
              >
                Ajustar tudo
              </Button>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              Página mantém o tamanho original e permite rolagem. Ajustar tudo reduz o conteúdo para caber.
            </p>
          </div>
          <div className="panel-section" data-testid="html-text-shadow-section">
            <h4 className="text-sm font-medium mb-2">Sombra do Texto</h4>
            <TextShadowControls
              value={style.textShadow}
              onChange={(next) => handleStyleChange('textShadow', next || '')}
            />
          </div>
        </>
      )}

      {element.type === 'text' && (
        <div className="panel-section">
          <h4 className="text-sm font-medium mb-3">Texto / Cores dos textos</h4>
          <div className="space-y-2">
            <div>
              <label className="text-xs text-muted-foreground">Font Family</label>
              <select
                data-testid="font-family-select"
                value={style.fontFamily || ''}
                onChange={(e) => handleStyleChange('fontFamily', e.target.value || null)}
                className="flex h-8 w-full rounded-md border border-input bg-background px-2 py-1 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                style={{ fontFamily: style.fontFamily || 'inherit' }}
              >
                <option value="">Padrao</option>
                <optgroup label="Sans-Serif">
                  <option value="Archivo" style={{fontFamily: 'Archivo'}}>Archivo</option>
                  <option value="Arial" style={{fontFamily: 'Arial'}}>Arial</option>
                  <option value="Helvetica" style={{fontFamily: 'Helvetica'}}>Helvetica</option>
                  <option value="IBM Plex Sans" style={{fontFamily: 'IBM Plex Sans'}}>IBM Plex Sans</option>
                  <option value="Inter" style={{fontFamily: 'Inter'}}>Inter</option>
                  <option value="Lato" style={{fontFamily: 'Lato'}}>Lato</option>
                  <option value="Manrope" style={{fontFamily: 'Manrope'}}>Manrope</option>
                  <option value="Montserrat" style={{fontFamily: 'Montserrat'}}>Montserrat</option>
                  <option value="Nunito" style={{fontFamily: 'Nunito'}}>Nunito</option>
                  <option value="Open Sans" style={{fontFamily: 'Open Sans'}}>Open Sans</option>
                  <option value="Oswald" style={{fontFamily: 'Oswald'}}>Oswald</option>
                  <option value="Outfit" style={{fontFamily: 'Outfit'}}>Outfit</option>
                  <option value="Poppins" style={{fontFamily: 'Poppins'}}>Poppins</option>
                  <option value="PT Sans" style={{fontFamily: 'PT Sans'}}>PT Sans</option>
                  <option value="Raleway" style={{fontFamily: 'Raleway'}}>Raleway</option>
                  <option value="Roboto" style={{fontFamily: 'Roboto'}}>Roboto</option>
                  <option value="Sora" style={{fontFamily: 'Sora'}}>Sora</option>
                  <option value="Source Sans 3" style={{fontFamily: 'Source Sans 3'}}>Source Sans 3</option>
                  <option value="Trebuchet MS" style={{fontFamily: 'Trebuchet MS'}}>Trebuchet MS</option>
                  <option value="Ubuntu" style={{fontFamily: 'Ubuntu'}}>Ubuntu</option>
                  <option value="Verdana" style={{fontFamily: 'Verdana'}}>Verdana</option>
                </optgroup>
                <optgroup label="Serif">
                  <option value="Fraunces" style={{fontFamily: 'Fraunces'}}>Fraunces</option>
                  <option value="Georgia" style={{fontFamily: 'Georgia'}}>Georgia</option>
                  <option value="Merriweather" style={{fontFamily: 'Merriweather'}}>Merriweather</option>
                  <option value="Playfair Display" style={{fontFamily: 'Playfair Display'}}>Playfair Display</option>
                  <option value="Source Serif 4" style={{fontFamily: 'Source Serif 4'}}>Source Serif 4</option>
                  <option value="Times New Roman" style={{fontFamily: 'Times New Roman'}}>Times New Roman</option>
                </optgroup>
                <optgroup label="Monospace">
                  <option value="Courier New" style={{fontFamily: 'Courier New'}}>Courier New</option>
                  <option value="JetBrains Mono" style={{fontFamily: 'JetBrains Mono'}}>JetBrains Mono</option>
                </optgroup>
              </select>
            </div>
            <div>
              <label className="text-xs text-muted-foreground">Font Size</label>
              <Input
                type="number"
                value={style.fontSize || 16}
                onChange={(e) => handleStyleChange('fontSize', parseFloat(e.target.value))}
                className="h-8"
              />
            </div>
            <div>
              <label className="text-xs text-muted-foreground">Cor do texto</label>
              <Input
                type="color"
                value={style.fontColor || '#000000'}
                onChange={(e) => handleStyleChange('fontColor', e.target.value)}
                className="h-8 p-1"
              />
            </div>
            <div>
              <label className="text-xs text-muted-foreground">Background Color</label>
              <div className="flex gap-2 items-center">
                <Input
                  type="color"
                  value={style.backgroundColor || '#FFFFFF'}
                  onChange={(e) => handleStyleChange('backgroundColor', e.target.value)}
                  className="h-8 p-1 flex-1"
                  disabled={style.transparentBackground}
                />
                <label className="flex items-center gap-1 text-xs cursor-pointer">
                  <input
                    type="checkbox"
                    checked={style.transparentBackground || false}
                    onChange={(e) => handleStyleChange('transparentBackground', e.target.checked)}
                    className="w-4 h-4"
                  />
                  Transparent
                </label>
              </div>
            </div>

            {/* Text shadow — full color-picker + blur/offset controls.
                Solves the "yellow text on busy background = unreadable"
                use case. Rendered by SlideCanvas/CoursePreview/exporters. */}
            <div className="pt-2 border-t border-border/50">
              <TextShadowControls
                value={style.textShadow}
                onChange={(next) => handleStyleChange('textShadow', next || '')}
              />
            </div>
          </div>
        </div>
      )}

      {element.type === 'shape' && (
        <div className="panel-section">
          <h4 className="text-sm font-medium mb-3">Fill & Stroke</h4>
          <div className="space-y-2">
            <div>
              <label className="text-xs text-muted-foreground">Fill</label>
              <Input
                type="color"
                value={style.fill || '#7C3AED'}
                onChange={(e) => handleStyleChange('fill', e.target.value)}
                className="h-8 p-1"
              />
            </div>
            <div>
              <label className="text-xs text-muted-foreground">Stroke</label>
              <Input
                type="color"
                value={style.stroke || '#000000'}
                onChange={(e) => handleStyleChange('stroke', e.target.value)}
                className="h-8 p-1"
              />
            </div>
          </div>
        </div>
      )}

      {element.type === 'quiz' && (
        <div className="panel-section">
          <h4 className="text-sm font-medium mb-3">Configuracoes do Quiz</h4>
          <div className="space-y-3">
            <div>
              <label className="text-xs text-muted-foreground">Titulo</label>
              <Input
                value={element.quizConfig?.title || 'Quiz'}
                onChange={(e) => onUpdate({ quizConfig: { ...element.quizConfig, title: e.target.value } })}
                className="h-8"
                data-testid="quiz-title-input"
              />
            </div>
            <div>
              <label className="text-xs text-muted-foreground">Tamanho da Fonte</label>
              <select
                value={element.quizConfig?.fontSize || 16}
                onChange={(e) => onUpdate({ quizConfig: { ...element.quizConfig, fontSize: parseInt(e.target.value) } })}
                className="w-full h-8 rounded-md border border-input bg-background px-3 text-sm"
                data-testid="quiz-font-size-select"
              >
                <option value="12">12px - Pequeno</option>
                <option value="14">14px - Medio</option>
                <option value="16">16px - Normal</option>
                <option value="18">18px - Grande</option>
                <option value="20">20px - Muito Grande</option>
                <option value="24">24px - Extra Grande</option>
                <option value="28">28px - Gigante</option>
              </select>
            </div>
            <div>
              <label className="text-xs text-muted-foreground">Nota minima (%)</label>
              <select
                value={element.quizConfig?.passingScore || 60}
                onChange={(e) => onUpdate({ quizConfig: { ...element.quizConfig, passingScore: parseInt(e.target.value) } })}
                className="w-full h-8 rounded-md border border-input bg-background px-3 text-sm"
                data-testid="quiz-passing-score-select"
              >
                <option value="50">50%</option>
                <option value="60">60%</option>
                <option value="70">70%</option>
                <option value="80">80%</option>
                <option value="90">90%</option>
                <option value="100">100%</option>
              </select>
            </div>
            <div className="flex items-center gap-2">
              <input type="checkbox" id="shuffle-questions" checked={element.quizConfig?.shuffleQuestions !== false}
                onChange={(e) => onUpdate({ quizConfig: { ...element.quizConfig, shuffleQuestions: e.target.checked } })} className="w-4 h-4" />
              <label htmlFor="shuffle-questions" className="text-xs text-muted-foreground cursor-pointer">Embaralhar questoes</label>
            </div>
            <div className="flex items-center gap-2">
              <input type="checkbox" id="shuffle-alternatives" checked={element.quizConfig?.shuffleAlternatives !== false}
                onChange={(e) => onUpdate({ quizConfig: { ...element.quizConfig, shuffleAlternatives: e.target.checked } })} className="w-4 h-4" />
              <label htmlFor="shuffle-alternatives" className="text-xs text-muted-foreground cursor-pointer">Embaralhar alternativas</label>
            </div>
            <div className="flex items-center gap-2">
              <input type="checkbox" id="show-feedback" checked={element.quizConfig?.showFeedback !== false}
                onChange={(e) => onUpdate({ quizConfig: { ...element.quizConfig, showFeedback: e.target.checked } })} className="w-4 h-4" />
              <label htmlFor="show-feedback" className="text-xs text-muted-foreground cursor-pointer">Mostrar feedback apos resposta</label>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="checkbox"
                id="quiz-transparent-bg"
                checked={element.quizConfig?.transparentBackground === true}
                onChange={(e) => onUpdate({ quizConfig: { ...element.quizConfig, transparentBackground: e.target.checked } })}
                className="w-4 h-4"
                data-testid="quiz-transparent-bg-checkbox"
              />
              <label htmlFor="quiz-transparent-bg" className="text-xs text-muted-foreground cursor-pointer">
                Fundo transparente (sobre o slide)
              </label>
            </div>
            <p className="text-xs text-muted-foreground mt-2">{element.questions?.length || 0} questoes neste quiz</p>
          </div>
        </div>
      )}

      {element.type === 'scenario' && (
        <div className="panel-section">
          <h4 className="text-sm font-medium mb-3">Configurações do Cenário</h4>
          <div className="space-y-3">
            <div>
              <label className="text-xs text-muted-foreground">Titulo</label>
              <Input
                value={element.scenarioData?.title || 'Cenario Interativo'}
                onChange={(e) => onUpdate({ scenarioData: { ...element.scenarioData, title: e.target.value } })}
                className="h-8"
                data-testid="scenario-title-input"
              />
            </div>
            <div>
              <label className="text-xs text-muted-foreground">Tamanho da Fonte</label>
              <select
                value={element.scenarioData?.fontSize || 16}
                onChange={(e) => onUpdate({ scenarioData: { ...element.scenarioData, fontSize: parseInt(e.target.value) } })}
                className="w-full h-8 rounded-md border border-input bg-background px-3 text-sm"
                data-testid="scenario-font-size-select"
              >
                <option value="12">12px - Pequeno</option>
                <option value="14">14px - Medio</option>
                <option value="16">16px - Normal</option>
                <option value="18">18px - Grande</option>
                <option value="20">20px - Muito Grande</option>
                <option value="24">24px - Extra Grande</option>
                <option value="28">28px - Gigante</option>
              </select>
            </div>
            <div className="text-xs text-muted-foreground space-y-1 mt-2">
              <p>{element.scenarioData?.nodes?.length || 0} cenas</p>
              <p>{element.scenarioData?.characters?.length || 0} personagens</p>
              <p>{(element.scenarioData?.nodes || []).filter(n => n.is_ending).length} finais possiveis</p>
            </div>
            <label className="flex gap-2 items-center text-xs">
              <input type="checkbox" checked={element.scenarioData?.config?.showScore !== false} onChange={e=>onUpdate({scenarioData:{...element.scenarioData,config:{...element.scenarioData?.config,showScore:e.target.checked}}})}/>
              Mostrar pontuação no desfecho (não altera as regras de aprovação)
            </label>
            <details className="text-xs space-y-2">
              <summary className="cursor-pointer font-medium">Imagens e falas das cenas</summary>
              <p className="text-muted-foreground">Use o endereço de uma imagem já salva na biblioteca ou uma URL HTTPS. Alterar a imagem não modifica as decisões.</p>
              {(element.scenarioData?.nodes || []).map((node,index)=><div key={node.id} className="border rounded p-2 space-y-2 mt-2">
                <strong>{index+1}. {node.title}</strong>
                <Button type="button" size="sm" variant="outline" onClick={()=>setScenarioImageNode(node.id)}>Escolher na biblioteca</Button>
                <Button type="button" size="sm" variant="outline" disabled={!projectId} onClick={()=>setScenarioImageTarget({key:`scenario-${element.id}-${node.id}`,nodeId:node.id,label:node.title||element.scenarioData.title,category:element.scenarioData.title,context:[element.scenarioData.context,node.narrative].filter(Boolean).join('\n'),description:'Ilustração editorial detalhada e realista da situação, sem textos, rótulos ou interfaces. '+(node.visual_description||node.summary||node.narrative||'')+' Personagens: '+(element.scenarioData.characters||[]).map(c=>[c.name,c.role,c.avatar_description].filter(Boolean).join(', ')).join('; ')})}><Sparkles className="w-3 h-3 mr-1"/>Gerar imagem com IA</Button>
                <label className="block">Imagem da cena
                  <Input aria-label={`Imagem da cena ${index+1}`} value={node.imageUrl||node.scene_image||node.background_image||''} placeholder="https://… ou /api/projects/…/assets/…" onChange={e=>onUpdate({scenarioData:{...element.scenarioData,nodes:element.scenarioData.nodes.map((n,i)=>i===index?{...n,imageUrl:e.target.value}:n)}})}/>
                </label>
                <label className="block">Descrição acessível da imagem
                  <Input aria-label={`Descrição da imagem da cena ${index+1}`} value={node.imageAlt||''} onChange={e=>onUpdate({scenarioData:{...element.scenarioData,nodes:element.scenarioData.nodes.map((n,i)=>i===index?{...n,imageAlt:e.target.value}:n)}})}/>
                </label>
                <label className="block">Fala em destaque
                  <Input aria-label={`Fala da cena ${index+1}`} value={node.dialogue||''} onChange={e=>onUpdate({scenarioData:{...element.scenarioData,nodes:element.scenarioData.nodes.map((n,i)=>i===index?{...n,dialogue:e.target.value}:n)}})}/>
                </label>
              </div>)}
            </details>
            <ScenarioImagePicker open={scenarioImageNode!==null} onClose={()=>setScenarioImageNode(null)} onSelect={image=>onUpdate({scenarioData:{...element.scenarioData,nodes:element.scenarioData.nodes.map(n=>n.id===scenarioImageNode?{...n,imageUrl:image.imageUrl,imageAlt:image.keywords||n.title}:n)}})}/>
            <AssessmentImageDialog usage="scenario" target={scenarioImageTarget} projectId={projectId} onClose={()=>setScenarioImageTarget(null)} onApply={media=>{onUpdate({scenarioData:{...element.scenarioData,nodes:element.scenarioData.nodes.map(n=>n.id===scenarioImageTarget.nodeId?{...n,imageUrl:media.url,imageAlt:media.name||n.title}:n)}});setScenarioImageTarget(null);}}/>
          </div>
        </div>
      )}

      {/* Animation */}
      <TimelineEffects element={element} slideDuration={slideDuration} onUpdate={onUpdate}/>
      <div className="panel-section">
        <h4 className="text-sm font-medium mb-3 flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-amber-400" /> Animacao de Entrada
        </h4>
        <div className="space-y-3">
          <div className="grid grid-cols-3 gap-1.5">
            <AnimPreviewButton animId="" label="Nenhuma" selected={!element.animation?.effect} onClick={() => onUpdate({ animation: null })} testId="anim-none" />
            {[
              { id: 'fadeIn', label: 'Fade In' },
              { id: 'slideInLeft', label: 'Slide Esq.' },
              { id: 'slideInRight', label: 'Slide Dir.' },
              { id: 'slideInUp', label: 'Slide Baixo' },
              { id: 'slideInDown', label: 'Slide Cima' },
              { id: 'zoomIn', label: 'Zoom In' },
              { id: 'typewriter', label: 'Typewriter' },
              { id: 'bounce', label: 'Bounce' },
            ].map(a => (
              <AnimPreviewButton
                key={a.id}
                animId={a.id}
                label={a.label}
                selected={element.animation?.effect === a.id}
                onClick={() => onUpdate({ animation: { type: 'entrance', effect: a.id, duration: element.animation?.duration || 0.5, delay: 0 } })}
                testId={`anim-${a.id}`}
              />
            ))}
          </div>
          {element.animation?.effect && (
            <div>
              <DurationControl key={element.id} value={element.animation?.duration??.5} onChange={n=>onUpdate({animation:{...element.animation,duration:n}})} min={.2} max={2} step={.1} label="Duração da animação (s)" inputLabel="Duração da animação clássica" sliderLabel="Ajustar duração da animação clássica" sliderTestId="anim-duration-slider"/>
            </div>
          )}
        </div>
      </div>

      <div className="panel-section">
        <h4 className="text-sm font-medium mb-3">Hyperlink</h4>
        <Input
          placeholder="https://..."
          value={element.hyperlink || ''}
          onChange={(e) => onUpdate({ hyperlink: e.target.value })}
          className="h-8"
        />
      </div>
    </div>
  );
}
