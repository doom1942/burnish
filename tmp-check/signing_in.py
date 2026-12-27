# Copyright 2026 Lance D'Souza
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
"""Temporary: what the real GitHub and a real Keychain say to signing in. Nobody signs in here, and no code is shown."""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))
from burnish import github  # noqa: E402

GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def hide(answer):
    return {name: f"({len(str(value))} characters)" if name in ("device_code", "user_code") else value
            for name, value in answer.items()}


begun = github._sign_in_step("device/code")
print("1. A code to sign in with:", hide(begun), flush=True)
if "device_code" in begun:
    time.sleep(begun.get("interval", 5) + 1)
    print("2. Before anyone has typed it in:", github._sign_in_step(
        "oauth/access_token", device_code=begun["device_code"], repository_id=github.NUMBER, grant_type=GRANT), flush=True)

for name, until in (("runs out soon", time.time() + 100), ("is good for hours", time.time() + 20000), ("never runs out", None)):
    key = {"key": "ghu_" + "a" * 500, "until": until, "renew": "ghr_" + "b" * 500}
    github._keep(key, "somebody")
    print(f"3. A made-up key that {name}. The Keychain gives it back unchanged:",
          github._kept() == {**key, "account": "somebody"}, flush=True)
    try:
        github.comment(36, "this must not arrive")
        print("   IT WAS TAKEN")
    except Exception as e:
        print("   Writing with it:", type(e).__name__, "|", e, flush=True)
github.sign_out()
print("4. After signing out:", github._kept(), flush=True)
