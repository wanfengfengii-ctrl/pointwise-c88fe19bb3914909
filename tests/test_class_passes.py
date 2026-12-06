from contextlib import ExitStack
from pathlib import Path

from follow.http import make_follow_handler
from rehearsal_demo import running
from tests.support import RehearsalCase


DESK_IDS = ('jia', 'yi')


class ClassPassCase(RehearsalCase):
    def setUp(self):
        super().setUp()
        self.desk_lifetime.close()
        self.desk_lifetime = self.enterContext(ExitStack())
        self.desk_dbs = {desk: self.hall_db.parent / f'follow-{desk}.sqlite3' for desk in DESK_IDS}
        self.desks = {}
        for desk in DESK_IDS:
            self.restart_named_desk(desk)
        self.desk = self.desks['jia']
        _, pair = self.initial_pair()
        self.original = pair
        self.proof_id = pair['left']['proof_id']

    def restart_named_desk(self, desk_id):
        client = self.desk_lifetime.enter_context(
            running(make_follow_handler(self.desk_dbs[desk_id], desk_id)))
        self.desks[desk_id] = client
        return client

    def issue_pass(self, request_id, last_field):
        body = {
            'request_id': request_id,
            'left_issue_no': self.original['left']['issue_no'],
            'right_issue_no': self.original['right']['issue_no'],
            'desk_ids': list(DESK_IDS), 'learner_id': 'xiaohe', **last_field,
        }
        return self.hall.ok('/class-passes', body)['class_pass']

    def deliver_pass(self, class_pass, desk):
        return self.desks[desk].ok('/intake', {
            'scene': self.scope['scene'], 'payload': class_pass})

    def deliver_originals(self, desk):
        for route in ('left', 'right'):
            self.desks[desk].ok('/intake', {
                'scene': self.scope['scene'], 'payload': self.original[route]})

    def limited_open(self, desk, session_id, class_pass_id, learner_id):
        return self.desks[desk].call('/open', {
            **self.scope, 'session_id': session_id,
            'class_pass_id': class_pass_id, 'learner_id': learner_id,
        })

    def limited_ok(self, desk, session_id, class_pass_id, learner_id):
        status, body = self.limited_open(desk, session_id, class_pass_id, learner_id)
        self.assertEqual(status, 200, body)
        return body


class HallClassPassTests(ClassPassCase):
    def test_issue_replay_get_and_conflict(self):
        class_pass = self.issue_pass('kite-1', {'last_desk': 'jia'})
        self.assertEqual(class_pass['class_pass_id'], 1)
        self.assertEqual(class_pass['proof_id'], self.proof_id)
        self.assertEqual(class_pass['last_mode'], 'desk')
        self.assertEqual(class_pass['last_desk'], 'jia')
        replay = self.issue_pass('kite-1', {'last_desk': 'jia'})
        self.assertEqual(replay, class_pass)
        self.assertEqual(self.hall.ok(f"/class-passes/{class_pass['class_pass_id']}"),
                         {'class_pass': class_pass})
        conflict = self.assert_error(
            self.hall, '/class-passes', 409, 'class_pass_conflict',
            {**_base_issue('kite-1', self.original), 'desk_ids': list(DESK_IDS),
             'learner_id': 'xiaohe', 'last_desk': 'yi'})
        self.assertIn('different', conflict['message'])

    def test_named_mode_payload_and_validation(self):
        class_pass = self.issue_pass('kite-2', {'last_learner_id': 'xiaocen'})
        self.assertEqual(class_pass['last_mode'], 'named')
        self.assertEqual(class_pass['last_learner_id'], 'xiaocen')
        self.assertNotIn('last_desk', class_pass)
        for body, code in (
            ({**_base_issue('bad-1', self.original), 'desk_ids': list(DESK_IDS),
              'learner_id': 'xiaohe'}, 'invalid_input'),
            ({**_base_issue('bad-2', self.original), 'desk_ids': list(DESK_IDS),
              'learner_id': 'xiaohe', 'last_desk': 'jia', 'last_learner_id': 'xiaocen'},
             'invalid_input'),
            ({**_base_issue('bad-3', self.original), 'desk_ids': ['jia', 'jia'],
              'learner_id': 'xiaohe', 'last_desk': 'jia'}, 'invalid_input'),
            ({**_base_issue('bad-4', self.original), 'desk_ids': list(DESK_IDS),
              'learner_id': 'xiaohe', 'last_desk': 'bing'}, 'invalid_input'),
            ({**_base_issue('bad-5', self.original), 'desk_ids': list(DESK_IDS),
              'learner_id': 'xiaohe', 'last_learner_id': 'xiaohe'}, 'invalid_input'),
        ):
            self.assert_error(self.hall, '/class-passes', 400, code, body)

    def test_unknown_issue_and_cross_proof_conflict(self):
        self.assert_error(self.hall, '/class-passes', 404, 'unknown_issue', {
            **_base_issue('missing', self.original), 'left_issue_no': 999,
            'desk_ids': list(DESK_IDS), 'learner_id': 'xiaohe', 'last_desk': 'jia'})
        _, late = self.late_pair()
        self.assert_error(self.hall, '/class-passes', 409, 'class_pass_scope', {
            'request_id': 'mixed', 'left_issue_no': self.original['left']['issue_no'],
            'right_issue_no': late['right']['issue_no'], 'desk_ids': list(DESK_IDS),
            'learner_id': 'xiaohe', 'last_desk': 'jia'})
        self.assert_error(self.hall, '/class-passes/999', 404, 'unknown_class_pass')


def _base_issue(request_id, pair):
    return {
        'request_id': request_id,
        'left_issue_no': pair['left']['issue_no'],
        'right_issue_no': pair['right']['issue_no'],
    }


class DeskIntakeTests(ClassPassCase):
    def test_only_designated_desks_accept_pass(self):
        class_pass = self.issue_pass('kite-intake', {'last_desk': 'jia'})
        for desk in DESK_IDS:
            receipt = self.deliver_pass(class_pass, desk)
            self.assertEqual(receipt, {'class_pass_id': class_pass['class_pass_id'], 'desk_id': desk})
            self.assertEqual(self.deliver_pass(class_pass, desk), receipt)
        bing_db = self.hall_db.parent / 'follow-bing.sqlite3'
        bing = self.desk_lifetime.enter_context(running(make_follow_handler(bing_db, 'bing')))
        self.assert_error(bing, '/intake', 409, 'wrong_desk',
                          {'scene': self.scope['scene'], 'payload': class_pass})

    def test_scene_and_content_conflicts(self):
        class_pass = self.issue_pass('kite-conflict', {'last_desk': 'jia'})
        self.deliver_pass(class_pass, 'jia')
        self.assert_error(self.desks['jia'], '/intake', 409, 'wrong_scene',
                          {'scene': 'morning', 'payload': class_pass})
        changed = dict(class_pass)
        changed['learner_id'] = 'another'
        self.assert_error(self.desks['jia'], '/intake', 409, 'class_pass_conflict',
                          {'scene': self.scope['scene'], 'payload': changed})

    def test_desk_without_identity_rejects_class_pass(self):
        plain_db = self.hall_db.parent / 'plain.sqlite3'
        plain = self.desk_lifetime.enter_context(running(make_follow_handler(plain_db)))
        class_pass = self.issue_pass('kite-plain', {'last_desk': 'jia'})
        self.assert_error(plain, '/intake', 409, 'wrong_desk',
                          {'scene': self.scope['scene'], 'payload': class_pass})


class LimitedOpenDeskModeTests(ClassPassCase):
    def setUp(self):
        super().setUp()
        self.class_pass = self.issue_pass('kite-desk', {'last_desk': 'jia'})
        self.cp_id = self.class_pass['class_pass_id']
        for desk in DESK_IDS:
            self.deliver_pass(self.class_pass, desk)
            self.deliver_originals(desk)

    def test_quota_order_and_last_desk_seat(self):
        he_jia = self.limited_ok('jia', 'he-jia', self.cp_id, 'xiaohe')
        self.assertEqual(he_jia['admission'], {
            'class_pass_id': self.cp_id, 'desk_id': 'jia', 'learner_id': 'xiaohe',
            'category': 'cross_desk'})
        self.assertEqual(he_jia['sources']['left']['issue_no'], self.original['left']['issue_no'])
        self.assertEqual(he_jia['sources']['right']['issue_no'], self.original['right']['issue_no'])
        self.limited_ok('yi', 'he-yi', self.cp_id, 'xiaohe')
        self.limited_ok('jia', 'zhu-jia', self.cp_id, 'xiaozhu')
        self.limited_ok('yi', 'shi-yi', self.cp_id, 'xiaoshi')
        # jia holds the published last desk seat.
        ning = self.limited_ok('jia', 'ning-jia', self.cp_id, 'xiaoning')
        self.assertEqual(ning['admission']['category'], 'local')
        # yi has only one local seat, already used by xiaoshi.
        self.assert_error(self.desks['yi'], '/open', 409, 'class_full', {
            **self.scope, 'session_id': 'cen-yi', 'class_pass_id': self.cp_id,
            'learner_id': 'xiaocen'})
        # jia is now full as well.
        self.assert_error(self.desks['jia'], '/open', 409, 'class_full', {
            **self.scope, 'session_id': 'cen-jia', 'class_pass_id': self.cp_id,
            'learner_id': 'xiaocen'})

    def test_admissions_query_and_single_seat_per_learner(self):
        self.limited_ok('jia', 'he-jia', self.cp_id, 'xiaohe')
        self.limited_ok('jia', 'zhu-jia', self.cp_id, 'xiaozhu')
        self.limited_ok('jia', 'zhu-jia-2', self.cp_id, 'xiaozhu')
        view = self.desks['jia'].ok(f'/class-passes/{self.cp_id}')
        self.assertEqual(view['desk_id'], 'jia')
        self.assertEqual(
            sorted(row['learner_id'] for row in view['admissions']),
            ['xiaohe', 'xiaozhu'])
        self.assertTrue(all(row['desk_id'] == 'jia' for row in view['admissions']))
        self.assertEqual(self.desks['jia'].ok(f'/class-passes/{self.cp_id}'), view)

    def test_replay_keeps_first_page_changed_params_conflict(self):
        first = self.limited_ok('jia', 'he-jia', self.cp_id, 'xiaohe')
        self.assertEqual(self.limited_open('jia', 'he-jia', self.cp_id, 'xiaohe')[1], first)
        self.assert_error(self.desks['jia'], '/open', 409, 'session_conflict', {
            **self.scope, 'session_id': 'he-jia', 'class_pass_id': self.cp_id,
            'learner_id': 'xiaozhu'})

    def test_ordinary_session_cannot_become_limited(self):
        ordinary = self.desks['jia'].ok('/open', {**self.scope, 'session_id': 'plain'})
        self.assertEqual(ordinary['status'], 'open')
        self.assert_error(self.desks['jia'], '/open', 409, 'session_conflict', {
            **self.scope, 'session_id': 'plain', 'class_pass_id': self.cp_id,
            'learner_id': 'xiaohe'})


class LimitedOpenNamedModeTests(ClassPassCase):
    def setUp(self):
        super().setUp()
        self.class_pass = self.issue_pass('kite-named', {'last_learner_id': 'xiaocen'})
        self.cp_id = self.class_pass['class_pass_id']
        for desk in DESK_IDS:
            self.deliver_pass(self.class_pass, desk)
            self.deliver_originals(desk)

    def test_reserved_named_learner_and_no_extra_desk_seat(self):
        self.limited_ok('jia', 'zhu-jia', self.cp_id, 'xiaozhu')
        self.limited_ok('yi', 'shi-yi', self.cp_id, 'xiaoshi')
        self.assert_error(self.desks['jia'], '/open', 409, 'class_full', {
            **self.scope, 'session_id': 'ning-jia', 'class_pass_id': self.cp_id,
            'learner_id': 'xiaoning'})
        cen_jia = self.limited_ok('jia', 'cen-jia', self.cp_id, 'xiaocen')
        cen_yi = self.limited_ok('yi', 'cen-yi', self.cp_id, 'xiaocen')
        self.assertEqual(cen_jia['admission']['category'], 'cross_desk')
        self.assertEqual(cen_yi['admission']['category'], 'cross_desk')
        self.limited_ok('jia', 'he-jia', self.cp_id, 'xiaohe')
        self.limited_ok('yi', 'he-yi', self.cp_id, 'xiaohe')
        # Four distinct learners across the whole class; each desk seats three.
        whole_class = set()
        for desk in DESK_IDS:
            view = self.desks[desk].ok(f'/class-passes/{self.cp_id}')
            learners = {row['learner_id'] for row in view['admissions']}
            self.assertEqual(len(learners), 3)
            whole_class |= learners
        self.assertEqual(whole_class, {'xiaohe', 'xiaozhu', 'xiaoshi', 'xiaocen'})
        # A fifth distinct learner cannot be admitted anywhere.
        for desk in DESK_IDS:
            self.assert_error(self.desks[desk], '/open', 409, 'class_full', {
                **self.scope, 'session_id': f'fifth-{desk}', 'class_pass_id': self.cp_id,
                'learner_id': 'xiaowu'})


class WaitingAndOfflineTests(ClassPassCase):
    def test_missing_designated_original_waits_then_succeeds_after_restart(self):
        class_pass = self.issue_pass('kite-wait', {'last_desk': 'jia'})
        cp_id = class_pass['class_pass_id']
        self.deliver_pass(class_pass, 'jia')
        self.desk.ok('/intake', {'scene': self.scope['scene'], 'payload': self.original['left']})
        # Same-proof alternative right and a complete new version cannot substitute.
        self.desk.ok('/intake', {'scene': self.scope['scene'], 'payload': self._other_right()})
        _, late = self.late_pair()
        for route in ('left', 'right'):
            self.desk.ok('/intake', {'scene': self.scope['scene'], 'payload': late[route]})
        status, waiting = self.limited_open('jia', 'zhu-wait', cp_id, 'xiaozhu')
        self.assertEqual((status, waiting), (202, {'status': 'waiting'}))
        # Waiting does not occupy a seat.
        self.assertEqual(self.desk.ok(f'/class-passes/{cp_id}')['admissions'], [])
        # Replay stays waiting.
        self.assertEqual(self.limited_open('jia', 'zhu-wait', cp_id, 'xiaozhu'),
                         (202, {'status': 'waiting'}))
        self.desk.ok('/intake', {'scene': self.scope['scene'], 'payload': self.original['right']})
        status, opened = self.limited_open('jia', 'zhu-wait', cp_id, 'xiaozhu')
        self.assertEqual(status, 200, opened)
        self.assertEqual(opened['admission']['category'], 'local')
        # Restart from the same local database and replay the first page.
        self.restart_named_desk('jia')
        status, replayed = self.limited_open('jia', 'zhu-wait', cp_id, 'xiaozhu')
        self.assertEqual((status, replayed), (200, opened))

    def _other_right(self):
        return self.hall.ok('/issue', {
            'proof_id': self.proof_id, 'route': 'right', 'request_id': 'spare-right'})

    def test_offline_operation_and_closure_keeps_admission(self):
        class_pass = self.issue_pass('kite-offline', {'last_desk': 'jia'})
        cp_id = class_pass['class_pass_id']
        self.deliver_pass(class_pass, 'jia')
        self.deliver_originals('jia')
        self.stop_hall()
        opened = self.limited_ok('jia', 'he-offline', cp_id, 'xiaohe')
        for page in (2, 3):
            self.desk.ok('/page', {'session_id': 'he-offline', 'page': page})
        closed = self.desk.ok('/close', {'session_id': 'he-offline', 'request_id': 'close-1'})
        self.assertEqual(closed['status'], 'closed')
        self.assertEqual(closed['admission'], opened['admission'])
        self.assertEqual(closed['sources'], opened['sources'])
        self.assertEqual(self.desk.ok(f"/closures/{closed['closure_id']}"), closed)

    def test_unknown_pass_and_invalid_fields(self):
        status, body = self.limited_open('jia', 'ghost', 999, 'xiaohe')
        self.assertEqual((status, body['error']), (404, 'unknown_class_pass'))
        status, body = self.desk.call('/open', {
            **self.scope, 'session_id': 'bad', 'class_pass_id': 1, 'learner_id': ' '})
        self.assertEqual((status, body['error']), (400, 'invalid_input'))
