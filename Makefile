# PitGlyph Makefile
# Copyright 2026 Lance D'Souza - licensed under Apache-2.0 (see LICENSE).
CC      ?= clang
CFLAGS  ?= -O2 -Wall -Wextra
FRAMEWORKS := -framework IOKit -framework CoreFoundation
BUILD   := build
HELPER  := $(BUILD)/macscsi
PY      := python3
CLI     := src/pitglyph.py

.PHONY: all helper test list info clean

all: helper

helper: $(HELPER)

$(HELPER): src/macscsi.c
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) src/macscsi.c $(FRAMEWORKS) -o $@

test:
	$(PY) -m unittest discover -s tests -v

list: helper
	$(PY) $(CLI) list

info: helper
	$(PY) $(CLI) info $(DEVICE)

# Example (ASUS slim USB drive on IODVDServices/0):
#   make DEVICE=disk5 info
#   $(PY) src/pitglyph.py surface /dev/rdisk5 --unmount --iso disc.iso --seek

clean:
	rm -rf $(BUILD) __pycache__ src/__pycache__ tests/__pycache__
