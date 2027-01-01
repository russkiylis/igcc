# SPDX-License-Identifier: GPL-3.0-or-later
# Use the original compilation flags in each build directory. No in-tree target.
.PHONY: pathmiss-cpp pathmiss-cxx
pathmiss-cpp:
	$(COMPILE.base) -o $(OUT)/files.o $(OUT)/files.cc
	python3 -B $(MISSDIR)/archive.py libcpp.a $(OUT)

ifeq ($(MAKECMDGOALS),pathmiss-cxx)
ifneq ($(words $(filter cp/cp-gimplify.o,$(CXX_OBJS))),1)
$(error expected exactly one cp/cp-gimplify.o)
endif
pathmiss_order := $(subst cp/cp-gimplify.o,$(OUT)/cp-gimplify.o,$(CXX_OBJS))
pathmiss_deps := $(pathmiss_order) $(BACKEND) $(CODYLIB) $(LIBDEPS)
pathmiss_link := $(pathmiss_order) $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
ifneq ($(sort $(filter %/libcpp.a libcpp.a,$(pathmiss_deps))),$(OUT)/libcpp.a)
$(error genchecksum must use only the private libcpp.a)
endif
ifneq ($(sort $(filter %/libcpp.a libcpp.a,$(pathmiss_link))),$(OUT)/libcpp.a)
$(error the link must use only the private libcpp.a)
endif
endif

pathmiss-cxx:
	$(COMPILER) -c -DIN_GCC_FRONTEND $(ALL_COMPILERFLAGS) -I. -Icp -I$(srcdir) -I$(srcdir)/cp $(ALL_CPPFLAGS) -o $(OUT)/cp-gimplify.o $(OUT)/cp-gimplify.cc
	build/genchecksum$(build_exeext) $(pathmiss_deps) checksum-options > $(OUT)/cc1plus-checksum.cc
	$(COMPILER) -c $(ALL_COMPILERFLAGS) $(ALL_CPPFLAGS) -o $(OUT)/cc1plus-checksum.o $(OUT)/cc1plus-checksum.cc
	$(LINKER) $(ALL_LINKERFLAGS) $(LDFLAGS) -o $(OUT)/cc1plus $(pathmiss_order) $(OUT)/cc1plus-checksum.o $(BACKEND) $(CODYLIB) $(LIBS) $(BACKENDLIBS)
