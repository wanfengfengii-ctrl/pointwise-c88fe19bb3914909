import json
from dataclasses import asdict, dataclass

from follow.intake import ReceivedIssue
from follow.pages import make_page_receipt
from follow.store import append_page_receipt, follow_transaction, load_page_receipt, load_session_row
from rehearsal_api import BusinessError, StatusResponse, canonical, fields, record_id, text


PASS_FIELDS = (
    'class_pass_id', 'scene', 'curtain', 'proof_id', 'left_issue_no', 'right_issue_no',
    'desk_ids', 'learner_id', 'last_mode',
)
DESK_FIELDS = PASS_FIELDS + ('last_desk',)
NAMED_FIELDS = PASS_FIELDS + ('last_learner_id',)


@dataclass(frozen=True)
class Admission:
    class_pass_id: int
    desk_id: str
    learner_id: str
    category: str

    def view(self):
        return asdict(self)


def _validate_class_pass(payload):
    mode = payload.get('last_mode')
    if mode == 'desk':
        allowed = DESK_FIELDS
    elif mode == 'named':
        allowed = NAMED_FIELDS
    else:
        raise BusinessError('invalid_input', 'last_mode must be desk or named.')
    fields(payload, allowed)
    record_id(payload['class_pass_id'], 'class_pass_id')
    text(payload['scene'], 'scene')
    text(payload['curtain'], 'curtain')
    record_id(payload['proof_id'], 'proof_id')
    record_id(payload['left_issue_no'], 'left_issue_no')
    record_id(payload['right_issue_no'], 'right_issue_no')
    desk_ids = payload['desk_ids']
    if not isinstance(desk_ids, list) or len(desk_ids) != 2 or any(
            not isinstance(desk_id, str) or not desk_id.strip() for desk_id in desk_ids) or len(set(desk_ids)) != 2:
        raise BusinessError('invalid_input', 'desk_ids must be two distinct nonblank identifiers.')
    text(payload['learner_id'], 'learner_id')
    if mode == 'desk':
        text(payload['last_desk'], 'last_desk')
        if payload['last_desk'] not in desk_ids:
            raise BusinessError('invalid_input', 'last_desk must be one of desk_ids.')
    else:
        text(payload['last_learner_id'], 'last_learner_id')


def _read_pass(db, class_pass_id):
    row = db.execute(
        'SELECT desk_id, payload FROM class_passes WHERE class_pass_id = ?', (class_pass_id,)
    ).fetchone()
    if row is None:
        return None
    return row['desk_id'], json.loads(row['payload'])


def _find_receipt(db, route, issue_no, proof_id, scene, curtain):
    row = db.execute('''
        SELECT * FROM received_issues
        WHERE route = ? AND issue_no = ? AND proof_id = ? AND scene = ? AND curtain = ?
    ''', (route, issue_no, proof_id, scene, curtain)).fetchone()
    return row


def _issue(row):
    return ReceivedIssue(
        receipt_id=row['receipt_id'], scene=row['scene'], curtain=row['curtain'],
        proof_id=row['proof_id'], route=row['route'], issue_no=row['issue_no'],
        payload=json.loads(row['payload']),
    )


def intake_class_pass(db, desk_id, scene, payload):
    if desk_id is None:
        raise BusinessError('wrong_desk', 'This desk is not configured for class passes.', 409)
    text(scene, 'scene')
    _validate_class_pass(payload)
    if scene != payload['scene']:
        raise BusinessError('wrong_scene', 'The class pass belongs to a different scene.', 409)
    if desk_id not in payload['desk_ids']:
        raise BusinessError('wrong_desk', 'The class pass is not addressed to this desk.', 409)
    class_pass_id = payload['class_pass_id']
    encoded = canonical(payload)
    with follow_transaction(db):
        previous = _read_pass(db, class_pass_id)
        if previous is not None:
            stored_desk, stored = previous
            if stored_desk != desk_id or canonical(stored) != encoded:
                raise BusinessError(
                    'class_pass_conflict',
                    'The class pass number already holds different content at this desk.',
                    409,
                )
            return {'class_pass_id': class_pass_id, 'desk_id': desk_id}
        db.execute(
            'INSERT INTO class_passes (class_pass_id, desk_id, payload) VALUES (?, ?, ?)',
            (class_pass_id, desk_id, encoded),
        )
        return {'class_pass_id': class_pass_id, 'desk_id': desk_id}


def _admission_rows(db, class_pass_id, desk_id):
    rows = db.execute('''
        SELECT class_pass_id, desk_id, learner_id, category
        FROM admissions WHERE class_pass_id = ? AND desk_id = ?
    ''', (class_pass_id, desk_id))
    return [Admission(**dict(row)).view() for row in rows]


def read_desk_class_pass(db, class_pass_id):
    record_id(class_pass_id, 'class_pass_id')
    record = _read_pass(db, class_pass_id)
    if record is None:
        raise BusinessError('unknown_class_pass', 'The class pass was not found.', 404)
    actual_desk, class_pass = record
    return {
        'class_pass': class_pass,
        'desk_id': actual_desk,
        'admissions': _admission_rows(db, class_pass_id, actual_desk),
    }


def _capacity_allowed(db, class_pass, desk_id, learner_id, category):
    class_pass_id = class_pass['class_pass_id']
    existing = db.execute('''
        SELECT category FROM admissions
        WHERE class_pass_id = ? AND desk_id = ? AND learner_id = ?
    ''', (class_pass_id, desk_id, learner_id)).fetchone()
    if existing is not None:
        return True
    if category == 'cross_desk':
        count = db.execute('''
            SELECT COUNT(*) AS total FROM admissions
            WHERE class_pass_id = ? AND desk_id = ? AND category = 'cross_desk'
        ''', (class_pass_id, desk_id)).fetchone()['total']
        return count < 2
    distinct = db.execute('''
        SELECT COUNT(DISTINCT learner_id) AS total FROM admissions
        WHERE class_pass_id = ? AND desk_id = ?
    ''', (class_pass_id, desk_id)).fetchone()['total']
    if distinct >= 4:
        return False
    local_seats = 1 + (1 if class_pass['last_mode'] == 'desk' and class_pass['last_desk'] == desk_id else 0)
    local_count = db.execute('''
        SELECT COUNT(DISTINCT learner_id) AS total FROM admissions
        WHERE class_pass_id = ? AND desk_id = ? AND category = 'local'
    ''', (class_pass_id, desk_id)).fetchone()['total']
    return local_count < local_seats


def open_limited_session(db, desk_id, body):
    if desk_id is None:
        raise BusinessError('wrong_desk', 'This desk is not configured for class passes.', 409)
    fields(body, ('scene', 'curtain', 'session_id', 'class_pass_id', 'learner_id'))
    scene = text(body['scene'], 'scene')
    curtain = text(body['curtain'], 'curtain')
    session_id = text(body['session_id'], 'session_id')
    class_pass_id = record_id(body['class_pass_id'], 'class_pass_id')
    learner_id = text(body['learner_id'], 'learner_id')
    with follow_transaction(db):
        previous = load_session_row(db, session_id)
        if previous is not None:
            if previous['class_pass_id'] is None:
                raise BusinessError(
                    'session_conflict',
                    'The session already opened as an ordinary follow session.',
                    409,
                )
            if (previous['class_pass_id'], previous['learner_id']) != (class_pass_id, learner_id) \
                    or (previous['scene'], previous['curtain']) != (scene, curtain):
                raise BusinessError(
                    'session_conflict',
                    'The session already identifies another class pass, learner or curtain.',
                    409,
                )
            receipt = load_page_receipt(db, session_id, 1)
            admission = _load_admission(db, class_pass_id, desk_id, learner_id)
            return {'status': 'open', **receipt, 'admission': admission.view()}

        record = _read_pass(db, class_pass_id)
        if record is None:
            raise BusinessError('unknown_class_pass', 'The class pass was not found.', 404)
        stored_desk, class_pass = record
        if stored_desk != desk_id or desk_id not in class_pass['desk_ids']:
            raise BusinessError('wrong_desk', 'The class pass is not addressed to this desk.', 409)
        if (class_pass['scene'], class_pass['curtain']) != (scene, curtain):
            raise BusinessError(
                'curtain_conflict',
                'The open request does not match the class pass scene or curtain.',
                409,
            )
        if learner_id == class_pass['learner_id'] or (
                class_pass['last_mode'] == 'named' and learner_id == class_pass['last_learner_id']):
            category = 'cross_desk'
        else:
            category = 'local'
        if not _capacity_allowed(db, class_pass, desk_id, learner_id, category):
            raise BusinessError('class_full', 'No seat remains for this learner at this desk.', 409)

        left = _find_receipt(
            db, 'left', class_pass['left_issue_no'], class_pass['proof_id'], scene, curtain)
        right = _find_receipt(
            db, 'right', class_pass['right_issue_no'], class_pass['proof_id'], scene, curtain)
        if left is None or right is None:
            raise StatusResponse(202, {'status': 'waiting'})

        db.execute('''
            INSERT INTO sessions
                (session_id, scene, curtain, left_receipt, right_receipt, class_pass_id, learner_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (session_id, scene, curtain, left['receipt_id'], right['receipt_id'],
              class_pass_id, learner_id))
        receipt = asdict(make_page_receipt(session_id, 1, _issue(left), _issue(right)))
        append_page_receipt(db, session_id, 1, receipt)
        admission = _save_admission(db, class_pass_id, desk_id, learner_id, category, session_id,
                                    receipt['receipt'])
        return {'status': 'open', **receipt, 'admission': admission.view()}


def _load_admission(db, class_pass_id, desk_id, learner_id):
    row = db.execute('''
        SELECT class_pass_id, desk_id, learner_id, category FROM admissions
        WHERE class_pass_id = ? AND desk_id = ? AND learner_id = ?
    ''', (class_pass_id, desk_id, learner_id)).fetchone()
    if row is None:
        raise BusinessError('admission_missing', 'The opened session must hold an admission.', 500)
    return Admission(**dict(row))


def _save_admission(db, class_pass_id, desk_id, learner_id, category, session_id, receipt):
    existing = db.execute('''
        SELECT class_pass_id, desk_id, learner_id, category FROM admissions
        WHERE class_pass_id = ? AND desk_id = ? AND learner_id = ?
    ''', (class_pass_id, desk_id, learner_id)).fetchone()
    if existing is not None:
        return Admission(**dict(existing))
    db.execute('''
        INSERT INTO admissions (class_pass_id, desk_id, learner_id, category, session_id, receipt)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (class_pass_id, desk_id, learner_id, category, session_id, receipt))
    return Admission(class_pass_id, desk_id, learner_id, category)


def session_admission(db, session_id):
    row = db.execute('''
        SELECT class_pass_id, desk_id, learner_id, category
        FROM admissions WHERE session_id = ?
    ''', (session_id,)).fetchone()
    return Admission(**dict(row)).view() if row is not None else None
