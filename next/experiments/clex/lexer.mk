# SPDX-License-Identifier: GPL-3.0-or-later
# GNU make reads MAKEFILES before the usual Makefile and trial.mk.  Defer
# expansion until the compiler object list exists.  Keep both objects private.
ifeq ($(MAKECMDGOALS),igcc-trial)
override trial_objects = $(patsubst c-family/c-lex.o,$(OUT)/c-lex.o,$(patsubst cp/parser.o,$(OUT)/parser.o,$(CXX_OBJS)))
.PHONY: igcc-lexer
igcc-trial: igcc-lexer
igcc-lexer:
	test "$(UNIT)" = parser
	test "$(words $(filter c-family/c-lex.o,$(CXX_OBJS)))" = 1
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Ic-family -I$(srcdir) -I$(srcdir)/c-family $(ALL_CPPFLAGS) -o $(OUT)/c-lex.o $(OUT)/c-lex.cc
endif
