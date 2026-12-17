"""Single-use, persistently reserved text-only storyboard dispatch envelope."""
import hashlib,json,re,base64,io,math
from decimal import Decimal

class StoryboardSpendBudget:
    no_media=True
    preserve_declared_types=True
    def __init__(self,approval,record,result_record,lookup=None,conceptual_only=False):
        self.approval=approval;self.record=record;self.result_record=result_record
        self.batch=None;self.simulator=False;self.failed=False;self.operations=set();self.batch_stages=set()
        self.lookup=lookup
        self.conceptual_only=conceptual_only
    def enter_batch(self,index,source):
        self.check();self.batch=index;self.simulator=any(s.get('type')=='simulator' for s in source);self.batch_stages=set()
        if self.conceptual_only and any(s.get('type') not in {'simulator','summary'} for s in source):
            self.failed=True;raise ValueError('Conclusão conceitual permite somente simulador salvo e resumo; outros lotes não serão gerados.')
        if index not in self.approval['missingBatches']:
            self.failed=True;raise ValueError('Este lote não faz parte dos faltantes aprovados; nenhum envio autorizado.')
        self.plan=next((p for p in self.approval['quote']['dispatchPlan'] if p['batch']==index),None)
        self.prior_stages={d['stage'] for d in self.approval.get('dispatches',[]) if d.get('batch')==index}
        if self.plan is None and not all(s.get('sourceImageOnly') for s in source):
            self.failed=True;raise ValueError('Lote sem provisão específica; nenhum envio autorizado.')
    def check(self):
        if self.failed:raise ValueError('Execução protegida interrompida. Sem novas chamadas ou repetição automática.')
    def stage(self,op):
        return re.sub(r'-\d+(?=-|$)','',op) if self.simulator else 'single-text-stage'
    def cached(self,op,provider,model):
        self.check()
        if self.batch is None or provider!='openai' or model!='gpt-4o':return False,None
        stage=self.stage(op)
        operation=hashlib.sha256(f'{self.batch}:{stage}'.encode()).hexdigest()
        if operation not in self.approval.get('operations',[]):return False,None
        if stage in self.batch_stages:
            self.failed=True;raise ValueError('Etapa já consultada nesta retomada; não haverá nova tentativa.')
        saved=self.lookup(operation) if self.lookup else None
        if not isinstance(saved,str):
            self.failed=True;raise ValueError('Etapa já enviada sem resposta recuperável. Reenvio bloqueado.')
        self.batch_stages.add(stage)
        return True,saved
    def reserve(self,op,provider,model,messages,max_tokens,request_metadata=None):
        import tiktoken
        self.check()
        # A regular batch has exactly one authorized send. Simulator stages have
        # distinct semantic suffixes, but attempt numbers never authorize retries.
        stage=self.stage(op)
        if self.conceptual_only and self.simulator:
            self.failed=True;raise ValueError('Simulador conceitual usa somente regras salvas; nenhum envio autorizado.')
        if self.batch is None or not self.plan or stage in self.batch_stages or stage in self.prior_stages or len(self.prior_stages|self.batch_stages)>=self.plan['maximumStages']:
            self.failed=True;raise ValueError('Etapa já enviada ou quantidade de etapas excedida. Nenhuma chamada repetida.')
        if provider!='openai' or model!='gpt-4o':
            self.failed=True;raise ValueError('Somente texto GPT-4o está autorizado; mídias e outras modalidades bloqueadas.')
        tokens=128
        try:
            from PIL import Image
            encoder=tiktoken.get_encoding('o200k_base')
            if request_metadata:tokens+=len(encoder.encode(json.dumps(request_metadata,ensure_ascii=False)))
            for message in messages:
                content=message.get('content')
                if isinstance(content,str):tokens+=len(encoder.encode(content))+16;continue
                if not self.plan.get('validationFrames') or not isinstance(content,list):raise ValueError('Modalidade não autorizada.')
                for part in content:
                    if part.get('type')=='text':tokens+=len(encoder.encode(part.get('text','')));continue
                    url=(part.get('image_url') or {}).get('url','')
                    if part.get('type')!='image_url' or not url.startswith('data:image/png;base64,') or len(url)>6*1024*1024:raise ValueError('Somente quadros PNG locais para revisão.')
                    with Image.open(io.BytesIO(base64.b64decode(url.split(',',1)[1],validate=True))) as frame:
                        w,h=frame.size
                    if not 64<=w<=4096 or not 64<=h<=4096 or max(w,h)/min(w,h)>8:raise ValueError('Quadro fora do limite seguro.')
                    # Conservative allowance for the bounded local review frame,
                    # including provider rescaling. Never treat base64 bytes as text tokens.
                    tokens+=20000
        except Exception:
            self.failed=True;raise ValueError('Entrada fora da modalidade ou dos limites aprovados; nenhum envio.')
        if tokens>self.plan['inputTokenCap'] or type(max_tokens) is not int or not 1<=max_tokens<=self.plan['outputTokenCap']:
            self.failed=True;raise ValueError('O envio ultrapassa os limites de tokens aprovados. Nenhuma chamada iniciada.')
        operation=hashlib.sha256(f'{self.batch}:{stage}'.encode()).hexdigest()
        try:self.record(operation,{'batch':self.batch,'stage':stage,'inputTokens':tokens,'maxOutputTokens':max_tokens,'reservedMicroUsd':self.plan['unitMicroUsd']})
        except Exception:
            self.failed=True;raise
        self.operations.add(operation);self.batch_stages.add(stage)
        return operation
    def received(self,operation,text):
        try:self.result_record(operation,text)
        except Exception:
            self.failed=True;raise

def callbacks(database,session_id,approval,run_id,structure=None,field='storyboardSpendApproval',config=None):
    if field not in ('storyboardSpendApproval','partialStoryboardApproval'):raise ValueError('Registro de aprovação inválido.')
    def record(operation,meta):
        maximum=approval['quote']['maximumCalls']
        fx=Decimal(str(approval['quote']['exchange']['rate']))
        limit=int(Decimal(str(approval['ceilingBrl']))/fx*1000000)
        price=meta['reservedMicroUsd']
        if price>limit:
            raise ValueError('O teto em reais não cobre a reserva; nenhum envio autorizado.')
        guard={'id':session_id,'userId':approval['ownerId'],
            'storyboardRunId':run_id,'step':'storyboarding',field+'.id':approval['id'],
            field+'.operations':{'$ne':operation},field+'.reservedCalls':{'$lt':maximum},
            field+'.reservedMicroUsd':{'$lte':limit-price}}
        if structure is not None:guard['structure']=structure
        if config is not None:guard['config']=config
        result=database.agent_sessions.update_one(guard,
            {'$inc':{field+'.reservedCalls':1,field+'.reservedMicroUsd':price},
             '$push':{field+'.operations':operation,field+'.dispatches':dict(meta,operation=operation)}})
        if result.matched_count!=1:raise ValueError('Operação já reservada, teto atingido ou sessão alterada; sem envio.')
    def received(operation,text):
        if not isinstance(text,str) or len(text.encode('utf-8'))>8*1024*1024:raise ValueError('Resposta fora do limite seguro de persistência; não repetir.')
        ident=approval['id']+':'+operation
        database.agent_storyboard_dispatches.update_one({'_id':ident},{'$setOnInsert':{
            'sessionId':session_id,'ownerId':approval['ownerId'],'approvalId':approval['id'],
            'operation':operation,'response':text}},upsert=True)
    return record,received

def lookup_callback(database,session_id,approval):
    def lookup(operation):
        saved=database.agent_storyboard_dispatches.find_one({'_id':approval['id']+':'+operation,
            'sessionId':session_id,'ownerId':approval['ownerId'],'approvalId':approval['id']},{'response':1})
        return saved.get('response') if saved else None
    return lookup
