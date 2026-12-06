import json
from contextlib import ExitStack, contextmanager
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from follow.http import make_follow_handler
from publish.http import make_hall_handler
from rehearsal_api import ROUTES, canonical
from score.initialize import initialize_rehearsal


LATE_SAMPLE = Path(__file__).resolve().parent / 'samples' / 'late.json'


class Client:
    def __init__(self, port):
        self.port = port

    def call(self, path, body=None):
        method = 'GET' if body is None else 'POST'
        content = None if body is None else canonical(body).encode('utf-8')
        headers = {} if body is None else {'Content-Type': 'application/json'}
        connection = HTTPConnection('127.0.0.1', self.port, timeout=10)
        try:
            connection.request(method, path, content, headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def ok(self, path, body=None):
        status, result = self.call(path, body)
        if status != 200:
            raise RuntimeError(f'{path} returned {status}: {result}')
        return result


@contextmanager
def running(handler):
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        thread.start()
        try:
            yield Client(server.server_port)
        finally:
            server.shutdown()
            thread.join()


def publish_pair(hall, revision, prefix, page_size=2):
    proof = hall.ok('/preview', {
        'scene': revision['scene'], 'curtain': revision['curtain'],
        'left_draft': revision['drafts']['left'], 'right_draft': revision['drafts']['right'],
        'page_size': page_size,
    })
    hall.ok('/approve', {'proof_id': proof['proof_id']})
    return proof, {
        route: hall.ok('/issue', {'proof_id': proof['proof_id'], 'route': route, 'request_id': f'{prefix}-{route}'})
        for route in ROUTES
    }


def revise_from_late_sample(hall, score_id):
    sample = json.loads(LATE_SAMPLE.read_text(encoding='utf-8'))
    page_size = sample.pop('page_size')
    return hall.ok('/revise', {**sample, 'score_id': score_id}), page_size


def main():
    with TemporaryDirectory() as working, ExitStack() as hall_lifetime, ExitStack() as desk_lifetime:
        hall_db = Path(working) / 'hall.sqlite3'
        desk_db = Path(working) / 'follow.sqlite3'
        initial = initialize_rehearsal(hall_db)['added'][0]
        scope = {name: initial[name] for name in ('scene', 'curtain')}
        opening = {**scope, 'session_id': 'first-class'}
        hall = hall_lifetime.enter_context(running(make_hall_handler(hall_db)))
        desk = desk_lifetime.enter_context(running(make_follow_handler(desk_db)))
        proof, early = publish_pair(hall, initial, 'original')
        late_revision, page_size = revise_from_late_sample(hall, initial['score_id'])
        _, late = publish_pair(hall, late_revision, 'late', page_size)
        desk.ok('/intake', {'scene': scope['scene'], 'payload': early['left']})
        hall_lifetime.close()
        waiting = desk.ok('/open', opening)
        desk.ok('/intake', {'scene': scope['scene'], 'payload': early['right']})
        first = desk.ok('/open', opening)
        desk.ok('/page', {'session_id': opening['session_id'], 'page': 2})
        closing = {'session_id': opening['session_id'], 'request_id': 'first-closure'}
        incomplete = desk.ok('/close', closing)
        for route in ROUTES:
            desk.ok('/intake', {'scene': scope['scene'], 'payload': late[route]})
        desk_lifetime.close()
        desk = desk_lifetime.enter_context(running(make_follow_handler(desk_db)))
        last = desk.ok('/page', {'session_id': opening['session_id'], 'page': 3})
        closed = desk.ok('/close', closing)
        second = desk.ok('/open', {**scope, 'session_id': 'next-class'})
        archived = desk.ok(f"/closures/{closed['closure_id']}")

        order = [item['occurrence_id'] for item in proof['occurrences']]
        if order != ['z-lift', 'a-lift', 'wrist', 'wind', 'rack']:
            raise RuntimeError('The sample action order does not match the score.')
        if waiting != {'status': 'waiting'} or incomplete != {
            'status': 'incomplete', 'missing': {'left': [3], 'right': [3]},
        }:
            raise RuntimeError('The sample did not wait for the missing issue and page.')
        if archived != closed or first['sources'] != last['sources'] or closed['sources'] != first['sources']:
            raise RuntimeError('The first class did not keep its original issues and closure.')
        if any(second['sources'][route]['issue_no'] != late[route]['issue_no'] for route in ROUTES):
            raise RuntimeError('The next class did not receive the late pair.')
        print(json.dumps({
            'score_order': order, 'before_right_issue': waiting, 'before_last_page': incomplete,
            'first_class': archived, 'next_class': second,
        }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
