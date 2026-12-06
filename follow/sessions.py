from dataclasses import asdict
from sqlite3 import IntegrityError

from follow.casting import choose_same_proof_pair
from follow.pages import make_page_receipt
from follow.store import append_page_receipt, follow_transaction, load_page_receipt, load_session_row
from rehearsal_api import BusinessError, text


def read_session(db, session_id):
    text(session_id, 'session_id')
    row = load_session_row(db, session_id)
    if row is None:
        raise BusinessError('unknown_session', 'The session has not opened.', 404)
    return dict(row)


def read_open_receipt(db, session_id):
    read_session(db, session_id)
    receipt = load_page_receipt(db, session_id, 1)
    if receipt is None:
        raise IntegrityError('An opened session must have its first receipt.')
    return {'status': 'open', **receipt}


def open_session(db, scene, curtain, session_id):
    text(scene, 'scene')
    text(curtain, 'curtain')
    text(session_id, 'session_id')
    with follow_transaction(db):
        previous = load_session_row(db, session_id)
        if previous is not None:
            if (previous['scene'], previous['curtain']) != (scene, curtain):
                raise BusinessError('session_conflict', 'The session already identifies another scene or curtain.', 409)
            return read_open_receipt(db, session_id)
        pair = choose_same_proof_pair(db, scene, curtain)
        if pair is None:
            return {'status': 'waiting'}
        db.execute('''
            INSERT INTO sessions (session_id, scene, curtain, left_receipt, right_receipt)
            VALUES (?, ?, ?, ?, ?)
        ''', (session_id, scene, curtain, pair.left.receipt_id, pair.right.receipt_id))
        receipt = asdict(make_page_receipt(session_id, 1, pair.left, pair.right))
        append_page_receipt(db, session_id, 1, receipt)
        return {'status': 'open', **receipt}
