from tests.support import RehearsalCase, scenario


EXPECTED_SEQUENCE = [
    (1, 1, '提线', 8, '先提横线', '留意左翼先起'),
    (1, 2, '提线', 8, '再提尾线', '留意尾羽随后升起'),
    (2, 1, '转腕', 9, '左腕转半圈', '看纸鸢转身'),
    (2, 2, '收线', 10, '合收双线', '向中心看'),
    (3, 1, '归架', 11, '轻放木架', '等纸鸢停稳'),
]


def sequence_rows(closure):
    keys = ('page', 'slot', 'name', 'beat', 'left', 'right')
    return [tuple(item[key] for key in keys) for item in closure['sequence']]


class ReviewTests(RehearsalCase):
    def test_early_close_then_close_with_same_request(self):
        _, pair = self.initial_pair()
        sources = self.deliver(pair)
        self.stop_hall()
        first = self.open_session()
        second = self.page(2)
        args = {'session_id': 'session', 'request_id': 'end'}
        before = self.desk.ok('/close', args)
        missing = {'left': [3], 'right': [3]}
        self.assertEqual(before, {'status': 'incomplete', 'missing': missing})
        self.assert_error(self.desk, '/closures/1', 404, 'unknown_closure')
        self.assertEqual(self.page(2), second)
        third = self.page(3)
        closed = self.desk.ok('/close', args)
        self.assertEqual(closed['status'], 'closed')
        self.assertEqual(closed['closure_id'], 1)
        self.assertEqual(closed['sources'], sources)
        self.assertEqual(closed['pages'], [
            {'page': 1, 'receipt': first['receipt']}, {'page': 2, 'receipt': second['receipt']},
            {'page': 3, 'receipt': third['receipt']},
        ])
        actual = sequence_rows(closed)
        self.assertEqual(actual, EXPECTED_SEQUENCE)
        self.assertEqual(self.desk.ok('/close', args), closed)
        self.assertEqual(self.desk.ok('/closures/1'), closed)
        self.assert_error(self.desk, '/closures/2', 404, 'unknown_closure')
        scenario('n7', {'before_close_claims': [1, 2], 'then_claim': 3}, missing, before['missing'],
                 EXPECTED_SEQUENCE, actual, ['review/completeness.py', 'review/sequence.py', 'review/close.py'],
                 'Subtract the two delivered pages from the three expected pages and trace the five sample cue pairs by hand.')

    def test_close_replay_conflicts_preserve_first_record(self):
        _, pair = self.initial_pair(page_size=9)
        self.deliver(pair)
        self.open_session('one')
        self.open_session('two')
        args = {'session_id': 'one', 'request_id': 'same-number'}
        first = self.desk.ok('/close', args)
        self.assert_error(self.desk, '/close', 409, 'closure_request_conflict', {**args, 'session_id': 'two'})
        self.assert_error(self.desk, '/close', 409, 'already_closed', {**args, 'request_id': 'another-number'})
        self.assertEqual(self.desk.ok('/close', args), first)
        second = self.desk.ok('/close', {'session_id': 'two', 'request_id': 'other'})
        self.assertEqual(second['closure_id'], 2)
        self.assertEqual(self.desk.ok('/closures/1'), first)

    def test_history_survives_later_issue_and_reopen(self):
        _, old = self.initial_pair()
        original_sources = self.deliver(old)
        self.open_session()
        self.page(2)
        self.page(3)
        args = {'session_id': 'session', 'request_id': 'historical'}
        closed = self.desk.ok('/close', args)
        _, new = self.late_pair()
        newer_sources = self.deliver(new)
        self.stop_hall()
        self.restart_desk()
        self.assertEqual(self.open_session('new-session')['sources'], newer_sources)
        fetched = self.desk.ok(f"/closures/{closed['closure_id']}")
        self.assertEqual(fetched, closed)
        self.assertEqual(fetched['sources'], original_sources)
        self.assertEqual(sequence_rows(fetched), EXPECTED_SEQUENCE)
        self.assertEqual(self.desk.ok('/close', args), closed)
        self.assert_error(self.desk, '/closures/100', 404, 'unknown_closure')
        scenario('n8', {'closure_id': closed['closure_id'], 'late_sources': newer_sources},
                 original_sources, fetched['sources'], closed, fetched,
                 ['follow/intake.py', 'review/close.py', 'review/history.py', 'follow/http.py'],
                 'Capture the issued closure before delivering the newer pair and compare the stored response after reopening.')
