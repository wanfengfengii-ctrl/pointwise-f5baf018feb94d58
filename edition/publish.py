from uuid import uuid4

from catalog.drafts import DraftStore
from common import database
from edition.coverage import has_exact_cover
from edition.snapshots import EditionSnapshot, EditionStore


class DraftNotFound(LookupError):
    pass


class NoCompleteCover(ValueError):
    pass


def publish_edition(db_path, draft_id):
    with database(db_path, write=True) as connection:
        manifest = DraftStore(connection).get(draft_id)
        if manifest is None:
            raise DraftNotFound(draft_id)
        if not has_exact_cover(manifest.segment_ids, manifest.recordings):
            raise NoCompleteCover(draft_id)
        snapshot = EditionSnapshot(uuid4().hex, draft_id, manifest)
        EditionStore(connection).save(snapshot)
        return snapshot
