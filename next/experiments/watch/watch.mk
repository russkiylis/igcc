# SPDX-License-Identifier: GPL-3.0-or-later
# Resolve the include path functions from this object before libbackend.a.
# Do not edit the native tree or its potentially thin backend archive.
BACKEND := $(OUT)/incpath.o $(BACKEND)
include $(dir $(lastword $(MAKEFILE_LIST)))../resume/trial.mk
resume-cxx: $(OUT)/incpath.o
$(OUT)/incpath.o: $(OUT)/incpath.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) -I. -I$(srcdir) $(ALL_CPPFLAGS) -o $@ $<
