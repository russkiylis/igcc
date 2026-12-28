# SPDX-License-Identifier: GPL-3.0-or-later
# Append to each generated makefile via a second -f. All outputs stay in OUT.
.PHONY: resume-cpp resume-cxx
resume-cpp:
	$(COMPILE.base) -o "$(OUT)/lex.o" "$(OUT)/lex.cc"
	cp libcpp.a "$(OUT)/libcpp.a"
	llvm-ar-19 rcs "$(OUT)/libcpp.a" "$(OUT)/lex.o"
	test "$$(llvm-ar-19 t "$(OUT)/libcpp.a" | grep -cx 'lex.o')" = 1

trial_objects = $(patsubst cp/parser.o,$(OUT)/parser.o,$(CXX_OBJS))
resume-cxx:
	test "$(words $(filter cp/parser.o,$(CXX_OBJS)))" = 1
	test "$(CPPLIB)" = "$(OUT)/libcpp.a"
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o $(OUT)/parser.o $(OUT)/parser.cc
	build/genchecksum$(build_exeext) $(trial_objects) $(BACKEND) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(trial_objects) $(OUT)/cc1plus-checksum.o $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
