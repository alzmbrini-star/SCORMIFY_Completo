"""Short Editor requests, durable status, and one lightweight async text request.

No startup replay: a lost process can never automatically repeat a paid call.
"""
import asyncio
import httpx
from fastapi import HTTPException

TASKS=set()

async def single_text(system,user,session_key):
    from services.llm_config import require_openai_api_key,openai_text_model
    payload={'model':openai_text_model(),'messages':[{'role':'system','content':system},{'role':'user','content':user}],
             'response_format':{'type':'json_object'},'max_completion_tokens':4500}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45,connect=10),transport=httpx.AsyncHTTPTransport(retries=0)) as client:
            response=await client.post('https://api.openai.com/v1/chat/completions',headers={'Authorization':'Bearer '+require_openai_api_key()},json=payload)
        if response.status_code!=200:raise HTTPException(502,'A IA de texto não concluiu a proposta. Não haverá repetição automática.')
        if len(response.content)>600000:raise ValueError('Resposta excede o limite.')
        result=response.json()
        if result['choices'][0].get('finish_reason')!='stop':raise ValueError('Resposta de texto incompleta.')
        text=result['choices'][0]['message']['content']
        if not isinstance(text,str):raise ValueError('Resposta sem texto.')
        return text
    except httpx.TimeoutException:raise HTTPException(504,'A consulta de texto excedeu o prazo. Não repetiremos a chamada.')
    except (httpx.HTTPError,ValueError,KeyError,IndexError,TypeError):raise HTTPException(502,'A consulta de texto foi interrompida ou retornou dados inválidos. Não repetiremos a chamada.')

def launch(db,pid,job_id,work):
    async def run():
        state='completed';message='Prévia salva; recupere sem IA para revisar.'
        try:await work()
        except asyncio.CancelledError:
            state='interrupted';message='O processamento foi interrompido; nenhuma nova chamada será iniciada.'
        except Exception as exc:
            state='failed';message=exc.detail if isinstance(exc,HTTPException) else 'A preparação falhou. Nada foi aplicado; não haverá nova tentativa automática.'
        finally:
            await db.projects.update_one({'id':pid,'editorPracticeJob.id':job_id,'editorPracticeJob.state':'running'},
                {'$set':{'editorPracticeJob.state':state,'editorPracticeJob.message':message}})
    task=asyncio.create_task(run());TASKS.add(task);task.add_done_callback(TASKS.discard)
