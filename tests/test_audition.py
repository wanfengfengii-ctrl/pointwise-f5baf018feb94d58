from guide import sample
from player.eligibility import Delivery
from tests.support import HttpCase


def alternate_manifest():
    return {
        'segments': [
            {'id': 'A', 'name': 'A'},
            {'id': 'B', 'name': 'B'},
            {'id': 'C', 'name': 'C'},
            {'id': 'D', 'name': 'D'},
        ],
        'recordings': [
            {'id': 'A', 'segments': ['A'], 'duration_ms': 1},
            {'id': 'B', 'segments': ['B'], 'duration_ms': 2},
            {'id': 'BCD', 'segments': ['B', 'C', 'D'], 'duration_ms': 3},
            {'id': 'ACD', 'segments': ['A', 'C', 'D'], 'duration_ms': 4},
        ],
    }


class AuditionTests(HttpCase):
    def audition_round(self):
        return self.round_for(sample('audition'))

    def test_first_audition_before_any_listen(self):
        round_id = self.audition_round()
        played = self.audition(round_id, 'try-1', 'AC')
        self.assertEqual(played['recording_id'], 'AC')
        self.assertEqual(played['segments'], ['A', 'C'])
        self.assertEqual(played['sequence'], 1)
        self.assertTrue(played['audition_id'])
        self.assertEqual(self.audition(round_id, 'try-1', 'AC', status=200), played)
        self.assertEqual(self.audition(round_id, 'try-1', 'BD', status=409)['error'], 'audition_conflict')

    def test_second_audition_rejected(self):
        round_id = self.audition_round()
        self.audition(round_id, 'try-1', 'AC')
        self.assertEqual(self.audition(round_id, 'try-2', 'BD', status=409)['error'], 'audition_conflict')

    def test_audition_after_listen_rejected(self):
        round_id = self.audition_round()
        self.listen(round_id, 'r1', 'A')
        self.assertEqual(self.audition(round_id, 'try-1', 'AC', status=409)['error'], 'audition_window_closed')

    def test_audition_must_leave_cover(self):
        round_id = self.round_for(sample('gallery'))
        # gallery has AB, AC, BD only: AB would leave C, D with no disjoint recording.
        self.assertEqual(self.audition(round_id, 'try-1', 'AB', status=409)['error'], 'audition_ineligible')
        # AC leaves exactly BD, so it is a legal audition.
        self.assertEqual(self.audition(round_id, 'try-2', 'AC')['sequence'], 1)

    def test_audition_counts_no_progress(self):
        round_id = self.audition_round()
        self.audition(round_id, 'try-1', 'AC')
        # Selection is unchanged by the audible-but-uncounted audition: B still picks AB.
        first = self.listen(round_id, 'r1', 'B')
        self.assertEqual(first['playback']['recording_id'], 'AB')

    def test_race_ordinary_first_blocks_adoption(self):
        round_id = self.audition_round()
        audition = self.audition(round_id, 'try-1', 'AC')
        played = self.listen(round_id, 'r1', 'B')
        self.assertEqual(played['playback']['recording_id'], 'AB')
        # AB already sounded ordinarily; adopting AC would repeat A.
        self.assertEqual(self.decide(audition['audition_id'], 'use-1', 'use', status=409)['error'],
                         'adoption_ineligible')
        # Complete with C -> CD, and the receipt lists only the ordinary plays.
        tail = self.listen(round_id, 'r2', 'C')
        self.assertEqual(tail['playback']['recording_id'], 'CD')
        receipt = self.close_round(round_id)
        self.assertEqual([row['recording_id'] for row in receipt['playbacks']], ['AB', 'CD'])
        self.assertTrue(all('decision_request_id' not in row for row in receipt['playbacks']))

    def test_adopt_before_ordinary_then_close(self):
        round_id = self.audition_round()
        audition = self.audition(round_id, 'try-1', 'AC')
        adopted = self.decide(audition['audition_id'], 'use-1', 'use')
        self.assertEqual(adopted['action'], 'use')
        self.assertEqual(self.audition_decision(audition['audition_id'], 'use-1'), adopted)
        second = self.listen(round_id, 'r1', 'B')
        self.assertEqual(second['playback']['recording_id'], 'BD')
        receipt = self.close_round(round_id)
        rows = [(row['recording_id'], row['segments'], row['sequence']) for row in receipt['playbacks']]
        self.assertEqual(rows, [('AC', ['A', 'C'], 1), ('BD', ['B', 'D'], 2)])
        adopted_row = receipt['playbacks'][0]
        self.assertEqual(adopted_row['decision_request_id'], 'use-1')
        self.assertEqual(adopted_row['request_id'], 'try-1')
        self.assertEqual(self.receipt(round_id), receipt)

    def test_skip_then_ordinary(self):
        round_id = self.audition_round()
        audition = self.audition(round_id, 'try-1', 'AC')
        skipped = self.decide(audition['audition_id'], 'skip-1', 'skip')
        self.assertEqual(skipped['action'], 'skip')
        self.listen(round_id, 'r1', 'B')
        self.listen(round_id, 'r2', 'C')
        receipt = self.close_round(round_id)
        self.assertEqual([row['recording_id'] for row in receipt['playbacks']], ['AB', 'CD'])
        self.assertTrue(all('decision_request_id' not in row for row in receipt['playbacks']))

    def test_decision_conflicts(self):
        round_id = self.audition_round()
        audition = self.audition(round_id, 'try-1', 'AC')
        self.decide(audition['audition_id'], 'use-1', 'skip')
        self.assertEqual(self.decide(audition['audition_id'], 'use-1', 'use', status=409)['error'],
                         'decision_conflict')
        self.assertEqual(self.decide(audition['audition_id'], 'use-2', 'use', status=409)['error'],
                         'decision_conflict')
        self.assertEqual(self.decide('unknown', 'use-1', 'use', status=404)['error'], 'unknown_audition')

    def test_alternate_manifest_adoption(self):
        round_id = self.round_for(alternate_manifest())
        audition = self.audition(round_id, 'try-1', 'A')
        first = self.listen(round_id, 'r1', 'B')
        self.assertEqual(first['playback']['recording_id'], 'B')
        # Adopting A has no overlap, but C and D cannot be completed on their own.
        self.assertEqual(self.decide(audition['audition_id'], 'use-1', 'use', status=409)['error'],
                         'adoption_ineligible')
        tail = self.listen(round_id, 'r2', 'C')
        self.assertEqual(tail['playback']['recording_id'], 'ACD')
        self.assertEqual([row['recording_id'] for row in self.close_round(round_id)['playbacks']], ['B', 'ACD'])

    def test_decide_at_terminal_with_api_down(self):
        round_id = self.audition_round()
        audition = self.audition(round_id, 'try-1', 'AC')
        self.only_terminal()
        adopted = self.decide(audition['audition_id'], 'decide-1', 'use')
        self.assertEqual(adopted, {'audition_id': audition['audition_id'], 'request_id': 'decide-1', 'action': 'use'})
        # Reopen the API: the decision is read back from the terminal by number.
        self.restore_api()
        self.assertEqual(self.audition_decision(audition['audition_id'], 'decide-1'), adopted)
        self.assertEqual(self.decide(audition['audition_id'], 'decide-1', 'skip', status=409)['error'],
                         'decision_conflict')
        second = self.listen(round_id, 'r1', 'B')
        self.assertEqual(second['playback']['recording_id'], 'BD')
        receipt = self.close_round(round_id)
        self.assertEqual([row['recording_id'] for row in receipt['playbacks']], ['AC', 'BD'])
        self.assertEqual(receipt['playbacks'][0]['decision_request_id'], 'decide-1')

    def test_audition_lost_reply_replays_by_number(self):
        self.reopen('hold')
        round_id = self.audition_round()
        waiting = self.call('POST', f'/rounds/{round_id}/auditions', 503,
                            {'request_id': 'try-1', 'recording_id': 'AC'})
        self.assertEqual(waiting['error'], 'terminal_unavailable')
        held = self.last_audition()
        # Forward the held package; the terminal sounds it once.
        actual = self.terminal.audition(
            __import__('player.auditions', fromlist=['AuditionDelivery']).AuditionDelivery.from_dict(held))
        self.assertEqual(actual.sequence, 1)
        # A replay with the same parameters recovers the original sequence.
        replay = self.audition(round_id, 'try-1', 'AC', status=201)
        self.assertEqual(replay['recording_id'], 'AC')
        self.assertEqual(replay['sequence'], 1)
        self.assertEqual(self.audition(round_id, 'try-1', 'AC', status=200), replay)
        self.assertEqual(len(self.terminal.list_history(round_id)), 1)

    def test_adoption_blocks_inflight_then_continue(self):
        round_id = self.audition_round()
        audition = self.audition(round_id, 'try-1', 'AC')
        self.arm('hold')
        waiting = self.listen(round_id, 'listen-b', 'B', 202)
        self.assertEqual(waiting['status'], 'pending')
        held = self.last_delivery()
        # Adoption happens at the terminal while the ordinary delivery is still in flight.
        self.decide(audition['audition_id'], 'decide-1', 'use')
        # Forwarding the held AB package must not make sound; it is sealed not_played.
        sealed = self.terminal.deliver(Delivery.from_dict(held))
        self.assertEqual(sealed.status, 'not_played')
        self.assertEqual(self.terminal.list_history(round_id)[0].recording_id, 'AC')
        self.assertEqual(len(self.terminal.list_history(round_id)), 1)
        # The visitor verifies by original request ID, then continues by the same number.
        self.assertEqual(self.lookup(round_id, 'listen-b')['status'], 'not_played')
        continued = self.listen(round_id, 'listen-b', 'B')
        self.assertEqual(continued['playback']['recording_id'], 'BD')
        receipt = self.close_round(round_id)
        self.assertEqual([row['recording_id'] for row in receipt['playbacks']], ['AC', 'BD'])
        self.assertEqual(receipt['playbacks'][0]['decision_request_id'], 'decide-1')

    def test_closeout_orders_adopted_between_ordinary(self):
        round_id = self.audition_round()
        audition = self.audition(round_id, 'try-1', 'AC')
        # The audition sounds first (sequence 1) but stays uncounted until adopted.
        self.decide(audition['audition_id'], 'use-1', 'use')
        second = self.listen(round_id, 'r1', 'B')
        third = self.listen(round_id, 'r2', 'D', status=409)
        self.assertEqual(third['error'], 'no_legal_recording')
        receipt = self.close_round(round_id)
        sequences = [row['sequence'] for row in receipt['playbacks']]
        self.assertEqual(sequences, [1, 2])
        self.assertEqual(receipt['playbacks'][0]['recording_id'], 'AC')
        self.assertEqual(receipt['playbacks'][1]['recording_id'], 'BD')
        self.assertEqual(receipt['playbacks'][0]['decision_request_id'], 'use-1')
        # Old receipt replays after reopen.
        self.reopen()
        self.assertEqual(self.receipt(round_id), receipt)
        self.assertEqual(self.listen(round_id, 'new', 'A', status=409)['error'], 'round_closed')
