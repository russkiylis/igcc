# SPDX-License-Identifier: GPL-3.0-or-later
# Private overlay with two replaced members. Never index the native archive.
trial_backend := $(patsubst libbackend.a,$(OUT)/libbackend.a,$(BACKEND))
.PHONY: replace-cxx
replace-cxx: $(OUT)/varasm.o $(OUT)/except.o
	test "$(words $(filter libbackend.a,$(BACKEND)))" = 1
	cp libbackend.a $(OUT)/libbackend.a
	llvm-ar-19 rcs $(OUT)/libbackend.a $(OUT)/varasm.o $(OUT)/except.o
	test "$$(llvm-ar-19 t $(OUT)/libbackend.a | grep -cx 'except.o')" = 1
	test "$$(llvm-ar-19 t $(OUT)/libbackend.a | grep -cx 'varasm.o')" = 1
	build/genchecksum$(build_exeext) $(CXX_OBJS) $(trial_backend) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -Wl,--export-dynamic-symbol=igcc_eh_counter_16 -o $(OUT)/cc1plus $(CXX_OBJS) $(OUT)/cc1plus-checksum.o $(trial_backend) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
	nm -D --defined-only $(OUT)/cc1plus | awk '$$3 == "igcc_eh_counter_16" { ++hits } END { exit hits != 1 }'

$(OUT)/varasm.o $(OUT)/except.o: $(OUT)/%.o: $(OUT)/%.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $@ $<
