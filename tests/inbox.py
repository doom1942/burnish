#!/usr/bin/env python3
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""A GitHub for tests. People can sign in to it, and leave comments with results.

  inbox.py PORT FOLDER      each result becomes a file in FOLDER, if the database would take it
"""

import http.server
import json
import re
import socketserver
import sys
import threading
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from burnish import github, shared

CODE, NAME, NUMBER = "WDJB-MJHT", "octocat", 583231
LETTERS = re.compile(rf"/repos/{github.PROJECT}/issues/(\d+)/comments")


class Page(http.server.BaseHTTPRequestHandler):
    def answer(self, what, status=200):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(what).encode("utf-8"))

    def is_known(self):
        return self.headers["Authorization"] == f"Bearer key-{self.server.given}"

    def do_GET(self):
        self.answer({"login": NAME, "id": NUMBER} if self.is_known() else {}, 200 if self.is_known() else 401)

    def do_POST(self):
        there, body = self.server, self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8")
        place = LETTERS.fullmatch(self.path)
        if place:
            there.tried += 1
            if not self.is_known():
                return self.answer({"message": "Bad credentials"}, 401)
            if there.status == 201:
                there.keep(int(place.group(1)), json.loads(body)["body"])
            return self.answer({"message": "Not now"}, there.status)
        asked = dict(urllib.parse.parse_qsl(body))
        there.asked.append(asked)
        if asked["client_id"] != github.CLIENT:
            return self.answer({"error": "incorrect_client_credentials"})
        if self.path == "/login/device/code":
            return self.answer({"device_code": "device", "user_code": CODE, "expires_in": there.good_for,
                                "verification_uri": there.page, "interval": there.pause})
        if there.steps:
            return self.answer({"error": there.steps.pop(0)})
        if asked["grant_type"] == "refresh_token" and asked["refresh_token"] != f"next-{there.given}":
            return self.answer({"error": "incorrect_client_credentials"})           # as the real one does
        there.given += 1
        return self.answer({"access_token": f"key-{there.given}", "token_type": "bearer",
                            **({"expires_in": there.lasts, "refresh_token": f"next-{there.given}",
                                "refresh_token_expires_in": 15897600} if there.lasts else {})})

    def log_message(self, *args):
        pass


class There(http.server.HTTPServer):
    page = "https://github.com/login/device"
    pause = 0                   # seconds between two questions whether someone has typed in the code
    good_for = 900              # seconds that the code is
    lasts = 28800               # and a key
    status = 201                # what it says to a comment

    def __init__(self, port=0, folder=None):
        super().__init__(("127.0.0.1", port), Page)
        self.address = f"http://127.0.0.1:{self.server_port}"
        self.folder, self.steps, self.asked = folder, [], []
        self.given = self.tried = 0
        self.letters = []       # comments, as (number of the issue, text)
        self.got = []           # the results in them

    def server_bind(self):
        """Without asking what this computer is called. That can take a Mac half a minute, and nobody gets through."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def keep(self, issue, text):
        self.letters.append((issue, text))
        found = re.search(r"^### Data\n\n```json\n(.*)\n```$", text, re.M)
        data = json.loads(found.group(1)) if found else None
        for result in data if isinstance(data, list) else ():
            self.got.append(result)
            about = {k: v for k, v in result.items() if k != "by"}
            if self.folder and not shared.problem_with(about):
                Path(self.folder, f"{len(self.got):03}.json").write_text(json.dumps(result), "utf-8")

    def open(self, test):
        """For as long as this test takes."""
        threading.Thread(target=self.serve_forever, daemon=True).start()
        test.addCleanup(self.server_close)
        test.addCleanup(self.shutdown)
        test.use(BURNISH_GITHUB=self.address, BURNISH_KEYCHAIN=str(Path(test.folder, "keychain")),
                 BURNISH_DATABASE=Path(test.folder, "burnish.json").as_uri())
        return self


if __name__ == "__main__":
    Path(sys.argv[2]).mkdir(parents=True, exist_ok=True)
    there = There(int(sys.argv[1]), sys.argv[2])
    there.steps, there.pause = ["authorization_pending"] * 6, 1         # time enough to take a picture of the code
    there.serve_forever()
