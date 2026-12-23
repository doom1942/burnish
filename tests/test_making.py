# Pit Tools tests: images, discs made of files, copies, comparisons and the advanced choices.
#
# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""What Pit Tools makes is read back with its own reader and, where there is one, by another
program: macOS itself on a Mac, or 7-Zip."""
import contextlib
import filecmp
import hashlib
import json
import os
import plistlib
import random
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_burning import WithDisc  # noqa: E402
from test_pittools import SRC, connect  # noqa: E402

from pittools import bench, booktype, build, drive, files, images, mmc, video, writer  # noqa: E402

SECTOR = 2048


def write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(content)
    return path


def everything(plan, step=512):
    return b"".join(plan.source(at, min(step, plan.sectors - at)) for at in range(0, plan.sectors, step))


def differing(found, wanted):
    """Which files are not the same. The contents would be too much for an error message."""
    return sorted(set(found) ^ set(wanted)) or sorted(n for n in wanted if found[n] != wanted[n])


class Held:
    """Data in memory, or anything with source(), as files.read_tree() reads it."""

    def __init__(self, data):
        self.data = data

    def read(self, sector, count):
        if hasattr(self.data, "source"):
            return self.data.source(sector, count)
        return self.data[sector * SECTOR:(sector + count) * SECTOR]


def trees(data, sectors):
    """What each of the file systems in an image says, by name."""
    held = Held(data)
    found = {"UDF": files.read_tree(held, sectors, seconds=60)}
    iso = files._Iso(files._Cache(held, sectors, 60), 0)
    found["ISO 9660"] = iso.tree()
    return held, found


def held_by(held, file):
    return b"".join(held.read(*extent) for extent in file.extents)[:file.size]


class TestMaking(unittest.TestCase):
    """Discs that are made of files and folders."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.top = os.path.join(self.folder, "My Trip")
        os.mkdir(self.top)

    def put(self, **inside):
        for path, content in inside.items():
            write(os.path.join(self.top, path), content)

    def plan(self, *paths, **kw):
        plan = build.Plan(paths or [self.top], **kw)
        self.addCleanup(plan.close)
        return plan

    def names(self, plan):
        return {f.path for f in files.read_tree(Held(plan), plan.sectors).files}

    def test_every_system_sees_the_same_files(self):
        rng = random.Random(1)
        inside = {"notes.txt": b"a note\n", "empty": b"", "a sector.bin": rng.randbytes(2048),
                  "over.bin": rng.randbytes(2049), "holiday photos/beach at noon.jpg": rng.randbytes(700_000),
                  "holiday photos/日本/Größe.txt": b"first\n", "smile \U0001F600.txt": b"!", "no ending.": b"1",
                  ".hidden": b"2", "two..dots.tar.gz": b"3"}
        inside.update({f"many/{'long ' * 10}{i}.dat": rng.randbytes(rng.randrange(1, 5000)) for i in range(300)})
        self.put(**inside)
        plan = self.plan()
        data = everything(plan)
        self.assertEqual((len(data), plan.sectors % 16, plan.label), (plan.sectors * SECTOR, 0, "My Trip"))
        held, found = trees(data, plan.sectors)
        for system, tree in found.items():
            with self.subTest(system):
                self.assertEqual((tree.system, tree.label, tree.complete), (system, "My Trip", True))
                self.assertEqual(differing({f.path: held_by(held, f) for f in tree.files}, inside), [])
        # Any part of it, asked for in any order, is the same as when all of it is read in one go
        for _ in range(200):
            at, count = rng.randrange(plan.sectors - 70), rng.randrange(1, 70)
            self.assertEqual(plan.source(at, count), data[at * SECTOR:(at + count) * SECTOR])

    def test_names_that_do_not_fit(self):
        self.put(**{f"{'x' * 200}{i}.jpeg": b"%d" % i for i in range(12)}, **{"a:b*c?.txt": b"a", "a_b_c_.txt": b"b"},
                 **{"é" * 60 + "日" * 27: b"c", "dir/" + "ü" * 120 + "1.txt": b"d", "dir/" + "ü" * 120 + "2.txt": b"e"})
        plan = self.plan()
        held, found = trees(everything(plan), plan.sectors)
        self.assertEqual(self.names(plan), {os.path.relpath(os.path.join(base, n), self.top)
                                            for base, _d, names in os.walk(self.top) for n in names})
        # Joliet allows 64 characters, and not all of them. No two may end up with the same name
        joliet = [f.path for f in found["ISO 9660"].files]
        self.assertEqual((len(joliet), max(len(n) for p in joliet for n in p.split("/"))), (len(set(joliet)), 64))
        self.assertEqual(sorted(held_by(held, f) for f in found["ISO 9660"].files),
                         sorted(held_by(held, f) for f in found["UDF"].files))

    def test_names_that_only_a_mac_has(self):
        """They can be twice as long there as UDF allows."""
        top = build.Node("", children=[build.Node("й" * 200 + f"{i}.txt") for i in range(12)])
        build._name_everything([top], False)
        names = [c.udf for c in top.children]
        self.assertEqual((len(set(names)), max(len(build._characters(n)) for n in names)), (12, 255))
        self.assertTrue(all(n.endswith(".txt") for n in names))

    def test_plain_names(self):
        """The third directory is for systems that know neither of the others."""
        self.put(**{"some long name (final) v2.jpeg": b"1", "some long name (final) v2 again.jpeg": b"2", "Größe": b"3",
                    "a folder.with dot/ü.txt": b"4", "日本.txt": b"5"})
        plan = self.plan()
        plain = plan.trees[0]
        names = [plain._name(n).decode() for folder in plain.folders for n in folder.children]
        self.assertEqual(sorted(names), ["A_FOLDER_WITH_DOT", "GROE.;1", "SOME_LONG_NAME__FINAL1.JPEG;1",
                                         "SOME_LONG_NAME__FINAL_.JPEG;1", "U.TXT;1", "_.TXT;1"])

    def test_a_file_of_more_than_4_gb(self):
        """ISO 9660 has to cut it up, and so has UDF."""
        path, size = os.path.join(self.top, "big.bin"), (4 << 30) + 5000
        marks = {0: b"start", (1 << 30) - 2048: b"before 1 GB", (1 << 30): b"at 1 GB",
                 0xFFFFF800: b"where the first part ends", (4 << 30): b"at 4 GB", size - 5: b"is it"}
        with open(path, "wb") as f:
            f.truncate(size)
            for at, text in marks.items():
                f.seek(at)
                f.write(text)
        self.put(**{"after.txt": b"still here"})
        plan = self.plan()
        self.assertGreater(plan.sectors * SECTOR, size)
        held, found = trees(plan, plan.sectors)
        for system, tree in found.items():
            with self.subTest(system):
                files_ = {f.path: f for f in tree.files}
                big = files_["big.bin"]
                self.assertEqual((big.size, sum(n for _at, n in big.extents)), (size, -(-size // SECTOR)))
                self.assertEqual(held_by(held, files_["after.txt"]), b"still here")
                places = [start + i for start, count in big.extents for i in range(count)]
                for at, text in marks.items():
                    self.assertTrue(held.read(places[at // SECTOR], 1)[at % SECTOR:].startswith(text), text)

    def test_what_goes_on_it(self):
        self.put(**{"a.txt": b"a", ".DS_Store": b"x", "._a.txt": b"x", "sub/Thumbs.db": b"x", "sub/b.txt": b"b"})
        os.symlink(self.top, os.path.join(self.top, "sub", "round and round"))
        os.symlink("/nowhere/at/all", os.path.join(self.top, "broken"))
        os.symlink(os.path.join(self.top, "a.txt"), os.path.join(self.top, "link.txt"))
        plan = self.plan()
        self.assertEqual(self.names(plan), {"a.txt", "sub/b.txt", "link.txt"})
        # Several things go next to each other, and keep their names
        other = write(os.path.join(self.folder, "other.txt"), b"other")
        plan = self.plan(self.top, other)
        self.assertEqual(self.names(plan), {"My Trip/a.txt", "My Trip/sub/b.txt", "My Trip/link.txt", "other.txt"})
        self.assertEqual(self.plan(other).label, "other")
        self.assertEqual(self.plan(other, label="  Chosen  ").label, "Chosen")
        empty = os.path.join(self.folder, "empty")
        os.mkdir(empty)
        for paths, problem in (((empty,), "no files"), ((os.path.join(empty, "gone"),), "not there any more")):
            with self.assertRaisesRegex(drive.DriveError, problem):
                build.Plan(paths)

    @unittest.skipIf(os.name != "posix" or os.geteuid() == 0, "root may read everything")
    def test_a_file_that_cannot_be_read(self):
        self.put(**{"secret.txt": b"a"})
        os.chmod(os.path.join(self.top, "secret.txt"), 0)
        with self.assertRaisesRegex(drive.DriveError, "secret.txt cannot be read: Permission denied"):
            self.plan()

    def test_a_file_that_changes(self):
        self.put(**{"log.txt": b"x" * 5000, "fine.txt": b"fine"})
        plan = self.plan()
        with open(os.path.join(self.top, "log.txt"), "r+b") as f:
            f.truncate(3000)
        held = Held(everything(plan))
        found = {f.path: held_by(held, f) for f in files.read_tree(held, plan.sectors).files}
        self.assertEqual(found, {"log.txt": b"x" * 3000 + bytes(2000), "fine.txt": b"fine"})
        self.assertEqual({os.path.basename(p) for p in plan.changed}, {"log.txt"})

    # -- DVD-Video

    def film(self, names=str.upper, titles_at=9, spoil=0):
        """A folder that is put together like a film: .IFO files say where the others are."""
        folder = os.path.join(self.top, names("VIDEO_TS"))
        rng = random.Random(4)

        def add(prefix, info, menu, titles, menu_at, titles_at):
            sizes = {f"{prefix}0.VOB" if prefix != "VIDEO_TS." else "VIDEO_TS.VOB": menu}
            sizes.update({f"{prefix}{i}.VOB": n for i, n in enumerate(titles, 1)})
            last = (titles_at + sum(titles) if titles else menu_at + menu) + info - 1
            head = bytearray(rng.randbytes(info * SECTOR))
            for at, value in ((0x0C, last + spoil), (0xC0, menu_at if menu else 0), (0xC4, titles_at)):
                head[at:at + 4] = struct.pack(">I", value)
            for name, sectors in sizes.items():
                if sectors:
                    write(os.path.join(folder, names(name)), rng.randbytes(sectors * SECTOR))
            for ending in ("IFO", "BUP"):
                name = f"VIDEO_TS.{ending}" if prefix == "VIDEO_TS." else f"{prefix}0.{ending}"
                write(os.path.join(folder, names(name)), bytes(head))
        add("VIDEO_TS.", 3, 7, (), 4, 0)
        add("VTS_01_", 2, 6, (30, 11), 3, titles_at)
        add("VTS_02_", 2, 0, (5,), 0, 2)
        return folder

    def places(self, plan):
        tree = files.read_tree(Held(plan), plan.sectors)
        return {f.path.rpartition("/")[2]: f.extents[0][0] for f in tree.files}

    def test_a_film(self):
        for names in (str.upper, str.lower):
            with self.subTest(names.__name__):
                folder = self.film(names)
                for given in (self.top, folder):            # the folder around it, or itself
                    plan = self.plan(given)
                    self.assertEqual((plan.about["video"], plan.about["note"], plan.label), (True, None, "My Trip"))
                    self.assertEqual(sorted({p.partition("/")[0] for p in self.names(plan)}), ["VIDEO_TS"])
                    self.assertEqual(sorted(c.name for c in plan.top.children), ["AUDIO_TS", "VIDEO_TS"])
                    at = self.places(plan)
                    start = at["VIDEO_TS.IFO"]
                    self.assertEqual({n: a - start for n, a in at.items() if n.startswith("VIDEO")},
                                     {"VIDEO_TS.IFO": 0, "VIDEO_TS.VOB": 4, "VIDEO_TS.BUP": 11})
                    start = at["VTS_01_0.IFO"]
                    self.assertEqual({n: a - start for n, a in at.items() if n.startswith("VTS_01")},
                                     {"VTS_01_0.IFO": 0, "VTS_01_0.VOB": 3, "VTS_01_1.VOB": 9, "VTS_01_2.VOB": 39,
                                      "VTS_01_0.BUP": 50})
                    start = at["VTS_02_0.IFO"]
                    self.assertEqual((at["VTS_02_1.VOB"] - start, at["VTS_02_0.BUP"] - start), (2, 7))
                shutil.rmtree(folder)

    def test_a_film_that_is_not_right(self):
        folder = self.film(titles_at=5000)
        self.assertIn("VTS_01_0.IFO describes other files than there are", self.plan().about["note"])
        os.remove(os.path.join(folder, "VTS_02_0.IFO"))
        self.assertIn("VTS_02_0.IFO is missing", self.plan().about["note"])

    def long_film(self, scenes, sectors=524_287):
        """A film of 5 GB in one title set, with scenes that start at these sectors. The files are
        mostly empty, so they take no room."""
        folder = os.path.join(self.top, "VIDEO_TS")
        self.film()
        for name in os.listdir(folder):
            if name.startswith("VTS_01"):
                os.remove(os.path.join(folder, name))
        for i in range(1, 6):
            with open(os.path.join(folder, f"VTS_01_{i}.VOB"), "wb") as f:
                f.truncate(sectors * SECTOR)
        info = bytearray(8 * SECTOR)
        info[:12] = b"DVDVIDEO-VTS"
        for at, value in ((0x0C, 8 + 5 * sectors + 8 - 1), (0xC4, 8), (0xCC, 1)):
            info[at:at + 4] = struct.pack(">I", value)
        chain, cells = SECTOR + 0x40, 0x100
        info[SECTOR:SECTOR + 2] = struct.pack(">H", 1)
        info[SECTOR + 12:SECTOR + 16] = struct.pack(">I", 0x40)
        info[chain + 3] = len(scenes)
        info[chain + 0xE8:chain + 0xEA] = struct.pack(">H", cells)
        for i, (at, several_angles) in enumerate(scenes):
            info[chain + cells + 24 * i] = 0x50 if several_angles else 0
            info[chain + cells + 24 * i + 8:chain + cells + 24 * i + 12] = struct.pack(">I", at)
        for ending in ("IFO", "BUP"):
            write(os.path.join(folder, f"VTS_01_0.{ending}"), bytes(info))

    def test_the_second_layer_starts_with_a_scene(self):
        self.long_film([(0, False), (1_200_000, False), (1_350_001, True), (1_400_007, False), (1_900_000, False)])
        plan = self.plan()
        at, second = self.places(plan), plan.about["layer_break"]
        self.assertIsNone(plan.about["note"])
        self.assertEqual(second % 16, 0)
        self.assertEqual(second, at["VTS_01_0.IFO"] + 8 + 1_400_007)            # the first one that is late enough
        self.assertGreaterEqual(2 * second, plan.sectors)
        self.assertEqual([at[f"VTS_01_{i}.VOB"] - at["VTS_01_0.IFO"] for i in range(1, 6)],
                         [8 + i * 524_287 for i in range(5)])                   # and the files still are where they say
        self.assertEqual(at["VTS_01_0.BUP"] - at["VTS_01_0.IFO"], 8 + 5 * 524_287)
        # The same goes for an image of it, where nothing can be moved
        held = Held(plan)
        self.assertEqual(video.in_image(files.read_tree(held, plan.sectors), held, plan.sectors), second)

    def test_no_scene_for_the_second_layer(self):
        self.long_film([(0, False), (1_100_000, False), (1_400_000, True), (2_300_000, False)])
        about = self.plan().about
        self.assertIsNone(about["layer_break"])
        self.assertIn("the second layer cannot start between two scenes", about["note"])

    # -- and to others

    def compare_with(self, folder):
        def walk(top):
            return {unicodedata.normalize("NFC", os.path.relpath(os.path.join(base, n), top)): os.path.join(base, n)
                    for base, _dirs, names in os.walk(top) for n in names}
        ours, theirs = walk(self.top), walk(folder)
        self.assertEqual(set(ours), set(theirs))
        self.assertEqual([p for p in ours if not filecmp.cmp(ours[p], theirs[p], shallow=False)], [])

    def assorted(self):
        rng = random.Random(2)
        self.put(**{"notes.txt": b"a note\n", "empty": b"", "holiday photos/beach at noon.jpg": rng.randbytes(300_000),
                    "holiday photos/日本/Größe.txt": b"first\n", "smile \U0001F600.txt": b"!"},
                 **{f"many/a picture with quite a long name, number {i}.jpg": rng.randbytes(3000) for i in range(200)})
        path = os.path.join(self.folder, "made.iso")
        plan = self.plan()
        with open(path, "wb") as f:
            f.write(everything(plan))
        return path

    @unittest.skipUnless(sys.platform == "darwin", "needs macOS")
    def test_macos_reads_it(self):
        path = self.assorted()
        for kind in ("udf", "cd9660"):
            with self.subTest(kind):
                out = subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-nomount", "-plist", path],
                                     stdout=subprocess.PIPE, check=True)
                device = plistlib.loads(out.stdout)["system-entities"][0]["dev-entry"]
                where = os.path.join(self.folder, kind)
                os.mkdir(where)
                try:
                    subprocess.run(["/sbin/mount", "-t", kind, "-o", "rdonly", device, where], check=True)
                    self.compare_with(where)
                finally:
                    subprocess.run(["/sbin/umount", where], check=False)
                    subprocess.run(["hdiutil", "detach", "-force", device], stdout=subprocess.DEVNULL, check=False)

    @unittest.skipUnless(shutil.which("7z"), "needs 7-Zip")
    def test_7zip_reads_it(self):
        where = os.path.join(self.folder, "7z")
        subprocess.run(["7z", "x", "-y", f"-o{where}", self.assorted()], stdout=subprocess.DEVNULL, check=True)
        self.compare_with(where)


class TestImages(WithDisc):
    def file(self, name, content):
        return write(os.path.join(self.folder, name), content)

    def raw(self, data, mode=1):
        """What a .bin holds: 16 bytes before each 2,048, and 288 after them."""
        out = bytearray()
        for i in range(0, len(data), SECTOR):
            out += images.SYNC + bytes([0, 2, i // SECTOR % 75, mode])
            out += data[i:i + SECTOR].ljust(SECTOR, b"\0") + b"\xEE" * 288
        return bytes(out)

    def test_what_cannot_be_burned(self):
        self.file("audio.bin", bytes(2352 * 4))
        for path, message in (
                (self.file("empty.iso", b""), "is empty"),
                (self.file("mac.dmg", bytes(4096) + b"koly" + bytes(508)), "hdiutil convert"),
                (self.file("game.bin", self.raw(bytes(SECTOR * 3), mode=2)), "Mode 2"),
                (self.file("mixed.bin", self.raw(bytes(SECTOR)) + bytes(2352)), "audio tracks"),
                (self.file("audio.cue", b'FILE "audio.bin" BINARY\n  TRACK 01 AUDIO\n'), "audio tracks"),
                (self.file("two.cue", b'FILE "a.bin" BINARY\n TRACK 01 MODE1/2352\n TRACK 02 MODE1/2352'), "2 tracks"),
                (self.file("lost.cue", b'FILE "C:\\Discs\\gone.bin" BINARY\n TRACK 01 MODE1/2352'), "not next to it"),
                (self.file("odd.cue", b"REM nothing"), "does not say which image"),
                (self.file("lost.dvd", b"LayerBreak=1024\ngone.iso\n"), "not next to it"),
                (self.file("disc.nrg", bytes(9000)), "not a plain disc image"),
                (self.file("disc.zip", b"PK" + bytes(9000)), "not a plain disc image"),
                (os.path.join(self.folder, "none.iso"), "could not be opened")):
            with self.subTest(message):
                self.assertIn(message, self.cli("image", path)[2])
                self.assertIn(message, self.burn(image=path)[2])
        self.assertFalse(os.path.exists(self.disc))
        self.assertIn("does not recognise", self.cli("image", self.image)[1])
        apple = self.file("mac.img", bytes(1024) + b"H+" + bytes(4096))
        with contextlib.closing(images.Image(apple)) as image:
            self.assertIsNone(image.about["note"])

    def test_forms_of_an_image(self):
        whole = self.content[:SECTOR * 1400]
        self.file("disc.bin", self.raw(whole))
        plain = self.file("disc.iso", whole)
        for path in (plain, os.path.join(self.folder, "disc.bin"),
                     self.file("disc.cue", b'FILE "D:\\old\\disc.bin" BINARY\r\n  TRACK 01 MODE1/2352\r\n'),
                     self.file("disc.dvd", b"LayerBreak=704\r\ndisc.iso\r\n")):
            with self.subTest(path), contextlib.closing(images.Image(path)) as image:
                self.assertEqual((image.sectors, image.about["size"]), (1400, len(whole)))
                self.assertEqual(image.source(0, 1400), whole)
                self.assertEqual(image.source(1390, 20), whole[1390 * SECTOR:] + bytes(10 * SECTOR))
                self.assertEqual(image.about["layer_break"], 704 if path.endswith(".dvd") else None)
        self.put_in("cd")
        self.assertEqual(self.burn("--compare", "--after", "none", image=os.path.join(self.folder, "disc.cue"))[0], 0)
        self.assertEqual(self.on_disc(), whole)

    def test_where_the_second_layer_starts(self):
        """An image can come with a file that says so. Asking for something else goes first."""
        self.file("film.iso", self.content[:SECTOR * 1472])
        film = self.file("film.dvd", b"LayerBreak=1024\nfilm.iso\n")
        for args, start in (((), 1024), (("--layer-break", "800"), 800)):
            self.put_in("dvd+rdl", FAKE_BLOCKS=2560)
            with self.subTest(start), mock.patch.object(mmc, "split_layers", wraps=mmc.split_layers) as split:
                self.assertEqual(self.burn("--after", "none", *args, image=film)[0], 0)
                split.assert_called_once_with(start)
            self.assertIn(f"second layer from sector {start:,}", self.result("burn")["settings"])
            os.remove(self.disc)

    def test_what_a_disc_would_be(self):
        os.mkdir(os.path.join(self.folder, "Trip"))
        self.file("Trip/a.txt", b"a")
        code, out, _err = self.cli("image", os.path.join(self.folder, "Trip"), "--name", "Summer")
        self.assertEqual((code, out.strip()), (0, "Summer: 0.9 MB, 1 files in UDF"))
        about = json.loads(self.cli("image", self.image, "--files", "--events")[1])["image"]
        self.assertEqual((about["count"], about["label"]), (1, "image"))       # an image can also go on as a file
        self.assertEqual(about["items"], [{"path": self.image, "size": self.SIZE, "count": 1}])
        both = json.loads(self.cli("image", os.path.join(self.folder, "Trip"), self.image, "--events")[1])["image"]
        self.assertEqual([(os.path.basename(i["path"]), i["size"], i["count"]) for i in both["items"]],
                         [("Trip", 1, 1), ("image.iso", self.SIZE, 1)])

    def test_an_image_of_files(self):
        self.file("Trip/a.txt", b"a")
        out = os.path.join(self.folder, "made.iso")
        self.assertEqual(self.cli("build", os.path.join(self.folder, "Trip"), "-o", out)[0], 0)
        with open(out, "rb") as f:
            made = f.read()
        self.assertEqual([f.path for f in files.read_tree(Held(made), len(made) // SECTOR).files], ["a.txt"])
        self.assertIn("Add --force", self.cli("build", self.image, "-o", out)[2])
        with open(out, "rb") as f:
            self.assertEqual(f.read(), made)
        events = [json.loads(line) for line in
                  self.cli("build", self.image, "-o", out, "--force", "--events")[1].splitlines()]
        self.assertEqual((events[-1]["event"], events[-1]["path"]), ("built", out))
        with open(out, "rb") as f:
            self.assertEqual(events[-1]["image"]["sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertFalse(os.path.exists(out + ".part"))


class TestBurningFiles(WithDisc):
    def test_on_every_kind_of_disc(self):
        folder = os.path.join(self.folder, "Trip")
        inside = {"a.txt": b"a note", "photos/one.jpg": self.content[:900_000],
                  "photos/two.jpg": self.content[900_000:]}
        for path, content in inside.items():
            write(os.path.join(folder, path), content)
        for kind in ("cd", "cdrw", "dvd-r", "dvd", "dvd+r", "dvd+rw"):
            self.put_in(kind)
            with self.subTest(kind):
                code, out, err = self.burn("--compare", "--after", "none", image=folder)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("Identical", out)
                held = Held(self.on_disc())
                tree = files.read_tree(held, len(held.data) // SECTOR)
                self.assertEqual(differing({f.path: held_by(held, f) for f in tree.files}, inside), [])
                self.assertEqual(tree.label, "Trip")
                self.assertEqual(self.result("burn")["image"]["name"], "Trip")
            os.remove(self.disc)

    def test_more_files_than_fit_in_a_command(self):
        """The Mac allows about 1 MB of arguments."""
        paths = [write(os.path.join(self.folder, "many", f"photo {i}.jpg"), b"%d" % i) for i in range(5000)]
        listed = write(os.path.join(self.folder, "list"), "\0".join(paths).encode() + b"\0")
        self.put_in("dvd", FAKE_BLOCKS=16384)
        self.assertEqual(self.saving("burn", "disk5", "--paths-from", listed, "--yes", "--after", "none", "--compare",
                                     "--name", "Photos")[0], 0)
        tree = files.read_tree(Held(self.on_disc()), len(self.on_disc()) // SECTOR)
        self.assertEqual((len(tree.files), tree.label), (5000, "Photos"))
        self.assertIn("could not be opened", self.cli("image", "--paths-from", "/nowhere")[2])
        self.assertIn("say what to burn", self.cli("image")[2])

    def test_a_drive_can_be_named_first(self):
        other = write(os.path.join(self.folder, "other.txt"), b"other")
        self.assertEqual(self.saving("burn", "disk5", self.image, other, "--yes", "--after", "none")[0], 0)
        tree = files.read_tree(Held(self.on_disc()), len(self.on_disc()) // SECTOR)
        self.assertEqual({f.path for f in tree.files}, {"image.iso", "other.txt"})
        os.remove(self.disc)
        self.assertEqual(self.saving("burn", "auto", self.image, "--yes", "--after", "none")[0], 0)
        self.assertTrue(self.on_disc().startswith(self.content))
        self.assertIn("disk9 is not a disc", self.saving("burn", "disk9", self.image, "--yes")[2])


class TestChoices(WithDisc):
    """The advanced settings of a burn."""

    def test_compared_and_scanned(self):
        code, out, _err = self.burn("--compare", "--after", "full", "--eject")
        self.assertEqual(code, 0)
        self.assertLess(out.index("Identical"), out.index("Grade:"))
        self.assertEqual([a["test"] for a in self.result("burn")["after"]], ["verify", "quality"])
        with open(next(p for p in self.paths(".html") if "-burn-" in p), encoding="utf-8") as f:
            self.assertEqual(f.read().count("Open the page"), 2)

    def test_a_disc_that_came_out_wrong(self):
        self.put_in("dvd", FAKE_DRIVE="flips")
        code, out, _err = self.burn("--compare", "--copies", "2")
        self.assertEqual(code, 2)
        self.assertIn("Not the same. 1 sector on the disc is not what it should be.", out)
        self.assertNotIn("Put in", out)                     # so nobody wastes another disc
        self.assertNotIn("Grade", out)

    def test_copies(self):
        """The second disc is not blank, so that one is not touched."""
        self.put_in("dvd", FAKE_NEXT=1)
        with open(self.disc + ".2", "wb") as f:
            f.write(b"something else" * 1000)
        with mock.patch.object(writer.time, "sleep"):
            code, out, err = self.burn("--copies", "3", "--after", "none", "--compare", "--events")
        self.assertEqual((code, err), (0, ""))
        for number in ("", ".3", ".4"):
            with open(self.disc + number, "rb") as f:
                self.assertTrue(f.read().startswith(self.content))
        with open(self.disc + ".2", "rb") as f:
            self.assertEqual(f.read(), b"something else" * 1000)
        events = [json.loads(line) for line in out.splitlines()]
        steps = [e.get("test") or e.get("copy") or e["event"] for e in events
                 if e["event"] in ("next", "insert", "done")]
        self.assertEqual(steps, ["done", "verify", "done", "burn", 2, 2, "done", "verify", "done",
                                 "burn", 3, "done", "verify", "done"])
        self.assertIn("That disc has something on it. Put in a blank one as disc 2 of 3.",
                      [e["message"] for e in events if e["event"] == "insert"])
        self.assertEqual(self.result("burn")["copy"], [3, 3])
        with open([p for p in self.paths(".html") if "-burn-" in p][-1], encoding="utf-8") as f:
            self.assertIn("3 of 3", f.read())

    def test_nobody_puts_in_the_next_disc(self):
        """And the drive that says it has opened has not."""
        self.put_in("dvd", FAKE_DRIVE="stays")
        with connect() as session, self.assertRaisesRegex(drive.DriveError, "no other disc was put in"):
            session.wait_ready()
            writer.eject(session)
            writer.wait_for_disc(session, limit=0)
        self.put_in("dvd")
        with mock.patch.object(writer.time, "sleep"), mock.patch.object(writer, "wait_for_disc",
                                                                        side_effect=drive.DriveError("no other disc")):
            code, _out, err = self.burn("--copies", "2", "--after", "none")
        self.assertEqual((code, err), (1, "error: no other disc, so 1 of 2 copies were burned\n"))
        os.remove(self.disc)
        with mock.patch.object(writer, "wait_for_disc", side_effect=KeyboardInterrupt):
            code, out, err = self.burn("--copies", "2", "--after", "none")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Stopped after 1 of 2 copies.", out)

    def test_the_drive_can_be_opened(self):
        self.assertEqual(self.cli("eject"), (0, "", ""))
        self.assertEqual(json.loads(self.cli("eject", "--events")[1])["event"], "ejected")
        with connect() as session:
            session.wait_ready()
            writer.eject(session)
            with self.assertRaisesRegex(drive.DriveError, "no disc"):
                session.wait_ready()

    def test_book_type(self):
        for maker in ("older", "lg", "plextor", "benq"):
            for kind in ("dvd+r", "dvd+rdl"):
                if kind == "dvd+rdl" and maker == "older":
                    continue                    # that one is told in the same way for both
                for asked, given in (("rom", "DVD-ROM"), ("own", "DVD+R" if kind == "dvd+r" else "DVD+R DL")):
                    self.put_in(kind, FAKE_MAKER=maker, FAKE_BLOCKS=2560)
                    with self.subTest(maker=maker, kind=kind, asked=asked):
                        code, out, _err = self.burn("--book-type", asked, "--after", "none")
                        self.assertEqual(code, 0)
                        self.assertNotIn("could not be set", out)
                        self.assertIn(f"The disc calls itself a {given}.", out)
                        self.assertEqual(self.result("burn")["disc"]["book_type"], given)
                    os.remove(self.disc)
        # A newer Lite-On refuses to be told, and does it anyway
        self.put_in("dvd+r")
        out = self.burn("--book-type", "own", "--after", "none")[1]
        self.assertIn("decides by itself", out)
        self.assertIn("The disc calls itself a DVD-ROM.", out)
        os.remove(self.disc)
        self.put_in("dvd-r")
        out = self.burn("--book-type", "rom", "--after", "none")[1]
        self.assertIn("Only a DVD+R can call itself something else", out)

    def test_no_drive_is_told_what_it_does_not_understand(self):
        """Each way of setting the book type first asks whether the drive is of that make."""
        makers = {"": None, "older": booktype._lite_on, "lg": booktype._lg, "plextor": booktype._plextor,
                  "benq": booktype._benq}
        for maker, right in makers.items():
            self.put_in("dvd+r", FAKE_MAKER=maker)
            for way in (booktype._lite_on, booktype._lg, booktype._plextor, booktype._benq, booktype._ricoh):
                with self.subTest(maker=maker, way=way.__name__), connect() as session:
                    session.wait_ready()
                    sent, execute = [], session.execute

                    def note(cdb, sent=sent, execute=execute, **kw):
                        sent.append(cdb)
                        return execute(cdb, **kw)
                    with mock.patch.object(session, "execute", note):
                        self.assertEqual(way(session, True, False), way is right)
                    self.assertGreater(len(sent), 1) if way is right else self.assertEqual(len(sent), 1)

    def test_laser_and_underrun_protection(self):
        for args, calibrated, protected, told in (
                ((), 1, 0x42, []), (("--no-calibrate", "--no-underrun-protection"), 0, 0x02,
                                    ["the laser was not set first", "no underrun protection"])):
            sent, execute = [], drive.Session.execute

            def note(session, cdb, sent=sent, execute=execute, **kw):
                sent.append((cdb[0], kw.get("data", b"")))
                return execute(session, cdb, **kw)
            with self.subTest(args), mock.patch.object(drive.Session, "execute", note):
                self.assertEqual(self.burn("--after", "none", *args)[0], 0)
                self.assertEqual([code for code, _data in sent].count(0x54), calibrated)
                self.assertEqual([data[10] for code, data in sent if code == 0x55], [protected])
                self.assertEqual(self.result("burn")["settings"], told)
            os.remove(self.disc)


class TestCopying(WithDisc):
    SIZE = 2048 * 2000

    def setUp(self):
        super().setUp()
        self.copy = os.path.join(self.folder, "copy.iso")
        patcher = mock.patch.object(bench, "mark_slow")         # or a busy computer looks like a bad disc
        patcher.start()
        self.addCleanup(patcher.stop)

    def copying(self, *args, content=None, **env):
        with open(self.disc, "wb") as f:
            f.write(self.content if content is None else content)
        self.put_in(env.pop("kind", "dvd"), **env)
        return self.saving("copy", self.copy, *args)

    def copied(self):
        with open(self.copy, "rb") as f:
            return f.read()

    def test_a_copy_is_the_same(self):
        for kind in ("dvd", "dvd+r", "cd"):
            with self.subTest(kind):
                code, out, _err = self.copying("--force", kind=kind)
                self.assertEqual((code, self.copied()), (0, self.content))
                self.assertIn("Complete. Everything was read at the first try.", out)
                record = self.saved(".json")
                self.assertEqual(record["image"], {"name": "copy.iso", "size": self.SIZE,
                                                   "sha256": hashlib.sha256(self.content).hexdigest()})
                self.assertIn(record["image"]["sha256"], self.saved(".html"))
        self.assertFalse(os.path.exists(self.copy + ".part"))
        os.remove(self.disc)
        self.assertEqual(self.burn("--compare", "--after", "none", image=self.copy)[0], 0)      # and back onto a disc

    def test_what_is_there_stays(self):
        write(self.copy, b"precious")
        code, _out, err = self.copying()
        self.assertEqual((code, self.copied()), (1, b"precious"))
        self.assertIn("Add --force", err)
        self.assertIn("is a folder", self.saving("copy", self.folder)[2])
        self.assertIn("could not be written there", self.saving("copy", "/nowhere/at/all.iso")[2])
        with mock.patch.object(shutil, "disk_usage", return_value=mock.Mock(free=1_000_000)):
            self.assertIn("the image takes 4.1 MB, and there is only room for 1.0 MB there", self.copying("--force")[2])
        self.assertEqual(self.copied(), b"precious")
        self.assertFalse(os.path.exists(self.copy + ".part"))

    def test_a_damaged_disc(self):
        code, out, _err = self.copying(FAKE_DRIVE="scratch")
        self.assertEqual(code, 2)
        self.assertIn("Damaged. 64 sectors could not be read, even slowly. The image has zeros in their place.", out)
        start = 1000 // 16 * 16 * SECTOR
        self.assertEqual(self.copied(), self.content[:start] + bytes(64 * SECTOR) + self.content[start + 64 * SECTOR:])
        self.assertIn("needed a second, slower read", self.copying("--force", FAKE_DRIVE="weak")[1])
        self.assertEqual(self.copied(), self.content)

    def test_what_is_left_alone(self):
        for env, message in (({"FAKE_DRIVE": "guarded"}, "copy protected"),
                             ({"FAKE_DRIVE": "sessions"}, "written in 2 goes"),
                             ({"kind": "cdaudio"}, "3 audio tracks")):
            with self.subTest(message):
                self.assertIn(message, self.copying(**env)[2])
                self.assertFalse(os.path.exists(self.copy))

    def test_where_a_disc_ends(self):
        """Some CDs have two sectors at the end that nothing can read. And a DVD+RW is always
        full, so what is behind the file system is left out."""
        self.assertEqual(self.copying(kind="cd", FAKE_DRIVE="runout")[0], 0)
        self.assertEqual(self.copied(), self.content[:-2 * SECTOR])
        volume = bytearray(self.content)
        volume[16 * SECTOR:16 * SECTOR + 6] = b"\1CD001"
        volume[16 * SECTOR + 80:16 * SECTOR + 84] = struct.pack("<I", 1001)
        self.assertEqual(self.copying("--force", content=bytes(volume), kind="dvd+rw")[0], 0)
        self.assertEqual(self.copied(), bytes(volume[:1008 * SECTOR]))          # in whole blocks of 16
        self.copying("--force", kind="dvd+rw")
        self.assertEqual(self.copied(), self.content)

    def test_stopping_leaves_nothing(self):
        with open(self.disc, "wb") as f:
            f.write(bytes(80_000_000))
        self.put_in("dvd", FAKE_PACE=4)
        p = subprocess.Popen([sys.executable, os.path.join(SRC, "pittools.py"), "copy", self.copy, "--events",
                              "--out-dir", self.folder], stdout=subprocess.PIPE, text=True)
        for line in p.stdout:
            if json.loads(line)["event"] == "progress":
                break
        self.assertTrue(os.path.exists(self.copy + ".part"))
        p.send_signal(signal.SIGINT)
        events = [json.loads(line) for line in p.stdout.read().splitlines()]
        p.stdout.close()
        self.assertEqual((p.wait(timeout=20), events[-1]), (1, {"event": "error", "message":
                                                               "stopped before the end. No image was made"}))
        self.assertEqual([n for n in os.listdir(self.folder) if "copy" in n], [])


if __name__ == "__main__":
    unittest.main()
