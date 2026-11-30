import socket
import unittest
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.parse import quote

from common import JsonHandler, call_json, encode
from guide import running
from player.delivery import TerminalGateway, serve_terminal
from session.http import serve


class RelayHandler(JsonHandler):
    def do_GET(self):
        self.relay('GET')

    def do_POST(self):
        self.relay('POST')

    def relay(self, method):
        body = self.read_json() if method == 'POST' else None
        action = None
        if method == 'POST' and self.path.split('?', 1)[0] in ('/deliveries', '/auditions'):
            with self.server.lock:
                if self.path.split('?', 1)[0] == '/deliveries':
                    self.server.last_delivery = body
                else:
                    self.server.last_audition = body
                action, self.server.action = self.server.action, None
        if action == 'hold':
            self.disconnect()
            return
        status, result = call_json(self.server.upstream, method, self.path, body)
        if action == 'drop' and status == 200:
            with self.server.lock:
                self.server.lost_outcome = result
            self.disconnect()
            return
        self.send_json(status, result)

    def disconnect(self):
        self.close_connection = True
        self.connection.shutdown(socket.SHUT_RDWR)


def relay(upstream, action):
    server = ThreadingHTTPServer(('127.0.0.1', 0), RelayHandler)
    server.upstream = upstream
    server.action = action
    server.lock = Lock()
    server.last_delivery = None
    server.last_audition = None
    server.lost_outcome = None
    return server


def single_recordings(*segments):
    return {
        'segments': [{'id': segment, 'name': f'Segment {segment}'} for segment in segments],
        'recordings': [{'id': segment, 'segments': [segment], 'duration_ms': 500} for segment in segments],
    }


def evidence(case_id, input_data, expected, actual, downstream_expected, downstream_actual, paths, oracle):
    print('POINTWISE_SCENARIO ' + encode({
        'case_id': case_id,
        'input': input_data,
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': paths,
        'oracle': oracle,
    }))


class HttpCase(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.service_db = directory / 'service.sqlite3'
        self.terminal_db = directory / 'terminal.sqlite3'
        self.servers = self.enterContext(ExitStack())
        self.reopen()

    def reopen(self, action=None):
        self.servers.close()
        self.terminal_url = self.servers.enter_context(running(serve_terminal(self.terminal_db, self.service_db)))
        self.terminal = TerminalGateway(self.terminal_url)
        self.relay = relay(self.terminal_url, action)
        gateway_url = self.servers.enter_context(running(self.relay))
        self.api = self.servers.enter_context(running(serve(self.service_db, gateway_url)))

    def only_terminal(self, action=None):
        """Reopen with the terminal up but the visitor API stopped."""
        self.servers.close()
        self.terminal_url = self.servers.enter_context(running(serve_terminal(self.terminal_db, self.service_db)))
        self.terminal = TerminalGateway(self.terminal_url)
        self.relay = relay(self.terminal_url, action)
        self.gateway_url = self.servers.enter_context(running(self.relay))
        self.api = None

    def restore_api(self, action=None):
        self.reopen(action)

    def call(self, method, path, status, body=None):
        actual_status, result = call_json(self.api, method, path, body)
        self.assertEqual(status, actual_status, (method, path, result))
        return result

    def put(self, manifest, draft_id='opening', status=200):
        return self.call('PUT', '/drafts/' + quote(draft_id, safe=''), status, manifest)

    def publish(self, draft_id='opening', status=201):
        return self.call('POST', '/editions', status, {'draft_id': draft_id})

    def open_round(self, edition_id, status=201):
        return self.call('POST', '/rounds', status, {'edition_id': edition_id})

    def round_for(self, manifest):
        self.put(manifest)
        return self.open_round(self.publish()['edition_id'])['round_id']

    def listen(self, round_id, request_id, target, status=200):
        return self.call('POST', f'/rounds/{round_id}/listen', status, {'request_id': request_id, 'target': target})

    def audition(self, round_id, request_id, recording_id, status=201):
        return self.call('POST', f'/rounds/{round_id}/auditions', status,
                         {'request_id': request_id, 'recording_id': recording_id})

    def decide(self, audition_id, request_id, action, status=200):
        actual_status, result = call_json(self.terminal_url, 'POST',
                                          f'/auditions/{audition_id}/decision',
                                          {'request_id': request_id, 'action': action})
        self.assertEqual(status, actual_status, (audition_id, request_id, action, result))
        return result

    def audition_decision(self, audition_id, request_id, status=200):
        actual_status, result = call_json(self.terminal_url, 'GET',
                                          f'/auditions/{audition_id}/decisions/{request_id}')
        self.assertEqual(status, actual_status, (audition_id, request_id, result))
        return result

    def lookup(self, round_id, request_id, status=200):
        return self.call('GET', f'/rounds/{round_id}/requests/{quote(request_id, safe="")}', status)

    def close_round(self, round_id, request_id='close', status=201):
        return self.call('POST', f'/rounds/{round_id}/close', status, {'request_id': request_id})

    def receipt(self, round_id, request_id='close', status=200):
        return self.call('GET', f'/rounds/{round_id}/closeouts/{quote(request_id, safe="")}', status)

    def last_delivery(self):
        with self.relay.lock:
            return self.relay.last_delivery.copy()

    def last_audition(self):
        with self.relay.lock:
            return self.relay.last_audition.copy()

    def arm(self, action):
        with self.relay.lock:
            self.relay.action = action

    def lost_outcome(self):
        with self.relay.lock:
            return self.relay.lost_outcome.copy()
