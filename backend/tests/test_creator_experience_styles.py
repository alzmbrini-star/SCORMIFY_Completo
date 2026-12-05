from unittest.mock import AsyncMock
import pytest
from services.creator_guide import topics_for,search_topics
from services.creator_tutor import answer_question

USER={'role':'super_admin','permissions':{'agent':True}}


def test_experience_comparison_documents_three_actual_modes_and_limits():
    topic=next(t for t in topics_for(USER) if t['id']=='experience-styles')
    text=' '.join(topic['steps'])
    for phrase in ['Configurar','Estilo da experiência','Slides premium variados','Jornada Visual Ilustrada',
                   'Percurso guiado com prática e projeto','Quiz tradicional','Avaliações interativas',
                   'autoverificação','não correção pedagógica automática','não Página Única',
                   'Storytelling','Astryx','não ativa','créditos','não altera slides']:
        assert phrase in text
    assert topic['link']['href']=='/agent'


@pytest.mark.parametrize('question',[
    'O que é Estilo da Experiência?',
    'Qual a diferença entre Slides premium variados e Jornada Visual Ilustrada?',
    'Quando escolher Percurso guiado com prática e projeto?',
    'Estilo da experiência é a mesma coisa que Storytelling e Astryx?',
])
def test_comparison_is_retrieved_for_users_questions(question):
    assert 'experience-styles' in [t['id'] for t in search_topics(question,topics_for(USER))]


@pytest.mark.asyncio
async def test_tutor_can_explain_comparison_without_live_ai_or_course_mutation():
    result=await answer_question('Qual a diferença entre os estilos da experiência?',USER,
                                generate=AsyncMock(return_value=None))
    assert result['mode']=='guide'
    for name in ['Slides premium variados','Jornada Visual Ilustrada','Percurso guiado']:
        assert name in result['answer']
    assert 'ops' not in result
