"""Local source text extraction; never converts a presentation or calls a provider."""
import io

def extract_text(data):
    from services.slidekiln import MAX_INPUT,safe_zip
    if not data or len(data)>MAX_INPUT:raise ValueError('Envie um PPTX de até 32 MB.')
    files=safe_zip(data)
    if 'ppt/presentation.xml' not in files:raise ValueError('Arquivo PPTX inválido.')
    try:
        from pptx import Presentation
        deck=Presentation(io.BytesIO(data))
        if not 1<=len(deck.slides)<=500:raise ValueError('Envie de 1 a 500 slides.')
        def paragraphs(shapes):
            for shape in shapes:
                if hasattr(shape,'shapes'):yield from paragraphs(shape.shapes)
                elif shape.has_table:
                    for row in shape.table.rows:yield '\t'.join(c.text for c in row.cells)
                elif shape.has_text_frame:yield shape.text
        result=[]
        for slide in deck.slides:
            result.extend(paragraphs(slide.shapes))
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                result.append(slide.notes_slide.notes_text_frame.text)
        return '\n\n'.join(t for t in result if t)
    except Exception as exc:
        raise ValueError('Não foi possível ler o PPTX localmente. Confira o arquivo original; nenhuma conversão foi enviada.') from exc
