# SPDX-License-Identifier: GPL-3.0-or-later
# Append to the generated gcc/Makefile with a second -f. Keep its artefacts intact.
UNIT ?= pt
trial_objects := $(patsubst cp/$(UNIT).o,$(OUT)/$(UNIT).o,$(CXX_OBJS))
.PHONY: igcc-trial
igcc-trial:
	test "$(words $(filter cp/$(UNIT).o,$(CXX_OBJS)))" = 1
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o $(OUT)/$(UNIT).o $(OUT)/$(UNIT).cc
	build/genchecksum$(build_exeext) $(trial_objects) $(BACKEND) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(trial_objects) $(OUT)/cc1plus-checksum.o $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
