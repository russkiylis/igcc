# SPDX-License-Identifier: GPL-3.0-or-later
# Append to each generated makefile via a second -f. All outputs stay in OUT.
.PHONY: id-cpp id-cxx
id-cpp:
	$(COMPILE.base) -o "$(OUT)/symtab.o" "$(OUT)/symtab.cc"
	cp libcpp.a "$(OUT)/libcpp.a"
	llvm-ar-19 rcs "$(OUT)/libcpp.a" "$(OUT)/symtab.o"
	test "$$(llvm-ar-19 t "$(OUT)/libcpp.a" | grep -cx 'symtab.o')" = 1

id-cxx:
	test "$(CPPLIB)" = "$(OUT)/libcpp.a"
	build/genchecksum$(build_exeext) $(CXX_OBJS) $(BACKEND) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(CXX_OBJS) $(OUT)/cc1plus-checksum.o $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
