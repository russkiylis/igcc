# SPDX-License-Identifier: GPL-3.0-or-later
units := lex files directives symtab
replacements := $(addprefix $(OUT)/,$(addsuffix .o,$(units)))
$(OUT)/%.o: $(OUT)/%.cc
	$(COMPILE.base) -o "$@" "$<"
.PHONY: guarded-cpp
guarded-cpp: $(replacements)
	cp "$(COMBINED)/libcpp.a" "$(OUT)/libcpp.a"
	llvm-ar-19 rcs "$(OUT)/libcpp.a" $(replacements)
	for unit in $(units); do test "$$(llvm-ar-19 t "$(OUT)/libcpp.a" | grep -Fxc "$$unit.o")" = 1 || exit 1; done
