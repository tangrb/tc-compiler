cmake_minimum_required(VERSION 3.16)

# Language and compiler contracts are at 0.0.50; the toolchain release is
# 0.0.52.  Build products are the private tc_core static library and the three
# tools tc / tc-vm / tc-aot.  Nothing is installed and no public API/ABI is
# exported.
#
# Target architecture: docs/designs/TC原生编译器设计说明书-0.0.46.md §14.
project(TC-Compiler VERSION 0.0.52 LANGUAGES C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

include(ProcessorCount)
ProcessorCount(TC_HOST_LOGICAL_CPUS)
if(TC_HOST_LOGICAL_CPUS LESS 1)
    set(TC_HOST_LOGICAL_CPUS 1)
endif()
if(TC_HOST_LOGICAL_CPUS GREATER 4)
    set(TC_DEFAULT_TEST_JOBS 4)
else()
    set(TC_DEFAULT_TEST_JOBS ${TC_HOST_LOGICAL_CPUS})
endif()
set(TC_TEST_JOBS ${TC_DEFAULT_TEST_JOBS} CACHE STRING
    "Maximum concurrent test worker slots")
if(NOT TC_TEST_JOBS MATCHES "^[1-9][0-9]*$")
    message(FATAL_ERROR "TC_TEST_JOBS must be a positive integer")
endif()
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/tests/ctest-resources.json.in
    ${CMAKE_CURRENT_BINARY_DIR}/ctest-resources.json
    @ONLY)
set(CTEST_RESOURCE_SPEC_FILE ${CMAKE_CURRENT_BINARY_DIR}/ctest-resources.json)

enable_testing()

add_subdirectory(src)
add_subdirectory(tests)
