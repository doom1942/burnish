# PitGlyph Makefile
# Copyright 2026 Lance D'Souza - licensed under Apache-2.0 (see LICENSE).
CC      ?= clang
CFLAGS  ?= -O2 -Wall -Wextra
FRAMEWORKS := -framework IOKit -framework CoreFoundation
BUILD   := build
HELPER  := $(BUILD)/macscsi
FAKE    := $(BUILD)/macscsi-fake
PY      := python3
CLI     := src/pitglyph.py

.PHONY: all helper test list info quality benchmark surface clean

all: helper

helper: $(HELPER)

$(HELPER): src/macscsi.c
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) src/macscsi.c $(FRAMEWORKS) -o $@

# The same helper, linked to a simulated drive instead of IOKit
$(FAKE): src/macscsi.c tests/fake_drive.c
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) src/macscsi.c tests/fake_drive.c -framework CoreFoundation -o $@

test: $(FAKE)
	$(PY) -m unittest discover -s tests -v

# With more than one drive connected, say which: make quality DEVICE=disk5
list: helper
	$(PY) $(CLI) list

info quality benchmark surface: helper
	$(PY) $(CLI) $@ $(DEVICE) --unmount

clean:
	rm -rf $(BUILD) src/__pycache__ src/pitglyph/__pycache__ tests/__pycache__
