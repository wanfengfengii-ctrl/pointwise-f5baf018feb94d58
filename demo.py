from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog.drafts import initialize_draft
from common import call_json, encode
from guide import running, sample
from player.delivery import serve_terminal
from session.http import serve


def expect(base, method, path, status, body=None):
    actual_status, result = call_json(base, method, path, body)
    if actual_status != status:
        raise AssertionError((method, path, status, actual_status, result))
    return result


def main():
    manifest = sample('gallery')
    with TemporaryDirectory() as directory, ExitStack() as stack:
        service_db = Path(directory) / 'service.sqlite3'
        terminal_db = Path(directory) / 'terminal.sqlite3'
        initialize_draft(service_db, 'opening', manifest)
        terminal = stack.enter_context(running(serve_terminal(terminal_db, service_db)))
        api = stack.enter_context(running(serve(service_db, terminal)))
        stored = expect(api, 'PUT', '/drafts/opening', 200, manifest)
        edition = expect(api, 'POST', '/editions', 201, {'draft_id': stored['draft_id']})
        opened = expect(api, 'POST', '/rounds', 201, {'edition_id': edition['edition_id']})
        path = '/rounds/' + opened['round_id']
        first = expect(api, 'POST', path + '/listen', 200, {'request_id': 'first', 'target': 'A'})
        recovered = expect(api, 'GET', path + '/requests/first', 200)
        second = expect(api, 'POST', path + '/listen', 200, {'request_id': 'second', 'target': 'B'})
        closed = expect(api, 'POST', path + '/close', 201, {'request_id': 'closing'})
        receipt = expect(api, 'GET', path + '/closeouts/closing', 200)

        first_actual = {key: first['playback'][key] for key in ('recording_id', 'segments', 'sequence')}
        expected_first = {'recording_id': 'AC', 'segments': ['A', 'C'], 'sequence': 1}
        ordered = [[row['recording_id'], row['segments'], row['sequence']] for row in closed['playbacks']]
        expected_order = [['AC', ['A', 'C'], 1], ['BD', ['B', 'D'], 2]]
        if first != recovered or receipt != closed or closed['playbacks'] != [first['playback'], second['playback']]:
            raise AssertionError('played and issued facts failed round trip')
        if first_actual != expected_first or ordered != expected_order:
            raise AssertionError((first_actual, ordered))
        print('已核对发行、两条实播和首执复领。')
        print('POINTWISE_SCENARIO ' + encode({
            'case_id': 'v5.dead_end',
            'input': {'required': opened['required_segments'], 'recordings': manifest['recordings'], 'targets': ['A', 'B']},
            'expected': expected_first,
            'actual': first_actual,
            'downstream_expected': expected_order,
            'downstream_actual': ordered,
            'code_paths': ['edition/coverage.py', 'session/admission.py', 'player/play.py', 'closeout/reconcile.py'],
            'oracle': 'AB leaves C and D with no disjoint recording. AC leaves exactly BD. The receipt lists both in play order.',
        }))

        audition_manifest = sample('audition')
        expect(api, 'PUT', '/drafts/audition', 200, audition_manifest)
        audition_edition = expect(api, 'POST', '/editions', 201, {'draft_id': 'audition'})
        audition_opened = expect(api, 'POST', '/rounds', 201, {'edition_id': audition_edition['edition_id']})
        audition_path = '/rounds/' + audition_opened['round_id']
        audition = expect(api, 'POST', audition_path + '/auditions', 201,
                          {'request_id': 'try-1', 'recording_id': 'AC'})
        adopted = expect(terminal, 'POST', '/auditions/' + audition['audition_id'] + '/decision', 200,
                         {'request_id': 'decide-1', 'action': 'use'})
        replayed = expect(terminal, 'GET',
                          '/auditions/' + audition['audition_id'] + '/decisions/decide-1', 200)
        if adopted != replayed or adopted['action'] != 'use':
            raise AssertionError('adoption decision failed round trip')
        ordinary = expect(api, 'POST', audition_path + '/listen', 200, {'request_id': 'listen-b', 'target': 'B'})
        audition_closed = expect(api, 'POST', audition_path + '/close', 201, {'request_id': 'closing'})
        audition_rows = [
            [row['recording_id'], row['segments'], row['sequence'], row.get('decision_request_id')]
            for row in audition_closed['playbacks']
        ]
        expected_audition = [
            ['AC', ['A', 'C'], audition['sequence'], 'decide-1'],
            ['BD', ['B', 'D'], ordinary['playback']['sequence'], None],
        ]
        if audition_rows != expected_audition:
            raise AssertionError(audition_rows)
        if ordinary['playback']['recording_id'] != 'BD':
            raise AssertionError('ordinary listen did not pick the compatible recording')
        print('已核对试听采用、按号读回裁决与含采用试听的结轮。')
        print('POINTWISE_SCENARIO ' + encode({
            'case_id': 'v7.adopted_audition',
            'input': {'required': audition_opened['required_segments'],
                      'recordings': audition_manifest['recordings'], 'audition': 'AC', 'decision': 'use'},
            'expected': expected_audition,
            'actual': audition_rows,
            'downstream_expected': ['AC', 'BD'],
            'downstream_actual': [row['recording_id'] for row in audition_closed['playbacks']],
            'code_paths': ['player/auditions.py', 'session/audition.py', 'closeout/issue.py', 'closeout/reconcile.py'],
            'oracle': 'The audition AC sounds immediately without progress, is adopted at the terminal, and BD completes the remainder. The receipt keeps AC first by sound order and marks decision_request_id.',
        }))


if __name__ == '__main__':
    main()
