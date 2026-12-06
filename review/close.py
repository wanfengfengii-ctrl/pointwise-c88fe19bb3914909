from follow.class_passes import session_admission
from follow.intake import read_received_issue
from follow.pages import read_claimed_pages
from follow.sessions import read_session
from follow.store import follow_transaction
from rehearsal_api import BusinessError, text
from review.completeness import find_missing_pages
from review.history import find_closure_request, find_session_closure, save_closure_record
from review.sequence import build_delivered_sequence


def close_session(db, session_id, request_id, desk_id=None):
    text(session_id, 'session_id')
    text(request_id, 'request_id')
    with follow_transaction(db):
        previous = find_closure_request(db, request_id)
        if previous is not None:
            if previous.session_id != session_id:
                raise BusinessError('closure_request_conflict', 'The request already identifies another closure.', 409)
            return previous.result()
        session = read_session(db, session_id)
        if find_session_closure(db, session_id) is not None:
            raise BusinessError('already_closed', 'The session already has a closure.', 409)
        left = read_received_issue(db, session['left_receipt'])
        right = read_received_issue(db, session['right_receipt'])
        claimed = read_claimed_pages(db, session_id)
        missing = find_missing_pages(left, right, claimed)
        if any(missing.values()):
            return {'status': 'incomplete', 'missing': missing}
        snapshot = {
            'sources': {'left': left.source(), 'right': right.source()},
            'pages': [{'page': page['page'], 'receipt': page['receipt']} for page in claimed],
            'sequence': build_delivered_sequence(claimed),
        }
        admission = session_admission(db, session_id)
        if admission is not None:
            snapshot['admission'] = admission
        return save_closure_record(db, session_id, request_id, snapshot).result()
