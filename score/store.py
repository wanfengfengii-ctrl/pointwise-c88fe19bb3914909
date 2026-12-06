import sqlite3
from contextlib import contextmanager


def open_hall_database(path):
    db = sqlite3.connect(path, isolation_level=None, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def ensure_score_schema(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS scenes (
            scene TEXT PRIMARY KEY,
            title TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS curtains (
            scene TEXT NOT NULL REFERENCES scenes(scene),
            curtain TEXT NOT NULL,
            title TEXT NOT NULL,
            position INTEGER NOT NULL CHECK (position > 0),
            PRIMARY KEY (scene, curtain),
            UNIQUE (scene, position)
        );
        CREATE TABLE IF NOT EXISTS action_scores (
            score_id INTEGER PRIMARY KEY,
            scene TEXT NOT NULL,
            curtain TEXT NOT NULL,
            occurrences TEXT NOT NULL,
            FOREIGN KEY (scene, curtain) REFERENCES curtains(scene, curtain)
        );
        CREATE TABLE IF NOT EXISTS route_drafts (
            draft_id INTEGER PRIMARY KEY,
            score_id INTEGER NOT NULL REFERENCES action_scores(score_id),
            route TEXT NOT NULL CHECK (route IN ('left', 'right')),
            cues TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS revisions (
            revision_id INTEGER PRIMARY KEY,
            score_id INTEGER NOT NULL REFERENCES action_scores(score_id),
            drafts TEXT NOT NULL
        );
    ''')


@contextmanager
def hall_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    with db:
        yield
