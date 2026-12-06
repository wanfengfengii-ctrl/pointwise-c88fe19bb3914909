from dataclasses import asdict, dataclass

from follow.intake import ReceivedIssue, read_received_issue
from follow.store import append_page_receipt, follow_transaction, list_page_receipts, load_page_receipt, load_session_row
from rehearsal_api import BusinessError, record_id, text


@dataclass(frozen=True)
class PageReceipt:
    session_id: str
    page: int
    receipt: str
    sources: dict
    routes: dict


def make_page_receipt(session_id, number, left: ReceivedIssue, right: ReceivedIssue):
    if not 1 <= number <= min(len(left.pages), len(right.pages)):
        raise BusinessError('page_out_of_range', 'The page is outside the selected curtain.', 409)
    return PageReceipt(
        session_id, number, f'page:{session_id}:{number}',
        {'left': left.source(), 'right': right.source()},
        {'left': left.pages[number - 1]['cues'], 'right': right.pages[number - 1]['cues']},
    )


def claim_page(db, session_id, page):
    text(session_id, 'session_id')
    record_id(page, 'page')
    with follow_transaction(db):
        session = load_session_row(db, session_id)
        if session is None:
            raise BusinessError('unknown_session', 'The session has not opened.', 404)
        already_claimed = load_page_receipt(db, session_id, page)
        if already_claimed is not None:
            return already_claimed
        left = read_received_issue(db, session['left_receipt'])
        right = read_received_issue(db, session['right_receipt'])
        if page > min(len(left.pages), len(right.pages)):
            raise BusinessError('page_out_of_range', 'The page is outside the selected curtain.', 409)
        if page != session['next_page']:
            raise BusinessError('page_out_of_order', 'Claim the next page in order.', 409)
        receipt = asdict(make_page_receipt(session_id, page, left, right))
        append_page_receipt(db, session_id, page, receipt)
        return receipt


def read_claimed_pages(db, session_id):
    return list_page_receipts(db, session_id)
