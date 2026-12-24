#!/usr/bin/env python3
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""A collector for tests. It takes what Burnish shares, and keeps it if the database would.

  inbox.py PORT FOLDER      each result becomes a file in FOLDER
"""

import http.server
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from burnish import shared


class Inbox(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.got.append(data)
        about = {k: v for k, v in data.items() if k != "by"}
        self.send_response(self.server.answer or (400 if shared.problem_with(about) else 202))
        self.end_headers()
        if self.server.folder and not shared.problem_with(about):
            name = f"{len(self.server.got):03} {data['test']}.json"
            Path(self.server.folder, name).write_text(json.dumps(data), "utf-8")

    def log_message(self, *args):
        pass


def open_at(port=0, answer=None, folder=None):
    """`answer` is what it says to everything, instead of what is right."""
    box = http.server.HTTPServer(("127.0.0.1", port), Inbox)
    box.got, box.answer, box.folder = [], answer, folder
    return box


if __name__ == "__main__":
    Path(sys.argv[2]).mkdir(parents=True, exist_ok=True)
    open_at(int(sys.argv[1]), folder=sys.argv[2]).serve_forever()
