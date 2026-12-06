import argparse
import json
from contextlib import closing
from pathlib import Path

from rehearsal_api import BusinessError, fields, record_id, text
from score.revisions import apply_revision
from score.scenes import find_curtain
from score.store import ensure_score_schema, hall_transaction, open_hall_database


DEFAULT_SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'evening.json'


def initialize_rehearsal(database, sample_path=DEFAULT_SAMPLE):
    sample = json.loads(Path(sample_path).read_text(encoding='utf-8'))
    fields(sample, ('scene', 'title', 'curtains'))
    scene = text(sample['scene'], 'scene')
    title = text(sample['title'], 'title')
    if not isinstance(sample['curtains'], list) or not sample['curtains']:
        raise BusinessError('invalid_sample', 'The sample needs a nonempty curtain list.')
    added = []
    skipped = []
    seen = set()
    with closing(open_hall_database(database)) as db:
        ensure_score_schema(db)
        with hall_transaction(db):
            for entry in sample['curtains']:
                fields(entry, ('curtain', 'title', 'position', 'actions', 'drafts'))
                curtain = text(entry['curtain'], 'curtain')
                if curtain in seen:
                    raise BusinessError('invalid_sample', 'A sample curtain occurs twice.')
                seen.add(curtain)
                text(entry['title'], 'title')
                record_id(entry['position'], 'position')
                if find_curtain(db, scene, curtain) is not None:
                    skipped.append(curtain)
                    continue
                added.append(apply_revision(db, {
                    'scene': scene, 'scene_title': title, 'curtain': curtain,
                    'curtain_title': entry['title'], 'position': entry['position'],
                    'actions': entry['actions'], 'drafts': entry['drafts'],
                }))
    return {'scene': scene, 'added': added, 'skipped': skipped}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Register the sample rehearsal if its curtains are missing.')
    parser.add_argument('--db', required=True)
    parser.add_argument('--sample', type=Path, default=DEFAULT_SAMPLE)
    args = parser.parse_args(argv)
    try:
        result = initialize_rehearsal(args.db, args.sample)
    except (BusinessError, ValueError, OSError) as exc:
        parser.exit(1, f'{exc}\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
