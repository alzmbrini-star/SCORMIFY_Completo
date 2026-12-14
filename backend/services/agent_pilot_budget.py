"""Single-attempt pilot text reservations, before any provider dispatch."""
import contextvars
import json
import re
from decimal import Decimal

active_pilot_budget=contextvars.ContextVar('active_pilot_budget',default=None)


class PilotTextBudget:
    def __init__(self,approval,record):
        self.text=approval['estimate']['storyboard'];self.record=record
        self.limit=Decimal(str(approval['ceilingBrl']))/Decimal(str(approval['estimate']['exchange']['rate']))
        self.used=Decimal(0);self.operations=set();self.failed=False

    def reserve(self,op,provider,model,messages,max_tokens):
        import tiktoken
        key=re.sub(r'_r\d+$','',op)
        key=re.sub(r'_(assessment|guided|game_plan)_(\d+)_\d+$',r'_\1_\2',key)
        if self.failed or key in self.operations:
            self.failed=True;raise ValueError('A tentativa paga desse lote já foi enviada. Sem repetição automática no piloto.')
        if provider!='openai' or model!=self.text['model'] or any(not isinstance(m.get('content'),str) for m in messages):
            self.failed=True;raise ValueError('O provedor ou modalidade não corresponde ao orçamento do piloto.')
        tokens=len(tiktoken.get_encoding('o200k_base').encode(json.dumps(messages,ensure_ascii=False)))+64
        price=Decimal(str(self.text['unitUsd']))
        if tokens>self.text['inputTokenCap'] or max_tokens>self.text['outputTokenCap'] or len(self.operations)>=self.text['quantity'] or self.used+price>self.limit:
            self.failed=True;raise ValueError('O pedido ultrapassa a provisão aprovada. Nenhuma nova chamada foi enviada.')
        self.record({'operation':key,'reservedUsd':float(price),'inputTokens':tokens,'maxOutputTokens':max_tokens,'status':'reserved_before_send'})
        self.operations.add(key);self.used+=price


async def consume_storyboard(db,s,user_id):
    if not s.get('pilot'):return
    from services.agent_pilot import assert_scope,storyboard_revision
    from fastapi import HTTPException
    from datetime import datetime,timezone
    assert_scope(s)
    approval=s.get('pilotStoryboardApproval') or {}
    if approval.get('revision')!=storyboard_revision(s) or approval.get('consumedAt'):
        raise HTTPException(409,'Aprove o orçamento do Storyboard deste piloto antes de gerar. Uma tentativa consumida não é repetida automaticamente.')
    stamp=datetime.now(timezone.utc).isoformat()
    result=await db.agent_sessions.update_one({'id':s['id'],'userId':user_id,'step':s.get('step'),
        'pilotStoryboardApproval.id':approval.get('id'),'pilotStoryboardApproval.consumedAt':{'$exists':False}},
        {'$set':{'pilotStoryboardApproval.consumedAt':stamp}})
    if result.matched_count!=1:raise HTTPException(409,'Outra execução já usou essa aprovação. Aguarde o resultado salvo.')
    approval['consumedAt']=stamp


def recorder(db,s):
    def record(event):
        approval=s['pilotStoryboardApproval']
        result=db.agent_sessions.update_one({'id':s['id'],'userId':s['userId'],
            'pilotStoryboardApproval.id':approval['id'],'pilotPaidOperations.operation':{'$ne':event['operation']}},
            {'$push':{'pilotPaidOperations':event}})
        if result.matched_count!=1:raise ValueError('Não foi possível reservar a operação; nenhuma chamada foi enviada.')
    return record
