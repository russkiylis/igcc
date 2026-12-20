# GNU make on Debian 13
SHELL := /bin/bash
CC := /usr/bin/gcc-14
BUILD ?= build
export WORK IGCC_HOST
export VERSION ?= $(shell cat packaging/VERSION)
FRONTENDS ?= /usr/libexec/igcc/14
CACHE_KEY ?= development
WARN = -std=c17 -Wpedantic -Wall -Wextra -Werror -Wformat=2 -Wshadow
OPT = -O3 -flto -D_FORTIFY_SOURCE=3 -fstack-protector-strong -fPIE -pie -Wl,-z,relro,-z,now
.PHONY: all test test-driver deb compiler bolt release release-bolt source
all: $(BUILD)/igcc $(BUILD)/ig++

$(BUILD)/igcc: src/igcc.c Makefile packaging/gcc14.mk
	mkdir -p "$(@D)"
	$(CC) $(WARN) $(OPT) $(CPPFLAGS) $(CFLAGS) \
	    '-DFRONTENDS="$(FRONTENDS)"' '-DCACHE_KEY="$(CACHE_KEY)"' \
	    $< -o "$@" $(LDFLAGS)

$(BUILD)/ig++: $(BUILD)/igcc
	ln -sf igcc "$@"

compiler:
	tools/build-gcc instrument
	tools/build-gcc train
	tools/build-gcc optimize

test-driver: all
	IGCC_BINDIR="$(abspath $(BUILD))" python3 tests/integration.py

test:
	IGCC_BINDIR=/usr/bin python3 tests/integration.py --installed

deb:
	tools/package

bolt:
	tools/bolt-experiment

release:
	@arch=$$(dpkg --print-architecture) && \
	  case "$$arch" in \
	    arm64) tools/package --bolt ;; \
	    amd64) tools/package ;; \
	    *) echo "Unsupported Debian architecture $$arch" >&2; exit 1 ;; \
	  esac && tools/check-package "dist/igcc_$(VERSION)_$$arch.deb"

release-bolt:
	tools/package --bolt
	tools/check-package "dist/igcc_$(VERSION)_$$(dpkg --print-architecture).deb"

source:
	tools/source-bundle
