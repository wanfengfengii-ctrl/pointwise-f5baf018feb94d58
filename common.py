import json
import sqlite3
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen


def text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{field} must be a nonblank string')
    value.encode('utf-8')
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=True, separators=(',', ':'), allow_nan=False)


@contextmanager
def database(path, *, write=False, readonly=False):
    filename = Path(path).resolve()
    if readonly:
        filename = filename.as_uri() + '?mode=ro'
    with closing(sqlite3.connect(filename, uri=readonly, timeout=5)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        with connection:
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield connection


class Problem(Exception):
    def __init__(self, status, code, detail=None):
        super().__init__(detail or code)
        self.status = status
        self.body = {'error': code}
        if detail is not None:
            self.body['detail'] = detail


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def read_json(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length <= 0:
                raise ValueError('missing JSON body')
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError('truncated JSON body')
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError('JSON body must be an object')
        except ValueError as error:
            raise Problem(400, 'invalid_body', str(error)) from error
        return body

    def send_json(self, status, value):
        payload = encode(value).encode('ascii')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def dispatch(self, method):
        try:
            path = urlsplit(self.path).path
            parts = tuple(unquote(part) for part in path.split('/')[1:])
            status, value = self.route(method, parts)
        except Problem as error:
            status, value = error.status, error.body
        except sqlite3.OperationalError:
            status, value = 503, {'error': 'storage_unavailable'}
        self.send_json(status, value)


def call_json(base_url, method, path, body=None, *, timeout=3):
    request = Request(base_url.rstrip('/') + path, method=method)
    if body is not None:
        request.data = encode(body).encode('ascii')
        request.add_header('Content-Type', 'application/json')
    try:
        response = urlopen(request, timeout=timeout)
    except HTTPError as error:
        response = error
    with response:
        value = json.loads(response.read())
        if not isinstance(value, dict):
            raise ValueError('response must be a JSON object')
        return response.code, value
