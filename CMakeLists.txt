cmake_minimum_required(VERSION 3.16)

# Language and compiler contracts are at 0.0.54; the toolchain release is
# 0.0.54.  Build products are the private tc_core static library and the three
# tools tc / tc-vm / tc-aot.  Nothing is installed and no public API/ABI is
# exported.
#
# Target architecture: docs/designs/TC原生编译器设计说明书-0.0.46.md §14.
project(TC-Compiler VERSION 0.0.54 LANGUAGES C)

set(TC_COMPILER_CACHE "OFF" CACHE STRING
    "Optional C compiler launcher: OFF, AUTO, CCACHE or SCCACHE")
set_property(CACHE TC_COMPILER_CACHE PROPERTY STRINGS OFF AUTO CCACHE SCCACHE)
set(tc_cache_candidate "")
if(NOT TC_COMPILER_CACHE STREQUAL "OFF")
    if(TC_COMPILER_CACHE STREQUAL "AUTO")
        find_program(TC_CCACHE_EXECUTABLE NAMES ccache)
        find_program(TC_SCCACHE_EXECUTABLE NAMES sccache)
        if(TC_CCACHE_EXECUTABLE)
            set(tc_cache_candidate "${TC_CCACHE_EXECUTABLE}")
        elseif(TC_SCCACHE_EXECUTABLE)
            set(tc_cache_candidate "${TC_SCCACHE_EXECUTABLE}")
        else()
            message(WARNING "TC_COMPILER_CACHE=AUTO but no ccache/sccache was found")
        endif()
    else()
        if(TC_COMPILER_CACHE STREQUAL "CCACHE")
            set(tc_cache_program ccache)
        elseif(TC_COMPILER_CACHE STREQUAL "SCCACHE")
            set(tc_cache_program sccache)
        else()
            set(tc_cache_program "${TC_COMPILER_CACHE}")
        endif()
        find_program(TC_REQUESTED_COMPILER_CACHE NAMES ${tc_cache_program})
        if(NOT TC_REQUESTED_COMPILER_CACHE)
            message(FATAL_ERROR
                "TC_COMPILER_CACHE=${TC_COMPILER_CACHE} was not found")
        endif()
        set(tc_cache_candidate "${TC_REQUESTED_COMPILER_CACHE}")
    endif()
endif()
if(tc_cache_candidate)
    set(TC_COMPILER_CACHE_EXECUTABLE "${tc_cache_candidate}"
        CACHE FILEPATH "Resolved C compiler cache" FORCE)
    set(CMAKE_C_COMPILER_LAUNCHER "${tc_cache_candidate}"
        CACHE FILEPATH "C compiler launcher" FORCE)
    set(TC_COMPILER_CACHE_MANAGED_LAUNCHER ON CACHE BOOL
        "Whether TC_COMPILER_CACHE manages CMAKE_C_COMPILER_LAUNCHER" FORCE)
    message(STATUS "C compiler cache: ${tc_cache_candidate}")
else()
    set(TC_COMPILER_CACHE_EXECUTABLE "" CACHE FILEPATH
        "Resolved C compiler cache" FORCE)
    if(TC_COMPILER_CACHE_MANAGED_LAUNCHER)
        set(CMAKE_C_COMPILER_LAUNCHER "" CACHE FILEPATH
            "C compiler launcher" FORCE)
        set(TC_COMPILER_CACHE_MANAGED_LAUNCHER OFF CACHE BOOL
            "Whether TC_COMPILER_CACHE manages CMAKE_C_COMPILER_LAUNCHER" FORCE)
    endif()
endif()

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
