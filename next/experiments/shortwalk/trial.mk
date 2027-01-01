# SPDX-License-Identifier: GPL-3.0-or-later
# Override precisely three frontend objects and one backend archive member.
# The private backend names C++ hooks and must only be used for this cc1plus.
walk_inputs := cp/cp-gimplify.o cp/tree.o cp/pt.o
walk_outputs := $(OUT)/cp-gimplify.o $(OUT)/cp-tree.o $(OUT)/pt.o
$(foreach input,$(walk_inputs) libbackend.a,$(if $(filter 1,$(words $(filter $(input),$(CXX_OBJS) $(BACKEND)))),,$(error expected exactly one $(input))))
walk_front := $(patsubst cp/pt.o,$(OUT)/pt.o,$(patsubst cp/tree.o,$(OUT)/cp-tree.o,$(patsubst cp/cp-gimplify.o,$(OUT)/cp-gimplify.o,$(CXX_OBJS))))
walk_back := $(patsubst libbackend.a,$(OUT)/libbackend.a,$(BACKEND))
ifneq ($(sort $(filter $(walk_outputs),$(walk_front))),$(sort $(walk_outputs)))
$(error missing shortwalk frontend input)
endif
ifeq ($(filter $(OUT)/libbackend.a,$(walk_back)),)
$(error missing private backend)
endif

$(walk_outputs): $(OUT)/%.o: $(OUT)/%.cc
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o $@ $<

$(OUT)/tree.o: $(OUT)/tree.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $@ $<

.PHONY: igcc-trial
igcc-trial: $(walk_outputs) $(OUT)/tree.o
	cp libbackend.a $(OUT)/libbackend.a
	llvm-ar-19 t libbackend.a > $(OUT)/before
	test "$$(grep -Fxc tree.o $(OUT)/before)" = 1
	llvm-ar-19 rcs $(OUT)/libbackend.a $(OUT)/tree.o
	llvm-ar-19 t $(OUT)/libbackend.a > $(OUT)/after
	cmp $(OUT)/before $(OUT)/after
	llvm-ar-19 p $(OUT)/libbackend.a tree.o | cmp - $(OUT)/tree.o
	build/genchecksum$(build_exeext) $(walk_front) $(walk_back) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(walk_front) $(OUT)/cc1plus-checksum.o $(walk_back) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
