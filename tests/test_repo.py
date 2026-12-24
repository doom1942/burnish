# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Checks that the repository agrees with itself: links, versions and headers."""
import argparse
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from burnish import VERSION, cli  # noqa: E402

FILES = [ROOT / name for name in subprocess.run(
    ["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, stdout=subprocess.PIPE,
    text=True, check=False).stdout.splitlines()]


def anchors(page):
    """The names GitHub gives the headings of a page."""
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.*)$", page, re.M)}


@unittest.skipUnless(FILES, "not a git checkout")
class TestRepository(unittest.TestCase):
    def test_links_between_pages_work(self):
        for page in (f for f in FILES if f.suffix == ".md"):
            text = page.read_text(encoding="utf-8")
            links = re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text)
            for link in links:
                if link.startswith(("https://", "http://", "mailto:")):
                    continue
                path, _, anchor = link.partition("#")
                target = (page.parent / path).resolve() if path else page
                with self.subTest(page=page.name, link=link):
                    self.assertTrue(target.exists())
                    if anchor and target.suffix == ".md":
                        self.assertIn(anchor, anchors(target.read_text(encoding="utf-8")))

    def test_links_to_this_repository_work(self):
        """Links that have to be absolute, such as those in the app and the issue forms."""
        for page in (f for f in FILES if f.suffix in (".md", ".yml", ".swift", ".py")):
            text = page.read_text(encoding="utf-8")
            for path in re.findall(r"github\.com/doom1942/pitglyph/blob/main/([\w./-]+)", text):
                with self.subTest(page=page.name, path=path):
                    self.assertTrue((ROOT / path).exists())

    def test_the_changelog_starts_with_this_version(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertEqual(re.search(r"^## (\S+)", changelog, re.M).group(1), VERSION)

    def test_release_notes_have_no_line_breaks_inside_a_sentence(self):
        out = subprocess.run([sys.executable, ROOT / ".github/release-notes.py", VERSION], stdout=subprocess.PIPE,
                             cwd=ROOT, text=True, check=True).stdout
        self.assertIn("Installing", out)
        for line in out.splitlines():
            with self.subTest(line=line):
                self.assertRegex(line, r"^$|^(## |- |[A-Z*])")

    def test_source_files_have_the_licence_header(self):
        for file in (f for f in FILES if f.suffix in (".py", ".c", ".swift", ".sh")):
            with self.subTest(file.name):
                self.assertIn("SPDX-License-Identifier: Apache-2.0", file.read_text(encoding="utf-8")[:1500])

    def test_no_results_were_added_by_accident(self):
        results = re.compile(r"(burnish|pitglyph|discspeed)-\w+-\d{8}-\d{6}")
        self.assertEqual([f.name for f in FILES if results.match(f.name) and f.parent.name != "examples"], [])

    def test_forms_have_the_fields_that_the_app_fills_in(self):
        source = (ROOT / "app/Sources/Burnish/Help.swift").read_text(encoding="utf-8")
        call = re.search(r'"bug\.yml", \[(.*?)\]\)', source, re.S).group(1)
        for form, sent in (("bug", set(re.findall(r'"(\w+)": ', call))), ("share", {"result", "data"})):
            page = (ROOT / f".github/ISSUE_TEMPLATE/{form}.yml").read_text(encoding="utf-8")
            with self.subTest(form):
                self.assertTrue(sent)
                self.assertLessEqual(sent, set(re.findall(r"^    id: (\w+)$", page, re.M)))

    def test_every_command_and_file_is_described(self):
        page = (ROOT / "docs/command-line.md").read_text(encoding="utf-8")
        parser = cli.build_parser()
        commands = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction)).choices
        self.assertGreater(len(commands), 20)
        self.assertEqual([name for name in commands if not re.search(rf"burnish {name}\b|`{name}`", page)], [])
        page = (ROOT / "docs/ARCHITECTURE.md").read_text(encoding="utf-8")
        files = [f.name for f in (ROOT / "src/burnish").glob("*.py") if not f.name.startswith("__")]
        self.assertEqual([name for name in files if f"`src/burnish/{name}`" not in page], [])

    def test_the_bundled_python_is_pinned(self):
        lock = json.loads((ROOT / "app/python.json").read_text())
        self.assertEqual({len(v) for v in lock["sha256"].values()}, {64})


if __name__ == "__main__":
    unittest.main()
