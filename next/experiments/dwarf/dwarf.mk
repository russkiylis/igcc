# SPDX-License-Identifier: GPL-3.0-or-later
# Select the exact gimplifier and include path hook before compiling the trial parser.
ifneq ($(words $(filter cp/cp-gimplify.o,$(CXX_OBJS))),1)
$(error Unexpected C++ gimplifier object list)
endif
BACKEND := $(BASE)/incpath.o $(BACKEND)
CXX_OBJS := $(patsubst cp/cp-gimplify.o,$(COMBINED)/cp-gimplify.o,$(CXX_OBJS))
