import argparse
import json
from contextlib import contextmanager
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from catalog.checks import InvalidDraft
from catalog.drafts import initialize_draft
from common import encode
from player.delivery import serve_terminal
from session.http import serve


SAMPLES = Path(__file__).resolve().parent / 'samples'


def sample(name):
    return json.loads((SAMPLES / (name + '.json')).read_text(encoding='utf-8'))


def address(server):
    return f'http://127.0.0.1:{server.server_port}'


@contextmanager
def running(server):
    with server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        thread.start()
        try:
            yield address(server)
        finally:
            server.shutdown()
            thread.join()


def main():
    parser = argparse.ArgumentParser(description='Community gallery listening service')
    commands = parser.add_subparsers(dest='command', required=True)
    seed = commands.add_parser('seed', help='insert the sample draft if absent and print the stored draft')
    seed.add_argument('--db', type=Path, required=True)
    seed.add_argument('--draft-id', default='opening')
    seed.add_argument('--sample', choices=('gallery', 'entrance', 'audition'), default='gallery')
    api = commands.add_parser('api', help='run the visitor and release API')
    api.add_argument('--db', type=Path, required=True)
    api.add_argument('--terminal-url', default='http://127.0.0.1:8766')
    api.add_argument('--port', type=int, default=8765)
    terminal = commands.add_parser('terminal', help='run the separate playback terminal')
    terminal.add_argument('--db', type=Path, required=True)
    terminal.add_argument('--edition-db', type=Path, required=True)
    terminal.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()

    if args.command == 'seed':
        try:
            stored = initialize_draft(args.db, args.draft_id, sample(args.sample))
        except (InvalidDraft, ValueError) as error:
            parser.error(str(error))
        print(encode({'draft_id': args.draft_id, **stored.to_dict()}))
        return
    if args.command == 'api':
        endpoint = urlsplit(args.terminal_url)
        if endpoint.scheme != 'http' or endpoint.hostname != '127.0.0.1':
            parser.error('terminal-url must use http://127.0.0.1')
        server = serve(args.db, args.terminal_url, port=args.port)
    else:
        server = serve_terminal(args.db, args.edition_db, port=args.port)
    with server:
        print(address(server), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
