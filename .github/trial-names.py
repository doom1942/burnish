# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Temporary: gives made-up discs names of their own."""
import glob, json, os, sys
folder, names = sys.argv[1], ["Family videos", "Holiday film", "Photos 2019 to 2022", "School play", "Music, January", "Letters"]
n = 0
for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
    r = json.load(open(path))
    if r["test"] == "quality" and "OLD" in path: r["label"], r["date"] = "Old backup", "2026-12-20T10:00:00"
    elif r["test"] == "burn": r["image"]["name"] = r["image"]["label"] = names[n]; n += 1
    else: continue
    json.dump(r, open(path, "w"))
print(n, "discs have names")
