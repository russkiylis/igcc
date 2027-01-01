# SPDX-License-Identifier: GPL-3.0-or-later
# Overlay only the previously built lab6 frontend. Load before backend.mk.
ifneq ($(words $(filter cp/parser.o cp/cp-gimplify.o,$(CXX_OBJS))),2)
$(error Unexpected frontend object list)
endif
ifneq ($(CPPLIB),$(LAB)/libcpp.a)
$(error Incorrect preprocessor)
endif
BACKEND := $(LAB)/incpath.o $(BACKEND)
CXX_OBJS := $(patsubst cp/parser.o,$(LAB)/parser.o,$(CXX_OBJS))
CXX_OBJS := $(patsubst cp/cp-gimplify.o,$(LAB)/cp-gimplify.o,$(CXX_OBJS))
