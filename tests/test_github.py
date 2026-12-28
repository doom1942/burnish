# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Signing in with GitHub: the code, the key, and what happens when that runs out."""

import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
import inbox  # noqa: E402
from test_burning import WithDisc  # noqa: E402

from burnish import github, shared  # noqa: E402
from burnish.drive import DriveError  # noqa: E402


class TestSigningIn(WithDisc):
    def setUp(self):
        super().setUp()
        self.there = inbox.There().open(self)
        self.shown = []

    def sign_in(self):
        return github.sign_in(lambda *code: self.shown.append(code))

    def test_the_usual_way(self):
        self.there.steps = ["authorization_pending"] * 3
        self.assertEqual(self.sign_in(), (inbox.NAME, inbox.NUMBER))
        self.assertEqual(self.shown, [(inbox.CODE, "https://github.com/login/device", 900)])
        self.assertEqual(len(self.there.asked), 5)
        self.assertTrue(all(asked["client_id"] == github.CLIENT for asked in self.there.asked))
        self.assertEqual(self.there.asked[-1]["repository_id"], "1505639847")       # the key is for nothing else
        github.comment(36, "What a disc")
        self.assertEqual(self.there.letters, [(36, "What a disc")])

    def test_a_real_client(self):
        """It has to be the one that GitHub gave out."""
        self.assertRegex(github.CLIENT, r"^Iv\d+[A-Za-z0-9.]{16,}$")
        self.assertEqual(shared.HOME, "https://github.com/doom1942/burnish")

    def test_asking_less_often(self):
        self.there.steps, self.there.pause = ["slow_down", "slow_down"], 1
        waited = []
        clock = SimpleNamespace(time=time.time, monotonic=time.monotonic, sleep=waited.append)
        with mock.patch.object(github, "time", clock):      # only there, because waiting for curl can take a nap too
            self.sign_in()
        self.assertEqual(waited, [1, 6, 11])

    def test_when_it_does_not_work(self):
        for step, said in (("access_denied", "pressed Cancel"), ("expired_token", "run out"),
                           ("device_flow_disabled", "does not let Burnish sign anyone in")):
            with self.subTest(step):
                self.there.steps = [step]
                with self.assertRaisesRegex(github.Refused, said):
                    self.sign_in()
        self.there.good_for = 0
        with self.assertRaisesRegex(github.Refused, "run out"):
            self.sign_in()
        self.assertIsNone(github._kept())

    def test_an_address_that_is_not_theirs(self):
        self.there.page = "https://github.com.example.org/login/device"
        with self.assertRaisesRegex(DriveError, "not its own"):
            self.sign_in()
        self.assertEqual(self.shown, [])

    def test_without_the_internet(self):
        self.use(BURNISH_GITHUB="http://127.0.0.1:9")
        self.assertIn("GitHub cannot be reached", self.cli("sign-in")[2])
        self.use(BURNISH_GITHUB=self.there.address)
        self.sign_in()
        self.use(BURNISH_GITHUB="http://127.0.0.1:9")
        with self.assertRaisesRegex(DriveError, "cannot be reached"):
            github.comment(36, "a")

    def test_a_key_that_runs_out(self):
        """It gets the next one by itself, before it writes anything."""
        self.there.lasts = 60
        self.sign_in()
        first = github._kept()
        github.comment(36, shared._letter("A", []))
        second = github._kept()
        self.assertEqual((first["key"], second["key"], second["renew"], second["account"]),
                         ("key-1", "key-2", "next-2", inbox.NAME))
        self.assertEqual(self.there.asked[-1], {"client_id": github.CLIENT, "grant_type": "refresh_token",
                                                "refresh_token": "next-1"})
        self.assertEqual(len(self.there.letters), 1)

    def test_a_key_that_was_taken_back(self):
        self.sign_in()
        self.there.given = 5                    # GitHub does not take the first one any more, nor the one after it
        for steps in ([], ["bad_refresh_token"]):
            self.there.steps = steps
            with self.assertRaisesRegex(github.SignedOut, "has run out. Sign in again"):
                github.comment(36, "a")
        self.there.steps = ["temporarily_unavailable"]                              # that says nothing about the key
        with self.assertRaisesRegex(DriveError, "Try again later"):
            github.comment(36, "a")
        github.sign_out()
        with self.assertRaisesRegex(github.SignedOut, "nobody is signed in"):
            github.comment(36, "a")

    def test_keys_that_do_not_run_out(self):
        self.there.lasts = 0
        self.sign_in()
        self.assertEqual((github._kept()["until"], github._kept()["renew"]), (None, None))
        github.comment(36, shared._letter("A", []))
        self.there.given = 5
        with self.assertRaises(github.SignedOut):
            github.comment(36, "a")

    def test_nobody_else_sees_the_key(self):
        """Neither in the arguments of a program, nor in the file that a test keeps it in."""
        ran = []

        def run(command, **more):
            ran.append((command, more.get("input") or b""))
            return real(command, **more)
        real = subprocess.run
        with mock.patch.object(github.subprocess, "run", run):
            self.sign_in()
            github.comment(36, shared._letter("A", []))
        self.assertTrue(ran)
        self.assertFalse([command for command, _typed in ran if "key-1" in " ".join(command)])
        self.assertTrue(any(b"key-1" in typed for _command, typed in ran))
        file = os.environ["BURNISH_KEYCHAIN"]
        self.assertEqual(stat.S_IMODE(os.stat(file).st_mode), 0o600)
        self.assertNotIn("key-1", Path(file).read_text("ascii"))

    def test_what_curl_makes_of_it(self):
        """Quotes, backslashes and line breaks arrive as they are."""
        text = shared._letter('"a" \\ \\n b\n\nä €', [{"what": 'x"\\'}])
        self.sign_in()
        github.comment(36, text)
        self.assertEqual(self.there.letters, [(36, text)])


@unittest.skipUnless(sys.platform == "darwin", "this is about the Keychain of a Mac")
class TestKeychain(unittest.TestCase):
    """With one of our own, so that the real one is left alone."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.place = os.path.join(folder.name, "test.keychain-db")
        for command in (("create-keychain", "-p", "a"), ("unlock-keychain", "-p", "a"), ("set-keychain-settings",)):
            subprocess.run(["/usr/bin/security", *command, self.place], check=True, capture_output=True)
        self.addCleanup(subprocess.run, ["/usr/bin/security", "delete-keychain", self.place], capture_output=True)

        def security(*arguments, typed=None):
            if typed:
                typed = typed.rstrip("\n") + f' "{self.place}"\n'
            else:
                arguments = (*arguments, self.place)
            return real(*arguments, typed=typed)
        real = github._security
        for patcher in (mock.patch.object(github, "_security", security), mock.patch.dict(os.environ)):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop("BURNISH_KEYCHAIN", None)

    def test_keeping_a_key(self):
        self.assertIsNone(github._kept())
        key = {"key": "ghu_" + "a" * 36, "until": 1798380000.5, "renew": "ghr_" + "b" * 76}
        github._keep(key, "octocat")
        self.assertEqual(github._kept(), {**key, "account": "octocat"})
        github._keep({**key, "key": "ghu_other"}, "octocat")            # there is only ever one
        self.assertEqual(github._kept()["key"], "ghu_other")
        listed = subprocess.run(["/usr/bin/security", "dump-keychain", self.place], capture_output=True,
                                text=True).stdout
        self.assertEqual(len(re.findall(github.ENTRY, listed)), 2)      # its name and its label
        github.sign_out()
        self.assertIsNone(github._kept())


if __name__ == "__main__":
    unittest.main()
