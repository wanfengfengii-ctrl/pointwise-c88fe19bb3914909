import json
from dataclasses import asdict, dataclass

from rehearsal_api import BusinessError, canonical, fields, integer, record_id, text
from score.scenes import read_curtain


@dataclass(frozen=True)
class ActionOccurrence:
    occurrence_id: str
    name: str
    beat: int
    ordinal: int


@dataclass(frozen=True)
class ActionScore:
    score_id: int
    scene: str
    curtain: str
    actions: list[ActionOccurrence]


def save_action_score(db, scene, curtain, actions):
    read_curtain(db, scene, curtain)
    if not isinstance(actions, list):
        raise BusinessError('invalid_input', 'actions must be an array.')
    seen = set()
    occurrences = []
    for ordinal, row in enumerate(actions, 1):
        fields(row, ('occurrence_id', 'name', 'beat'))
        occurrence_id = text(row['occurrence_id'], 'occurrence_id')
        if occurrence_id in seen:
            raise BusinessError('duplicate_occurrence', f'Occurrence {occurrence_id} appears twice.')
        seen.add(occurrence_id)
        occurrences.append(ActionOccurrence(
            occurrence_id, text(row['name'], 'name'), integer(row['beat'], 'beat'), ordinal
        ))
    score_id = db.execute(
        'INSERT INTO action_scores (scene, curtain, occurrences) VALUES (?, ?, ?)',
        (scene, curtain, canonical([asdict(item) for item in occurrences])),
    ).lastrowid
    return ActionScore(score_id, scene, curtain, occurrences)


def read_action_score(db, score_id):
    record_id(score_id, 'score_id')
    row = db.execute('SELECT * FROM action_scores WHERE score_id = ?', (score_id,)).fetchone()
    if row is None:
        raise BusinessError('unknown_score', 'The action score was not found.', 404)
    return ActionScore(
        score_id, row['scene'], row['curtain'],
        [ActionOccurrence(**item) for item in json.loads(row['occurrences'])],
    )


def ordered_occurrences(score):
    return sorted(score.actions, key=lambda item: (item.beat, item.ordinal))
