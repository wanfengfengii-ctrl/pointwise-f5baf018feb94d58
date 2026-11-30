import json
from dataclasses import dataclass
from uuid import uuid4

from common import encode
from player.eligibility import Delivery
from player.history import PlaybackRecord


@dataclass(frozen=True)
class PlaybackAttempt:
    delivery_id: str
    edition_id: str
    recording_id: str


@dataclass(frozen=True)
class ListenRequest:
    round_id: str
    request_id: str
    target: str
    attempt: PlaybackAttempt
    status: str
    playback: PlaybackRecord | None

    @property
    def delivery(self):
        return Delivery(
            self.attempt.delivery_id, self.round_id, self.attempt.edition_id,
            self.request_id, self.target, self.attempt.recording_id,
        )

    def response(self):
        result = {
            'status': self.status,
            'round_id': self.round_id,
            'request_id': self.request_id,
            'target': self.target,
            'delivery_id': self.attempt.delivery_id,
        }
        if self.playback is not None:
            result['playback'] = self.playback.to_dict()
        return result


class RequestStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS requests (
                round_id TEXT NOT NULL REFERENCES rounds (round_id),
                request_id TEXT NOT NULL,
                target TEXT NOT NULL,
                delivery_id TEXT NOT NULL UNIQUE,
                edition_id TEXT NOT NULL REFERENCES editions (edition_id),
                recording_id TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('pending', 'played', 'not_played')),
                playback TEXT,
                PRIMARY KEY (round_id, request_id),
                CHECK ((status = 'played') = (playback IS NOT NULL))
            )
        ''')
        self.connection.execute('''
            CREATE UNIQUE INDEX IF NOT EXISTS one_pending_request_per_round
            ON requests (round_id) WHERE status = 'pending'
        ''')

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        attempt = PlaybackAttempt(row['delivery_id'], row['edition_id'], row['recording_id'])
        playback = PlaybackRecord.from_dict(json.loads(row['playback'])) if row['playback'] is not None else None
        return ListenRequest(row['round_id'], row['request_id'], row['target'], attempt, row['status'], playback)

    def get(self, round_id, request_id):
        row = self.connection.execute('''
            SELECT * FROM requests WHERE round_id = ? AND request_id = ?
        ''', (round_id, request_id)).fetchone()
        return self._decode(row)

    def pending(self, round_id):
        row = self.connection.execute('''
            SELECT * FROM requests WHERE round_id = ? AND status = 'pending'
        ''', (round_id,)).fetchone()
        return self._decode(row)

    def has_any(self, round_id):
        row = self.connection.execute(
            'SELECT 1 FROM requests WHERE round_id = ? LIMIT 1', (round_id,)
        ).fetchone()
        return row is not None

    def confirmed(self, round_id):
        rows = self.connection.execute('''
            SELECT playback FROM requests WHERE round_id = ? AND status = 'played'
        ''', (round_id,))
        return tuple(PlaybackRecord.from_dict(json.loads(row['playback'])) for row in rows)

    def reserve_attempt(self, listening_round, request_id, target, recording_id):
        delivery_id = uuid4().hex
        update = self.connection.execute('''
            INSERT INTO requests (round_id, request_id, target, delivery_id, edition_id, recording_id, status)
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
            ON CONFLICT (round_id, request_id) DO UPDATE SET
                delivery_id = excluded.delivery_id,
                recording_id = excluded.recording_id,
                status = 'pending'
            WHERE requests.status = 'not_played'
                AND requests.target = excluded.target
                AND requests.edition_id = excluded.edition_id
        ''', (listening_round.round_id, request_id, target, delivery_id, listening_round.edition_id, recording_id))
        if update.rowcount != 1:
            raise RuntimeError('request cannot reserve a new attempt')
        return self.get(listening_round.round_id, request_id)

    def _settle(self, delivery, status, playback):
        self.connection.execute('''
            UPDATE requests SET status = ?, playback = ?
            WHERE round_id = ? AND request_id = ? AND delivery_id = ? AND status = 'pending'
        ''', (status, playback, delivery.round_id, delivery.request_id, delivery.delivery_id))
        return self.get(delivery.round_id, delivery.request_id)

    def settle_played(self, delivery, playback):
        return self._settle(delivery, 'played', encode(playback.to_dict()))

    def settle_not_played(self, delivery):
        return self._settle(delivery, 'not_played', None)
