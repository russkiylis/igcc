# SPDX-License-Identifier: GPL-3.0-or-later
# Load after one generated GNU Makefile. Compile the C++ units in this checkout.
ifeq ($(IGCC_PART),libcpp)
igcc_preprocessor := lex macro mkdeps files directives symtab
igcc_cpp_objects := $(addprefix $(OUT)/,$(addsuffix .o,$(igcc_preprocessor)))
$(OUT)/%.o: $(NATIVE_SRC)/libcpp/%.cc
	$(COMPILE.base) -o "$@" "$<"
.PHONY: native-cpp
native-cpp: $(igcc_cpp_objects)
	cp libcpp.a "$(OUT)/libcpp.a"
	llvm-ar-19 rcs "$(OUT)/libcpp.a" $(igcc_cpp_objects)
	for unit in $(igcc_preprocessor); do test "$$(llvm-ar-19 t "$(OUT)/libcpp.a" | grep -Fxc "$$unit.o")" = 1 || exit 1; done
else ifeq ($(IGCC_PART),gcc)
$(OUT)/incpath.o: $(NATIVE_SRC)/gcc/incpath.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) -I. -I$(srcdir) $(ALL_CPPFLAGS) -o "$@" "$<"
$(OUT)/parser.o $(OUT)/cp-gimplify.o: $(OUT)/%.o: $(NATIVE_SRC)/gcc/cp/%.cc
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o "$@" "$<"
# The existing release link rule takes the parser from DEBUG, the gimplifier
# from COMBINED, the include search object from BASE and libcpp from CPPLIB.
guarded-cxx: igcc-link-inputs $(OUT)/incpath.o $(OUT)/parser.o $(OUT)/cp-gimplify.o
.PHONY: igcc-link-inputs
igcc-link-inputs:
	test "$(words $(filter $(OUT)/parser.o $(OUT)/cp-gimplify.o,$(trial_objects)))" = 2
	test "$(firstword $(BACKEND))" = "$(OUT)/incpath.o"
	test "$(CPPLIB)" = "$(OUT)/libcpp.a"
else
$(error Set IGCC_PART to gcc or libcpp)
endif
