# Contributing to PitGlyph

Thanks for stopping by. PitGlyph is an independent macOS reimplementation of the
Nero DiscSpeed / Lite-On KProbe *workflow*. Contributions that help it read and
judge optical media on macOS are welcome.

## Licensing

PitGlyph is licensed under the Apache License, Version 2.0 (see `LICENSE`
and `NOTICE`). By submitting a contribution you agree to license it under
Apache-2.0 on the same terms as the project, and you confirm you have the
right to submit it.

New source files should carry the standard Apache-2.0 header, e.g.:

```python
# Copyright 2026 <your name>
# Licensed under the Apache License, Version 2.0. See LICENSE.
# SPDX-License-Identifier: Apache-2.0
```

## Ground rules

- **Standard library only** for the Python CLI — no pip dependencies.
  `macscsi` builds against IOKit/CoreFoundation only.
- Run the tests before opening a PR: `make test`
- Don't copy code from GPL projects such as QPxTool, cdrtools or redumper. Reading
  them to learn how a drive behaves is fine. Say so where you did.
- Keep hardware claims honest: if a feature needs a specific drive/chipset,
  say which one you tested with (drive model, firmware, USB bridge if any).
- Don't commit scan outputs, ISOs, or other large binaries (see `.gitignore`).
- Trademarked names (DiscSpeed, KProbe, Lite-On, Nero, …) may be mentioned
  descriptively to explain compatibility; PitGlyph is not affiliated with
  or endorsed by their owners.
