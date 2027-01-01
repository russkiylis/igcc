# SPDX-License-Identifier: GPL-3.0-or-later
# Load after lab.mk. Keep every other lab6 unit and the ordinary compiler.
ifneq ($(words $(filter $(LAB)/parser.o,$(CXX_OBJS))),1)
$(error Unexpected parser object list)
endif
CXX_OBJS := $(patsubst $(LAB)/parser.o,$(OUT)/parser.o,$(CXX_OBJS))
replace-cxx: $(OUT)/parser.o

$(OUT)/parser.o: $(OUT)/parser.cc
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o "$@" "$<"
