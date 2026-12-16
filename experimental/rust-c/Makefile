# Debian arm64, standalone rustc, no crates, no network
BUILD ?= ../../build/rust-c
RUSTC ?= rustc
FLAGS = --edition=2021 -D warnings -C opt-level=3 -C codegen-units=1 -C panic=abort -C strip=symbols
INPUTS = src/main.rs src/front.rs src/arm64.rs src/elf.rs
.PHONY: all test unit plain
all: $(BUILD)/igcc-rs

plain: $(BUILD)/igcc-rs-plain

$(BUILD)/igcc-rs-plain: $(INPUTS) Makefile
	mkdir -p "$(BUILD)"
	$(RUSTC) $(FLAGS) --cfg no_fuse src/main.rs -o "$@"

$(BUILD)/igcc-rs: $(INPUTS) Makefile
	mkdir -p "$(BUILD)"
	$(RUSTC) $(FLAGS) src/main.rs -o "$@"

unit:
	mkdir -p "$(BUILD)"
	$(RUSTC) --edition=2021 -D warnings --test src/main.rs -o "$(BUILD)/unit"
	"$(BUILD)/unit"

test: all unit
	python3 test.py "$(BUILD)/igcc-rs"
