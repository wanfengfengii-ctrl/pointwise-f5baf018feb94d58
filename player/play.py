from common import database
from edition.lookup import load_edition
from player.auditions import delivery_allowed
from player.eligibility import InvalidDelivery, authorized_recording
from player.history import HistoryStore
from player.outcomes import OutcomeStore


def execute_delivery(terminal_db, edition_db, delivery):
    with database(terminal_db, write=True) as connection:
        outcomes = OutcomeStore(connection)
        previous = outcomes.get(delivery.delivery_id)
        if previous is not None:
            if previous.playback is not None and not previous.playback.matches(delivery):
                raise InvalidDelivery('delivery ID was already used with different parameters')
            return previous

        with database(edition_db, readonly=True) as source:
            snapshot = load_edition(source, delivery.edition_id)
            recording = authorized_recording(delivery, snapshot)
        if not delivery_allowed(connection, snapshot, delivery.round_id, recording.segments):
            # An adopted audition already fills these items; this delivery must not sound.
            return outcomes.seal_not_played(delivery.delivery_id)
        actual = HistoryStore(connection).append(delivery, recording)
        return outcomes.bind_played(actual)


def finalize_delivery(terminal_db, delivery_id):
    with database(terminal_db, write=True) as connection:
        outcomes = OutcomeStore(connection)
        previous = outcomes.get(delivery_id)
        if previous is not None:
            return previous
        return outcomes.seal_not_played(delivery_id)
