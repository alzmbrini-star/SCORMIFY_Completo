"""Explicit traditional Quiz renderer; never an empty illustrated assessment."""
import uuid

def render(spec,source,question_sink):
    if not isinstance(question_sink,list):raise ValueError('Banco de questões do Quiz tradicional indisponível.')
    questions=[]
    for item in spec.get('questions') or []:
        options=item.get('options') or []
        if item.get('type')!='single_choice' or not 2<=len(options)<=6 or sum(o.get('isCorrect') is True for o in options)!=1:
            raise ValueError('O Quiz tradicional requer alternativas e um gabarito único; não será convertido em Avaliação com Imagens.')
        ident='quiz_'+uuid.uuid4().hex
        questions.append({'id':ident,'type':'multiple_choice','text':item['prompt'],
            'alternatives':[{'id':o.get('id') or uuid.uuid4().hex,'text':o['text'],'isCorrect':o.get('isCorrect') is True} for o in options],
            'explanation':item.get('explanation',''),'points':item.get('points',1),
            'difficulty':item.get('difficulty',2),'learningObjective':item.get('learningObjective',''),
            'reinforcement':item.get('reinforcement',''),'tags':[source.get('moduleName') or source.get('title','')]})
    if not questions:raise ValueError('O Quiz tradicional não retornou questões.')
    question_sink.extend(questions);ids=[q['id'] for q in questions]
    element={'id':uuid.uuid4().hex,'type':'quiz','x':120,'y':100,'width':1680,'height':820,'startTime':0,
        'quizConfig':{'id':uuid.uuid4().hex,'title':source['title'],'questionIds':ids,'questionCount':len(ids),
            'fontSize':24,'shuffleQuestions':False,'shuffleAlternatives':False,'showFeedback':True,
            'showExplanation':True,'passingScore':60,'maxAttempts':0,'adaptiveMode':False}}
    return element,ids
