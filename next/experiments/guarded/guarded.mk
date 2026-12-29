# SPDX-License-Identifier: GPL-3.0-or-later
# Use the already-built parser, leaving every other frontend object unchanged.
trial_objects := $(patsubst cp/parser.o,$(DEBUG)/parser.o,$(CXX_OBJS))
.PHONY: guarded-cxx
guarded-cxx:
	test "$(words $(filter cp/parser.o,$(CXX_OBJS)))" = 1
	build/genchecksum$(build_exeext) $(trial_objects) $(BACKEND) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(trial_objects) $(OUT)/cc1plus-checksum.o $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
