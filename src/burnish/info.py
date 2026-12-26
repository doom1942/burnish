# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Everything standard MMC commands say about a drive and the disc in it."""

import shutil
import subprocess

from . import mmc
from .drive import DriveError


def gather(session):
    """Read the drive and disc details. Drives leave out commands they do not
    support, so anything missing is listed under "unavailable" with the reason."""
    inquiry = mmc.parse_inquiry(session.do(mmc.INQUIRY, "identifying the drive", alloc=36).data)
    info = {"drive": inquiry, "disc": None, "features": [], "profiles": [], "unavailable": {}}

    def ask(name, cdb, alloc, parser):
        try:
            r = session.execute(cdb, alloc=alloc)
        except DriveError as e:
            if not session.shared:
                raise
            info["unavailable"][name] = str(e)      # macOS has no way to ask this for others
            return None
        if not r.ok:
            info["unavailable"][name] = r.why
            return None
        try:
            return parser(r.data)
        except ValueError as e:
            info["unavailable"][name] = str(e)
            return None

    try:
        session.wait_ready()
        info["state"] = "ready"
    except DriveError as e:
        info["state"] = str(e)
    config = ask("features", mmc.get_configuration(), 4096, mmc.parse_get_configuration)
    if config:
        info["features"], info["profiles"] = config["features"], config["profiles"]
    if info["state"] != "ready" or not config:
        return info

    profile = config["current_profile"]
    kind = mmc.disc_kind(profile)
    disc = {"type": config["current_profile_name"], "profile": profile, "kind": kind,
            "manufacturer_code": None}
    # Whether it can be written a stretch at a time. A DVD-RW that was erased quickly cannot
    disc["in_steps"] = any(f["feature"] == 0x0021 and f["current"] for f in config["features"])
    disc.update(ask("disc status", mmc.read_disc_information(), 34,
                    mmc.parse_disc_information) or {})
    disc.update(ask("capacity", mmc.READ_CAPACITY, 8, mmc.parse_read_capacity) or {"blocks": 0})
    disc["track_1"] = ask("track", mmc.read_track_information(), 36, mmc.parse_track_information)
    disc["format_capacities"] = ask("format capacities", mmc.read_format_capacities(), 252,
                                    mmc.parse_format_capacities)
    if kind == "dvd":
        disc.update(ask("physical format", mmc.read_disc_structure(0x00, 2052), 2052,
                        mmc.parse_dvd_physical) or {})
        disc.update(ask("copy protection", mmc.read_disc_structure(0x01, 8), 8,
                        mmc.parse_dvd_copyright) or {})
        disc["bca"] = ask("burst cutting area", mmc.read_disc_structure(0x03, 192), 192,
                          mmc.parse_bca)
    if profile in mmc.DVD_DASH:
        disc["manufacturer_code"] = ask("manufacturer code", mmc.read_disc_structure(0x0E, 68), 68,
                                        mmc.parse_media_id_dash)
    elif profile in mmc.DVD_PLUS:
        disc["manufacturer_code"] = ask("manufacturer code", mmc.read_disc_structure(0x11, 260), 260,
                                        mmc.parse_media_id_plus)
    elif kind == "bd":
        disc["manufacturer_code"], disc["layers"] = ask(
            "manufacturer code", mmc.read_disc_structure(0x00, 4096, True), 4096,
            lambda data: (mmc.parse_media_id_blu_ray(data), mmc.parse_layers_blu_ray(data))) or (None, None)
    elif profile in (0x09, 0x0A):
        disc["manufacturer_code"], disc["room"] = ask(
            "manufacturer code", mmc.read_atip(), 28,
            lambda data: (mmc.parse_atip(data), mmc.parse_atip_room(data))) or (None, None)
    if kind == "dvd":
        disc["room"] = _room_on_dvd(disc)
    speeds = ask("write speeds", mmc.get_write_speeds(), 1032, mmc.parse_write_speeds)
    disc["write_speeds_kbps"] = speeds or []
    info["disc"] = disc
    return info


def _room_on_dvd(disc):
    """How many sectors fit on a writable DVD when it is blank, or None if the drive does
    not say. One that was erased quickly may leave out the first answer."""
    free = (disc["track_1"] or {}).get("free_blocks")
    if disc.get("disc_status") == "blank" and free and disc["profile"] != 0x1A:
        return free
    return max((f["blocks"] for f in disc["format_capacities"] or ()), default=0) // mmc.ECC * mmc.ECC or None


def last_resort(drive, reason):
    """What dvd+rw-mediainfo says, for when the drive cannot be opened directly.
    None if it is not installed or has nothing to say either."""
    tool = shutil.which("dvd+rw-mediainfo")
    if not tool or not drive.bsd:
        return None
    run = subprocess.run([tool, f"/dev/r{drive.bsd}"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    text = run.stdout.decode("utf-8", "replace").strip()
    if "INQUIRY" not in text:
        return None
    return {"source": "dvd+rw-mediainfo", "not_opened_because": reason, "text": text,
            "drive": {"vendor": drive.vendor, "product": drive.product, "revision": drive.revision}}


def layer_break(disc):
    """Sectors on the first layer of a two-layer disc, or None."""
    if disc.get("layers") == 2 and disc.get("kind") == "bd":
        return disc["blocks"] // 2          # its layers are of the same size
    if (disc.get("layers") or 1) < 2 or not disc.get("layer_0_end_sector"):
        return None
    return disc["layer_0_end_sector"] - disc["data_start_sector"] + 1


def panel(info):
    """The details as rows of (label, value), ready to show."""
    drive, disc = info["drive"], info["disc"]
    rows = {"drive": [("Drive", f"{drive['vendor']} {drive['product']}"), ("Firmware", drive["revision"])],
            "disc": []}
    if info.get("switches"):
        names = [s.get("turns_off") or s["name"].partition(",")[0] for s in info["switches"]]
        rows["drive"].append(("Burn switches", ", ".join(names)))

    def row(label, value):
        if value not in (None, "", []):
            rows["disc"].append((label, str(value)))
    if not disc:
        row("Disc", info["state"])
    else:
        row("Disc", disc["type"])
        row("Manufacturer", disc["manufacturer_code"])
        if disc.get("blocks"):
            row("Size", f"{disc['blocks'] * 2048 / 1e9:.2f} GB ({disc['blocks']:,} sectors)")
        row("Status", disc.get("disc_status"))
        if disc.get("disc_status") == "blank" and disc.get("room"):
            row("Room", f"{disc['room'] * 2048 / 1e9:.2f} GB ({disc['room']:,} sectors)")
        if disc.get("last_session") == "reserved/damaged":
            row("Problem", "The last session is reserved or damaged. A full erase usually recovers it.")
        row("Book type", disc.get("book_type"))
        row("Layers", disc.get("layers"))
        row("Copy protection", disc.get("copy_protection"))
        if disc.get("regions") and len(disc["regions"]) < 8:
            row("Regions", ", ".join(map(str, disc["regions"])))
        row("BCA", disc.get("bca"))
        one_x = {"cd": 176.4, "bd": 4495.5}.get(disc["kind"], 1385)
        row("Write speeds", ", ".join(f"{s / one_x:.0f}x" for s in disc["write_speeds_kbps"]))
    if info.get("spindle"):
        rows["drive"] += [("Spin up and read", f"{info['spindle']['spin_up_s']:g} s"),
                          ("Spin down", f"{info['spindle']['spin_down_s']:g} s")]
    return rows


def as_text(info):
    """The panel `burnish info` prints."""
    rows = panel(info)
    lines = [f"{label:16} {value}" for label, value in rows["drive"] + rows["disc"]]
    if info["profiles"]:
        lines += ["", "Discs supported (* in the drive now)"]
        lines += [f"  {'*' if p['current'] else ' '} {p['name']}" for p in info["profiles"]]
    if info["features"]:
        lines += ["", "Features (* active with this disc)"]
        lines += [f"  {'*' if f['current'] else ' '} {f['name']}" for f in info["features"]]
    if info["unavailable"]:
        lines += ["", "Not available from this drive or disc"]
        lines += [f"    {name}: {why}" for name, why in info["unavailable"].items()]
    return "\n".join(lines)
