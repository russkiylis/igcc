# SPDX-License-Identifier: GPL-3.0-or-later
# Replace both C++ objects in place, preserving the original link order.
lookup_objects := $(patsubst cp/name-lookup.o,$(OUT)/name-lookup.o,$(CXX_OBJS))
trial_objects := $(patsubst cp/cp-gimplify.o,$(OUT)/cp-gimplify.o,$(lookup_objects))
.PHONY: igcc-trial
igcc-trial:
	test "$(words $(filter cp/name-lookup.o,$(CXX_OBJS)))" = 1
	test "$(words $(filter cp/cp-gimplify.o,$(CXX_OBJS)))" = 1
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o $(OUT)/name-lookup.o $(OUT)/name-lookup.cc
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o $(OUT)/cp-gimplify.o $(OUT)/cp-gimplify.cc
	build/genchecksum$(build_exeext) $(trial_objects) $(BACKEND) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(trial_objects) $(OUT)/cc1plus-checksum.o $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
