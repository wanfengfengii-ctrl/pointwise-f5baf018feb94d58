from common import Problem, database
from edition.lookup import find_recording, load_edition
from player.delivery import TerminalUnavailable
from session.requests import RequestStore
from session.rounds import RoundStore


def apply_outcome(db_path, delivery, outcome):
    with database(db_path, write=True) as connection:
        requests = RequestStore(connection)
        current = requests.get(delivery.round_id, delivery.request_id)
        if current is None:
            raise Problem(404, 'request_not_found')
        if current.status != 'pending' or current.delivery != delivery:
            return current
        if outcome.delivery_id != delivery.delivery_id:
            return current
        if outcome.status == 'not_played' and outcome.playback is None:
            return requests.settle_not_played(delivery)
        if outcome.status == 'played' and outcome.playback is not None:
            playback = outcome.playback
            snapshot = load_edition(connection, delivery.edition_id)
            recording = find_recording(snapshot, delivery.recording_id)
            if (recording is not None and playback.matches(delivery)
                    and playback.sequence > 0 and playback.segments == recording.segments
                    and delivery.target in recording.segments):
                return requests.settle_played(delivery, playback)
        return current


def request_status(db_path, terminal, round_id, request_id):
    with database(db_path) as connection:
        RoundStore(connection).get(round_id)
        request = RequestStore(connection).get(round_id, request_id)
    if request is None:
        raise Problem(404, 'request_not_found')
    if request.status != 'pending':
        return request
    try:
        outcome = terminal.query(request.attempt.delivery_id)
    except TerminalUnavailable:
        return request
    if outcome is None:
        return request
    return apply_outcome(db_path, request.delivery, outcome)
