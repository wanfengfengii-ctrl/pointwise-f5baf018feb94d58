from http.client import HTTPException
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

from common import JsonHandler, Problem, call_json, database, text
from edition.lookup import EditionNotFound
from player.eligibility import Delivery, InvalidDelivery
from player.history import HistoryStore, PlaybackRecord
from player.outcomes import OutcomeStore, PlaybackOutcome
from player.play import execute_delivery, finalize_delivery


class TerminalUnavailable(RuntimeError):
    pass


class TerminalGateway:
    def __init__(self, base_url):
        self.base_url = base_url

    def _call(self, method, path, body=None):
        try:
            return call_json(self.base_url, method, path, body)
        except (OSError, HTTPException, ValueError) as error:
            raise TerminalUnavailable('terminal reply unavailable') from error

    @staticmethod
    def _outcome(status, body, delivery_id):
        if status != 200:
            raise TerminalUnavailable('terminal did not provide an outcome')
        try:
            outcome = PlaybackOutcome.from_dict(body)
            if outcome.delivery_id != delivery_id:
                raise ValueError('outcome is for a different delivery')
        except ValueError as error:
            raise TerminalUnavailable('terminal returned an invalid outcome') from error
        return outcome

    def deliver(self, delivery):
        status, body = self._call('POST', '/deliveries', delivery.to_dict())
        return self._outcome(status, body, delivery.delivery_id)

    def query(self, delivery_id):
        status, body = self._call('GET', '/deliveries/' + quote(delivery_id, safe=''))
        if status == 404 and body.get('error') == 'unknown_delivery':
            return None
        return self._outcome(status, body, delivery_id)

    def finalize(self, delivery_id):
        status, body = self._call('POST', '/deliveries/finalize', {'delivery_id': delivery_id})
        return self._outcome(status, body, delivery_id)

    def list_history(self, round_id):
        status, body = self._call('GET', '/history/' + quote(round_id, safe=''))
        if status != 200 or not isinstance(body.get('playbacks'), list):
            raise TerminalUnavailable('terminal history unavailable')
        try:
            return tuple(PlaybackRecord.from_dict(row) for row in body['playbacks'])
        except ValueError as error:
            raise TerminalUnavailable('terminal history is invalid') from error


class TerminalHandler(JsonHandler):
    def do_POST(self):
        self.dispatch('POST')

    def do_GET(self):
        self.dispatch('GET')

    def route(self, method, parts):
        if method == 'POST' and parts == ('deliveries',):
            try:
                delivery = Delivery.from_dict(self.read_json())
                outcome = execute_delivery(self.server.terminal_db, self.server.edition_db, delivery)
            except (InvalidDelivery, EditionNotFound) as error:
                raise Problem(422, 'invalid_delivery', str(error)) from error
            return 200, outcome.to_dict()

        if method == 'POST' and parts == ('deliveries', 'finalize'):
            try:
                delivery_id = text(self.read_json().get('delivery_id'), 'delivery_id')
            except ValueError as error:
                raise Problem(400, 'invalid_body', str(error)) from error
            return 200, finalize_delivery(self.server.terminal_db, delivery_id).to_dict()

        if method == 'GET' and len(parts) == 2:
            resource, identity = parts
            if resource == 'deliveries':
                with database(self.server.terminal_db) as connection:
                    outcome = OutcomeStore(connection).get(identity)
                if outcome is None:
                    raise Problem(404, 'unknown_delivery')
                return 200, outcome.to_dict()
            if resource == 'history':
                with database(self.server.terminal_db) as connection:
                    actual = HistoryStore(connection).by_round(identity)
                return 200, {'playbacks': [record.to_dict() for record in actual]}
        raise Problem(404, 'route_not_found')


def serve_terminal(terminal_db, edition_db, host='127.0.0.1', port=0):
    if Path(terminal_db).resolve() == Path(edition_db).resolve():
        raise ValueError('terminal and service require separate databases')
    with database(terminal_db, write=True) as connection:
        HistoryStore(connection).initialize()
        OutcomeStore(connection).initialize()
    server = ThreadingHTTPServer((host, port), TerminalHandler)
    server.terminal_db = terminal_db
    server.edition_db = edition_db
    return server
