"""Exact local reuse of same-module saved quiz questions, never a provider call."""
import copy

def proposal(storyboard):
    from services.ai_agent import _interactive_html_is_functional
    slides=storyboard.get('slides') or [];result=[]
    for gi,game in enumerate(slides):
        if game.get('type')!='game':continue
        saved=next((e.get('htmlContent') or e.get('content') or '' for e in game.get('elements',[]) if e.get('type')=='html'),'')
        if _interactive_html_is_functional(saved,'game'):continue
        questions=[];sources=[]
        for si,slide in enumerate(slides):
            if slide.get('type')!='quiz' or not game.get('moduleName') or slide.get('moduleName')!=game['moduleName']:continue
            for qi,q in enumerate(slide.get('quizQuestions') or []):
                alternatives=q.get('alternatives') or []
                correct=[i for i,a in enumerate(alternatives) if a.get('isCorrect') is True]
                text=q.get('text') or q.get('question') or q.get('prompt')
                if not text or len(alternatives)<2 or len(correct)!=1 or not all(a.get('text') for a in alternatives):continue
                ident=f'saved-quiz-{si}-{qi}'
                questions.append({'id':ident,'question':text,'alternatives':[{'id':str(i),'text':a['text']} for i,a in enumerate(alternatives)],
                                  'correctAnswer':str(correct[0]),'explanation':q.get('explanation') or '',
                                  'difficulty':q.get('difficulty') or 'medio','topic':game['moduleName']})
                sources.append({'slide':si+1,'title':slide.get('title','Quiz'),'question':qi+1})
        if not questions:raise ValueError('O jogo não tem perguntas completas salvas em quizzes do mesmo módulo. Revise antes de produzir; nenhuma chamada paga.')
        result.append({'gameIndex':gi,'title':game.get('title','Jogo'),'questions':copy.deepcopy(questions[:8]),'sources':sources[:8]})
    return result
