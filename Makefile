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

.PHONY: all helper test list info quality clean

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

list: helper
	$(PY) $(CLI) list

info: helper
	$(PY) $(CLI) info $(DEVICE)

quality: helper
	$(PY) $(CLI) quality $(DEVICE) --unmount

# Example (ASUS slim USB drive on IODVDServices/0):
#   make DEVICE=disk5 info
#   $(PY) src/pitglyph.py surface /dev/rdisk5 --unmount --iso disc.iso --seek

clean:
	rm -rf $(BUILD) __pycache__ src/__pycache__ tests/__pycache__
