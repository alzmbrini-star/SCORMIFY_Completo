import React, { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import { getApiUrl } from '../../../utils/apiUrl';
import { authHeaders, useAuth } from '../../../contexts/AuthContext';
import { Button } from '../../../components/ui/button';
import { Input } from '../../../components/ui/input';
import { Textarea } from '../../../components/ui/textarea';
import { Card, CardContent, CardHeader, CardTitle } from '../../../components/ui/card';
import { Badge } from '../../../components/ui/badge';
import { ScrollArea } from '../../../components/ui/scroll-area';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '../../../components/ui/select';
import { AnimPreviewButton } from '../../../components/AnimPreviewButton';
import { Checkbox } from '../../../components/ui/checkbox';
import { toast } from 'sonner';
import SimulatorExperienceOptions from '../../../components/SimulatorExperienceOptions';
import StorytellingOptions from './StorytellingOptions';
import ComicOptions from './ComicOptions';
import {AstryxAppearanceButton} from '../../../components/AstryxAppearanceDialog';
import {
  Brain, Upload, FileText, Settings, BookOpen, Layers, Play,
  Send, ArrowLeft, ArrowRight, Check, Loader2, Sparkles,
  GraduationCap, Clock, BarChart3, Lightbulb, ChevronRight,
  X, MessageSquare, PanelRightOpen, PanelRightClose,
  Pencil, Plus, Shield, Wrench, Heart, HardHat, TrendingUp, Users,
  AlertTriangle, Star, Zap, Image, Video, UserCircle, Eye,
  Palette, Droplets, ImagePlus, UploadCloud,
  ChevronDown, ChevronUp, RefreshCw, Monitor, Rocket, BookMarked,
  PaintBucket, Target, Code, ExternalLink, BookOpenCheck, Volume2, Type,
  Gamepad2, FlipVertical, LayoutList, BriefcaseBusiness,
  Swords, PieChart, Info,
} from 'lucide-react';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '../../../components/ui/tabs';

const API = getApiUrl();

const TEMPLATE_ICONS = {
  users: Users, shield: Shield, wrench: Wrench, heart: Heart,
  'hard-hat': HardHat, 'trending-up': TrendingUp,
};

export default function ConfigPanel({ config, setConfig, analysis, loading, onGenerate, templates, selectedTemplate, setSelectedTemplate, designTemplates, selectedDesignTemplate, setSelectedDesignTemplate,sessionId,onReuseInFilm }) {
  const { canCreateSimulators } = useAuth();
  useEffect(() => {
    if (!canCreateSimulators && config.enabledResources?.simulator) setConfig(previous => ({...previous, enabledResources: {...previous.enabledResources, simulator: false}}));
  }, [canCreateSimulators, config.enabledResources?.simulator, setConfig]);
  const update = (k, v) => setConfig(prev => ({ ...prev, [k]: v }));
  const [elVoices, setElVoices] = useState([]);
  const [loadingVoices, setLoadingVoices] = useState(false);

  useEffect(() => {
    if (config.narrationEnabled && elVoices.length === 0 && !loadingVoices) {
      setLoadingVoices(true);
      fetch(`${API}/api/elevenlabs/voices`, { headers: authHeaders() })
        .then(r => r.json())
        .then(data => setElVoices(data.voices || []))
        .catch(() => {})
        .finally(() => setLoadingVoices(false));
    }
  }, [config.narrationEnabled]); // eslint-disable-line react-hooks/exhaustive-deps

  if(config.contentMode==='didactic_structuring')return <section className="space-y-3 border border-cyan-700 p-4 rounded">
    <h2 className="font-semibold text-cyan-300">Configuração da Estruturação Didática</h2>
    <p className="text-sm">O material-base não é reescrito. A apresentação usa hierarquia legível e recursos originais. Repreparar a estrutura local descarta a organização proposta anterior, mas mantém os arquivos e blocos; revise tudo novamente antes de gerar.</p>
    <label className="block">Título do curso<Input value={config.title||''} onChange={e=>update('title',e.target.value)} className="bg-slate-800 border-slate-600" /></label>
    {[['quiz','Quizzes'],['interactive_assessment','Avaliações com imagens'],['scenario','Cenários de decisão']].map(([key,label])=><label key={key} className="block"><input type="checkbox" checked={config.enabledResources?.[key]!==false} onChange={e=>update('enabledResources',{...config.enabledResources,[key]:e.target.checked})}/> {label}</label>)}
    <label className="block">Questões por avaliação<Input type="number" min={1} max={10} value={config.assessmentQuestionCount||3} onChange={e=>update('assessmentQuestionCount',Math.max(1,Math.min(10,Number(e.target.value)||1)))} className="w-24 bg-slate-800" /></label>
    <Button onClick={onGenerate} disabled={loading}>Repreparar estrutura local — sem chamar IA</Button>
   </section>;
  return (
    <div className="space-y-4" data-testid="config-panel">
      <h2 className="text-lg font-semibold flex items-center gap-2"><Settings className="w-5 h-5 text-emerald-400" /> Configuração do Curso</h2>

      {/* Template Selection */}
      {templates.length > 0 && (
        <div className="space-y-2">
          <label className="text-xs text-slate-400 block">Template (opcional)</label>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-2" data-testid="template-grid">
            {templates.map(t => {
              const Icon = TEMPLATE_ICONS[t.icon] || BookOpen;
              const isSelected = selectedTemplate?.id === t.id;
              return (
                <button
                  key={t.id}
                  onClick={() => {
                    if (isSelected) {
                      setSelectedTemplate(null);
                    } else {
                      setSelectedTemplate(t);
                      setConfig(prev => ({ ...prev, ...t.defaultConfig }));
                    }
                  }}
                  className={`flex items-center gap-2 p-3 rounded-lg border text-left transition-all text-sm ${
                    isSelected
                      ? 'border-emerald-500 bg-emerald-600/10'
                      : 'border-slate-700 bg-slate-800/50 hover:border-slate-600'
                  }`}
                  data-testid={`template-${t.id}`}
                >
                  <div className="w-8 h-8 rounded-lg flex items-center justify-center shrink-0" style={{ backgroundColor: t.color + '20' }}>
                    <Icon className="w-4 h-4" style={{ color: t.color }} />
                  </div>
                  <div className="min-w-0">
                    <p className="font-medium text-xs truncate">{t.name}</p>
                    <p className="text-[10px] text-slate-400 truncate">{t.description}</p>
                  </div>
                  {isSelected && <Check className="w-4 h-4 text-emerald-400 shrink-0 ml-auto" />}
                </button>
              );
            })}
          </div>
          {selectedTemplate && (
            <p className="text-xs text-emerald-400/70">
              <Zap className="w-3 h-3 inline mr-1" />
              Template "{selectedTemplate.name}" selecionado - configuração ajustada automaticamente
            </p>
          )}
        </div>
      )}

      {/* Design Template (Visual Theme) Selection */}
      {designTemplates.length > 0 && (
        <div className="space-y-2">
          <label className="text-xs text-slate-400 block flex items-center gap-1"><Palette className="w-3 h-3" /> Tema Visual</label>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-3" data-testid="design-template-grid">
            {designTemplates.map(dt => {
              const isSelected = selectedDesignTemplate?.id === dt.id;
              const p = dt.palette || {};
              return (
                <button
                  key={dt.id}
                  onClick={() => setSelectedDesignTemplate(isSelected ? null : dt)}
                  className={`relative overflow-hidden rounded-xl border text-left transition-all ${
                    isSelected
                      ? 'border-emerald-500 ring-2 ring-emerald-500/30 scale-[1.02]'
                      : 'border-slate-700 hover:border-slate-500'
                  }`}
                  data-testid={`design-template-${dt.id}`}
                >
                  {/* Mini slide preview */}
                  <div className="aspect-[16/9] relative" style={{ background: p.primary || '#0f172a' }}>
                    {/* Header bar */}
                    <div className="absolute top-0 left-0 right-0 h-[6px]" style={{ background: p.accent || '#10b981' }} />
                    {/* Content area */}
                    <div className="absolute bottom-0 left-0 right-0 h-[55%] mx-2 mb-1 rounded-t-sm" style={{ background: p.contentBg || '#f0fdf4' }}>
                      <div className="p-1.5 space-y-0.5">
                        <div className="h-1 rounded-full w-[60%]" style={{ background: (p.text || '#1e293b') + '88' }} />
                        <div className="h-0.5 rounded-full w-[80%]" style={{ background: (p.text || '#1e293b') + '44' }} />
                        <div className="h-0.5 rounded-full w-[50%]" style={{ background: (p.text || '#1e293b') + '44' }} />
                      </div>
                    </div>
                    {/* Font preview */}
                    <div className="absolute top-2 left-2 right-2 text-center">
                      <span style={{ fontFamily: dt.fonts?.heading, color: '#fff', fontSize: '9px', fontWeight: 700 }}>Aa</span>
                    </div>
                    {isSelected && (
                      <div className="absolute top-1 right-1 bg-emerald-500 rounded-full p-0.5">
                        <Check className="w-2.5 h-2.5 text-white" />
                      </div>
                    )}
                  </div>
                  {/* Name and description */}
                  <div className="p-2 bg-slate-900/80">
                    <p className="font-medium text-[11px] truncate" style={{ fontFamily: dt.fonts?.heading }}>{dt.name}</p>
                    <p className="text-[9px] text-slate-500 truncate">{dt.description}</p>
                  </div>
                </button>
              );
            })}
          </div>
          {selectedDesignTemplate && (
            <div className="p-2 rounded-lg border border-emerald-500/20 bg-emerald-900/10 flex items-center gap-2">
              <div className="w-5 h-5 rounded shrink-0" style={{ background: selectedDesignTemplate.preview }} />
              <p className="text-xs text-emerald-400/80">
                Tema <span className="font-semibold" style={{ fontFamily: selectedDesignTemplate.fonts?.heading }}>"{selectedDesignTemplate.name}"</span> {selectedDesignTemplate.id === 'astryx' ? '— para novos cursos, em qualquer tema. Capas, explicações e resumos responsivos; quizzes, avaliações com imagens, simuladores e capturas originais mantêm seus motores. Sem créditos adicionais pelo design; conteúdo e mídias seguem os custos configurados.' : 'será aplicado a todos os slides'}
              </p>
            </div>
          )}
          {selectedDesignTemplate?.id === 'astryx' && <AstryxAppearanceButton title={config.title} value={config.astryxAppearance} onChange={v=>update('astryxAppearance',v)}/>}
        </div>
      )}

      <div className="grid gap-4">
        <Card className="bg-slate-900/50 border-slate-800">
          <CardContent className="p-4 space-y-4">
            <div>
              <label className="text-xs text-slate-400 mb-1 block">Título do Curso</label>
              <Input data-testid="config-title" value={config.title} onChange={e => update('title', e.target.value)} className="bg-slate-800 border-slate-700" />
            </div>
            <div>
              <label className="text-xs text-slate-400 mb-1 block">Descrição</label>
              <Textarea value={config.description} onChange={e => update('description', e.target.value)} className="bg-slate-800 border-slate-700 text-sm" rows={2} />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="text-xs text-slate-400 mb-1 block">Nível</label>
                <Select value={config.depth} onValueChange={v => update('depth', v)}>
                  <SelectTrigger className="bg-slate-800 border-slate-700"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="basico">Básico</SelectItem>
                    <SelectItem value="intermediario">Intermediário</SelectItem>
                    <SelectItem value="avancado">Avançado</SelectItem>
                    <SelectItem value="especialista">Especialista</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <label className="text-xs text-slate-400 mb-1 block">Formato</label>
                <Select value={config.format} onValueChange={v => update('format', v)}>
                  <SelectTrigger className="bg-slate-800 border-slate-700"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="curso_completo">Curso Completo</SelectItem>
                    <SelectItem value="microlearning">Microlearning</SelectItem>
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div>
              <label className="text-xs text-slate-400 mb-1 block">Estilo da experiência</label>
              <Select value={config.visualCourseMode || 'standard'} onValueChange={v => {
                if (v === 'illustrated_journey') {
                  setConfig(prev => ({
                    ...prev,
                    visualCourseMode: v,
                    resourceBalance: ['alta', 'maxima'].includes(prev.resourceBalance) ? prev.resourceBalance : 'alta',
                    enabledResources: {
                      ...(prev.enabledResources || {}),
                      game: true, simulator: true, scenario: true,
                      infographic: true, quiz: true,
                    },
                  }));
                } else {
                  update('visualCourseMode', v);
                }
              }}>
                <SelectTrigger className="bg-slate-800 border-slate-700" data-testid="visual-course-mode">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="standard">Slides premium variados</SelectItem>
                  <SelectItem value="comic_course">Curso em Quadrinhos (HQ)</SelectItem>
                  <SelectItem value="illustrated_journey">Jornada Visual Ilustrada</SelectItem>
                  <SelectItem value="guided_practice_project">Percurso guiado com prática e projeto</SelectItem>
                </SelectContent>
              </Select>
              {config.visualCourseMode === 'illustrated_journey' && (
                <div className="mt-2 rounded-lg border border-emerald-500/25 bg-emerald-500/10 p-3">
                  <p className="text-xs font-medium text-emerald-300 flex items-center gap-2">
                    <ImagePlus className="w-3.5 h-3.5" /> Cenas contextualizadas + aprendizagem pela ação
                  </p>
                  <p className="text-[10px] leading-relaxed text-slate-400 mt-1">
                    O Agente cria personagens e ambientes coerentes, imagens que mostram ações reais e exercícios ligados às cenas. Recomendado usar imagens IA na etapa Mídia.
                  </p>
                </div>
              )}
            </div>
            <div>
              <StorytellingOptions config={config} setConfig={setConfig} sessionId={sessionId} onReuseInFilm={onReuseInFilm}/>
              <ComicOptions config={config} setConfig={setConfig} sessionId={sessionId}/>
              <label className="block rounded border border-teal-800 p-3 text-sm"><input type="checkbox" aria-label="Pausas para praticar" checked={config.practicePauses===true} disabled={config.contentMode==='didactic_structuring'&&!config.practicePauses} onChange={e=>update('practicePauses',e.target.checked)}/> Pausas para praticar
                <span className="block text-xs text-slate-400 mt-1">Novos cursos com conteúdo redigido por IA: sugestões curtas de escolha, verdadeiro/falso e ordenação no Storyboard, com edição, prévia e confirmação. Resumo quantitativo por assunto ao final, sem nota formal. Não substitui quizzes, avaliações ou cenários. Não gera imagens extras. Não disponível na importação fiel ou Estruturação Didática da fonte.</span>
              </label>
              <label className="block rounded border border-violet-800 p-3 text-sm"><input type="checkbox" aria-label="Sugerir animações em pequenos blocos" checked={config.lessonBlockSuggestions===true} disabled={selectedDesignTemplate?.id!=='astryx'&&config.lessonBlockSuggestions!==true} onChange={e=>update('lessonBlockSuggestions',e.target.checked)}/> Sugerir animações em pequenos blocos
                <span className="block text-xs text-slate-400 mt-1">Para novos cursos com o tema Astryx. Propõe direção, duração e intervalo sem IA extra. Edite, veja a prévia e confirme no Storyboard antes de gerar. Quizzes, avaliações e cenários continuam protegidos. Selecione Astryx para habilitar.</span>
              </label>
              <label className="block rounded border border-slate-700 p-3 text-sm"><input type="checkbox" aria-label="Destaques didáticos com IA" checked={config.didacticHighlights===true} onChange={e=>update('didacticHighlights',e.target.checked)}/> Destaques didáticos com IA
                <span className="block text-xs text-slate-400 mt-1">Propõe hierarquia de fontes, marcações discretas e entradas suaves. Revise a prévia no Storyboard e confirme antes de gerar o curso. Não gera mídias extras nem substitui avaliações. Texto dentro de imagens não é separado.</span>
              </label>
              {config.didacticHighlights===true&&<div className="mt-2 space-y-1">
                <label htmlFor="didactic-visual-style" className="block text-sm">Apresentação dos destaques</label>
                <select id="didactic-visual-style" className="w-full rounded border border-slate-600 bg-slate-800 p-2 text-sm" value={config.didacticVisualStyle||'classic'} onChange={e=>update('didacticVisualStyle',e.target.value)}>
                  <option value="classic">Discreta — modo atual</option>
                  <option value="expressive">Fontes, cores e fundos — novo</option>
                </select>
                <p className="text-xs text-slate-400">O novo modo combina Georgia/Arial com tamanhos hierárquicos, títulos com fundo azul-claro, termos importantes em âmbar e entrada suave. Revise e confirme no Storyboard. Não altera cursos existentes; Storytelling e avaliações continuam independentes.</p>
              </div>}
              <label className="text-xs text-slate-400 mb-1 block mt-4" htmlFor="agent-duration">Duração alvo em minutos</label>
              <Input id="agent-duration" type="number" min={5} max={10080} step={5} value={config.duration} onChange={e=>update('duration',Number(e.target.value))} />
              <p className="text-xs text-slate-400 mt-1">Inclua oficinas e atividades práticas na estimativa. A duração não autoriza omitir assuntos nem corresponde ao tempo automático do player.</p>
            </div>
            <div>
              <label className="text-xs text-slate-400 mb-1 block" htmlFor="agent-modules">Quantidade sugerida de módulos</label>
              <Input id="agent-modules" type="number" min={1} max={100} step={1} value={config.modules} onChange={e=>update('modules',Number(e.target.value))} />
              <p className="text-xs text-slate-400 mt-1">A estrutura pode precisar de mais telas para desenvolver todo o material.</p>
            </div>
          </CardContent>
        </Card>

        {config.visualCourseMode === 'guided_practice_project' && <Card className="border-teal-500/40 bg-teal-950/30" data-testid="guided-path-options">
          <CardContent className="p-4 space-y-4">
            <h3 className="font-semibold text-teal-200">Aprender → explorar → praticar → avaliar → aplicar</h3>
            <p className="text-sm text-slate-300">Preserva as explicações e as imagens originais. Acrescenta práticas com cartões de revisão, Avaliações interativas por unidade, projeto integrador e Avaliação interativa final — sem o Quiz tradicional.</p>
            <div className="grid gap-3 sm:grid-cols-2">
              {[
                ['guidedQuestionsPerUnit','Questões por unidade',3,config.adaptiveAssessments?3:1,10],
                ['guidedFinalQuestionCount','Questões na avaliação final',12,3,100],
                ['guidedUnitPassingScore','Nota mínima da unidade (%)',100,0,100],
                ['guidedPassingScore','Nota mínima final (%)',80,0,100],
              ].map(([key,label,fallback,min,max])=><label key={key} className="text-sm">{label}<Input type="number" min={min} max={max} value={config[key] ?? fallback} onChange={e=>update(key,Number(e.target.value))} data-testid={key}/></label>)}
            </div>
            <p className="text-xs text-slate-400">A avaliação final terá ao menos uma questão por unidade. Novas tentativas são permitidas e a melhor nota é preservada.</p>
            {[
              ['guidedAssessmentImages','Gerar imagem IA para cada questão e salvar na biblioteca'],
              ['guidedProjectRequired','Exigir projeto com autoverificação para concluir'],
              ['guidedConfirmReading','Solicitar confirmação de leitura e exploração'],
            ].map(([key,label])=><label key={key} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={config[key] !== false} onChange={e=>update(key,e.target.checked)}/>{label}</label>)}
            <p className="text-xs text-amber-200">Imagens das avaliações consomem créditos de IA e podem aumentar o tempo de geração. A quantidade será mostrada em Mídia. O projeto usa autoverificação, não correção automática: textos ficam no navegador do aluno e podem ser exportados como portfólio TXT; o LMS guarda somente o progresso.</p>
          </CardContent>
        </Card>}

        {canCreateSimulators ? <SimulatorExperienceOptions complexity={config.simulatorComplexity || 'guided'} visualStyle={config.simulatorVisualStyle || 'illustrated'} disabled={loading}
          activityType={config.simulatorActivityType || 'simulation'} objectImages={config.simulatorObjectImages === true} onChange={({ complexity, visualStyle, activityType, objectImages }) => setConfig(previous => ({ ...previous, simulatorComplexity: complexity, simulatorVisualStyle: visualStyle, simulatorActivityType: activityType, simulatorObjectImages:objectImages === true }))} /> : <p role="note" className="text-sm text-amber-400">Criação de simuladores desabilitada pela Administração para seu usuário.</p>}

        {/* Resource Balance Config */}
        <Card className="bg-slate-900/50 border-slate-800" data-testid="resource-balance-card">
          <CardContent className="p-4 space-y-4">
            <div className="flex items-center gap-2">
              <Gamepad2 className="w-4 h-4 text-violet-400" />
              <label className="text-sm font-medium">Recursos Pedagogicos</label>
            </div>
            <p className="text-xs text-slate-400">Configure o nivel de interatividade e quais recursos o Agente IA deve usar ao criar o curso.</p>

            {/* Interactivity Level */}
            <div className="space-y-2">
              <label className="text-xs text-slate-400 block">Nivel de Interatividade</label>
              <div className="grid grid-cols-4 gap-2" data-testid="interactivity-level-grid">
                {[
                  { id: 'baixa', label: 'Baixa', desc: '~80% conteudo', color: 'slate' },
                  { id: 'media', label: 'Media', desc: 'Balanceado', color: 'blue' },
                  { id: 'alta', label: 'Alta', desc: 'Muito interativo', color: 'violet' },
                  { id: 'maxima', label: 'Maxima', desc: 'Todos os recursos', color: 'amber' },
                ].map(level => {
                  const selected = config.resourceBalance === level.id;
                  return (
                    <button
                      key={level.id}
                      onClick={() => {
                        update('resourceBalance', level.id);
                        // Auto-enable resources based on level
                        const presets = {
                          baixa: { quiz: true, game: false, simulator: false, scenario: false, avatar_scene: false, infographic: false, flashcard: true, timeline: false, case_study: false },
                          media: { quiz: true, game: true, simulator: true, scenario: true, avatar_scene: false, infographic: true, flashcard: true, timeline: true, case_study: true },
                          alta: { quiz: true, game: true, simulator: true, scenario: true, avatar_scene: true, infographic: true, flashcard: true, timeline: true, case_study: true },
                          maxima: { quiz: true, game: true, simulator: true, scenario: true, avatar_scene: true, infographic: true, flashcard: true, timeline: true, case_study: true },
                        };
                        update('enabledResources', {...presets[level.id], interactive_assessment: !!config.enabledResources?.interactive_assessment, simulator: canCreateSimulators && presets[level.id].simulator});
                      }}
                      className={`p-2.5 rounded-lg border text-center transition-all ${
                        selected
                          ? `border-${level.color}-500 bg-${level.color}-600/10 ring-1 ring-${level.color}-500/30`
                          : 'border-slate-700 bg-slate-800/50 hover:border-slate-600'
                      }`}
                      data-testid={`interactivity-${level.id}`}
                    >
                      <p className={`text-xs font-semibold ${selected ? 'text-white' : 'text-slate-300'}`}>{level.label}</p>
                      <p className="text-[10px] text-slate-500">{level.desc}</p>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Resource Toggles */}
            <div className="space-y-2">
              <label className="text-xs text-slate-400 block">Recursos Habilitados</label>
              <div className="grid grid-cols-2 gap-2" data-testid="resource-toggles">
                {[
                  { id: 'quiz', label: 'Quizzes', icon: Target, desc: 'Perguntas de fixacao', color: 'text-emerald-400' },
                  { id: 'interactive_assessment', label: 'Avaliações interativas', icon: BookOpenCheck, desc: 'Questões com imagens IA de apoio', color: 'text-teal-400' },
                  { id: 'game', label: 'Jogos Educativos', icon: Gamepad2, desc: 'Missoes gamificadas com XP e conquistas', color: 'text-violet-400' },
                  { id: 'simulator', label: 'Simuladores', icon: Wrench, desc: 'Pratica de decisoes e ferramentas HTML', color: 'text-indigo-400' },
                  { id: 'scenario', label: 'Cenarios de Desafio', icon: Swords, desc: 'Arvore de decisoes', color: 'text-amber-400' },
                  { id: 'infographic', label: 'Infograficos', icon: PieChart, desc: 'Dados visuais interativos', color: 'text-blue-400' },
                  { id: 'flashcard', label: 'Flashcards', icon: FlipVertical, desc: 'Cartoes de revisao flip', color: 'text-cyan-400' },
                  { id: 'timeline', label: 'Linhas do Tempo', icon: LayoutList, desc: 'Cronologia interativa', color: 'text-rose-400' },
                  { id: 'case_study', label: 'Estudos de Caso', icon: BriefcaseBusiness, desc: 'Casos reais com analise', color: 'text-orange-400' },
                  { id: 'avatar_scene', label: 'Cenas com Avatar', icon: UserCircle, desc: 'Avatar IA apresentando', color: 'text-pink-400' },
                ].map(res => {
                  const blocked = res.id === 'simulator' && !canCreateSimulators;
                  const enabled = !blocked && (config.enabledResources?.[res.id] ?? false);
                  const Icon = res.icon;
                  return (
                    <button
                      key={res.id}
                      disabled={blocked}
                      title={blocked ? 'Solicite a permissão Criar simuladores à Administração' : undefined}
                      onClick={() => {
                        const updated = { ...config.enabledResources, [res.id]: !enabled };
                        update('enabledResources', updated);
                      }}
                      className={`flex items-center gap-2.5 p-2.5 rounded-lg border text-left transition-all ${
                        enabled
                          ? 'border-slate-600 bg-slate-800/80'
                          : 'border-slate-800 bg-slate-900/50 opacity-50'
                      }`}
                      data-testid={`resource-toggle-${res.id}`}
                    >
                      <div className={`w-7 h-7 rounded-md flex items-center justify-center shrink-0 ${enabled ? 'bg-slate-700' : 'bg-slate-800'}`}>
                        <Icon className={`w-3.5 h-3.5 ${enabled ? res.color : 'text-slate-600'}`} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className={`text-xs font-medium ${enabled ? 'text-slate-200' : 'text-slate-500'}`}>{res.label}</p>
                        <p className="text-[10px] text-slate-500 truncate">{res.desc}</p>
                      </div>
                      <div className={`w-4 h-4 rounded border flex items-center justify-center shrink-0 ${
                        enabled ? 'border-emerald-500 bg-emerald-600/20' : 'border-slate-700'
                      }`}>
                        {enabled && <Check className="w-2.5 h-2.5 text-emerald-400" />}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <label className="flex items-start gap-3 rounded-lg border border-cyan-500/40 bg-cyan-950/30 p-3 text-sm" data-testid="agent-adaptive-assessments">
              <input type="checkbox" aria-label="Avaliações adaptativas nos novos recursos" checked={config.adaptiveAssessments === true} onChange={e=>{const checked=e.target.checked;setConfig(previous=>({...previous,adaptiveAssessments:checked,...(checked?{assessmentQuestionCount:Math.max(3,previous.assessmentQuestionCount||3),guidedQuestionsPerUnit:Math.max(3,previous.guidedQuestionsPerUnit||3)}:{})}));}} className="mt-1"/>
              <span><strong className="block text-cyan-200">Avaliações adaptativas</strong>Aplicar aos novos Quizzes tradicionais e às avaliações com imagens habilitados: questões fáceis, intermediárias e avançadas, com reforço após erros. Mínimo de 3 questões por avaliação. Revise no Storyboard; a escolha acompanha a fase Mídia e o Editor. Não converte formatos nem altera cursos existentes. A geração usa os créditos habituais; responder não consome IA.</span>
            </label>
            {/* Distribution Preview */}
            {config.enabledResources?.interactive_assessment && config.visualCourseMode !== 'guided_practice_project' && <div className="rounded-lg border border-teal-500/40 bg-teal-950/30 p-3 space-y-3" data-testid="assessment-resource-options">
              <p className="text-sm text-teal-100">Uma Avaliação interativa por módulo, além do conteúdo e das capturas originais. Os Quizzes continuam independentes.</p>
              <label className="block text-sm">Questões por avaliação<Input type="number" min={config.adaptiveAssessments?3:1} max={10} value={config.assessmentQuestionCount ?? 3} onChange={e=>update('assessmentQuestionCount',Number(e.target.value))}/></label>
              <label className="flex gap-2 items-center text-sm"><input type="checkbox" checked={config.assessmentImages !== false} onChange={e=>update('assessmentImages',e.target.checked)}/>Gerar imagem IA para cada questão e salvar na biblioteca</label>
              <p className="text-xs text-amber-200">Questões e imagens usam créditos de IA. Revise no Storyboard; ajuste por tela em Mídia. As imagens ficam no material de apoio e na Biblioteca de Imagens; as questões ficam no Banco do projeto.</p>
            </div>}
            <p className="rounded-lg border border-teal-600/30 bg-teal-950/30 p-3 text-xs text-teal-200">
              A ementa vem primeiro: atividades habilitadas são complementos ao ensino, sem remover assuntos ou capturas originais. Revise as propostas na Estrutura e no Storyboard; imagens novas são escolhidas em Mídia. Mais recursos podem aumentar o número de slides, o tempo e os créditos de geração.
            </p>
            {(() => {
              const res = config.enabledResources || {};
              const enabledCount = Object.values(res).filter(Boolean).length;
              const level = config.resourceBalance || 'media';
              const distMap = {
                baixa:  { content: 70, quiz: 15, flashcard: 10, other: 5 },
                media:  { content: 40, quiz: 12, game: 10, simulator: 10, scenario: 8, infographic: 6, flashcard: 5, timeline: 4, case_study: 5 },
                alta:   { content: 25, quiz: 10, game: 14, simulator: 13, scenario: 9, infographic: 8, flashcard: 7, timeline: 6, case_study: 5, avatar_scene: 3 },
                maxima: { content: 15, quiz: 8, game: 16, simulator: 15, scenario: 11, infographic: 9, flashcard: 8, timeline: 7, case_study: 6, avatar_scene: 5 },
              };
              const dist = distMap[level] || distMap.media;
              const colorMap = {
                content: '#64748b', quiz: '#10b981', game: '#a855f7', simulator: '#6366f1', scenario: '#f59e0b',
                infographic: '#3b82f6', flashcard: '#06b6d4', timeline: '#f43f5e',
                case_study: '#f97316', avatar_scene: '#ec4899', other: '#475569',
              };
              const labelMap = {
                content: 'Conteudo', quiz: 'Quiz', game: 'Jogos', simulator: 'Simuladores', scenario: 'Cenarios',
                infographic: 'Infograficos', flashcard: 'Flashcards', timeline: 'Timeline',
                case_study: 'Caso', avatar_scene: 'Avatar', other: 'Outros',
              };
              return (
                <div className="space-y-2 pt-1">
                  <div className="flex items-center gap-1">
                    <Info className="w-3 h-3 text-slate-500" />
                    <span className="text-[10px] text-slate-500">Distribuicao aproximada ({enabledCount} recursos ativos)</span>
                  </div>
                  <div className="h-3 rounded-full overflow-hidden flex bg-slate-800">
                    {Object.entries(dist).map(([key, pct]) => {
                      if (key !== 'content' && key !== 'other' && !res[key]) return null;
                      return (
                        <div
                          key={key}
                          style={{ width: `${pct}%`, backgroundColor: colorMap[key] || '#475569' }}
                          className="h-full transition-all duration-300"
                          title={`${labelMap[key] || key}: ~${pct}%`}
                        />
                      );
                    })}
                  </div>
                  <div className="flex flex-wrap gap-x-3 gap-y-1">
                    {Object.entries(dist).map(([key, pct]) => {
                      if (key !== 'content' && key !== 'other' && !res[key]) return null;
                      return (
                        <span key={key} className="flex items-center gap-1 text-[10px] text-slate-400">
                          <span className="w-2 h-2 rounded-full inline-block" style={{ backgroundColor: colorMap[key] }} />
                          {labelMap[key]} ~{pct}%
                        </span>
                      );
                    })}
                  </div>
                </div>
              );
            })()}
          </CardContent>
        </Card>

        {/* Narration Config */}
        <Card className="bg-slate-900/50 border-slate-800" data-testid="narration-config-card">
          <CardContent className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Play className="w-4 h-4 text-amber-400" />
                <label className="text-sm font-medium">Narração Automática</label>
              </div>
              <button
                onClick={() => update('narrationEnabled', !config.narrationEnabled)}
                className={`w-10 h-5 rounded-full transition-colors relative ${config.narrationEnabled ? 'bg-amber-600' : 'bg-slate-700'}`}
                data-testid="narration-toggle"
              >
                <span className={`absolute top-0.5 w-4 h-4 rounded-full bg-white transition-transform ${config.narrationEnabled ? 'translate-x-5' : 'translate-x-0.5'}`} />
              </button>
            </div>
            <p className="text-xs text-slate-400">Gerar áudio de narração para cada slide usando ElevenLabs (processado após criação do curso).</p>

            {config.narrationEnabled && (
              <div className="space-y-2 pt-1">
                <label className="text-xs text-slate-400 font-medium">Voz ElevenLabs</label>
                {loadingVoices ? (
                  <div className="flex items-center gap-2 text-xs text-slate-500"><Loader2 className="w-3 h-3 animate-spin" /> Carregando vozes...</div>
                ) : (
                  <div className="space-y-1 max-h-36 overflow-y-auto pr-1">
                    {elVoices.slice(0, 30).map(v => (
                      <button
                        key={v.voice_id}
                        onClick={() => update('narrationVoiceId', v.voice_id)}
                        className={`w-full flex items-center gap-2 px-3 py-2 rounded-lg border text-xs transition-all text-left ${
                          config.narrationVoiceId === v.voice_id
                            ? 'border-amber-500 bg-amber-600/10 text-amber-300'
                            : 'border-slate-700/50 text-slate-400 hover:border-amber-500/30'
                        }`}
                        data-testid={`el-voice-${v.voice_id}`}
                      >
                        <span className="font-medium">{v.name}</span>
                        {v.gender && <span className="text-slate-500">{v.gender}</span>}
                        {v.accent && <span className="text-slate-600">{v.accent}</span>}
                        {v.preview_url && (
                          <span
                            role="button"
                            onClick={(e) => { e.stopPropagation(); new Audio(v.preview_url).play(); }}
                            className="ml-auto text-amber-400 hover:text-amber-300 cursor-pointer"
                          >
                            <Play className="w-3 h-3" />
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                )}
                {config.narrationEnabled && !config.narrationVoiceId && (
                  <p className="text-[11px] text-amber-400/70 flex items-center gap-1">
                    <AlertTriangle className="w-3 h-3" /> Selecione uma voz para a narração.
                  </p>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
      <Button onClick={onGenerate} disabled={loading} className="w-full bg-emerald-600 hover:bg-emerald-700" data-testid="generate-structure-btn">
        {loading ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : <Layers className="w-4 h-4 mr-1" />}
        {selectedTemplate ? `Gerar com Template "${selectedTemplate.name}"` : 'Gerar Estrutura do Curso'}
      </Button>
    </div>
  );
}
