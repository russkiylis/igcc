# SPDX-License-Identifier: GPL-3.0-or-later
# Append to gcc/Makefile via -f. The archive is copied before indexing it.
trial_backend := $(patsubst libbackend.a,$(OUT)/libbackend.a,$(BACKEND))
.PHONY: ira-cxx
ira-cxx:
	test "$(words $(filter libbackend.a,$(BACKEND)))" = 1
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/ira-costs.o $(OUT)/ira-costs.cc
	cp libbackend.a $(OUT)/libbackend.a
	llvm-ar-19 rcs $(OUT)/libbackend.a $(OUT)/ira-costs.o
	test "$$(llvm-ar-19 t $(OUT)/libbackend.a | grep -cx 'ira-costs.o')" = 1
	build/genchecksum$(build_exeext) $(CXX_OBJS) $(trial_backend) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(CXX_OBJS) $(OUT)/cc1plus-checksum.o $(trial_backend) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
