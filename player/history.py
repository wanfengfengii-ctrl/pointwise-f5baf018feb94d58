import json
from dataclasses import dataclass

from common import encode, text


@dataclass(frozen=True)
class PlaybackRecord:
    sequence: int
    delivery_id: str
    round_id: str
    edition_id: str
    request_id: str
    target: str
    recording_id: str
    segments: tuple[str, ...]
    kind: str = 'listen'
    decision_request_id: str | None = None
    audition_id: str | None = None

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict):
            raise ValueError('playback must be an object')
        sequence = value.get('sequence')
        if type(sequence) is not int or sequence <= 0:
            raise ValueError('sequence must be a positive integer')
        segments = value.get('segments')
        if not isinstance(segments, list) or not segments:
            raise ValueError('playback segments must be a nonempty array')
        fields = ('delivery_id', 'round_id', 'edition_id', 'request_id', 'target', 'recording_id')
        identity = {field: text(value.get(field), field) for field in fields}
        kind = value.get('kind', 'listen')
        if kind not in ('listen', 'audition'):
            raise ValueError('playback kind must be listen or audition')
        decision = value.get('decision_request_id')
        decision = None if decision is None else text(decision, 'decision_request_id')
        audition = value.get('audition_id')
        audition = None if audition is None else text(audition, 'audition_id')
        return cls(sequence, **identity, segments=tuple(text(item, 'segment') for item in segments),
                   kind=kind, decision_request_id=decision, audition_id=audition)

    def to_dict(self):
        result = {
            'sequence': self.sequence,
            'delivery_id': self.delivery_id,
            'round_id': self.round_id,
            'edition_id': self.edition_id,
            'request_id': self.request_id,
            'target': self.target,
            'recording_id': self.recording_id,
            'segments': list(self.segments),
        }
        if self.kind != 'listen':
            result['kind'] = self.kind
        if self.audition_id is not None:
            result['audition_id'] = self.audition_id
        if self.decision_request_id is not None:
            result['decision_request_id'] = self.decision_request_id
        return result

    def matches(self, delivery):
        return (
            self.delivery_id == delivery.delivery_id
            and self.round_id == delivery.round_id
            and self.edition_id == delivery.edition_id
            and self.request_id == delivery.request_id
            and self.target == delivery.target
            and self.recording_id == delivery.recording_id
        )


class HistoryStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS playback (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                delivery_id TEXT NOT NULL UNIQUE,
                round_id TEXT NOT NULL,
                edition_id TEXT NOT NULL,
                request_id TEXT NOT NULL,
                target TEXT NOT NULL,
                recording_id TEXT NOT NULL,
                segments TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'listen'
            )
        ''')
        columns = {row['name'] for row in self.connection.execute('PRAGMA table_info(playback)')}
        if 'kind' not in columns:
            # Upgrade databases written before audition support; old rows stay ordinary.
            self.connection.execute("ALTER TABLE playback ADD COLUMN kind TEXT NOT NULL DEFAULT 'listen'")
        self.connection.execute('CREATE INDEX IF NOT EXISTS playback_round ON playback (round_id, sequence)')

    def append(self, delivery, recording, kind='listen'):
        cursor = self.connection.execute('''
            INSERT INTO playback
                (delivery_id, round_id, edition_id, request_id, target, recording_id, segments, kind)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            delivery.delivery_id, delivery.round_id, delivery.edition_id, delivery.request_id,
            delivery.target, recording.id, encode(recording.segments), kind,
        ))
        return PlaybackRecord(
            cursor.lastrowid, delivery.delivery_id, delivery.round_id, delivery.edition_id,
            delivery.request_id, delivery.target, recording.id, recording.segments, kind,
        )

    @staticmethod
    def _decode(row):
        return PlaybackRecord.from_dict({**dict(row), 'segments': json.loads(row['segments'])})

    def get(self, sequence):
        row = self.connection.execute('SELECT * FROM playback WHERE sequence = ?', (sequence,)).fetchone()
        return None if row is None else self._decode(row)

    def by_round(self, round_id):
        rows = self.connection.execute('SELECT * FROM playback WHERE round_id = ? ORDER BY sequence', (round_id,))
        return tuple(self._decode(row) for row in rows)
