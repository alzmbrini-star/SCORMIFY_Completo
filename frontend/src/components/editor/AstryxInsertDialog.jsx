import React, {useRef, useState} from 'react';
import {Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle} from '../ui/dialog';
import {Button} from '../ui/button';
import {authHeaders} from '../../contexts/AuthContext';
import {getApiUrl} from '../../utils/apiUrl';
import {resolveAssetUrls} from '../../utils/htmlUtils';
import AstryxExplanationAI, {EXPLANATION_LIMIT} from './AstryxExplanationAI';

const models = {
  cover: ['Capa editorial', 'Apresente o tema e o objetivo da aula.'],
  explanation: ['Explicação', 'Desenvolva um conceito com suas próprias palavras.'],
  steps: ['Três passos', 'Mostre uma sequência em ordem de execução.'],
  comparison: ['Comparação em cartões', 'Coloque duas ideias, situações ou respostas lado a lado.'],
  timeline: ['Linha do tempo', 'Organize de dois a seis marcos em ordem.'],
  case: ['Estudo de caso', 'Apresente a situação, uma ação e o aprendizado.'],
  checklist: ['Checklist', 'Liste o que observar ou conferir.'],
  summary: ['Resumo do módulo', 'Destaque uma mensagem e os pontos-chave.'],
};

const emptyMilestone = () => ({label:'', text:''});
const pointLimits = {checklist:8, summary:5};
const empty = {template:'explanation', title:'', topic:'', body:'', theme:'course',
  stepOne:'', stepTwo:'', stepThree:'', leftTitle:'', leftText:'', rightTitle:'', rightText:'',
  milestones:[emptyMilestone(),emptyMilestone()], caseSituation:'', caseAction:'', caseLearning:'',
  keyMessage:'', checklistLines:'', summaryLines:''};

function preparedContent(draft) {
  const {milestones,caseSituation,caseAction,caseLearning,keyMessage,checklistLines,summaryLines,...payload}=draft;
  switch (draft.template) {
    case 'timeline':
      return {payload:{...payload, milestones}, valid:milestones.every(({label,text})=>label.trim()&&text.trim())};
    case 'case':
      return {payload:{...payload,caseSituation,caseAction,caseLearning}, valid:[caseSituation,caseAction,caseLearning].every(v=>v.trim())};
    case 'checklist':
    case 'summary': {
      const summary=draft.template==='summary';
      const points=(summary?summaryLines:checklistLines).split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
      return {payload:{...payload,points,...(summary?{keyMessage}:{})},
        valid:points.length>=2&&points.length<=pointLimits[draft.template]&&points.every(line=>line.length<=240),
        points};
    }
    case 'steps':
      return {payload,valid:['stepOne','stepTwo','stepThree'].every(k=>draft[k].trim())};
    case 'comparison':
      return {payload,valid:['leftTitle','leftText','rightTitle','rightText'].every(k=>draft[k].trim())};
    default:
      return {payload,valid:draft.body.trim()};
  }
}

export default function AstryxInsertDialog({projectId, onClose, onInserted}) {
  const [draft, setDraft] = useState(empty), [review, setReview] = useState(null);
  const [approved, setApproved] = useState(false), [error, setError] = useState(''), [busy, setBusy] = useState('');
  const requestId = useRef(null), inFlight = useRef(false);
  const edit = (key,value) => {
    setDraft(old=>({...old,[key]:value}));
    setReview(null); setApproved(false); setError(''); requestId.current=null;
  };
  const content = preparedContent(draft);
  const ready = draft.title.trim() && content.valid;
  const pointLimit = pointLimits[draft.template];
  const editMilestone = (index,key,value)=>edit('milestones',draft.milestones.map((m,i)=>i===index?{...m,[key]:value}:m));
  const call = async (mode) => {
    if(inFlight.current||!ready||(mode==='insert'&&(!review||!approved)))return;
    inFlight.current=true; setBusy(mode); setError('');
    if(mode==='preview'){setReview(null);setApproved(false);}
    try {
      requestId.current??=crypto.randomUUID();
      const payload={...content.payload,requestId:requestId.current,
        ...(mode==='insert'?{confirm:true,fingerprint:review.fingerprint}:{})};
      const res=await fetch(`${getApiUrl()}/api/projects/${encodeURIComponent(projectId)}/astryx-slides/${mode}`,{
        method:'POST', headers:authHeaders({'Content-Type':'application/json'}), body:JSON.stringify(payload),
      });
      const data=await res.json();
      if(!res.ok){
        if(res.status===409){setReview(null);setApproved(false);}
        throw Error(typeof data.detail==='string'?data.detail:'Revise os campos e tente novamente.');
      }
      if(mode==='preview'){setReview(data);}
      else if(data.slide?.id){onInserted(data);onClose();}
      else throw Error('Não foi possível confirmar a resposta. Tente confirmar novamente para verificar a mesma inserção.');
    }catch(e){setError(e.message||'Não foi possível concluir.');}
    finally{inFlight.current=false;setBusy('');}
  };

  const field = (key,label,maxLength,placeholder,area=false,value=draft[key],onEdit=v=>edit(key,v)) => {
    const props={value,maxLength,placeholder,onChange:e=>onEdit(e.target.value),
      className:`block w-full rounded-md border bg-background p-2 text-sm ${area?'min-h-20':''}`};
    return <label className="block space-y-1 text-sm">{label}{area?<textarea {...props}/>:<input {...props}/>}</label>;
  };

  return <Dialog open onOpenChange={v=>{if(!v&&!inFlight.current)onClose();}}>
    <DialogContent className="!max-w-[1280px] w-[96vw] max-h-[94vh] overflow-y-auto">
      <DialogHeader><DialogTitle>Inserir slide Astryx</DialogTitle>
        <DialogDescription>Preencha o modelo sem editar HTML. Após confirmar, um slide é acrescentado ao final deste curso, sem criar outro projeto.</DialogDescription>
      </DialogHeader>
      <div className="grid gap-5 lg:grid-cols-[320px_minmax(0,1fr)]">
        <fieldset disabled={!!busy} className="space-y-3 min-w-0">
          <legend className="font-semibold mb-2">Escolha o modelo</legend>
          <div className="grid grid-cols-2 gap-2">
            {Object.entries(models).map(([id,[name,help]])=><button type="button" key={id} aria-pressed={draft.template===id}
              onClick={()=>edit('template',id)} className={`border rounded-lg text-left p-2.5 ${draft.template===id?'border-cyan-500 bg-cyan-600/15':'border-border'}`}>
              <strong className="block text-sm">{name}</strong><span className="text-xs text-muted-foreground">{help}</span>
            </button>)}
          </div>
          {field('title','Título do slide',160,'Ex.: Feedback sem julgamento')}
          {field('topic','Tema curto (opcional)',80,'Ex.: Comunicação no trabalho')}
          {draft.template==='cover'&&field('body','Apresentação',3600,'O que o aluno vai aprender?',true)}
          {draft.template==='explanation'&&field('body','Texto da explicação',EXPLANATION_LIMIT,'Escreva um parágrafo por linha.',true)}
          <AstryxExplanationAI active={draft.template==='explanation'} title={draft.title} topic={draft.topic}
            hasBody={!!draft.body.trim()} onUse={text=>edit('body',text)}/>
          {draft.template==='steps'&&<>
            {field('body','Introdução aos passos (opcional)',3600,'Quando usar esta sequência?',true)}
            {field('stepOne','Passo 1',400,'Ex.: Descreva o que observou.')}
            {field('stepTwo','Passo 2',400,'Ex.: Pergunte antes de concluir.')}
            {field('stepThree','Passo 3',400,'Ex.: Combine o próximo passo.')}
          </>}
          {draft.template==='comparison'&&<>
            {field('leftTitle','Título do primeiro cartão',100,'Ex.: Julgamento')}
            {field('leftText','Texto do primeiro cartão',900,'Ex.: Atribui uma intenção sem verificar.',true)}
            {field('rightTitle','Título do segundo cartão',100,'Ex.: Observação')}
            {field('rightText','Texto do segundo cartão',900,'Ex.: Descreve o que pode ser verificado.',true)}
          </>}
          {draft.template==='timeline'&&<>
            {draft.milestones.map((milestone,index)=><div key={index} className="space-y-2 rounded-lg border p-2">
              {field('label',`Data ou rótulo do marco ${index+1}`,80,'Ex.: Semana 1',false,milestone.label,v=>editMilestone(index,'label',v))}
              {field('text',`Descrição do marco ${index+1}`,360,'O que aconteceu ou vai acontecer?',true,milestone.text,v=>editMilestone(index,'text',v))}
              {draft.milestones.length>2&&<Button type="button" variant="outline" size="sm" onClick={()=>edit('milestones',draft.milestones.filter((_,i)=>i!==index))}>Remover marco {index+1}</Button>}
            </div>)}
            <Button type="button" variant="outline" size="sm" disabled={draft.milestones.length>=6} onClick={()=>edit('milestones',[...draft.milestones,emptyMilestone()])}>Adicionar marco</Button>
          </>}
          {draft.template==='case'&&<>
            {field('caseSituation','Situação do caso',420,'Quem está envolvido e qual é o desafio?',true)}
            {field('caseAction','Como agir',420,'Descreva uma ação possível e por que ela ajuda.',true)}
            {field('caseLearning','O que aprender',420,'Qual lição se aplica em outra situação?',true)}
          </>}
          {draft.template==='summary'&&field('keyMessage','Mensagem principal (opcional)',320,'O que você quer que o aluno lembre?',true)}
          {pointLimit&&<>
            {field(draft.template==='summary'?'summaryLines':'checklistLines',
              draft.template==='summary'?'Pontos-chave':'Itens do checklist',
              pointLimit*241,`Escreva de 2 a ${pointLimit} itens, um por linha.`,true)}
            <p className="text-xs text-muted-foreground">De 2 a {pointLimit} itens, até 240 caracteres por linha.
              {draft.template==='checklist'?' A lista é visual e não registra respostas.':''}</p>
            {(content.points.length>pointLimit||content.points.some(line=>line.length>240))&&
              <p className="text-xs text-red-500" role="alert">Há itens demais ou uma linha passou de 240 caracteres.</p>}
          </>}
          <label className="block space-y-1 text-sm">Tema visual<select aria-label="Tema visual do slide" value={draft.theme} onChange={e=>edit('theme',e.target.value)} className="block w-full rounded-md border bg-background p-2">
            <option value="course">Seguir o curso</option><option value="light">Claro</option><option value="dark">Escuro</option><option value="midnight">Azul-noturno</option>
          </select></label>
          <Button type="button" disabled={!ready||!!busy} onClick={()=>call('preview')}>{busy==='preview'?'Preparando…':'Preparar prévia — sem inserir'}</Button>
        </fieldset>
        <section aria-label="Prévia do slide Astryx" className="min-w-0 space-y-3 lg:sticky lg:top-0 lg:self-start">
          {review?<><p className="text-sm" role="status">Prévia · posição {review.position}, ao final do curso. Ainda não inserido.</p>
            <iframe title="Prévia Astryx — sem inserir" sandbox="allow-scripts" srcDoc={resolveAssetUrls(review.html)} className="block w-full h-[520px] rounded-lg border bg-background"/>
          </>:<div className="min-h-[320px] flex items-center justify-center rounded-lg border border-dashed p-7 text-center text-muted-foreground">
            {busy==='preview'?'Preparando a prévia…':'Escolha um modelo, escreva o conteúdo e prepare a prévia neste espaço.'}
          </div>}
          <p className="text-xs text-muted-foreground">Preparar a prévia e inserir o slide não usam créditos nem geram mídias. Os slides, perguntas e interações existentes não são alterados.</p>
        </section>
      </div>
      {error&&<p className="text-sm text-red-500" role="alert">{error}</p>}
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" aria-label="Confirmar prévia do novo slide" checked={approved} disabled={!review||!!busy} onChange={e=>setApproved(e.target.checked)}/> Revisei a prévia e quero incluir este slide no curso aberto.</label>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="outline" onClick={onClose} disabled={!!busy}>Cancelar sem inserir</Button>
        <Button type="button" disabled={!review||!approved||!!busy} onClick={()=>call('insert')}>{busy==='insert'?'Inserindo…':'Confirmar e inserir slide'}</Button>
      </div>
    </DialogContent>
  </Dialog>;
}
