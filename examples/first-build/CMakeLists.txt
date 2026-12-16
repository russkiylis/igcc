cmake_minimum_required(VERSION 3.20)
project(igcc_first_build LANGUAGES C CXX)

message(STATUS "C driver   = ${CMAKE_C_COMPILER} (${CMAKE_C_COMPILER_ID})")
message(STATUS "C++ driver = ${CMAKE_CXX_COMPILER} (${CMAKE_CXX_COMPILER_ID})")

add_executable(hello main.cpp answer.c)
target_compile_features(hello PRIVATE cxx_std_17)
enable_testing()
add_test(NAME answer COMMAND hello)
