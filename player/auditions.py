from dataclasses import dataclass

from common import database, text
from edition.coverage import has_exact_cover
from edition.lookup import find_recording, load_edition
from player.eligibility import InvalidDelivery
from player.history import HistoryStore


class InvalidAudition(ValueError):
    pass


class AuditionConflict(ValueError):
    pass


class UnknownAudition(LookupError):
    pass


class AdoptionIneligible(ValueError):
    pass


@dataclass(frozen=True)
class AuditionDelivery:
    delivery_id: str
    audition_id: str
    round_id: str
    edition_id: str
    request_id: str
    recording_id: str

    @property
    def target(self):
        return 'audition'

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise InvalidAudition('an audition must be an object')
        fields = ('delivery_id', 'audition_id', 'round_id', 'edition_id', 'request_id', 'recording_id')
        try:
            return cls(**{field: text(value.get(field), field) for field in fields})
        except ValueError as error:
            raise InvalidAudition(str(error)) from error

    def to_dict(self):
        return {
            'delivery_id': self.delivery_id,
            'audition_id': self.audition_id,
            'round_id': self.round_id,
            'edition_id': self.edition_id,
            'request_id': self.request_id,
            'recording_id': self.recording_id,
        }


@dataclass(frozen=True)
class AuditionDecision:
    audition_id: str
    request_id: str
    action: str

    def to_dict(self):
        return {'audition_id': self.audition_id, 'request_id': self.request_id, 'action': self.action}


class AuditionStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS auditions (
                audition_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL UNIQUE,
                edition_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                recording_id TEXT NOT NULL,
                delivery_id TEXT NOT NULL UNIQUE,
                sequence INTEGER NOT NULL REFERENCES playback (sequence),
                decision_request_id TEXT,
                decision_action TEXT CHECK (decision_action IN ('use', 'skip')),
                CHECK ((decision_action IS NULL) = (decision_request_id IS NULL))
            )
        ''')

    def get(self, audition_id):
        return self.connection.execute('SELECT * FROM auditions WHERE audition_id = ?', (audition_id,)).fetchone()

    def by_request(self, round_id, request_id):
        return self.connection.execute(
            'SELECT * FROM auditions WHERE round_id = ? AND request_id = ?', (round_id, request_id)
        ).fetchone()

    def for_round(self, round_id):
        return self.connection.execute('SELECT * FROM auditions WHERE round_id = ?', (round_id,)).fetchone()

    def insert(self, delivery, sequence):
        self.connection.execute('''
            INSERT INTO auditions
                (audition_id, round_id, edition_id, request_id, recording_id, delivery_id, sequence)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (delivery.audition_id, delivery.round_id, delivery.edition_id, delivery.request_id,
              delivery.recording_id, delivery.delivery_id, sequence))

    def decide(self, audition_id, request_id, action):
        self.connection.execute('''
            UPDATE auditions SET decision_request_id = ?, decision_action = ?
            WHERE audition_id = ? AND decision_action IS NULL
        ''', (request_id, action, audition_id))


def _ordinary_segments(connection, round_id):
    return {
        segment
        for record in HistoryStore(connection).by_round(round_id)
        if record.kind == 'listen'
        for segment in record.segments
    }


def adopted_segments(connection, round_id):
    row = AuditionStore(connection).for_round(round_id)
    if row is None or row['decision_action'] != 'use':
        return set()
    playback = HistoryStore(connection).get(row['sequence'])
    return set(playback.segments) if playback is not None else set()


def _eligible_for_adoption(connection, snapshot, round_id, sequence):
    playback = HistoryStore(connection).get(sequence)
    if playback is None:
        return False
    cover = set(playback.segments)
    sounded = _ordinary_segments(connection, round_id)
    if cover & sounded:
        return False
    required = set(snapshot.manifest.segment_ids)
    return has_exact_cover(required - sounded - cover, snapshot.manifest.recordings)


def delivery_allowed(connection, snapshot, round_id, segments):
    """Whether an ordinary recording may sound after adoption, keeping exact cover."""
    adopted = adopted_segments(connection, round_id)
    if not adopted:
        return True
    cover = set(segments)
    if cover & adopted:
        return False
    required = set(snapshot.manifest.segment_ids)
    sounded = _ordinary_segments(connection, round_id)
    return has_exact_cover(required - sounded - adopted - cover, snapshot.manifest.recordings)


def audition_state(connection, round_id):
    row = AuditionStore(connection).for_round(round_id)
    if row is None:
        return None
    playback = HistoryStore(connection).get(row['sequence'])
    return {
        'audition_id': row['audition_id'],
        'round_id': row['round_id'],
        'edition_id': row['edition_id'],
        'request_id': row['request_id'],
        'target': 'audition',
        'recording_id': row['recording_id'],
        'delivery_id': row['delivery_id'],
        'sequence': row['sequence'],
        'segments': list(playback.segments) if playback is not None else [],
        'adopted': row['decision_action'] == 'use',
        'decision_request_id': row['decision_request_id'],
        'decision_action': row['decision_action'],
    }


def execute_audition(terminal_db, edition_db, delivery):
    with database(terminal_db, write=True) as connection:
        auditions = AuditionStore(connection)
        existing = auditions.by_request(delivery.round_id, delivery.request_id)
        if existing is not None:
            if existing['recording_id'] != delivery.recording_id:
                raise AuditionConflict('audition request ID was already used with a different recording')
            return HistoryStore(connection).get(existing['sequence'])
        if auditions.for_round(delivery.round_id) is not None:
            raise AuditionConflict('this round already has an audition')
        with database(edition_db, readonly=True) as source:
            snapshot = load_edition(source, delivery.edition_id)
            recording = find_recording(snapshot, delivery.recording_id)
            if recording is None:
                raise InvalidDelivery('fixed recording is not in this edition')
        actual = HistoryStore(connection).append(delivery, recording, kind='audition')
        auditions.insert(delivery, actual.sequence)
        return actual


def decide(terminal_db, edition_db, audition_id, request_id, action):
    with database(terminal_db, write=True) as connection:
        auditions = AuditionStore(connection)
        row = auditions.get(audition_id)
        if row is None:
            raise UnknownAudition(audition_id)
        if row['decision_action'] is not None:
            if row['decision_request_id'] == request_id and row['decision_action'] == action:
                return AuditionDecision(audition_id, request_id, action)
            raise AuditionConflict('audition already has a different decision')
        if action == 'use':
            with database(edition_db, readonly=True) as source:
                snapshot = load_edition(source, row['edition_id'])
            if not _eligible_for_adoption(connection, snapshot, row['round_id'], row['sequence']):
                raise AdoptionIneligible('the whole audition cannot exactly complete the remaining items')
        auditions.decide(audition_id, request_id, action)
        return AuditionDecision(audition_id, request_id, action)


def read_decision(terminal_db, audition_id, request_id):
    with database(terminal_db) as connection:
        row = AuditionStore(connection).get(audition_id)
    if row is None:
        raise UnknownAudition(audition_id)
    if row['decision_action'] is None or row['decision_request_id'] != request_id:
        return None
    return AuditionDecision(audition_id, row['decision_request_id'], row['decision_action'])
