# SPDX-License-Identifier: GPL-3.0-or-later
# Opt in at the first configure. Do not propagate to CMake compiler tests.
get_property(_igcc_probe GLOBAL PROPERTY IN_TRY_COMPILE)
if(_igcc_probe OR NOT CMAKE_CXX_COMPILER_LOADED)
  unset(_igcc_probe)
  return()
endif()
unset(_igcc_probe)
if(CMAKE_CXX_ARCHIVE_CREATE MATCHES "igcc-archive/create ")
  return()
endif()
if(NOT CMAKE_CXX_ARCHIVE_CREATE STREQUAL "<CMAKE_AR> qc <TARGET> <LINK_FLAGS> <OBJECTS>" OR
   NOT CMAKE_CXX_ARCHIVE_APPEND STREQUAL "<CMAKE_AR> q <TARGET> <LINK_FLAGS> <OBJECTS>" OR
   NOT CMAKE_CXX_ARCHIVE_FINISH STREQUAL "<CMAKE_RANLIB> <TARGET>")
  message(FATAL_ERROR "igcc-archive requires the default CMake GNU archive recipe")
endif()
set(IGCC_ARCHIVE_PROGRAM "${CMAKE_CURRENT_LIST_DIR}/create")
include("${CMAKE_CURRENT_LIST_DIR}/archive.cmake")
unset(IGCC_ARCHIVE_PROGRAM)
