# SPDX-License-Identifier: GPL-3.0-or-later
# Append after libcpp/Makefile, then after gcc/Makefile.
ifeq ($(PART),cpp)
trace_units := files.o lex.o directives.o macro.o
trace_objects := $(foreach x,$(libcpp_a_OBJS),$(if $(filter $(x),$(trace_units)),$(OUT)/$(x),$(x)))
$(OUT)/%.o: $(OUT)/%.cc
	$(COMPILE.base) -o $@ $<
.PHONY: regions-cpp
regions-cpp: $(addprefix $(OUT)/,$(trace_units))
	test "$(words $(filter $(trace_units),$(libcpp_a_OBJS)))" = 4
	test ! -e $(OUT)/libcpp.a
	$(AR) $(ARFLAGS) $(OUT)/libcpp.a $(trace_objects)
	$(RANLIB) $(OUT)/libcpp.a
else
.PHONY: regions-cxx
regions-cxx:
	test "$(CPPLIB)" = "$(OUT)/libcpp.a"
	test ! -e $(OUT)/cc1plus
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/incpath.o $(OUT)/incpath.cc
	build/genchecksum$(build_exeext) $(CXX_OBJS) $(OUT)/incpath.o $(BACKEND) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(CXX_OBJS) $(OUT)/incpath.o $(OUT)/cc1plus-checksum.o $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
endif
