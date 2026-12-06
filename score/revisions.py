import json

from rehearsal_api import BusinessError, ROUTES, canonical, fields, record_id, text
from score.actions import read_action_score, save_action_score
from score.routes import save_route_draft
from score.scenes import read_curtain, register_scene
from score.store import hall_transaction


CURTAIN_DETAILS = ('scene_title', 'curtain_title', 'position')


def apply_revision(db, data):
    fields(data, ('scene', 'curtain'), CURTAIN_DETAILS + ('actions', 'score_id', 'drafts'))
    scene = text(data['scene'], 'scene')
    curtain = text(data['curtain'], 'curtain')
    has_actions = 'actions' in data
    if has_actions == ('score_id' in data):
        raise BusinessError('invalid_input', 'Supply either actions or score_id.')
    drafts = fields(data.get('drafts', {}), optional=ROUTES)
    if not has_actions and not drafts:
        raise BusinessError('invalid_input', 'A revision using an existing score needs a route draft.')

    if any(key in data for key in CURTAIN_DETAILS):
        if not all(key in data for key in CURTAIN_DETAILS):
            raise BusinessError('invalid_input', 'Supply both titles and the curtain position together.')
        register_scene(db, scene, data['scene_title'], curtain, data['curtain_title'], data['position'])
    else:
        read_curtain(db, scene, curtain)

    if has_actions:
        score = save_action_score(db, scene, curtain, data['actions'])
    else:
        score = read_action_score(db, data['score_id'])
        if (score.scene, score.curtain) != (scene, curtain):
            raise BusinessError('score_scope', 'The score belongs to another scene or curtain.')

    draft_ids = {}
    for route in ROUTES:
        if route in drafts:
            draft_ids[route] = save_route_draft(db, score, route, drafts[route]).draft_id
    revision_id = db.execute(
        'INSERT INTO revisions (score_id, drafts) VALUES (?, ?)',
        (score.score_id, canonical(draft_ids)),
    ).lastrowid
    return {
        'revision_id': revision_id, 'scene': scene, 'curtain': curtain,
        'score_id': score.score_id, 'drafts': draft_ids,
    }


def revise(db, data):
    with hall_transaction(db):
        return apply_revision(db, data)


def read_revision(db, revision_id):
    record_id(revision_id, 'revision_id')
    row = db.execute('''
        SELECT r.revision_id, r.score_id, r.drafts, s.scene, s.curtain
        FROM revisions AS r JOIN action_scores AS s ON s.score_id = r.score_id
        WHERE r.revision_id = ?
    ''', (revision_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_revision', 'The revision was not found.', 404)
    result = dict(row)
    result['drafts'] = json.loads(row['drafts'])
    return result
