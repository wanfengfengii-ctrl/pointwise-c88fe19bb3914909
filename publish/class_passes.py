import json

from publish.history import read_issue_record
from rehearsal_api import BusinessError, canonical, fields, record_id, text
from score.store import hall_transaction


PASS_REQUIRED = (
    'request_id', 'left_issue_no', 'right_issue_no', 'desk_ids', 'learner_id',
)
PASS_OPTIONAL = ('last_desk', 'last_learner_id')
LAST_MODES = ('desk', 'named')


def ensure_class_pass_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS class_passes (
            class_pass_id INTEGER PRIMARY KEY,
            request_id TEXT NOT NULL UNIQUE,
            payload TEXT NOT NULL
        )
    ''')


def _validate_desk_ids(desk_ids):
    if not isinstance(desk_ids, list) or len(desk_ids) != 2:
        raise BusinessError('invalid_input', 'desk_ids must be two distinct desk identifiers.')
    normalized = [text(desk_id, 'desk_ids') for desk_id in desk_ids]
    if normalized[0] == normalized[1]:
        raise BusinessError('invalid_input', 'desk_ids must name two different desks.')
    return normalized


def _validate_request(body):
    fields(body, PASS_REQUIRED, PASS_OPTIONAL)
    request_id = text(body['request_id'], 'request_id')
    left_issue_no = record_id(body['left_issue_no'], 'left_issue_no')
    right_issue_no = record_id(body['right_issue_no'], 'right_issue_no')
    desk_ids = _validate_desk_ids(body['desk_ids'])
    learner_id = text(body['learner_id'], 'learner_id')
    has_desk = 'last_desk' in body
    has_named = 'last_learner_id' in body
    if has_desk == has_named:
        raise BusinessError('invalid_input', 'Supply exactly one of last_desk or last_learner_id.')
    if has_desk:
        last_mode = 'desk'
        last_desk = text(body['last_desk'], 'last_desk')
        if last_desk not in desk_ids:
            raise BusinessError('invalid_input', 'last_desk must be one of desk_ids.')
        last_field = {'last_desk': last_desk}
    else:
        last_mode = 'named'
        last_learner_id = text(body['last_learner_id'], 'last_learner_id')
        if last_learner_id == learner_id:
            raise BusinessError('invalid_input', 'last_learner_id must name another learner.')
        last_field = {'last_learner_id': last_learner_id}
    return {
        'request_id': request_id,
        'left_issue_no': left_issue_no,
        'right_issue_no': right_issue_no,
        'desk_ids': desk_ids,
        'learner_id': learner_id,
        'last_mode': last_mode,
        **last_field,
    }


def _issue_view(record):
    return json.loads(record.payload)


def create_class_pass(db, body):
    request = _validate_request(body)
    with hall_transaction(db):
        previous = db.execute(
            'SELECT payload FROM class_passes WHERE request_id = ?', (request['request_id'],)
        ).fetchone()
        left = read_issue_record(db, 'left', request['left_issue_no'])
        right = read_issue_record(db, 'right', request['right_issue_no'])
        left_view = _issue_view(left)
        right_view = _issue_view(right)
        scope = (left_view['scene'], left_view['curtain'], left_view['proof_id'])
        if scope != (right_view['scene'], right_view['curtain'], right_view['proof_id']):
            raise BusinessError(
                'class_pass_scope',
                'The two issues must share the same scene, curtain and proof.',
                409,
            )
        class_pass = {
            'scene': left_view['scene'], 'curtain': left_view['curtain'],
            'proof_id': left_view['proof_id'],
            'left_issue_no': request['left_issue_no'],
            'right_issue_no': request['right_issue_no'],
            'desk_ids': request['desk_ids'], 'learner_id': request['learner_id'],
            'last_mode': request['last_mode'],
        }
        if request['last_mode'] == 'desk':
            class_pass['last_desk'] = request['last_desk']
        else:
            class_pass['last_learner_id'] = request['last_learner_id']
        if previous is not None:
            stored = json.loads(previous['payload'])
            stored_identity = {key: value for key, value in stored.items() if key != 'class_pass_id'}
            if stored_identity != class_pass:
                raise BusinessError(
                    'class_pass_conflict',
                    'The request already identifies a different class pass.',
                    409,
                )
            return {'class_pass': stored}
        class_pass_id = db.execute(
            'INSERT INTO class_passes (request_id, payload) VALUES (?, ?)',
            (request['request_id'], canonical(class_pass)),
        ).lastrowid
        class_pass = {'class_pass_id': class_pass_id, **class_pass}
        db.execute(
            'UPDATE class_passes SET payload = ? WHERE class_pass_id = ?',
            (canonical(class_pass), class_pass_id),
        )
        return {'class_pass': class_pass}


def read_class_pass(db, class_pass_id):
    record_id(class_pass_id, 'class_pass_id')
    row = db.execute(
        'SELECT payload FROM class_passes WHERE class_pass_id = ?', (class_pass_id,)
    ).fetchone()
    if row is None:
        raise BusinessError('unknown_class_pass', 'The class pass was not found.', 404)
    return {'class_pass': json.loads(row['payload'])}
