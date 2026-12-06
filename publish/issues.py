from proof.approval import read_approved_proof
from publish.delivery import deliver_issue
from publish.history import IssueRecord, find_issue_request, next_issue_number, save_issue_record
from publish.payloads import build_issue_payload, encode_issue_payload
from rehearsal_api import BusinessError, record_id, route_name, text
from score.store import hall_transaction


def issue(db, proof_id, route, request_id):
    record_id(proof_id, 'proof_id')
    route_name(route)
    text(request_id, 'request_id')
    with hall_transaction(db):
        previous = find_issue_request(db, request_id)
        if previous is not None:
            if (previous.proof_id, previous.route) != (proof_id, route):
                raise BusinessError('issue_request_conflict', 'The request already identifies a different issue.', 409)
            return deliver_issue(previous)
        approved = read_approved_proof(db, proof_id)
        issue_no = next_issue_number(db, route)
        payload = build_issue_payload(approved, route, issue_no)
        record = IssueRecord(route, issue_no, request_id, proof_id, encode_issue_payload(payload))
        save_issue_record(db, record)
        return deliver_issue(record)
