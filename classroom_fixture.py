"""Prepare two offline desks and a hall with sample route issues."""
import argparse
import json
import signal
from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from follow.http import make_follow_handler
from publish.http import main as serve_hall
from publish.http import make_hall_handler
from rehearsal_api import ROUTES
from rehearsal_demo import publish_pair, revise_from_late_sample, running
from score.initialize import initialize_rehearsal


DESK_IDS = ('jia', 'yi')


class Classroom:
    def __init__(self, folder, lifetime, desk_factory=None):
        hall_db = folder / 'hall.sqlite3'
        initial = initialize_rehearsal(hall_db)['added'][0]
        self.scope = {key: initial[key] for key in ('scene', 'curtain')}
        self.hall_lifetime = lifetime.enter_context(ExitStack())
        self.hall = self.hall_lifetime.enter_context(running(make_hall_handler(hall_db)))
        self.proof, self.original = publish_pair(self.hall, initial, 'class-original')
        self.other_right = self.hall.ok('/issue', {
            'proof_id': self.proof['proof_id'], 'route': 'right', 'request_id': 'class-another-right',
        })
        revised, size = revise_from_late_sample(self.hall, initial['score_id'])
        self.late_proof, self.late = publish_pair(self.hall, revised, 'class-late', size)
        self.desk_factory = desk_factory
        self.desk_databases = {desk: folder / f'{desk}.sqlite3' for desk in DESK_IDS}
        self.desk_lifetimes = {desk: lifetime.enter_context(ExitStack()) for desk in DESK_IDS}
        self.desks = {}
        for desk in DESK_IDS:
            self.restart_desk(desk)

    def stop_hall(self):
        self.hall_lifetime.close()

    def restart_desk(self, desk_id):
        lifetime = self.desk_lifetimes[desk_id]
        lifetime.close()
        database = self.desk_databases[desk_id]
        if self.desk_factory is None:
            handler = make_follow_handler(database)
        else:
            handler = self.desk_factory(database, desk_id)
        client = lifetime.enter_context(running(handler))
        self.desks[desk_id] = client
        return client

    def deliver(self, desk_id, payload):
        return self.desks[desk_id].ok('/intake', {'scene': self.scope['scene'], 'payload': payload})


@contextmanager
def classroom(desk_factory=None):
    with TemporaryDirectory(prefix='rehearsal-class-') as folder, ExitStack() as lifetime:
        yield Classroom(Path(folder), lifetime, desk_factory)


def require_equal(actual, expected, operation):
    if actual != expected:
        raise RuntimeError(f'{operation}: got {actual!r}, expected {expected!r}')


def check():
    with classroom() as room:
        jia, yi = (room.desks[desk] for desk in DESK_IDS)
        opening = {**room.scope, 'session_id': 'first-class'}
        closing = {'session_id': opening['session_id'], 'request_id': 'class-close'}
        room.deliver('jia', room.original['left'])
        room.stop_hall()
        waiting = jia.ok('/open', opening)
        require_equal(waiting, {'status': 'waiting'}, 'waiting with one route')
        room.deliver('jia', room.other_right)
        first = jia.ok('/open', opening)
        require_equal(first['sources']['right']['issue_no'], room.other_right['issue_no'], 'other same-proof issue')
        incomplete = jia.ok('/close', closing)
        require_equal(incomplete, {'status': 'incomplete', 'missing': {'left': [2, 3], 'right': [2, 3]}},
                      'early closure')
        for route in ROUTES:
            room.deliver('yi', room.original[route])
            room.deliver('jia', room.late[route])
        jia = room.restart_desk('jia')
        require_equal(jia.ok('/open', opening), first, 'original first page after restart')
        for page in (2, 3):
            response = jia.ok('/page', {'session_id': opening['session_id'], 'page': page})
            require_equal(response['sources'], first['sources'], f'original sources on page {page}')
        closed = jia.ok('/close', closing)
        require_equal(closed['status'], 'closed', 'closure status')
        require_equal(closed['sources'], first['sources'], 'closure sources')
        require_equal(jia.ok(f"/closures/{closed['closure_id']}"), closed, 'closure snapshot')
        desk_proofs = {}
        for desk, client, expected in (('jia', jia, room.late_proof), ('yi', yi, room.proof)):
            result = client.ok('/open', {**room.scope, 'session_id': 'next-class'})
            desk_proofs[desk] = result['sources']['right']['proof_id']
            require_equal(desk_proofs[desk], expected['proof_id'], f'next proof at {desk}')
        print(json.dumps({'waiting': waiting, 'first_sources': first['sources'], 'incomplete': incomplete,
                          'closed': closed, 'next_proofs': desk_proofs}, ensure_ascii=False))


def interrupt(signum, frame):
    raise KeyboardInterrupt


def serve(port):
    with TemporaryDirectory(prefix='rehearsal-hall-') as folder:
        database = Path(folder) / 'hall.sqlite3'
        initialize_rehearsal(database)
        previous = signal.signal(signal.SIGTERM, interrupt)
        try:
            serve_hall(['--db', str(database), '--port', str(port)])
        finally:
            signal.signal(signal.SIGTERM, previous)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    tasks = parser.add_subparsers(dest='action', required=True)
    tasks.add_parser('check', help='Run the ordinary two-desk rehearsal.')
    startup = tasks.add_parser('serve', help='Start a sample hall HTTP service.')
    startup.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    startup.add_argument('--port', type=int, required=True)
    args = parser.parse_args(argv)
    if args.action == 'serve':
        serve(args.port)
    else:
        check()


if __name__ == '__main__':
    main()
