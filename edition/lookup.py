from edition.snapshots import EditionStore


class EditionNotFound(LookupError):
    pass


def load_edition(connection, edition_id):
    snapshot = EditionStore(connection).read(edition_id)
    if snapshot is None:
        raise EditionNotFound(edition_id)
    return snapshot


def find_recording(snapshot, recording_id):
    return next((entry for entry in snapshot.manifest.recordings if entry.id == recording_id), None)
