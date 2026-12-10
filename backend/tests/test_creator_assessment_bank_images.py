from services.creator_guide import topics_for

def test_assessment_image_refresh_guide_is_explicit_and_safe():
    topic = next(t for t in topics_for({'role':'editor'}, '/editor/course') if t['id'] == 'assessment')
    steps = ' '.join(topic['steps'])
    for text in ['Atualizar imagens do Banco', 'Confirmar atualização das imagens', 'identificador exato', 'Cancelar', 'pontuação', 'Não usa IA', 'reexportação']:
        if text == 'reexportação':
            assert 'nova exportação' in steps
        else:
            assert text in steps
