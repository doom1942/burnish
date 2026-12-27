# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Temporary: what the real GitHub says to keys that are no good. Nobody signs in here, and no code is shown."""
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from burnish import github  # noqa: E402

TOKEN = "https://github.com/login/oauth/access_token"
for name, renew in (("long", "ghr_" + "b" * 500), ("as long as real ones", "ghr_" + "b" * 76), ("nonsense", "nonsense")):
    print(f"Renewing with a made-up key, {name}:",
          github._ask(TOKEN, urllib.parse.urlencode({"client_id": github.CLIENT, "grant_type": "refresh_token",
                                                     "refresh_token": renew})), flush=True)
print("Asking about a code that never was:",
      github._ask(TOKEN, urllib.parse.urlencode({"client_id": github.CLIENT, "device_code": "0" * 40,
                                                 "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})), flush=True)
print("An app that never was:",
      github._ask("https://github.com/login/device/code", urllib.parse.urlencode({"client_id": "Iv23liNOTHING0000000"})), flush=True)
print("Who am I, with a made-up key:",
      github._ask("https://api.github.com/user", None, "Authorization: Bearer ghu_" + "a" * 36), flush=True)
