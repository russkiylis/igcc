# SPDX-License-Identifier: GPL-3.0-or-later
# Append to the prepared GCC makefile. Substitute the frontend object and
# a private copy of the backend archive without changing their link order.
slot_front := $(patsubst cp/cp-gimplify.o,$(OUT)/cp-gimplify.o,$(CXX_OBJS))
slot_lib := $(PILOT_TMP)/libbackend.a
slot_back := $(patsubst libbackend.a,$(slot_lib),$(BACKEND))
slot_units := ggc-page ggc-common
slot_objects := $(addprefix $(OUT)/,$(addsuffix .o,$(slot_units)))
.PHONY: igcc-slots
igcc-slots: $(slot_objects) $(OUT)/cp-gimplify.o
	test "$(words $(filter cp/cp-gimplify.o,$(CXX_OBJS)))" = 1
	test "$(words $(filter libbackend.a,$(BACKEND)))" = 1
	cp libbackend.a $(slot_lib)
	llvm-ar-19 t libbackend.a > $(PILOT_TMP)/before
	for name in $(slot_units); do test "$$(grep -Fxc "$$name.o" $(PILOT_TMP)/before)" = 1 || exit 1; done
	llvm-ar-19 rcs $(slot_lib) $(slot_objects)
	llvm-ar-19 t $(slot_lib) > $(PILOT_TMP)/after
	cmp $(PILOT_TMP)/before $(PILOT_TMP)/after
	build/genchecksum$(build_exeext) $(slot_front) $(slot_back) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(slot_front) $(OUT)/cc1plus-checksum.o $(slot_back) $(CODYLIB) $(LIBS) $(BACKENDLIBS)

$(OUT)/cp-gimplify.o: $(OUT)/cp-gimplify.cc
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o $@ $<

$(slot_objects): $(OUT)/%.o: $(OUT)/%.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $@ $<
