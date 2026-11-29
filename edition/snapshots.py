import json
from dataclasses import dataclass

from catalog.checks import DraftManifest, validate_manifest
from common import encode


@dataclass(frozen=True)
class EditionSnapshot:
    edition_id: str
    draft_id: str
    manifest: DraftManifest

    def to_dict(self):
        return {
            'edition_id': self.edition_id,
            'draft_id': self.draft_id,
            **self.manifest.to_dict(),
        }


class EditionStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS editions (
                edition_id TEXT PRIMARY KEY,
                draft_id TEXT NOT NULL,
                manifest TEXT NOT NULL
            )
        ''')

    def save(self, snapshot):
        self.connection.execute('''
            INSERT INTO editions (edition_id, draft_id, manifest) VALUES (?, ?, ?)
        ''', (snapshot.edition_id, snapshot.draft_id, encode(snapshot.manifest.to_dict())))

    def read(self, edition_id):
        row = self.connection.execute('''
            SELECT draft_id, manifest FROM editions WHERE edition_id = ?
        ''', (edition_id,)).fetchone()
        if row is None:
            return None
        return EditionSnapshot(edition_id, row['draft_id'], validate_manifest(json.loads(row['manifest'])))
