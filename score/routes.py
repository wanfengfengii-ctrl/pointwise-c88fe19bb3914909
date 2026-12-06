import json
from dataclasses import dataclass

from rehearsal_api import BusinessError, canonical, record_id, route_name, text


@dataclass(frozen=True)
class RouteDraft:
    draft_id: int
    scene: str
    curtain: str
    score_id: int
    route: str
    cues: dict[str, str | None]


def validate_cue_references(score, cues):
    if not isinstance(cues, dict):
        raise BusinessError('invalid_input', 'Route cues must be an object keyed by occurrence.')
    known = {item.occurrence_id for item in score.actions}
    for occurrence_id, cue in cues.items():
        text(occurrence_id, 'occurrence_id')
        if occurrence_id not in known:
            raise BusinessError('unknown_occurrence', f'{occurrence_id} is outside the selected score.')
        if cue is not None and not isinstance(cue, str):
            raise BusinessError('invalid_input', 'Cue text must be text or null.')
        if cue is not None and cue.strip():
            text(cue, 'cue')


def save_route_draft(db, score, route, cues):
    route_name(route)
    validate_cue_references(score, cues)
    draft_id = db.execute(
        'INSERT INTO route_drafts (score_id, route, cues) VALUES (?, ?, ?)',
        (score.score_id, route, canonical(cues)),
    ).lastrowid
    return RouteDraft(draft_id, score.scene, score.curtain, score.score_id, route, dict(cues))


def read_route_draft(db, draft_id):
    record_id(draft_id, 'draft_id')
    row = db.execute('''
        SELECT d.draft_id, d.score_id, d.route, d.cues, s.scene, s.curtain
        FROM route_drafts AS d JOIN action_scores AS s ON s.score_id = d.score_id
        WHERE d.draft_id = ?
    ''', (draft_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_draft', 'The route draft was not found.', 404)
    return RouteDraft(
        row['draft_id'], row['scene'], row['curtain'], row['score_id'], row['route'],
        json.loads(row['cues']),
    )
