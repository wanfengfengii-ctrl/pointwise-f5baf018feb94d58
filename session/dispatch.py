from common import Problem, database
from edition.lookup import load_edition
from player.delivery import TerminalUnavailable
from session.admission import choose_recording
from session.audition import adopted_segments
from session.requests import RequestStore
from session.resolve import apply_outcome
from session.rounds import RoundStore


def listen(db_path, terminal, round_id, request_id, target):
    with database(db_path, write=True) as connection:
        listening_round = RoundStore(connection).get(round_id)
        requests = RequestStore(connection)
        previous = requests.get(round_id, request_id)
        if previous is not None and previous.target != target:
            raise Problem(409, 'request_conflict')
        if previous is not None and previous.status == 'played':
            return previous
        if listening_round.closed:
            raise Problem(409, 'round_closed')
        pending = requests.pending(round_id)
        if pending is not None:
            return pending

        snapshot = load_edition(connection, listening_round.edition_id)
        heard = {segment for record in requests.confirmed(round_id) for segment in record.segments}
        adopted = adopted_segments(terminal, round_id)
        # Adopted segments are already heard; the audition contributes nothing to progress.
        remaining = set(listening_round.required_segments) - heard - adopted
        recording = choose_recording(snapshot, target, remaining)
        if recording is None:
            raise Problem(409, 'no_legal_recording')
        attempt = requests.reserve_attempt(listening_round, request_id, target, recording.id)

    # The service reservation commits before the terminal can commit independently.
    try:
        outcome = terminal.deliver(attempt.delivery)
    except TerminalUnavailable:
        return attempt
    return apply_outcome(db_path, attempt.delivery, outcome)
