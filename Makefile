# Pit Tools Makefile
# Copyright 2026 Lance D'Souza - licensed under Apache-2.0 (see LICENSE).
CC      ?= clang
CFLAGS  ?= -O2 -Wall -Wextra
MACOS   := -mmacosx-version-min=13.0
ARCHS   ?=
FRAMEWORKS := -framework IOKit -framework CoreFoundation
BUILD   := build
HELPER  := $(BUILD)/macscsi
FAKE    := $(BUILD)/macscsi-fake
PY      := python3
CLI     := src/pittools.py

.PHONY: all helper app app-test dmg dmg-test lint test list info quality benchmark surface clean

all: helper

helper: $(HELPER)

$(HELPER): src/macscsi.c
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(MACOS) $(ARCHS) src/macscsi.c $(FRAMEWORKS) -o $@

# The same helper, linked to a simulated drive instead of IOKit
$(FAKE): src/macscsi.c tests/fake_drive.c
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) $(MACOS) src/macscsi.c tests/fake_drive.c -framework CoreFoundation -o $@

# The app for this Mac
app:
	app/build.sh

# The disk image people download. See docs/releasing.md
dmg:
	$(PY) app/package.py

# Runs every test in the app on the simulated drive, and saves pictures of it
app-test: app $(FAKE)
	app/test.sh "$(BUILD)/Pit Tools.app"

# The same with the app inside the disk image, as people get it
dmg-test: $(FAKE)
	app/test.sh $(BUILD)/PitTools.dmg

test: $(FAKE)
	$(PY) -m unittest discover -s tests -v

# Needs: python3 -m pip install -r requirements-dev.txt
lint:
	ruff check .
	shellcheck app/*.sh app/pittools
	actionlint
	zizmor --offline --min-severity medium .github
	codespell

# With more than one drive connected, say which: make quality DEVICE=disk5
list: helper
	$(PY) $(CLI) list

info quality benchmark surface: helper
	$(PY) $(CLI) $@ $(DEVICE) --unmount

clean:
	rm -rf $(BUILD) app/.build src/__pycache__ src/pittools/__pycache__ tests/__pycache__
