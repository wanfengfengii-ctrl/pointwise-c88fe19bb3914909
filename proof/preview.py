import json
from dataclasses import asdict, dataclass

from proof.coverage import check_coverage
from proof.pagination import fill_route_pages, paginate_occurrences
from rehearsal_api import BusinessError, ROUTES, canonical, integer, record_id, text
from score.actions import ordered_occurrences, read_action_score
from score.routes import read_route_draft
from score.scenes import read_curtain
from score.store import hall_transaction


@dataclass(frozen=True)
class ProofPreview:
    proof_id: int
    scene: str
    curtain: str
    score_id: int
    draft_ids: dict
    page_size: int
    occurrences: list
    pages: dict
    missing: list
    approvable: bool


def ensure_preview_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS proof_previews (
            proof_id INTEGER PRIMARY KEY,
            snapshot TEXT NOT NULL
        )
    ''')


def preview(db, scene, curtain, left_draft, right_draft, page_size):
    text(scene, 'scene')
    text(curtain, 'curtain')
    integer(page_size, 'page_size', 1)
    with hall_transaction(db):
        read_curtain(db, scene, curtain)
        drafts = {'left': read_route_draft(db, left_draft), 'right': read_route_draft(db, right_draft)}
        score_id = drafts['left'].score_id
        for route, draft in drafts.items():
            if (draft.scene, draft.curtain, draft.route, draft.score_id) != (scene, curtain, route, score_id):
                raise BusinessError('draft_scope', 'The preview needs one draft per route from the same score and curtain.')
        occurrences = ordered_occurrences(read_action_score(db, score_id))
        coverage = check_coverage(occurrences, drafts)
        mapping = paginate_occurrences(occurrences, page_size)
        snapshot = {
            'scene': scene, 'curtain': curtain, 'score_id': score_id,
            'draft_ids': {route: drafts[route].draft_id for route in ROUTES},
            'page_size': page_size, 'occurrences': [asdict(item) for item in occurrences],
            'pages': {route: fill_route_pages(mapping, drafts[route]) for route in ROUTES},
            'missing': coverage.missing, 'approvable': coverage.approvable,
        }
        proof_id = db.execute(
            'INSERT INTO proof_previews (snapshot) VALUES (?)', (canonical(snapshot),)
        ).lastrowid
        return ProofPreview(proof_id, **snapshot)


def read_preview(db, proof_id):
    record_id(proof_id, 'proof_id')
    row = db.execute('SELECT snapshot FROM proof_previews WHERE proof_id = ?', (proof_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_proof', 'The preview was not found.', 404)
    return ProofPreview(proof_id, **json.loads(row['snapshot']))
