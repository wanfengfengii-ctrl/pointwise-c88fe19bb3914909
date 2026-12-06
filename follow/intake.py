import json
from dataclasses import dataclass

from follow.store import follow_transaction
from rehearsal_api import BusinessError, canonical, fields, integer, record_id, route_name, text


@dataclass(frozen=True)
class ReceivedIssue:
    receipt_id: int
    scene: str
    curtain: str
    proof_id: int
    route: str
    issue_no: int
    payload: dict

    def source(self):
        return {
            'receipt_id': self.receipt_id, 'scene': self.scene, 'curtain': self.curtain,
            'proof_id': self.proof_id, 'route': self.route, 'issue_no': self.issue_no,
        }

    @property
    def pages(self):
        return self.payload['pages']


def _validate_payload(payload):
    fields(payload, ('version', 'scene', 'curtain', 'proof_id', 'route', 'draft_id', 'issue_no', 'pages'))
    if integer(payload['version'], 'version') != 1:
        raise BusinessError('issue_version', 'This receiver accepts version 1 issues.')
    for key in ('scene', 'curtain'):
        text(payload[key], key)
    for key in ('proof_id', 'draft_id', 'issue_no'):
        record_id(payload[key], key)
    route_name(payload['route'])
    pages = payload['pages']
    if not isinstance(pages, list) or not pages:
        raise BusinessError('invalid_issue', 'The issue needs at least one page.')
    previous_beat = None
    for number, page in enumerate(pages, 1):
        fields(page, ('page', 'cues'))
        if integer(page['page'], 'page') != number:
            raise BusinessError('invalid_issue', 'Issue pages must be consecutive from one.')
        cues = page['cues']
        if not isinstance(cues, list) or not cues:
            raise BusinessError('invalid_issue', 'Each issue page must carry at least one cue.')
        for slot, cue in enumerate(cues, 1):
            fields(cue, ('slot', 'name', 'beat', 'text'))
            if integer(cue['slot'], 'slot') != slot:
                raise BusinessError('invalid_issue', 'Cue slots must be consecutive from one on each page.')
            beat = integer(cue['beat'], 'beat')
            if previous_beat is not None and beat < previous_beat:
                raise BusinessError('invalid_issue', 'Cue beats must be in order.')
            previous_beat = beat
            text(cue['name'], 'name')
            text(cue['text'], 'text')


def _layout(payload):
    return [[(cue['name'], cue['beat']) for cue in page['cues']] for page in payload['pages']]


def _from_row(row):
    values = dict(row)
    values['payload'] = json.loads(values['payload'])
    return ReceivedIssue(**values)


def intake(db, scene, payload):
    text(scene, 'scene')
    _validate_payload(payload)
    if payload['scene'] != scene:
        raise BusinessError('wrong_scene', 'The issue belongs to a different scene.', 409)
    curtain = payload['curtain']
    route = payload['route']
    proof_id = payload['proof_id']
    issue_no = payload['issue_no']
    encoded = canonical(payload)
    with follow_transaction(db):
        previous = db.execute(
            'SELECT * FROM received_issues WHERE route = ? AND issue_no = ?', (route, issue_no)
        ).fetchone()
        if previous is not None:
            if previous['payload'] != encoded:
                raise BusinessError('redelivery_conflict', 'This issue identity has different frozen content.', 409)
            return _from_row(previous).source()
        reference = db.execute('''
            SELECT payload FROM received_issues WHERE scene = ? AND curtain = ? AND proof_id = ?
            ORDER BY receipt_id LIMIT 1
        ''', (scene, curtain, proof_id)).fetchone()
        if reference is not None and _layout(json.loads(reference['payload'])) != _layout(payload):
            raise BusinessError('proof_layout_conflict', 'The incoming layout disagrees with the received proof.', 409)
        receipt_id = db.execute('''
            INSERT INTO received_issues (scene, curtain, proof_id, route, issue_no, payload)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (scene, curtain, proof_id, route, issue_no, encoded)).lastrowid
        return ReceivedIssue(receipt_id, scene, curtain, proof_id, route, issue_no, payload).source()


def read_received_issue(db, receipt_id):
    record_id(receipt_id, 'receipt_id')
    row = db.execute('SELECT * FROM received_issues WHERE receipt_id = ?', (receipt_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_receipt', 'The received issue was not found.', 404)
    return _from_row(row)


def list_received_issues(db, scene, curtain):
    rows = db.execute('''
        SELECT * FROM received_issues WHERE scene = ? AND curtain = ? ORDER BY receipt_id
    ''', (scene, curtain))
    return [_from_row(row) for row in rows]
