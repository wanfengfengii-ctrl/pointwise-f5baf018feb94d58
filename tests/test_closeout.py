from player.eligibility import Delivery
from tests.support import HttpCase, single_recordings


class CloseoutTests(HttpCase):
    def test_missing_segment(self):
        round_id = self.round_for(single_recordings('A', 'B'))
        first = self.listen(round_id, 'r1', 'A')
        missing = self.close_round(round_id, status=409)
        self.assertEqual(missing['error'], 'incomplete_playback')
        self.assertNotIn('receipt_id', missing)
        self.assertEqual(self.receipt(round_id, status=404)['error'], 'receipt_not_found')
        second = self.listen(round_id, 'r2', 'B')
        self.assertEqual(self.close_round(round_id)['playbacks'], [first['playback'], second['playback']])

    def test_pending_close(self):
        self.reopen('hold')
        round_id = self.round_for(single_recordings('A'))
        waiting = self.listen(round_id, 'r1', 'A', 202)
        self.assertEqual(self.close_round(round_id, status=202), waiting)
        self.assertEqual(self.receipt(round_id, status=404)['error'], 'receipt_not_found')
        self.terminal.finalize(waiting['delivery_id'])
        self.assertEqual(self.lookup(round_id, 'r1')['status'], 'not_played')
        self.assertEqual(self.close_round(round_id, status=409)['error'], 'incomplete_playback')
        played = self.listen(round_id, 'r1', 'A')
        self.assertEqual(self.close_round(round_id)['playbacks'], [played['playback']])

    def test_exact_history(self):
        self.put(single_recordings('A', 'B'))
        edition_id = self.publish()['edition_id']
        self.put(single_recordings('X'), 'other')
        other_edition = self.publish('other')['edition_id']
        for case in ('repeat', 'outside', 'unconfirmed'):
            with self.subTest(case=case):
                round_id = self.open_round(edition_id)['round_id']
                self.listen(round_id, 'r1', 'A')
                if case != 'unconfirmed':
                    self.listen(round_id, 'r2', 'B')
                stray_edition, target = {
                    'repeat': (edition_id, 'A'),
                    'outside': (other_edition, 'X'),
                    'unconfirmed': (edition_id, 'B'),
                }[case]
                stray = Delivery('stray-' + case, round_id, stray_edition, 'outside-service', target, target)
                self.assertEqual(self.terminal.deliver(stray).playback.segments, (target,))
                self.assertEqual(self.close_round(round_id, status=409)['error'], 'incomplete_playback')
                self.assertEqual(self.receipt(round_id, status=404)['error'], 'receipt_not_found')

    def test_review_original_receipt(self):
        round_id = self.round_for(single_recordings('A', 'B'))
        first = self.listen(round_id, 'r1', 'B')
        second = self.listen(round_id, 'r2', 'A')
        signed = self.close_round(round_id)
        self.assertTrue(signed['receipt_id'])
        self.assertEqual(signed['playbacks'], [first['playback'], second['playback']])
        self.assertEqual([row['sequence'] for row in signed['playbacks']], [1, 2])
        self.assertEqual([row['segments'] for row in signed['playbacks']], [['B'], ['A']])
        self.reopen()
        self.assertEqual(self.receipt(round_id), signed)
        self.assertEqual(self.lookup(round_id, 'r1'), first)
        self.assertEqual(self.listen(round_id, 'r1', 'B'), first)
        self.assertEqual(self.listen(round_id, 'new', 'B', 409)['error'], 'round_closed')

    def test_repeat_close(self):
        round_id = self.round_for(single_recordings('A'))
        self.listen(round_id, 'r1', 'A')
        signed = self.close_round(round_id, request_id='close/first')
        self.reopen()
        self.assertEqual(self.close_round(round_id, 'close/first', 200), signed)
        self.assertEqual(self.receipt(round_id, 'close/first'), signed)
        self.assertEqual(self.close_round(round_id, 'new-close', 409)['error'], 'round_closed')
        self.assertEqual(self.receipt(round_id, 'new-close', 404)['error'], 'receipt_not_found')

    def test_unknown_receipt(self):
        round_id = self.round_for(single_recordings('A'))
        self.assertEqual(self.receipt(round_id, 'not-issued', 404), {'error': 'receipt_not_found'})
