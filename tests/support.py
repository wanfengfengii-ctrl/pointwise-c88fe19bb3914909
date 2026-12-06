import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from follow.http import make_follow_handler
from publish.http import make_hall_handler
from rehearsal_demo import publish_pair, revise_from_late_sample, running
from score.initialize import initialize_rehearsal


class RehearsalCase(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.hall_db = directory / 'hall.sqlite3'
        self.follow_db = directory / 'follow.sqlite3'
        self.base = initialize_rehearsal(self.hall_db)['added'][0]
        self.scope = {'scene': 'evening', 'curtain': 'kite'}
        self.hall_lifetime = self.enterContext(ExitStack())
        self.desk_lifetime = self.enterContext(ExitStack())
        self.hall = self.hall_lifetime.enter_context(running(make_hall_handler(self.hall_db)))
        self.restart_desk()

    def stop_hall(self):
        self.hall_lifetime.close()

    def restart_desk(self):
        self.desk_lifetime.close()
        self.desk = self.desk_lifetime.enter_context(running(make_follow_handler(self.follow_db)))

    def initial_pair(self, page_size=2):
        return publish_pair(self.hall, self.base, 'original', page_size)

    def late_pair(self):
        revision, page_size = revise_from_late_sample(self.hall, self.base['score_id'])
        return publish_pair(self.hall, revision, 'late', page_size)

    def intake(self, payload):
        return self.desk.ok('/intake', {'scene': self.scope['scene'], 'payload': payload})

    def deliver(self, pair):
        return {route: self.intake(pair[route]) for route in ('left', 'right')}

    def open_session(self, session_id='session'):
        return self.desk.ok('/open', {**self.scope, 'session_id': session_id})

    def page(self, number, session_id='session'):
        return self.desk.ok('/page', {'session_id': session_id, 'page': number})

    def assert_error(self, client, path, expected_status, code, body=None):
        status, result = client.call(path, body)
        self.assertEqual(status, expected_status, result)
        self.assertEqual(result.get('error'), code, result)
        return result


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    data = {
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': code_paths, 'oracle': oracle,
    }
    print('POINTWISE_SCENARIO ' + json.dumps(data, ensure_ascii=False, sort_keys=True))
