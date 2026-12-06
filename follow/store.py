import json
import sqlite3
from contextlib import contextmanager

from rehearsal_api import canonical


def open_follow_database(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def ensure_follow_schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS received_issues (
            receipt_id INTEGER PRIMARY KEY,
            scene TEXT NOT NULL,
            curtain TEXT NOT NULL,
            proof_id INTEGER NOT NULL,
            route TEXT NOT NULL CHECK (route IN ('left', 'right')),
            issue_no INTEGER NOT NULL,
            payload TEXT NOT NULL,
            UNIQUE (route, issue_no)
        );
        CREATE INDEX IF NOT EXISTS received_by_curtain
            ON received_issues (scene, curtain, receipt_id);
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            scene TEXT NOT NULL,
            curtain TEXT NOT NULL,
            left_receipt INTEGER NOT NULL REFERENCES received_issues(receipt_id),
            right_receipt INTEGER NOT NULL REFERENCES received_issues(receipt_id),
            next_page INTEGER NOT NULL DEFAULT 1 CHECK (next_page > 0)
        );
        CREATE TABLE IF NOT EXISTS page_receipts (
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            page INTEGER NOT NULL CHECK (page > 0),
            result TEXT NOT NULL,
            PRIMARY KEY (session_id, page)
        );
        CREATE TABLE IF NOT EXISTS class_passes (
            class_pass_id INTEGER PRIMARY KEY,
            desk_id TEXT NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admissions (
            class_pass_id INTEGER NOT NULL,
            desk_id TEXT NOT NULL,
            learner_id TEXT NOT NULL,
            category TEXT NOT NULL CHECK (category IN ('cross_desk', 'local')),
            session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
            receipt TEXT NOT NULL,
            PRIMARY KEY (class_pass_id, desk_id, learner_id)
        );
    ''')
    existing = {row['name'] for row in db.execute('PRAGMA table_info(sessions)')}
    if 'class_pass_id' not in existing:
        db.execute('ALTER TABLE sessions ADD COLUMN class_pass_id INTEGER')
    if 'learner_id' not in existing:
        db.execute('ALTER TABLE sessions ADD COLUMN learner_id TEXT')


@contextmanager
def follow_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    with db:
        yield


def load_session_row(db, session_id):
    return db.execute('SELECT * FROM sessions WHERE session_id = ?', (session_id,)).fetchone()


def append_page_receipt(db, session_id, number, result):
    advanced = db.execute('''
        UPDATE sessions SET next_page = next_page + 1 WHERE session_id = ? AND next_page = ?
    ''', (session_id, number)).rowcount
    if advanced != 1:
        raise sqlite3.IntegrityError('The receipt must advance its session by exactly one page.')
    db.execute('INSERT INTO page_receipts (session_id, page, result) VALUES (?, ?, ?)',
               (session_id, number, canonical(result)))


def load_page_receipt(db, session_id, number):
    row = db.execute(
        'SELECT result FROM page_receipts WHERE session_id = ? AND page = ?', (session_id, number)
    ).fetchone()
    return json.loads(row['result']) if row is not None else None


def list_page_receipts(db, session_id):
    rows = db.execute('SELECT result FROM page_receipts WHERE session_id = ? ORDER BY page', (session_id,))
    return [json.loads(row['result']) for row in rows]
