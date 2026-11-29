import json
from dataclasses import dataclass

from common import encode
from player.history import PlaybackRecord


@dataclass(frozen=True)
class CloseoutReceipt:
    round_id: str
    edition_id: str
    request_id: str
    receipt_id: str
    playbacks: tuple[PlaybackRecord, ...]

    def to_dict(self):
        return {
            'status': 'closed',
            'round_id': self.round_id,
            'edition_id': self.edition_id,
            'request_id': self.request_id,
            'receipt_id': self.receipt_id,
            'playbacks': [record.to_dict() for record in self.playbacks],
        }


class ReceiptStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS receipts (
                round_id TEXT PRIMARY KEY REFERENCES rounds (round_id),
                edition_id TEXT NOT NULL REFERENCES editions (edition_id),
                request_id TEXT NOT NULL,
                receipt_id TEXT NOT NULL UNIQUE,
                playbacks TEXT NOT NULL
            )
        ''')

    def save(self, receipt):
        self.connection.execute('''
            INSERT INTO receipts (round_id, edition_id, request_id, receipt_id, playbacks) VALUES (?, ?, ?, ?, ?)
        ''', (
            receipt.round_id, receipt.edition_id, receipt.request_id, receipt.receipt_id,
            encode([record.to_dict() for record in receipt.playbacks]),
        ))

    @staticmethod
    def _decode(row):
        if row is None:
            return None
        playbacks = tuple(PlaybackRecord.from_dict(item) for item in json.loads(row['playbacks']))
        return CloseoutReceipt(row['round_id'], row['edition_id'], row['request_id'], row['receipt_id'], playbacks)

    def get(self, round_id, request_id):
        return self._decode(self.connection.execute('''
            SELECT * FROM receipts WHERE round_id = ? AND request_id = ?
        ''', (round_id, request_id)).fetchone())

    def for_round(self, round_id):
        return self._decode(self.connection.execute('SELECT * FROM receipts WHERE round_id = ?', (round_id,)).fetchone())
