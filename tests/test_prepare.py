from rehearsal_demo import publish_pair, revise_from_late_sample
from score.initialize import initialize_rehearsal
from tests.support import RehearsalCase, scenario


class PrepareTests(RehearsalCase):
    def preview(self, revision, page_size=2):
        return self.hall.ok('/preview', {
            **self.scope, 'left_draft': revision['drafts']['left'],
            'right_draft': revision['drafts']['right'], 'page_size': page_size,
        })

    def test_aligned_order_and_issued_pages(self):
        proof, issued = self.initial_pair()
        expected = [['z-lift', 'a-lift'], ['wrist', 'wind'], ['rack']]
        actual = {route: [[cue['occurrence_id'] for cue in page['cues']] for page in proof['pages'][route]]
                  for route in ('left', 'right')}
        self.assertEqual(proof['missing'], [])
        self.assertTrue(proof['approvable'])
        self.assertEqual(actual, {'left': expected, 'right': expected})
        self.assertEqual(self.hall.ok(f"/proofs/{proof['proof_id']}"), proof)
        expected_issued = {
            'left': [['先提横线', '再提尾线'], ['左腕转半圈', '合收双线'], ['轻放木架']],
            'right': [['留意左翼先起', '留意尾羽随后升起'], ['看纸鸢转身', '向中心看'], ['等纸鸢停稳']],
        }
        actual_issued = {route: [[cue['text'] for cue in page['cues']] for page in payload['pages']]
                         for route, payload in issued.items()}
        self.assertEqual(actual_issued, expected_issued)
        for route, payload in issued.items():
            self.assertEqual(payload['issue_no'], 1)
            self.assertEqual(payload['route'], route)
            self.assertEqual([page['page'] for page in payload['pages']], [1, 2, 3])
            self.assertEqual([[cue['slot'] for cue in page['cues']] for page in payload['pages']], [[1, 2], [1, 2], [1]])
        scenario('n1', {'drafts': self.base['drafts'], 'page_size': 2,
                       'score': self.hall.ok(f"/scores/{self.base['score_id']}")['actions']},
                 {'left': expected, 'right': expected}, actual, expected_issued, actual_issued,
                 ['score/actions.py', 'proof/pagination.py', 'proof/preview.py', 'publish/payloads.py'],
                 'Hand order the five sample appearances by beat and original entry, then group two per page.')

    def test_beat_tie_at_page_break(self):
        proof, issued = self.initial_pair(page_size=1)
        for route in ('left', 'right'):
            self.assertEqual([page['cues'][0]['occurrence_id'] for page in proof['pages'][route]][:2], ['z-lift', 'a-lift'])
            self.assertEqual([page['cues'][0]['beat'] for page in issued[route]['pages']][:2], [8, 8])
        self.assertEqual([page['cues'][0]['text'] for page in issued['left']['pages']][:2], ['先提横线', '再提尾线'])
        self.assertEqual([page['cues'][0]['text'] for page in issued['right']['pages']][:2], ['留意左翼先起', '留意尾羽随后升起'])

    def test_missing_second_same_name_blocks_approval_and_issue(self):
        draft = self.hall.ok(f"/drafts/{self.base['drafts']['right']}")
        del draft['cues']['a-lift']
        new = self.hall.ok('/revise', {**self.scope, 'score_id': self.base['score_id'], 'drafts': {'right': draft['cues']}})
        mixed = {**self.base, 'drafts': {**self.base['drafts'], **new['drafts']}}
        proof = self.preview(mixed)
        expected = [{'route': 'right', 'occurrence_id': 'a-lift'}]
        self.assertEqual(proof['missing'], expected)
        self.assertFalse(proof['approvable'])
        approval = self.assert_error(self.hall, '/approve', 409, 'proof_incomplete', {'proof_id': proof['proof_id']})
        attempt = self.assert_error(self.hall, '/issue', 409, 'proof_not_approved', {
            'proof_id': proof['proof_id'], 'route': 'left', 'request_id': 'missing-left',
        })
        original_lookup = self.assert_error(self.hall, '/issues/left/1', 404, 'unknown_issue')
        _, healthy = self.initial_pair()
        self.assertEqual(healthy['left']['issue_no'], 1)
        downstream = [approval['error'], attempt['error'], original_lookup['error']]
        scenario('n2', {'removed': 'a-lift', 'route': 'right'}, expected, proof['missing'],
                 ['proof_incomplete', 'proof_not_approved', 'unknown_issue'], downstream,
                 ['proof/coverage.py', 'proof/approval.py', 'publish/issues.py', 'publish/history.py'],
                 'The initial two right-hand lift cues are distinct and the second appearance alone was removed.')

    def test_null_whitespace_empty_score_and_bad_page_size(self):
        new = self.hall.ok('/revise', {
            **self.scope, 'score_id': self.base['score_id'],
            'drafts': {'left': {'z-lift': None, 'a-lift': '  ', 'wrist': '转', 'wind': '收', 'rack': '归'}},
        })
        proof = self.preview({**self.base, 'drafts': {**self.base['drafts'], **new['drafts']}})
        self.assertEqual(proof['missing'], [
            {'route': 'left', 'occurrence_id': 'z-lift'}, {'route': 'left', 'occurrence_id': 'a-lift'},
        ])
        arguments = {**self.scope, 'left_draft': self.base['drafts']['left'], 'right_draft': self.base['drafts']['right']}
        for invalid in (0, -1, 1.5, True):
            with self.subTest(page_size=invalid):
                self.assert_error(self.hall, '/preview', 400, 'invalid_input', {**arguments, 'page_size': invalid})
        self.assert_error(self.hall, '/proofs/2', 404, 'unknown_proof')
        empty = self.hall.ok('/revise', {**self.scope, 'actions': [], 'drafts': {'left': {}, 'right': {}}})
        empty_proof = self.preview(empty)
        self.assertEqual(empty_proof['pages'], {'left': [], 'right': []})
        self.assertEqual(empty_proof['missing'], [])
        self.assertFalse(empty_proof['approvable'])
        self.assert_error(self.hall, '/approve', 409, 'proof_incomplete', {'proof_id': empty_proof['proof_id']})
        self.assert_error(self.hall, '/preview', 400, 'draft_scope', {**arguments, 'right_draft': empty['drafts']['right'], 'page_size': 2})

    def test_invalid_occurrence_reference_rolls_back_all_changes(self):
        invalid = {
            'scene': 'other', 'scene_title': '晨场', 'curtain': 'kite', 'curtain_title': '纸鸢起势', 'position': 1,
            'actions': [{'occurrence_id': 'a-lift', 'name': '提线', 'beat': 8}],
            'drafts': {'left': {'a-lift': '起'}, 'right': {'z-lift': '看'}},
        }
        self.assert_error(self.hall, '/revise', 400, 'unknown_occurrence', invalid)
        self.assertEqual(self.hall.ok('/scenes/other/curtains'), {'curtains': []})
        self.assert_error(self.hall, '/scores/2', 404, 'unknown_score')
        self.assert_error(self.hall, '/drafts/3', 404, 'unknown_draft')
        self.assert_error(self.hall, '/revisions/2', 404, 'unknown_revision')
        invalid['drafts']['right'] = {'a-lift': '看'}
        good = self.hall.ok('/revise', invalid)
        self.assertEqual(good['revision_id'], 2)
        self.assertEqual(self.hall.ok('/revisions/2'), good)

    def test_exact_integer_beats_and_curtain_order(self):
        high = 10 ** 24
        second = {**self.scope, 'scene_title': '青石社区偶戏馆晚场', 'curtain': 'bow',
                  'curtain_title': '谢幕', 'position': 2,
                  'actions': [{'occurrence_id': 'end', 'name': '鞠躬', 'beat': high + 1},
                              {'occurrence_id': 'start', 'name': '站定', 'beat': high}],
                  'drafts': {'left': {'end': '鞠躬', 'start': '站定'}, 'right': {'end': '看谢幕', 'start': '看就位'}}}
        for invalid in (True, '8', 8.5, None):
            with self.subTest(beat=invalid):
                actions = [{**second['actions'][0], 'beat': invalid}]
                self.assert_error(self.hall, '/revise', 400, 'invalid_input', {**second, 'actions': actions})
        revision = self.hall.ok('/revise', second)
        self.assertEqual([row['curtain'] for row in self.hall.ok('/scenes/evening/curtains')['curtains']], ['kite', 'bow'])
        preview, issued = publish_pair(self.hall, revision, 'bow')
        self.assertEqual([item['occurrence_id'] for item in preview['occurrences']], ['start', 'end'])
        self.assertEqual([cue['beat'] for cue in issued['right']['pages'][0]['cues']], [high, high + 1])

    def test_preview_snapshot_survives_later_work_draft(self):
        proof = self.preview(self.base)
        changed, _ = revise_from_late_sample(self.hall, self.base['score_id'])
        self.assertNotEqual(changed['drafts'], proof['draft_ids'])
        self.assertEqual(self.hall.ok('/approve', {'proof_id': proof['proof_id']})['status'], 'approved')
        for route, expected in [('left', '先提横线'), ('right', '留意左翼先起')]:
            issued = self.hall.ok('/issue', {'proof_id': proof['proof_id'], 'route': route, 'request_id': f'old-{route}'})
            self.assertEqual(issued['draft_id'], self.base['drafts'][route])
            self.assertEqual(issued['pages'][0]['cues'][0]['text'], expected)
        self.assertEqual(self.hall.ok(f"/proofs/{proof['proof_id']}"), proof)

    def test_seed_replay_and_issue_replay_preserve_both_histories(self):
        proof, old = self.initial_pair()
        change, page_size = revise_from_late_sample(self.hall, self.base['score_id'])
        _, new = publish_pair(self.hall, change, 'later', page_size)
        self.assertGreater(new['left']['issue_no'], old['left']['issue_no'])
        before_reset = self.hall.ok(f"/revisions/{change['revision_id']}")
        self.assertEqual(initialize_rehearsal(self.hall_db), {'scene': 'evening', 'added': [], 'skipped': ['kite']})
        actual = self.hall.ok(f"/revisions/{change['revision_id']}")
        self.assertEqual(actual, before_reset)
        changed_text = self.hall.ok(f"/drafts/{change['drafts']['left']}")['cues']['z-lift']
        self.assertEqual(changed_text, '轻提前横线')
        refetched = {}
        for route in ('left', 'right'):
            self.assertEqual(self.hall.ok('/issue', {
                'proof_id': proof['proof_id'], 'route': route, 'request_id': f'original-{route}',
            }), old[route])
            refetched[route] = self.hall.ok(f"/issues/{route}/{old[route]['issue_no']}")
            self.assertEqual(refetched[route], old[route])
        scenario('n3', {'old_proof': proof['proof_id'], 'retained_revision': change['revision_id']},
                 '轻提前横线', changed_text, old, refetched,
                 ['score/initialize.py', 'score/revisions.py', 'publish/history.py', 'publish/issues.py'],
                 'Compare the revised words with the late sample and compare the old issue with its captured first response.')

    def test_issue_request_conflict_preserves_original_and_numbering(self):
        proof, old = self.initial_pair()
        args = {'proof_id': proof['proof_id'], 'route': 'right', 'request_id': 'original-left'}
        self.assert_error(self.hall, '/issue', 409, 'issue_request_conflict', args)
        self.assertEqual(self.hall.ok('/issues/left/1'), old['left'])
        self.assertEqual(self.hall.ok('/issue', {**args, 'request_id': 'second-right'})['issue_no'], 2)
        self.assert_error(self.hall, '/issues/left/2', 404, 'unknown_issue')
