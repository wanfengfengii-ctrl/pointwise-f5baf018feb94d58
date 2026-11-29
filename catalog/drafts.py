import json

from catalog.checks import validate_manifest
from common import database, encode, text


class DraftStore:
    def __init__(self, connection):
        self.connection = connection

    def initialize(self):
        self.connection.execute('''
            CREATE TABLE IF NOT EXISTS drafts (
                draft_id TEXT PRIMARY KEY,
                manifest TEXT NOT NULL
            )
        ''')

    def get(self, draft_id):
        row = self.connection.execute(
            'SELECT manifest FROM drafts WHERE draft_id = ?', (draft_id,)
        ).fetchone()
        return None if row is None else validate_manifest(json.loads(row['manifest']))

    def replace(self, draft_id, payload):
        draft_id = text(draft_id, 'draft_id')
        manifest = validate_manifest(payload)
        self.connection.execute('''
            INSERT INTO drafts (draft_id, manifest) VALUES (?, ?)
            ON CONFLICT (draft_id) DO UPDATE SET manifest = excluded.manifest
        ''', (draft_id, encode(manifest.to_dict())))
        return manifest

    def insert_if_absent(self, draft_id, payload):
        draft_id = text(draft_id, 'draft_id')
        manifest = validate_manifest(payload)
        self.connection.execute('''
            INSERT INTO drafts (draft_id, manifest) VALUES (?, ?)
            ON CONFLICT (draft_id) DO NOTHING
        ''', (draft_id, encode(manifest.to_dict())))
        return self.get(draft_id)


def initialize_draft(db_path, draft_id, payload):
    with database(db_path, write=True) as connection:
        store = DraftStore(connection)
        store.initialize()
        return store.insert_if_absent(draft_id, payload)
