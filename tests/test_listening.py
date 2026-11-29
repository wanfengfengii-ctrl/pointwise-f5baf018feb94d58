from common import call_json
from guide import sample
from player.eligibility import Delivery
from tests.support import HttpCase, evidence, single_recordings


class ListeningTests(HttpCase):
    def test_single_segment(self):
        round_id = self.round_for(single_recordings('A', 'B'))
        first = self.listen(round_id, 'single/request', 'A')
        self.assertEqual(first['status'], 'played')
        self.assertEqual(first['playback']['segments'], ['A'])
        self.assertEqual(first['playback']['sequence'], 1)
        self.assertEqual(self.listen(round_id, 'single/request', 'A'), first)
        self.assertEqual(self.lookup(round_id, 'single/request'), first)
        self.assertEqual(self.listen(round_id, 'single/request', 'B', 409)['error'], 'request_conflict')
        self.assertEqual([row.to_dict() for row in self.terminal.list_history(round_id)], [first['playback']])

    def test_round_scope(self):
        self.put(single_recordings('A', 'B'))
        edition_id = self.publish()['edition_id']
        first_round = self.open_round(edition_id)['round_id']
        second_round = self.open_round(edition_id)['round_id']
        self.assertNotEqual(first_round, second_round)
        first = self.listen(first_round, 'same', 'A')
        self.assertEqual(self.lookup(second_round, 'same', 404)['error'], 'request_not_found')
        second = self.listen(second_round, 'same', 'A')
        self.assertNotEqual(first['delivery_id'], second['delivery_id'])
        self.assertEqual(second['playback']['segments'], ['A'])
        self.assertEqual([item.sequence for item in self.terminal.list_history(first_round)], [1])
        self.assertEqual([item.sequence for item in self.terminal.list_history(second_round)], [2])

    def test_unknown_edition(self):
        self.assertEqual(self.open_round('unknown', 404)['error'], 'edition_not_found')

    def test_unknown_request(self):
        round_id = self.round_for(single_recordings('A'))
        self.assertEqual(self.lookup(round_id, 'unknown', 404)['error'], 'request_not_found')
        self.assertEqual(self.terminal.list_history(round_id), ())

    def test_bundle_then_tail(self):
        round_id = self.round_for(sample('entrance'))
        first = self.listen(round_id, 'r1', 'A')['playback']
        self.assertEqual((first['recording_id'], first['segments']), ('AB', ['A', 'B']))
        self.assertEqual(self.listen(round_id, 'r2', 'B', 409)['error'], 'no_legal_recording')
        last = self.listen(round_id, 'r3', 'C')['playback']
        self.assertEqual((last['recording_id'], last['segments']), ('C', ['C']))
        self.assertEqual(self.close_round(round_id)['playbacks'], [first, last])

    def test_dead_end(self):
        manifest = sample('gallery')
        round_id = self.round_for(manifest)
        first = self.listen(round_id, 'r1', 'A')['playback']
        second = self.listen(round_id, 'r2', 'B')['playback']
        receipt = self.close_round(round_id)
        expected = [['AC', ['A', 'C']], ['BD', ['B', 'D']]]
        actual = [[item['recording_id'], item['segments']] for item in (first, second)]
        downstream = [[item['recording_id'], item['segments']] for item in receipt['playbacks']]
        self.assertEqual(actual, expected)
        self.assertEqual(downstream, expected)
        self.assertEqual([row.to_dict() for row in self.terminal.list_history(round_id)], receipt['playbacks'])
        evidence('v5.dead_end', {'recordings': manifest['recordings'], 'targets': ['A', 'B']},
                 expected, actual, expected, downstream,
                 ['edition/coverage.py', 'session/admission.py', 'player/play.py', 'closeout/reconcile.py'],
                 'AB leaves C,D with no disjoint choices. AC leaves exactly BD.')

    def test_multiple_choices(self):
        manifest = sample('gallery')
        manifest['recordings'].extend([
            {'id': 'AD', 'segments': ['A', 'D'], 'duration_ms': 1200},
            {'id': 'BC', 'segments': ['B', 'C'], 'duration_ms': 1250},
        ])
        round_id = self.round_for(manifest)
        first = self.listen(round_id, 'r1', 'A')['playback']
        tails = {'AC': ('BD', ['B', 'D']), 'AD': ('BC', ['B', 'C'])}
        self.assertIn(first['recording_id'], tails)
        second = self.listen(round_id, 'r2', 'B')['playback']
        self.assertEqual((second['recording_id'], second['segments']), tails[first['recording_id']])
        self.assertEqual(self.close_round(round_id)['playbacks'], [first, second])

    def test_authorized_delivery(self):
        round_id = self.round_for(sample('gallery'))
        first = self.listen(round_id, 'r1', 'A')['playback']
        delivered = self.last_delivery()
        self.assertEqual(delivered['recording_id'], 'AC')
        self.assertEqual(delivered['delivery_id'], first['delivery_id'])
        actual = self.terminal.list_history(round_id)
        self.assertEqual([(row.recording_id, row.segments) for row in actual], [('AC', ('A', 'C'))])
        replay = self.terminal.deliver(Delivery.from_dict(delivered))
        self.assertEqual(replay.playback, actual[0])
        status, invalid = call_json(self.terminal_url, 'POST', '/deliveries', {
            **delivered, 'delivery_id': 'invalid-target', 'recording_id': 'BD',
        })
        self.assertEqual((status, invalid['error']), (422, 'invalid_delivery'))
        self.assertEqual(self.terminal.list_history(round_id), actual)

    def test_lost_reply_after_play(self):
        self.reopen('drop')
        round_id = self.round_for(sample('gallery'))
        waiting = self.listen(round_id, 'r1', 'A', 202)
        self.assertEqual(waiting['status'], 'pending')
        self.assertNotIn('playback', waiting)
        lost = self.lost_outcome()
        self.assertEqual(lost['playback']['sequence'], 1)
        self.assertEqual(lost['playback']['recording_id'], 'AC')
        self.assertEqual(lost['playback']['segments'], ['A', 'C'])
        self.assertEqual(self.listen(round_id, 'r2', 'B', 202), waiting)
        self.assertEqual(self.close_round(round_id, status=202), waiting)
        self.assertEqual(self.lookup(round_id, 'r2', 404)['error'], 'request_not_found')
        self.assertEqual(self.receipt(round_id, status=404)['error'], 'receipt_not_found')

        self.reopen()
        recovered = self.lookup(round_id, 'r1')
        self.assertEqual(recovered['playback'], lost['playback'])
        self.assertEqual(self.listen(round_id, 'r1', 'A'), recovered)
        self.assertEqual(self.listen(round_id, 'repeat-C', 'C', 409)['error'], 'no_legal_recording')
        second = self.listen(round_id, 'r2', 'B')
        self.assertEqual((second['playback']['sequence'], second['playback']['segments']), (2, ['B', 'D']))
        receipt = self.close_round(round_id)
        self.assertEqual(receipt['playbacks'], [recovered['playback'], second['playback']])
        self.assertEqual([row.to_dict() for row in self.terminal.list_history(round_id)], receipt['playbacks'])
        actual = [recovered['playback'][key] for key in ('recording_id', 'segments', 'sequence')]
        evidence('v6.bundle_proof', {'target': 'A', 'reply_lost_after': 'terminal_commit'},
                 ['AC', ['A', 'C'], 1], actual, ['AC', 'BD'],
                 [row['recording_id'] for row in receipt['playbacks']],
                 ['player/history.py', 'player/outcomes.py', 'session/resolve.py', 'closeout/issue.py'],
                 'The first actual play is AC, which uses both A and C. The remaining recording is BD.')

    def test_late_delivery_after_no_play(self):
        self.reopen('hold')
        round_id = self.round_for(sample('gallery'))
        waiting = self.listen(round_id, 'r1', 'A', 202)
        held = Delivery.from_dict(self.last_delivery())
        self.assertEqual(held.recording_id, 'AC')
        self.assertEqual(held.delivery_id, waiting['delivery_id'])
        self.assertIsNone(self.terminal.query(held.delivery_id))
        self.assertEqual(self.lookup(round_id, 'r1', 202), waiting)
        self.assertEqual(self.close_round(round_id, status=202), waiting)
        sealed = self.terminal.finalize(held.delivery_id)
        self.assertEqual(sealed.status, 'not_played')
        self.reopen()
        not_played = self.lookup(round_id, 'r1')
        self.assertEqual(not_played['status'], 'not_played')
        self.assertNotIn('playback', not_played)
        self.assertEqual(self.terminal.deliver(held), sealed)
        self.assertEqual(self.terminal.list_history(round_id), ())
        self.assertEqual(self.listen(round_id, 'r1', 'B', 409)['error'], 'request_conflict')
        played = self.listen(round_id, 'r1', 'A')
        self.assertNotEqual(played['delivery_id'], held.delivery_id)
        self.assertEqual((played['playback']['sequence'], played['playback']['segments']), (1, ['A', 'C']))
        self.assertEqual(self.terminal.deliver(held), sealed)
        self.assertEqual(self.listen(round_id, 'r1', 'A'), played)
        self.assertEqual([row.to_dict() for row in self.terminal.list_history(round_id)], [played['playback']])

    def test_retry_checks_current_coverage(self):
        self.reopen('hold')
        round_id = self.round_for(sample('gallery'))
        waiting = self.listen(round_id, 'r1', 'A', 202)
        self.terminal.finalize(waiting['delivery_id'])
        self.assertEqual(self.lookup(round_id, 'r1')['status'], 'not_played')
        first = self.listen(round_id, 'r2', 'C')
        self.assertEqual(first['playback']['segments'], ['A', 'C'])
        self.assertEqual(self.listen(round_id, 'r1', 'A', 409)['error'], 'no_legal_recording')
        self.assertEqual(self.lookup(round_id, 'r1')['status'], 'not_played')
        self.assertEqual(len(self.terminal.list_history(round_id)), 1)
