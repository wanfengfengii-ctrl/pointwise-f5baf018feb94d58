from copy import deepcopy

from catalog.drafts import DraftStore, initialize_draft
from common import database
from edition.lookup import load_edition
from guide import sample
from tests.support import HttpCase, evidence, single_recordings


class ReleaseTests(HttpCase):
    def test_freeze_and_seed(self):
        original = sample('entrance')
        self.assertEqual(initialize_draft(self.service_db, 'opening', original).to_dict(), original)
        edited = deepcopy(original)
        edited['segments'][0]['name'] = '修订门牌'
        edited['recordings'][0].update(segments=['B', 'A'], duration_ms=1450)
        self.assertEqual(self.put(edited), {'draft_id': 'opening', **edited})
        for _ in range(2):
            self.assertEqual(initialize_draft(self.service_db, 'opening', original).to_dict(), edited)
        edition = self.publish()
        self.assertEqual(edition, {'draft_id': 'opening', 'edition_id': edition['edition_id'], **edited})

        later = deepcopy(original)
        later['segments'][0]['name'] = '另一次改版'
        later['recordings'][0]['duration_ms'] = 1900
        self.put(later)
        self.reopen()
        with database(self.service_db) as connection:
            self.assertEqual(DraftStore(connection).get('opening').to_dict(), later)
            self.assertEqual(load_edition(connection, edition['edition_id']).to_dict(), edition)
        opened = self.open_round(edition['edition_id'])
        self.assertEqual(opened['required_segments'], ['A', 'B', 'C'])
        playback = self.listen(opened['round_id'], 'r1', 'A')['playback']
        self.assertEqual((playback['recording_id'], playback['segments']), ('AB', ['B', 'A']))

    def test_unknown_segment(self):
        original = sample('entrance')
        self.put(original)
        invalid = deepcopy(original)
        invalid['segments'][0]['name'] = 'this edit must not survive'
        invalid['recordings'][0]['segments'] = ['A', 'X']
        self.assertEqual(self.put(invalid, status=422)['error'], 'invalid_draft')
        self.reopen()
        with database(self.service_db) as connection:
            self.assertEqual(DraftStore(connection).get('opening').to_dict(), original)
        self.assertEqual(self.publish()['recordings'], original['recordings'])

    def test_manifest_validation(self):
        original = sample('entrance')
        self.put(original)
        for value in (True, False, 1.5, 0, -1, None, '1000'):
            with self.subTest(duration=value):
                invalid = deepcopy(original)
                invalid['recordings'][0]['duration_ms'] = value
                self.assertEqual(self.put(invalid, status=422)['error'], 'invalid_draft')
        invalid = deepcopy(original)
        del invalid['recordings'][0]['duration_ms']
        self.assertEqual(self.put(invalid, status=422)['error'], 'invalid_draft')
        for parts in ([], ['A', 'A'], [' A ']):
            with self.subTest(coverage=parts):
                invalid = deepcopy(original)
                invalid['recordings'][0]['segments'] = parts
                self.assertEqual(self.put(invalid, status=422)['error'], 'invalid_draft')
        for key in ('segments', 'recordings'):
            with self.subTest(duplicate=key):
                invalid = deepcopy(original)
                invalid[key].append(invalid[key][0])
                self.assertEqual(self.put(invalid, status=422)['error'], 'invalid_draft')
        invalid = deepcopy(original)
        invalid['segments'][0]['name'] = ' '
        self.assertEqual(self.put(invalid, status=422)['error'], 'invalid_draft')
        with database(self.service_db) as connection:
            self.assertEqual(DraftStore(connection).get('opening').to_dict(), original)

    def test_no_exact_cover(self):
        self.put(single_recordings('X'), draft_id='other')
        existing_id = self.publish('other')['edition_id']
        manifest = sample('entrance')
        manifest['recordings'][1] = {'id': 'BC', 'segments': ['B', 'C'], 'duration_ms': 700}
        self.put(manifest)
        response = self.publish(status=422)
        self.assertEqual(response, {'error': 'no_complete_cover'})
        with database(self.service_db) as connection:
            ids = [row['edition_id'] for row in connection.execute('SELECT edition_id FROM editions')]
        self.assertEqual(ids, [existing_id])
        self.assertEqual(self.open_round(existing_id)['required_segments'], ['X'])
        evidence('v3', manifest, {'error': 'no_complete_cover'}, response, 1, len(ids),
                 ['edition/coverage.py', 'edition/publish.py', 'edition/snapshots.py'],
                 'AB and BC share B. Neither alone covers A, B and C, so only the preexisting edition can remain.')

    def test_coverage_backtracking(self):
        manifest = sample('gallery')
        self.put(manifest)
        edition = self.publish()
        self.assertEqual(edition['recordings'], manifest['recordings'])
        opened = self.open_round(edition['edition_id'])
        first = self.listen(opened['round_id'], 'first', 'A')
        self.assertEqual(first['playback']['recording_id'], 'AC')
        second = self.listen(opened['round_id'], 'second', 'B')
        self.assertEqual(second['playback']['recording_id'], 'BD')
        self.assertEqual(self.close_round(opened['round_id'])['playbacks'], [first['playback'], second['playback']])
