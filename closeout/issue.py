from uuid import uuid4

from closeout.receipts import CloseoutReceipt, ReceiptStore
from closeout.reconcile import IncompletePlayback, reconcile_history
from common import Problem, database
from player.delivery import TerminalUnavailable
from player.history import PlaybackRecord
from session.requests import RequestStore
from session.rounds import RoundStore


def _adopted_records(terminal, listening_round):
    state = terminal.audition_state(listening_round.round_id)
    if state is None or not state.get('adopted'):
        return ()
    return (PlaybackRecord(
        state['sequence'], state['delivery_id'], state['round_id'], state['edition_id'],
        state['request_id'], state.get('target') or 'audition', state['recording_id'], tuple(state['segments']),
        kind='audition', decision_request_id=state['decision_request_id'], audition_id=state['audition_id'],
    ),)


def close_round(db_path, terminal, round_id, request_id):
    # Use the same write boundary as point-listen reservation.
    with database(db_path, write=True) as connection:
        rounds = RoundStore(connection)
        listening_round = rounds.get(round_id)
        receipts = ReceiptStore(connection)
        existing = receipts.for_round(round_id)
        if existing is not None:
            if existing.request_id != request_id:
                raise Problem(409, 'round_closed')
            return 200, existing.to_dict()
        requests = RequestStore(connection)
        pending = requests.pending(round_id)
        if pending is not None:
            return 202, pending.response()
        try:
            actual = terminal.list_history(round_id)
            adopted = _adopted_records(terminal, listening_round)
            ordered = reconcile_history(listening_round, requests.confirmed(round_id), actual, adopted)
        except TerminalUnavailable as error:
            raise Problem(503, 'terminal_unavailable') from error
        except IncompletePlayback as error:
            raise Problem(409, 'incomplete_playback', str(error)) from error
        receipt = CloseoutReceipt(round_id, listening_round.edition_id, request_id, uuid4().hex, ordered)
        receipts.save(receipt)
        rounds.mark_closed(round_id)
        return 201, receipt.to_dict()
