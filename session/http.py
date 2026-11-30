from http.server import ThreadingHTTPServer

from catalog.checks import InvalidDraft
from catalog.drafts import DraftStore
from closeout.issue import close_round
from closeout.readback import ReceiptNotFound, read_receipt
from closeout.receipts import ReceiptStore
from common import JsonHandler, Problem, database, text
from edition.lookup import EditionNotFound
from edition.publish import DraftNotFound, NoCompleteCover, publish_edition
from edition.snapshots import EditionStore
from player.delivery import TerminalGateway
from session.audition import AuditionStore, start_audition
from session.dispatch import listen
from session.opening import open_round
from session.requests import RequestStore
from session.resolve import request_status
from session.rounds import RoundNotFound, RoundStore


class ListeningServiceHandler(JsonHandler):
    def do_PUT(self):
        self.dispatch('PUT')

    def do_POST(self):
        self.dispatch('POST')

    def do_GET(self):
        self.dispatch('GET')

    @staticmethod
    def _identity(value, name):
        try:
            return text(value, name)
        except ValueError as error:
            raise Problem(400, 'invalid_identity', str(error)) from error

    @staticmethod
    def _listen_reply(request):
        return (202 if request.status == 'pending' else 200), request.response()

    def route(self, method, parts):
        try:
            return self._route_service(method, parts)
        except InvalidDraft as error:
            raise Problem(422, 'invalid_draft', str(error)) from error
        except NoCompleteCover as error:
            raise Problem(422, 'no_complete_cover') from error
        except DraftNotFound as error:
            raise Problem(404, 'draft_not_found') from error
        except EditionNotFound as error:
            raise Problem(404, 'edition_not_found') from error
        except RoundNotFound as error:
            raise Problem(404, 'round_not_found') from error
        except ReceiptNotFound as error:
            raise Problem(404, 'receipt_not_found') from error

    def _route_service(self, method, parts):
        db_path = self.server.db_path
        terminal = self.server.terminal
        if method == 'PUT' and len(parts) == 2 and parts[0] == 'drafts':
            draft_id = self._identity(parts[1], 'draft_id')
            body = self.read_json()
            with database(db_path, write=True) as connection:
                manifest = DraftStore(connection).replace(draft_id, body)
            return 200, {'draft_id': draft_id, **manifest.to_dict()}
        if method == 'POST' and parts == ('editions',):
            draft_id = self._identity(self.read_json().get('draft_id'), 'draft_id')
            return 201, publish_edition(db_path, draft_id).to_dict()
        if method == 'POST' and parts == ('rounds',):
            edition_id = self._identity(self.read_json().get('edition_id'), 'edition_id')
            return 201, open_round(db_path, edition_id).to_dict()
        if parts and parts[0] == 'rounds' and len(parts) in (3, 4):
            round_id = self._identity(parts[1], 'round_id')
            action = parts[2]
            if method == 'POST' and len(parts) == 3 and action == 'auditions':
                body = self.read_json()
                request_id = self._identity(body.get('request_id'), 'request_id')
                recording_id = self._identity(body.get('recording_id'), 'recording_id')
                return start_audition(db_path, terminal, round_id, request_id, recording_id)
            if method == 'POST' and len(parts) == 3 and action in ('listen', 'close'):
                body = self.read_json()
                request_id = self._identity(body.get('request_id'), 'request_id')
                if action == 'close':
                    return close_round(db_path, terminal, round_id, request_id)
                target = self._identity(body.get('target'), 'target')
                return self._listen_reply(listen(db_path, terminal, round_id, request_id, target))
            if method == 'GET' and len(parts) == 4 and action in ('requests', 'closeouts'):
                request_id = self._identity(parts[3], 'request_id')
                if action == 'closeouts':
                    return 200, read_receipt(db_path, round_id, request_id)
                return self._listen_reply(request_status(db_path, terminal, round_id, request_id))
        raise Problem(404, 'route_not_found')


def serve(db_path, terminal_url, host='127.0.0.1', port=0):
    with database(db_path, write=True) as connection:
        for store in (DraftStore, EditionStore, RoundStore, RequestStore, ReceiptStore, AuditionStore):
            store(connection).initialize()
    server = ThreadingHTTPServer((host, port), ListeningServiceHandler)
    server.db_path = db_path
    server.terminal = TerminalGateway(terminal_url)
    return server
