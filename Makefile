# GNU make on Debian 13
SHELL := /bin/bash
CC := /usr/bin/gcc-14
BUILD ?= build
WORK ?= /var/tmp/igcc/pgo
export VERSION ?= $(shell cat VERSION)
FRONTENDS ?= /usr/libexec/igcc/14
CACHE_KEY ?= development
WARN = -std=c17 -Wpedantic -Wall -Wextra -Werror -Wformat=2 -Wshadow
OPT = -O3 -flto -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fPIE -pie -Wl,-z,relro,-z,now
.PHONY: all test test-driver deb compiler bolt release source
all: $(BUILD)/igcc $(BUILD)/ig++

$(BUILD)/igcc: src/igcc.c Makefile
	mkdir -p "$(@D)"
	$(CC) $(WARN) $(OPT) $(CPPFLAGS) $(CFLAGS) \
	    '-DFRONTENDS="$(FRONTENDS)"' '-DCACHE_KEY="$(CACHE_KEY)"' \
	    $< -o "$@" $(LDFLAGS)

$(BUILD)/ig++: $(BUILD)/igcc
	ln -sf igcc "$@"

compiler:
	WORK="$(WORK)" tools/build-gcc instrument
	WORK="$(WORK)" tools/build-gcc train
	WORK="$(WORK)" tools/build-gcc optimize

test-driver: all
	IGCC_BINDIR="$(abspath $(BUILD))" python3 tests/integration.py

test:
	IGCC_BINDIR=/usr/bin python3 tests/integration.py --installed

deb:
	WORK="$(WORK)" tools/package

bolt:
	WORK="$(WORK)" tools/bolt-experiment

release:
	WORK="$(WORK)" IGCC_BINARIES="$(WORK)/bolt/final" tools/package
	tools/check-package dist/igcc_$(VERSION)_arm64.deb

source:
	WORK="$(WORK)" tools/source-bundle
