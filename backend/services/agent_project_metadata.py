"""Resolve display metadata without mutating source content or the approved plan."""

def project_metadata(session):
    config = session.get('config') or {}
    analysis = session.get('analysis') or {}
    structure = session.get('structure') or {}

    def text(*values, default=''):
        return next((value for value in values if isinstance(value, str) and value.strip()), default)

    return {
        'name': text(config.get('title'), analysis.get('title'), structure.get('courseTitle'), default='Curso Gerado por IA'),
        'description': text(config.get('description'), analysis.get('summary'), structure.get('courseDescription')),
    }


def with_project_description(course, description):
    metadata={**(course.get('metadata') or {})}
    if metadata.get('description') is None:
        metadata['description']=description
    return {**course,'metadata':metadata}
