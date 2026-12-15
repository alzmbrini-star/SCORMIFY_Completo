"""Explicit GET-only inventory and quotation, with existing owner/tenant fencing."""
import copy
from fastapi import Depends, HTTPException
from routes.auth import require_agent_access
from routes.deps import db

def register(router):
    @router.get('/agent/sessions/{session_id}/storyboard-inventory')
    async def inspect(session_id: str,user:dict=Depends(require_agent_access)):
        from routes.agent import _owned_diagnostic_session
        from services.simulator_permissions import restrict_config, restrict_structure
        from services.film_exchange import usd_brl_reference
        from services.llm_config import openai_text_model,simulator_generation_config
        from services.storyboard_inventory import inventory
        s=copy.deepcopy(await _owned_diagnostic_session(session_id,user))
        if not s.get('structure'):raise HTTPException(409,'Prepare a estrutura antes de consultar os lotes.')
        s['config']=restrict_config(s.get('config'),user)
        s['structure']=restrict_structure(s['structure'],user)
        provider,_,sim_model=simulator_generation_config()
        try:return await inventory(db,s,await usd_brl_reference(),openai_text_model(),sim_model,provider)
        except ValueError as exc:raise HTTPException(409,str(exc)) from exc
    return inspect
