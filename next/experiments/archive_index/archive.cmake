# SPDX-License-Identifier: GPL-3.0-or-later
# Opt-in experiment for projects using GNU C++ and plain static libraries.
# Include after project(), before the first relevant add_library().
if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR
   NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU" OR
   NOT CMAKE_GENERATOR STREQUAL "Ninja" OR
   NOT CMAKE_AR STREQUAL "/usr/bin/ar" OR
   NOT CMAKE_RANLIB STREQUAL "/usr/bin/ranlib")
  message(FATAL_ERROR "igcc-archive needs Linux, Ninja, GNU C++ and ordinary GNU ar and ranlib")
endif()
if(NOT IGCC_ARCHIVE_PROGRAM MATCHES "^/[A-Za-z0-9_./+-]+$" OR
   NOT EXISTS "${IGCC_ARCHIVE_PROGRAM}" OR IS_DIRECTORY "${IGCC_ARCHIVE_PROGRAM}")
  message(FATAL_ERROR "Set IGCC_ARCHIVE_PROGRAM to the absolute path of the trial binary")
endif()
if(CMAKE_INTERPROCEDURAL_OPTIMIZATION OR CMAKE_CXX_CREATE_STATIC_LIBRARY)
  message(FATAL_ERROR "Use this recipe only with ordinary objects and the default CMake archive rules")
endif()
set(_igcc_archive "${IGCC_ARCHIVE_PROGRAM}")
if(IGCC_ARCHIVE_STRICT)
  string(APPEND _igcc_archive " --native")
endif()
# Ninja removes the old archive. Every append must rebuild the index if
# CMake splits an oversized input list into several commands.
set(CMAKE_CXX_ARCHIVE_CREATE "${_igcc_archive} <TARGET> <LINK_FLAGS> <OBJECTS>")
set(CMAKE_CXX_ARCHIVE_APPEND "<CMAKE_AR> qcsD <TARGET> <LINK_FLAGS> <OBJECTS>")
set(CMAKE_CXX_ARCHIVE_FINISH "")
unset(_igcc_archive)
