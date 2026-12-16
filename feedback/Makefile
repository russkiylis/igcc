# Native launcher for Debian. The Python backend also works independently.
CC := /usr/bin/gcc-14
BUILD ?= ../build/feedback
WARN := -std=c17 -Wall -Wextra -Werror -Wshadow -Wformat=2 -Wconversion -Wpedantic
HARDEN := -O2 -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fPIE -pie -Wl,-z,relro,-z,now
.PHONY: all test
all: $(BUILD)/igcc-log

$(BUILD)/igcc-log: launcher.c Makefile
	mkdir -p "$(@D)"
	$(CC) $(WARN) $(HARDEN) $(CFLAGS) $(CPPFLAGS) $< -o "$@" $(LDFLAGS)

$(BUILD)/test-launcher: launcher.c Makefile igcc-log
	mkdir -p "$(@D)"
	$(CC) $(WARN) $(HARDEN) $(CFLAGS) $(CPPFLAGS) '-DRECORDER="$(abspath igcc-log)"' $< -o "$@" $(LDFLAGS)

test: $(BUILD)/test-launcher
	python3 test.py
	IGCC_LOG_BIN="$(abspath $(BUILD)/test-launcher)" python3 test.py
