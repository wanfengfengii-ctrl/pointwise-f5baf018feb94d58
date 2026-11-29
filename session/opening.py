from uuid import uuid4

from common import database
from edition.lookup import load_edition
from session.rounds import ListeningRound, RoundStore


def open_round(db_path, edition_id):
    with database(db_path, write=True) as connection:
        edition = load_edition(connection, edition_id)
        listening_round = ListeningRound(uuid4().hex, edition_id, edition.manifest.segment_ids)
        RoundStore(connection).create(listening_round)
        return listening_round
