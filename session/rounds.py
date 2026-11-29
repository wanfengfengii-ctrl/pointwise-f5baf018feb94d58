import json
from dataclasses import dataclass

from common import encode


class RoundNotFound(LookupError):
    pass


@dataclass(frozen=True)
class ListeningRound:
    round_id: str
    edition_id: str
    required_segments: tuple[str, ...]
    closed: bool = False

    def to_dict(self):
        return {
            'round_id': self.round_id,
            'edition_id': self.edition_id,
            'required_segments': list(self.required_segments),
            'status': 'closed' if self.closed else 'open',
        }


class RoundStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS rounds (
                round_id TEXT PRIMARY KEY,
                edition_id TEXT NOT NULL REFERENCES editions (edition_id),
                required_segments TEXT NOT NULL,
                closed INTEGER NOT NULL DEFAULT 0 CHECK (closed IN (0, 1))
            )
        ''')

    def create(self, listening_round):
        self.connection.execute('''
            INSERT INTO rounds (round_id, edition_id, required_segments) VALUES (?, ?, ?)
        ''', (listening_round.round_id, listening_round.edition_id, encode(listening_round.required_segments)))

    def get(self, round_id):
        row = self.connection.execute('SELECT * FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
        if row is None:
            raise RoundNotFound(round_id)
        return ListeningRound(
            round_id, row['edition_id'], tuple(json.loads(row['required_segments'])), bool(row['closed'])
        )

    def mark_closed(self, round_id):
        update = self.connection.execute('UPDATE rounds SET closed = 1 WHERE round_id = ? AND closed = 0', (round_id,))
        if update.rowcount != 1:
            raise RuntimeError('round was not open at closeout')
