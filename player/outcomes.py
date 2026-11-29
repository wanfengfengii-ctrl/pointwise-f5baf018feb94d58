from dataclasses import dataclass

from common import text
from player.history import HistoryStore, PlaybackRecord


@dataclass(frozen=True)
class PlaybackOutcome:
    delivery_id: str
    status: str
    playback: PlaybackRecord | None = None

    @classmethod
    def from_dict(cls, value):
        delivery_id = text(value.get('delivery_id'), 'delivery_id')
        status = value.get('status')
        if status == 'played':
            record = PlaybackRecord.from_dict(value.get('playback'))
            if record.delivery_id != delivery_id:
                raise ValueError('terminal outcome refers to a different delivery')
            return cls(delivery_id, status, record)
        if status == 'not_played' and 'playback' not in value:
            return cls(delivery_id, status)
        raise ValueError('response is not a definite playback outcome')

    def to_dict(self):
        result = {'delivery_id': self.delivery_id, 'status': self.status}
        if self.playback is not None:
            result['playback'] = self.playback.to_dict()
        return result


class OutcomeStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS outcomes (
                delivery_id TEXT PRIMARY KEY,
                status TEXT NOT NULL CHECK (status IN ('played', 'not_played')),
                sequence INTEGER UNIQUE REFERENCES playback (sequence),
                CHECK ((status = 'played') = (sequence IS NOT NULL))
            )
        ''')

    def get(self, delivery_id):
        row = self.connection.execute('''
            SELECT status, sequence FROM outcomes WHERE delivery_id = ?
        ''', (delivery_id,)).fetchone()
        if row is None:
            return None
        playback = HistoryStore(self.connection).get(row['sequence']) if row['sequence'] is not None else None
        return PlaybackOutcome(delivery_id, row['status'], playback)

    def bind_played(self, playback):
        self.connection.execute('''
            INSERT INTO outcomes (delivery_id, status, sequence) VALUES (?, 'played', ?)
        ''', (playback.delivery_id, playback.sequence))
        return PlaybackOutcome(playback.delivery_id, 'played', playback)

    def seal_not_played(self, delivery_id):
        self.connection.execute('''
            INSERT INTO outcomes (delivery_id, status) VALUES (?, 'not_played')
        ''', (delivery_id,))
        return PlaybackOutcome(delivery_id, 'not_played')
