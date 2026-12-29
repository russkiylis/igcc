# SPDX-License-Identifier: GPL-3.0-or-later
# For a private build-tree static target only. Keep its object files where
# the build generator put them. Never copy or install the resulting .a.
function(igcc_local_thin_archive target)
  if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_GENERATOR STREQUAL "Ninja")
    message(FATAL_ERROR "This experiment was tested with Linux and Ninja")
  endif()
  if(NOT TARGET "${target}")
    message(FATAL_ERROR "Create the static library before calling igcc_local_thin_archive")
  endif()
  get_target_property(kind "${target}" TYPE)
  get_target_property(imported "${target}" IMPORTED)
  get_target_property(alias "${target}" ALIASED_TARGET)
  if(NOT kind STREQUAL "STATIC_LIBRARY" OR imported OR alias)
    message(FATAL_ERROR "Expected a local static library target")
  endif()
  set_property(TARGET "${target}" APPEND PROPERTY STATIC_LIBRARY_OPTIONS "--thin")
endfunction()
