# Debian 13. The development build targets GNU GCC 16.2.
# Historical GCC 14 source bundles do not contain the next/ tree.
SHELL := /bin/bash
IGCC_BASE ?= $(if $(wildcard next/tools/build),16,14)
ifeq ($(IGCC_BASE),14)
include packaging/gcc14.mk
else ifeq ($(IGCC_BASE),16)
CC := /usr/bin/gcc-14
BUILD ?= build
IGCC_WORK ?= $(abspath $(BUILD)/gcc16)
export IGCC_WORK JOBS THINLTO_JOBS IGCC_DISTFILES IGCC_FLAVOR IGCC_VARIANT
WARN = -std=c17 -Wpedantic -Wall -Wextra -Werror -Wformat=2 -Wshadow
OPT = -O2 -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fPIE -pie -Wl,-z,relro,-z,now
.PHONY: all prepare compiler deb source release test test-driver
all: $(BUILD)/native/igcc $(BUILD)/native/ig++

$(BUILD)/native/igcc: src/igcc.c src/native.h Makefile
	mkdir -p "$(@D)"
	$(CC) $(WARN) $(OPT) $(CPPFLAGS) $(CFLAGS) -DIGCC_NATIVE $< -o "$@" $(LDFLAGS)

$(BUILD)/native/ig++: $(BUILD)/native/igcc
	ln -sf igcc "$@"

prepare compiler:
	bash next/tools/build "$@"

deb source release:
	bash next/tools/build "$(if $(filter deb,$@),package,$@)"
	mkdir -p dist
	@set -e; for artifact in "$(IGCC_WORK)"/dist/igcc_*; do \
	  dest="dist/$${artifact##*/}"; \
	  if test -e "$$dest"; then cmp "$$artifact" "$$dest"; else cp "$$artifact" "$$dest"; fi; \
	done

test-driver:
	python3 -B next/tests/driver.py

test:
	bash next/tests/smoke --sanitizers
else
$(error Set IGCC_BASE to 16 or 14)
endif
