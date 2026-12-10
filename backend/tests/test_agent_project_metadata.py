import ast
import copy
from pathlib import Path
import pytest
from models import Project
from services.agent_project_metadata import project_metadata
from services.agent_generation_budget import revision


@pytest.mark.parametrize('description', [None, '', '   '])
def test_empty_description_uses_saved_structure_without_changing_approval(description):
    session = {'config': {'title': 'Original', 'description': description}, 'analysis': {'summary': None},
               'structure': {'courseDescription': 'Conteúdo original organizado.'},
               'storyboard': {'slides': [{'id': 'original', 'elements': [{'content': '<p>Fonte original</p>'}]}]},
               'generationBudgetApproval': {'id': 'same', 'ceilingBrl': 10.74}, 'generationPaidOperations': []}
    before = copy.deepcopy(session)
    approved_revision = revision(session)
    metadata = project_metadata(session)
    project = Project(**metadata)
    assert project.description == 'Conteúdo original organizado.' and project.name == 'Original'
    assert session == before and revision(session) == approved_revision


@pytest.mark.parametrize('session', [{}, {'config': None, 'analysis': None, 'structure': None},
    {'config': {'title': None, 'description': None}, 'analysis': {'title': None, 'summary': None}},
    {'config': {'title': [], 'description': {}}, 'analysis': {'summary': 12}}])
def test_absent_metadata_creates_valid_project_without_ai(session):
    metadata = project_metadata(session)
    assert metadata == {'name': 'Curso Gerado por IA', 'description': ''}
    assert Project(**metadata).description == ''


def test_valid_author_text_is_not_rewritten_or_trimmed():
    session = {'config': {'title': ' Nome ', 'description': 'Descrição\noriginal  '},
               'analysis': {'title': 'Outro', 'summary': 'Outra'}}
    assert project_metadata(session) == {'name': ' Nome ', 'description': 'Descrição\noriginal  '}


def test_actual_generation_worker_uses_metadata_before_project_creation_and_provider():
    tree = ast.parse((Path(__file__).parents[1] / 'routes/agent.py').read_text(encoding='utf-8'))
    route = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'agent_generate_course')
    worker = next(n for n in ast.walk(route) if isinstance(n, ast.FunctionDef) and n.name == '_sync_generate_course')
    calls = list(ast.walk(worker))
    line = lambda name: min(n.lineno for n in calls if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name)
    assert line('project_metadata') < line('Project') < line('generate_course_from_storyboard')
