from copy import deepcopy

from rehearsal_demo import publish_pair
from tests.support import RehearsalCase, scenario


class FollowTests(RehearsalCase):
    def test_wrong_scene_does_not_affect_original_intake(self):
        _, pair = self.initial_pair()
        left = self.intake(pair['left'])
        foreign = self.hall.ok('/revise', {
            'scene': 'morning', 'scene_title': '晨场', 'curtain': 'kite', 'curtain_title': '纸鸢起势', 'position': 1,
            'actions': [{'occurrence_id': 'z-lift', 'name': '提线', 'beat': 8}],
            'drafts': {'left': {'z-lift': '另场起'}, 'right': {'z-lift': '另场看'}},
        })
        _, other = publish_pair(self.hall, foreign, 'foreign')
        refused = self.assert_error(self.desk, '/intake', 409, 'wrong_scene', {
            'scene': self.scope['scene'], 'payload': other['right'],
        })
        listed = self.desk.ok('/receipts/evening/kite')['receipts']
        self.assertEqual(listed, [left])
        self.assertEqual(self.desk.ok(f"/receipts/{left['receipt_id']}")['payload'], pair['left'])
        right = self.intake(pair['right'])
        opened = self.open_session()
        self.assertEqual(opened['sources'], {'left': left, 'right': right})
        scenario('n4', {'receiving_scene': 'evening', 'incoming_scene': other['right']['scene']},
                 'wrong_scene', refused['error'], {'left': left, 'right': right}, opened['sources'],
                 ['follow/intake.py', 'follow/casting.py', 'follow/sessions.py'],
                 'The other curtain shares its title and identifier, but its issuer records a different scene.')

    def test_receipt_replay_and_conflicting_redelivery(self):
        _, issued = self.initial_pair()
        payload = issued['left']
        first = self.intake(payload)
        self.restart_desk()
        self.assertEqual(self.intake(dict(reversed(list(payload.items())))), first)
        changed = deepcopy(payload)
        changed['pages'][0]['cues'][0]['text'] = '错稿'
        self.assert_error(self.desk, '/intake', 409, 'redelivery_conflict', {'scene': 'evening', 'payload': changed})
        self.assertEqual(self.desk.ok('/receipts/evening/kite'), {'receipts': [first]})
        self.assertEqual(self.desk.ok(f"/receipts/{first['receipt_id']}")['payload'], payload)
        right = self.intake(issued['right'])
        self.assertEqual(self.open_session()['sources'], {'left': first, 'right': right})

    def test_wait_then_open_same_number_offline(self):
        _, pair = self.initial_pair()
        left = self.intake(pair['left'])
        self.stop_hall()
        waiting = self.open_session()
        self.assertEqual(waiting, {'status': 'waiting'})
        self.assert_error(self.desk, '/page', 404, 'unknown_session', {'session_id': 'session', 'page': 1})
        right = self.intake(pair['right'])
        opened = self.open_session()
        self.assertEqual(opened['status'], 'open')
        self.assertEqual(opened['page'], 1)
        self.assertEqual(opened['sources'], {'left': left, 'right': right})
        self.assertTrue(opened['receipt'])
        scenario('n5', {'before_open': [left], 'delayed_issue': right},
                 {'status': 'waiting'}, waiting, {'left': left, 'right': right}, opened['sources'],
                 ['follow/intake.py', 'follow/casting.py', 'follow/sessions.py', 'follow/store.py'],
                 'A same-proof pair exists only after the separately issued right-hand item arrives.')

    def test_open_repeat_keeps_first_page_and_refuses_changed_scope(self):
        _, pair = self.initial_pair()
        self.deliver(pair)
        first = self.open_session()
        page_two = self.page(2)
        self.assertEqual(self.open_session(), first)
        self.assertEqual(self.page(2), page_two)
        for changed in ({'scene': 'morning'}, {'curtain': 'other'}):
            self.assert_error(self.desk, '/open', 409, 'session_conflict', {**self.scope, **changed, 'session_id': 'session'})
        self.assertEqual(self.page(3)['sources'], first['sources'])

    def test_page_before_open_and_skips_do_not_advance(self):
        _, pair = self.initial_pair()
        sources = self.deliver(pair)
        self.stop_hall()
        self.assert_error(self.desk, '/page', 404, 'unknown_session', {'session_id': 'session', 'page': 1})
        opened = self.open_session()
        request = {'session_id': 'session'}
        skipped = self.assert_error(self.desk, '/page', 409, 'page_out_of_order', {**request, 'page': 3})
        self.assert_error(self.desk, '/page', 409, 'page_out_of_range', {**request, 'page': 4})
        second = self.page(2)
        replay = self.page(2)
        last = self.page(3)
        self.assertEqual(replay, second)
        self.assertEqual(self.page(1), {key: value for key, value in opened.items() if key != 'status'})
        self.assertEqual([cue['text'] for cue in second['routes']['left']], ['左腕转半圈', '合收双线'])
        self.assertEqual([cue['text'] for cue in last['routes']['right']], ['等纸鸢停稳'])
        self.assertEqual([second['sources'], last['sources']], [sources, sources])
        self.assertEqual([second['page'], last['page']], [2, 3])
        self.assertNotEqual(second['receipt'], last['receipt'])
        scenario('n6', {'claims': [3, 4, 2, 2, 3]}, 'page_out_of_order', skipped['error'], [2, 3],
                 [second['page'], last['page']], ['follow/pages.py', 'follow/store.py', 'follow/sessions.py'],
                 'After page one the sole valid first claim is two, and replay leaves three as the next page.')

    def test_late_delivery_reopen_preserves_old_session(self):
        _, old = self.initial_pair()
        _, late = self.late_pair()
        old_sources = self.deliver(old)
        first = self.open_session()
        new_left = self.intake(late['left'])
        self.assertEqual(self.open_session('one-new-issue')['sources'], old_sources)
        new_right = self.intake(late['right'])
        self.stop_hall()
        self.restart_desk()
        self.assertEqual(self.open_session(), first)
        self.assert_error(self.desk, '/open', 409, 'session_conflict', {**self.scope, 'curtain': 'changed', 'session_id': 'session'})
        second = self.page(2)
        self.assertEqual(second['sources'], old_sources)
        self.assertEqual(second['routes']['left'][0]['text'], '左腕转半圈')
        self.assertEqual(self.page(2), second)
        self.assertEqual(self.page(3)['sources'], old_sources)
        closure = self.desk.ok('/close', {'session_id': 'session', 'request_id': 'finish-old'})
        self.assertEqual(closure['sources'], old_sources)
        self.assertEqual(closure['sequence'][2]['left'], '左腕转半圈')
        fresh = self.open_session('fresh')
        self.assertEqual(fresh['sources'], {'left': new_left, 'right': new_right})
        self.assertEqual(fresh['routes']['left'][0]['text'], '轻提前横线')

    def test_v1_priority_uses_proof_then_local_receipt_order(self):
        old_proof, old = self.initial_pair()
        _, late = self.late_pair()
        late_sources = self.deliver(late)
        self.deliver(old)
        third_left = self.hall.ok('/issue', {
            'proof_id': old_proof['proof_id'], 'route': 'left', 'request_id': 'old-spare',
        })
        self.assertGreater(third_left['issue_no'], late['left']['issue_no'])
        self.intake(third_left)
        self.assertEqual(self.open_session('proof-priority')['sources'], late_sources)
        first_copy = self.hall.ok('/issue', {
            'proof_id': late['left']['proof_id'], 'route': 'left', 'request_id': 'new-copy-first',
        })
        second_copy = self.hall.ok('/issue', {
            'proof_id': late['left']['proof_id'], 'route': 'left', 'request_id': 'new-copy-second',
        })
        self.intake(second_copy)
        last_arrival = self.intake(first_copy)
        self.assertEqual(self.open_session('arrival-priority')['sources'], {**late_sources, 'left': last_arrival})

    def test_single_page_is_complete_at_open(self):
        _, issued = self.initial_pair(page_size=9)
        self.deliver(issued)
        opened = self.open_session()
        self.assertEqual(len(opened['routes']['left']), 5)
        closed = self.desk.ok('/close', {'session_id': 'session', 'request_id': 'single'})
        self.assertEqual(closed['pages'], [{'page': 1, 'receipt': opened['receipt']}])
        self.assertEqual(closed['sources'], opened['sources'])
        self.assertEqual(len(closed['sequence']), 5)
