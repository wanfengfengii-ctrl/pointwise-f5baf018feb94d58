import hashlib
import json
from dataclasses import dataclass

from common import Problem, database
from edition.coverage import has_exact_cover
from edition.lookup import find_recording, load_edition
from player.auditions import AuditionDelivery
from player.delivery import AuditionRejected, TerminalUnavailable
from session.requests import RequestStore
from session.rounds import RoundStore


@dataclass(frozen=True)
class AuditionRow:
    round_id: str
    audition_id: str
    edition_id: str
    request_id: str
    recording_id: str
    delivery_id: str
    sequence: int
    segments: tuple[str, ...]

    def to_dict(self):
        return {
            'audition_id': self.audition_id,
            'round_id': self.round_id,
            'edition_id': self.edition_id,
            'request_id': self.request_id,
            'recording_id': self.recording_id,
            'segments': list(self.segments),
            'sequence': self.sequence,
        }


class AuditionStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS audition_rounds (
                round_id TEXT PRIMARY KEY REFERENCES rounds (round_id),
                audition_id TEXT NOT NULL UNIQUE,
                edition_id TEXT NOT NULL REFERENCES editions (edition_id),
                request_id TEXT NOT NULL,
                recording_id TEXT NOT NULL,
                delivery_id TEXT NOT NULL UNIQUE,
                sequence INTEGER NOT NULL,
                segments TEXT NOT NULL
            )
        ''')

    def get(self, round_id):
        row = self.connection.execute(
            'SELECT * FROM audition_rounds WHERE round_id = ?', (round_id,)
        ).fetchone()
        if row is None:
            return None
        return AuditionRow(
            row['round_id'], row['audition_id'], row['edition_id'], row['request_id'],
            row['recording_id'], row['delivery_id'], row['sequence'], tuple(json.loads(row['segments'])),
        )

    def save(self, row):
        self.connection.execute('''
            INSERT INTO audition_rounds
                (round_id, audition_id, edition_id, request_id, recording_id, delivery_id, sequence, segments)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (row.round_id, row.audition_id, row.edition_id, row.request_id, row.recording_id,
              row.delivery_id, row.sequence, json.dumps(list(row.segments))))


def _derived_id(kind, round_id, request_id):
    return hashlib.sha256(f'{kind}:{round_id}:{request_id}'.encode('utf-8')).hexdigest()[:32]


def _terminal_state(terminal, round_id):
    try:
        return terminal.audition_state(round_id)
    except TerminalUnavailable:
        return None


def adopted_segments(terminal, round_id):
    state = _terminal_state(terminal, round_id)
    if state is None or not state.get('adopted'):
        return frozenset()
    return frozenset(state.get('segments') or ())


def start_audition(db_path, terminal, round_id, request_id, recording_id):
    with database(db_path, write=True) as connection:
        listening_round = RoundStore(connection).get(round_id)
        auditions = AuditionStore(connection)
        previous = auditions.get(round_id)
        if previous is not None:
            if previous.request_id != request_id or previous.recording_id != recording_id:
                raise Problem(409, 'audition_conflict')
            return 200, previous.to_dict()
        if listening_round.closed:
            raise Problem(409, 'round_closed')
        if RequestStore(connection).has_any(round_id):
            raise Problem(409, 'audition_window_closed')
        snapshot = load_edition(connection, listening_round.edition_id)
        recording = find_recording(snapshot, recording_id)
        if recording is None:
            raise Problem(422, 'invalid_audition', 'recording is not in this edition')
        remainder = set(listening_round.required_segments) - set(recording.segments)
        if not has_exact_cover(remainder, snapshot.manifest.recordings):
            raise Problem(409, 'audition_ineligible',
                          'the whole audition cannot then leave an exactly coverable remainder')
        audition_id = _derived_id('audition', round_id, request_id)
        delivery = AuditionDelivery(_derived_id('audition-delivery', round_id, request_id), audition_id,
                                    round_id, listening_round.edition_id, request_id, recording_id)

    try:
        playback = terminal.audition(delivery)
    except AuditionRejected as error:
        raise Problem(409, 'audition_conflict', str(error)) from error
    except TerminalUnavailable as error:
        raise Problem(503, 'terminal_unavailable') from error

    row = AuditionRow(round_id, audition_id, listening_round.edition_id, request_id,
                      recording_id, delivery.delivery_id, playback.sequence, recording.segments)
    with database(db_path, write=True) as connection:
        current = AuditionStore(connection).get(round_id)
        if current is not None:
            if current.request_id != request_id or current.recording_id != recording_id:
                raise Problem(409, 'audition_conflict')
            return 200, current.to_dict()
        AuditionStore(connection).save(row)
    return 201, row.to_dict()
