from dataclasses import dataclass

from rehearsal_api import BusinessError, record_id, route_name


@dataclass(frozen=True)
class IssueRecord:
    route: str
    issue_no: int
    request_id: str
    proof_id: int
    payload: str


def ensure_issue_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS issued_routes (
            route TEXT NOT NULL CHECK (route IN ('left', 'right')),
            issue_no INTEGER NOT NULL CHECK (issue_no > 0),
            request_id TEXT NOT NULL UNIQUE,
            proof_id INTEGER NOT NULL REFERENCES approved_proofs(proof_id),
            payload TEXT NOT NULL,
            PRIMARY KEY (route, issue_no)
        )
    ''')


def next_issue_number(db, route):
    row = db.execute(
        'SELECT COALESCE(MAX(issue_no), 0) AS last_number FROM issued_routes WHERE route = ?',
        (route,),
    ).fetchone()
    return record_id(row['last_number'] + 1, 'issue_no')


def save_issue_record(db, record):
    db.execute('''
        INSERT INTO issued_routes (route, issue_no, request_id, proof_id, payload)
        VALUES (?, ?, ?, ?, ?)
    ''', (record.route, record.issue_no, record.request_id, record.proof_id, record.payload))


def find_issue_request(db, request_id):
    row = db.execute('SELECT * FROM issued_routes WHERE request_id = ?', (request_id,)).fetchone()
    return IssueRecord(**dict(row)) if row is not None else None


def read_issue_record(db, route, issue_no):
    route_name(route)
    record_id(issue_no, 'issue_no')
    row = db.execute(
        'SELECT * FROM issued_routes WHERE route = ? AND issue_no = ?', (route, issue_no)
    ).fetchone()
    if row is None:
        raise BusinessError('unknown_issue', 'The frozen issue was not found.', 404)
    return IssueRecord(**dict(row))
