"""Serve the built site to try the game on another device, and keep the reports sent from it.

python solo/tools/trial.py SITE ADDRESS PORT REPORT_DIR

It does not check who is calling. Bind it to an address only your own devices can reach.
"""
from __future__ import annotations

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from uuid import uuid4


class Server(ThreadingHTTPServer):
    # A page asks for dozens of files at once; the default queue of 5 drops some of them.
    request_queue_size = 128


class Handler(SimpleHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      '.mjs': 'text/javascript', '.wasm': 'application/wasm',
                      '.gz': 'application/octet-stream',
                      '.webmanifest': 'application/manifest+json'}

    def end_headers(self) -> None:
        self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def list_directory(self, path: str) -> None:
        self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get('Content-Length', 0))
        if (self.path != '/api/report' or not 0 < length <= 200_000
                or self.headers.get_content_type() != 'application/json'):
            self.send_error(404)
            return
        try:
            report = json.loads(self.rfile.read(length))
        except ValueError:
            self.send_error(400)
            return
        name = f'{uuid4()}.json'
        (reports / name).write_text(json.dumps(report, ensure_ascii=False, indent=1), 'utf-8')
        print('report', name, flush=True)
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', '2')
        self.end_headers()
        self.wfile.write(b'{}')


if __name__ == '__main__':
    site, address, port, reports = sys.argv[1], sys.argv[2], int(sys.argv[3]), Path(sys.argv[4])
    reports.mkdir(parents=True, exist_ok=True)
    print(f'http://{address}:{port}', flush=True)
    Server((address, port), partial(Handler, directory=site)).serve_forever()
