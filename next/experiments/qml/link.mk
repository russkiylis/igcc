# SPDX-License-Identifier: GPL-3.0-or-later
# The build helper compares all six source files with freshly generated
# inputs before reusing five existing objects from the previous experiment.
BACKEND := $(BASE)/incpath.o $(BACKEND)
qml_objects = $(patsubst cp/parser.o,$(BASE)/parser.o,$(CXX_OBJS))

.PHONY: qml-cxx
qml-cxx:
	test "$(words $(filter cp/parser.o,$(CXX_OBJS)))" = 1
	test "$(CPPLIB)" = "$(OUT)/libcpp.a"
	build/genchecksum$(build_exeext) $(qml_objects) $(BACKEND) $(CODYLIB) $(LIBDEPS) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(qml_objects) $(OUT)/cc1plus-checksum.o $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
