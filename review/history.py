import json
from dataclasses import dataclass

from rehearsal_api import BusinessError, canonical, record_id


@dataclass(frozen=True)
class ClosureRecord:
    closure_id: int
    session_id: str
    request_id: str
    snapshot: dict

    def result(self):
        return {'status': 'closed', 'closure_id': self.closure_id,
                'session_id': self.session_id, 'request_id': self.request_id, **self.snapshot}


def ensure_closure_schema(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS closures (
            closure_id INTEGER PRIMARY KEY,
            session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
            request_id TEXT NOT NULL UNIQUE,
            snapshot TEXT NOT NULL
        )
    ''')


def _decode(row):
    if row is None:
        return None
    return ClosureRecord(row['closure_id'], row['session_id'], row['request_id'], json.loads(row['snapshot']))


def save_closure_record(db, session_id, request_id, snapshot):
    number = db.execute(
        'INSERT INTO closures (session_id, request_id, snapshot) VALUES (?, ?, ?)',
        (session_id, request_id, canonical(snapshot)),
    ).lastrowid
    return ClosureRecord(number, session_id, request_id, snapshot)


def find_closure_request(db, request_id):
    return _decode(db.execute('SELECT * FROM closures WHERE request_id = ?', (request_id,)).fetchone())


def find_session_closure(db, session_id):
    return _decode(db.execute('SELECT * FROM closures WHERE session_id = ?', (session_id,)).fetchone())


def read_closure(db, closure_id):
    record_id(closure_id, 'closure_id')
    closure = _decode(db.execute('SELECT * FROM closures WHERE closure_id = ?', (closure_id,)).fetchone())
    if closure is None:
        raise BusinessError('unknown_closure', 'The closure was not found.', 404)
    return closure.result()
