# SPDX-License-Identifier: GPL-3.0-or-later
# The generated gcc Makefile is loaded first. Replace its C++ parser and add
# the include path hook before trial.mk expands the list of objects.
ifneq ($(words $(filter cp/parser.o,$(CXX_OBJS))),1)
$(error Unexpected parser object list)
endif
BACKEND := $(BASE)/incpath.o $(BACKEND)
CXX_OBJS := $(patsubst cp/parser.o,$(BASE)/parser.o,$(CXX_OBJS))
