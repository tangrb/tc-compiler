# Contract tests: contract units, code-table/traceability checks, harness and
# golden self-tests, CLI contract.  All tests are deterministic and offline.

find_package(Python3 COMPONENTS Interpreter REQUIRED)
find_program(TC_QEMU_SYSTEM_AARCH64 NAMES qemu-system-aarch64)
find_program(TC_QEMU_SYSTEM_ARM NAMES qemu-system-arm)
find_program(TC_QEMU_SYSTEM_RISCV32 NAMES qemu-system-riscv32)

configure_file(${CMAKE_CURRENT_SOURCE_DIR}/tools/tc_reduce.py
               ${PROJECT_BINARY_DIR}/src/driver/tc-reduce COPYONLY)
configure_file(${CMAKE_CURRENT_SOURCE_DIR}/run.py
               ${PROJECT_BINARY_DIR}/tests/run.py COPYONLY)

file(MAKE_DIRECTORY ${PROJECT_SOURCE_DIR}/.tmp)
add_compile_definitions(TC_TEST_TMP_ROOT="${PROJECT_SOURCE_DIR}/.tmp")

add_executable(tc_contract_test unit/contract_test.c)
target_link_libraries(tc_contract_test PRIVATE tc_core)
target_include_directories(tc_contract_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_contract_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_frontend_test unit/frontend_test.c)
target_link_libraries(tc_frontend_test PRIVATE tc_core)
target_include_directories(tc_frontend_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_frontend_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_frontend_memory_unit unit/frontend_memory_unit.c)
target_link_libraries(tc_frontend_memory_unit PRIVATE tc_core)
target_include_directories(tc_frontend_memory_unit PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_frontend_memory_unit PRIVATE
                       -Wall -Wextra -Werror -Wpedantic -UNDEBUG)

add_executable(tc_frontend_performance_policy_unit
               unit/frontend_performance_policy_unit.c)
target_compile_options(tc_frontend_performance_policy_unit PRIVATE
                       -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_sem_test unit/sem_test.c)
target_link_libraries(tc_sem_test PRIVATE tc_core)
target_include_directories(tc_sem_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_sem_test PRIVATE -Wall -Wextra -Werror -Wpedantic)
target_compile_definitions(tc_sem_test PRIVATE
    TC_TEST_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}")

add_executable(tc_ir_test unit/ir_test.c)
target_link_libraries(tc_ir_test PRIVATE tc_core)
target_include_directories(tc_ir_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_ir_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_linemap_test unit/linemap_test.c)
target_link_libraries(tc_linemap_test PRIVATE tc_core)
target_include_directories(tc_linemap_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_linemap_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_debug_fixture unit/debug_fixture.c)
target_link_libraries(tc_debug_fixture PRIVATE tc_core)
target_include_directories(tc_debug_fixture PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_debug_fixture PRIVATE -Wall -Wextra -Werror -Wpedantic)
# This fixture invokes the linked AOT driver directly, so give it the same
# executable-relative resource layout as tc-aot.
set(TC_AOT_RESOURCE_DIR ${PROJECT_BINARY_DIR}/src/driver/resources)
add_dependencies(tc_debug_fixture tc_aot_resources)
add_custom_target(tc_debug_fixture_resources ALL
    COMMAND ${CMAKE_COMMAND} -E copy_directory
            ${TC_AOT_RESOURCE_DIR} ${CMAKE_CURRENT_BINARY_DIR}/resources
    DEPENDS tc_aot_resources
    COMMENT "Refreshing tc_debug_fixture resources"
    VERBATIM)
add_dependencies(tc_debug_fixture tc_debug_fixture_resources)
add_custom_command(TARGET tc_debug_fixture POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_directory
            ${TC_AOT_RESOURCE_DIR} ${CMAKE_CURRENT_BINARY_DIR}/resources
    VERBATIM)

add_executable(tc_ct_test unit/ct_test.c)
target_link_libraries(tc_ct_test PRIVATE tc_core)
target_include_directories(tc_ct_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_ct_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_runtime_test unit/runtime_test.c)
target_link_libraries(tc_runtime_test PRIVATE tc_core)
target_include_directories(tc_runtime_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_runtime_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_rt_alloc_test unit/rt_alloc_test.c
               ${PROJECT_SOURCE_DIR}/src/backend/common/rt_alloc.c)
target_include_directories(tc_rt_alloc_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_rt_alloc_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_vm_test unit/vm_test.c)
target_link_libraries(tc_vm_test PRIVATE tc_core)
target_include_directories(tc_vm_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_vm_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_gdb_journal_test unit/gdb_journal_test.c)
target_link_libraries(tc_gdb_journal_test PRIVATE tc_core)
target_include_directories(tc_gdb_journal_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_gdb_journal_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_gdb_rsp_test unit/gdb_rsp_test.c)
target_link_libraries(tc_gdb_rsp_test PRIVATE tc_core)
target_include_directories(tc_gdb_rsp_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_gdb_rsp_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_aot_test unit/aot_test.c)
target_link_libraries(tc_aot_test PRIVATE tc_core)
target_include_directories(tc_aot_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_aot_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_asm_allowlist_test unit/asm_allowlist_driver.c)
target_link_libraries(tc_asm_allowlist_test PRIVATE tc_core)
target_include_directories(tc_asm_allowlist_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_asm_allowlist_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_intrinsic_ir_driver unit/intrinsic_ir_driver.c)
target_link_libraries(tc_intrinsic_ir_driver PRIVATE tc_core)
target_include_directories(tc_intrinsic_ir_driver PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_intrinsic_ir_driver PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_backend_efficiency_test unit/backend_efficiency_test.c)
target_link_libraries(tc_backend_efficiency_test PRIVATE tc_core)
target_include_directories(tc_backend_efficiency_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_backend_efficiency_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_oom_test unit/oom_test.c)
target_link_libraries(tc_oom_test PRIVATE tc_core)
target_include_directories(tc_oom_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_oom_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

if(TC_FRONTEND_MEMORY_STATS)
    set(TC_FRONTEND_PERFORMANCE_TIME_BUILD "${PROJECT_BINARY_DIR}-time"
        CACHE PATH "Stats-OFF Release build used by frontend.performance_time")
    add_executable(tc_frontend_memory_probe unit/frontend_memory_probe.c)
    target_link_libraries(tc_frontend_memory_probe PRIVATE tc_core)
    target_include_directories(tc_frontend_memory_probe PRIVATE ${PROJECT_SOURCE_DIR}/src)
    target_compile_definitions(tc_frontend_memory_probe PRIVATE TC_FRONTEND_MEMORY_STATS=1)
    target_compile_options(tc_frontend_memory_probe PRIVATE -Wall -Wextra -Werror -Wpedantic)
    add_executable(tc_frontend_memory_lifecycle unit/frontend_memory_lifecycle.c)
    target_link_libraries(tc_frontend_memory_lifecycle PRIVATE tc_core)
    target_include_directories(tc_frontend_memory_lifecycle PRIVATE ${PROJECT_SOURCE_DIR}/src)
    target_compile_definitions(tc_frontend_memory_lifecycle PRIVATE TC_FRONTEND_MEMORY_STATS=1)
    target_compile_options(tc_frontend_memory_lifecycle PRIVATE
                           -Wall -Wextra -Werror -Wpedantic -UNDEBUG)
    add_executable(tc_frontend_performance_unit unit/frontend_performance_unit.c)
    target_link_libraries(tc_frontend_performance_unit PRIVATE tc_core)
    target_include_directories(tc_frontend_performance_unit PRIVATE ${PROJECT_SOURCE_DIR}/src)
    target_compile_definitions(tc_frontend_performance_unit PRIVATE TC_FRONTEND_MEMORY_STATS=1)
    target_compile_options(tc_frontend_performance_unit PRIVATE
                           -Wall -Wextra -Werror -Wpedantic)
endif()

add_executable(tc_project_manifest_test unit/project_manifest_test.c)
target_link_libraries(tc_project_manifest_test PRIVATE tc_core)
target_include_directories(tc_project_manifest_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_project_manifest_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_module_path_test unit/module_path_test.c)
target_link_libraries(tc_module_path_test PRIVATE tc_core)
target_include_directories(tc_module_path_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_module_path_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_enum_test unit/enum_test.c)
target_link_libraries(tc_enum_test PRIVATE tc_core)
target_include_directories(tc_enum_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_enum_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_conditional_test unit/conditional_test.c)
target_link_libraries(tc_conditional_test PRIVATE tc_core)
target_include_directories(tc_conditional_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_conditional_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_project_init_fault_test project/init_fault_driver.c)
target_link_libraries(tc_project_init_fault_test PRIVATE tc_core)
target_include_directories(tc_project_init_fault_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_project_init_fault_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_path_test unit/path_test.c)
target_link_libraries(tc_path_test PRIVATE tc_core)
target_include_directories(tc_path_test PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_definitions(tc_path_test PRIVATE
    TC_TEST_SOURCE_DIR="${CMAKE_CURRENT_SOURCE_DIR}")
target_compile_options(tc_path_test PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_executable(tc_dump_codes unit/dump_codes.c)
target_link_libraries(tc_dump_codes PRIVATE tc_core)
target_include_directories(tc_dump_codes PRIVATE ${PROJECT_SOURCE_DIR}/src)
target_compile_options(tc_dump_codes PRIVATE -Wall -Wextra -Werror -Wpedantic)

add_test(NAME contract.unit COMMAND tc_contract_test)
add_test(NAME frontend.unit COMMAND tc_frontend_test)
add_test(NAME frontend.module_path COMMAND tc_module_path_test)
add_test(NAME frontend.enum COMMAND tc_enum_test frontend)
add_test(NAME ct.enum COMMAND tc_enum_test ct)
add_test(NAME ir.enum COMMAND tc_enum_test ir)
add_test(NAME frontend.conditional COMMAND tc_conditional_test)
add_test(NAME frontend.memory_unit COMMAND tc_frontend_memory_unit)
add_test(NAME sem.unit COMMAND tc_sem_test)
add_test(NAME ct.unit COMMAND tc_ct_test)
add_test(NAME ir.unit COMMAND tc_ir_test)
add_test(NAME linemap.unit COMMAND tc_linemap_test)
add_test(NAME runtime.unit COMMAND tc_runtime_test)
add_test(NAME runtime.allocator COMMAND tc_rt_alloc_test)
add_test(NAME vm.unit COMMAND tc_vm_test)
add_test(NAME gdb_journal.unit COMMAND tc_gdb_journal_test)
add_test(NAME gdb_rsp.unit COMMAND tc_gdb_rsp_test)
add_test(NAME vm.gdb.protocol
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/vm_gdb_protocol_test.py
                 $<TARGET_FILE:tc-vm>)
add_test(NAME vm.gdb.semantics
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/vm_gdb_semantics_test.py
                 $<TARGET_FILE:tc-vm>)
set_tests_properties(gdb_journal.unit gdb_rsp.unit vm.gdb.protocol vm.gdb.semantics
                    PROPERTIES TIMEOUT 180)
add_test(NAME aot.unit COMMAND tc_aot_test)
add_test(NAME backend.opt_facts COMMAND tc_backend_efficiency_test opt_facts)
add_test(NAME backend.frame_analysis COMMAND tc_backend_efficiency_test frame_analysis)
add_test(NAME backend.report COMMAND tc_backend_efficiency_test report)
add_test(NAME oom.unit COMMAND tc_oom_test)
add_test(NAME adversarial.semantics_oracle
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/semantics_oracle.py
                 $<TARGET_FILE:tc-vm>)
add_test(NAME adversarial.diagnostics
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/diagnostic_adversary.py
                 $<TARGET_FILE:tc-vm>)
add_test(NAME adversarial.pointer_state
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/pointer_state_adversary.py
                 $<TARGET_FILE:tc-vm>)
add_test(NAME adversarial.frontend_local_index
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/frontend_local_index_adversary.py
                 --tc-vm $<TARGET_FILE:tc-vm>)
set_tests_properties(adversarial.frontend_local_index PROPERTIES TIMEOUT 180)
add_test(NAME adversarial.frontend_member_index
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/frontend_member_index_adversary.py
                 --tc-vm $<TARGET_FILE:tc-vm>)
set_tests_properties(adversarial.frontend_member_index PROPERTIES TIMEOUT 180)
add_test(NAME adversarial.frontend_source_file
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/frontend_source_file_adversary.py
                 --tc-aot $<TARGET_FILE:tc-aot>)
set_tests_properties(adversarial.frontend_source_file PROPERTIES TIMEOUT 180)
add_test(NAME adversarial.filesystem
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/filesystem_adversary.py
                 $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)
add_test(NAME adversarial.module_path
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/module_path_adversary.py
                 --check --jobs ${TC_TEST_JOBS}
                  --tc-vm $<TARGET_FILE:tc-vm>
                  --tc $<TARGET_FILE:tc>
                  --aot $<TARGET_FILE:tc-aot>
                 --output-dir ${PROJECT_SOURCE_DIR}/.tmp/g17a-mutations)
set_tests_properties(adversarial.module_path PROPERTIES
                     LABELS "adversarial;toolchain;slow" TIMEOUT 900)
add_test(NAME adversarial.enum
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/enum_adversary.py
                 --check --jobs ${TC_TEST_JOBS}
                 --tc-vm $<TARGET_FILE:tc-vm>
                 --tc-aot $<TARGET_FILE:tc-aot>
                 --output-dir ${PROJECT_SOURCE_DIR}/.tmp/g17b-mutations)
set_tests_properties(adversarial.enum PROPERTIES
                      LABELS "adversarial;toolchain;aot;slow" TIMEOUT 900)
add_test(NAME adversarial.conditional
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/conditional_adversary.py
                 --check --jobs ${TC_TEST_JOBS}
                 --tc-vm $<TARGET_FILE:tc-vm>
                 --tc-aot $<TARGET_FILE:tc-aot>
                 --output-dir ${PROJECT_SOURCE_DIR}/.tmp/g17c-mutations)
set_tests_properties(adversarial.conditional PROPERTIES
                      LABELS "adversarial;toolchain;aot;slow" TIMEOUT 900)
add_test(NAME adversarial.security_hardening
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/security_hardening.py
                 $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot> $<TARGET_FILE:tc>)
add_test(NAME adversarial.release_workflow
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/release_workflow_adversary.py)
add_test(NAME adversarial.runtime_size
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/runtime_size_adversary.py)
add_test(NAME adversarial.backend_efficiency_m0a
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/backend_efficiency_m0a_adversary.py)
add_test(NAME adversarial.backend_efficiency_m0b
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/backend_efficiency_m0b_adversary.py)
add_test(NAME adversarial.backend_efficiency_m1
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/backend_efficiency_m1_adversary.py)
add_test(NAME adversarial.backend_efficiency_m3
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/backend_efficiency_m3_adversary.py)
add_test(NAME adversarial.backend_efficiency_m2
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/backend_efficiency_m2_adversary.py
                 --check
                 --tc-aot $<TARGET_FILE:tc-aot>
                 --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                 --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                 --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                 --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-m2-adversary)
set_tests_properties(adversarial.backend_efficiency_m2 PROPERTIES
                     TIMEOUT 600)
add_test(NAME adversarial.backend_efficiency_m4
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/backend_efficiency_m4_adversary.py
                 --check
                 --tc-aot $<TARGET_FILE:tc-aot>
                 --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-m4-adversary)
set_tests_properties(adversarial.backend_efficiency_m4 PROPERTIES
                     TIMEOUT 300)
set(TC_MUTATION_SHARDS 4)
set(TC_MUTATION_SHARD_DIR ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-mutations)
foreach(tc_mutation_index RANGE 0 3)
    add_test(NAME adversarial.mutation.${tc_mutation_index}
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/mutation_test.py
                     --jobs 1
                     --shard-index ${tc_mutation_index}
                     --shard-count ${TC_MUTATION_SHARDS}
                     --jsonl ${TC_MUTATION_SHARD_DIR}/shard-${tc_mutation_index}.jsonl)
    set_tests_properties(adversarial.mutation.${tc_mutation_index} PROPERTIES
                         TIMEOUT 1800
                         FIXTURES_SETUP adversarial-mutation-shard-${tc_mutation_index})
endforeach()
add_test(NAME adversarial.mutation
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/mutation_test.py
                 --aggregate
                 --shard-count ${TC_MUTATION_SHARDS}
                 --shard-dir ${TC_MUTATION_SHARD_DIR}
                 --jsonl ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-mutations.jsonl)
set_tests_properties(adversarial.mutation PROPERTIES
                     TIMEOUT 120
                     FIXTURES_REQUIRED "adversarial-mutation-shard-0;adversarial-mutation-shard-1;adversarial-mutation-shard-2;adversarial-mutation-shard-3")
add_test(NAME adversarial.mutation_sharding
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/mutation_test.py
                 --selftest)
set_tests_properties(adversarial.mutation_sharding PROPERTIES TIMEOUT 120)
add_test(NAME adversarial.test_speedup
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/test_speedup_adversary.py
                 ${CMAKE_BINARY_DIR})
set_tests_properties(adversarial.test_speedup PROPERTIES TIMEOUT 180)
set_tests_properties(adversarial.semantics_oracle adversarial.diagnostics
                     adversarial.pointer_state adversarial.filesystem
                     adversarial.release_workflow adversarial.runtime_size
                     PROPERTIES TIMEOUT 180)
set_tests_properties(adversarial.security_hardening PROPERTIES TIMEOUT 300)
add_test(NAME project.manifest
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/project/manifest_test.py --check
                 $<TARGET_FILE:tc_project_manifest_test>)
add_test(NAME project.init
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/project/tc_cli_test.py
                 $<TARGET_FILE:tc>)
add_test(NAME project.test_runner
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/project/test_runner_test.py --check
                 $<TARGET_FILE:tc>)
add_test(NAME project.paths_unit COMMAND tc_path_test)
add_test(NAME project.paths
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/project/path_test.py --check
                 $<TARGET_FILE:tc-vm>)
add_test(NAME project.module_path
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/project/module_path_test.py --check
                 $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot> $<TARGET_FILE:tc>)
set_tests_properties(project.module_path PROPERTIES LABELS "project;toolchain;fast" TIMEOUT 180)
add_test(NAME project.conditional
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/project/conditional_test.py --check
                 $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot> $<TARGET_FILE:tc>)
set_tests_properties(project.conditional PROPERTIES LABELS "project;toolchain;fast" TIMEOUT 180)
add_test(NAME project.init_fault
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/project/init_fault_test.py
                 $<TARGET_FILE:tc_project_init_fault_test>)
add_test(NAME release.audit_selftest
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/s10_release_audit.py
                 --selftest)
add_test(NAME toolchain.release_catalog
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/release_catalog.py
                 --selftest)
set_tests_properties(toolchain.release_catalog PROPERTIES
                     LABELS "toolchain;fast" TIMEOUT 120)
add_test(NAME toolchain.release_evidence
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/release_evidence.py
                 selftest)
set_tests_properties(toolchain.release_evidence PROPERTIES
                     LABELS "toolchain;fast" TIMEOUT 120)
add_test(NAME toolchain.g17_contract
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/g17_contract.py
                 --selftest)
set_tests_properties(toolchain.g17_contract PROPERTIES
                     LABELS "toolchain;fast" TIMEOUT 120)
add_test(NAME toolchain.conditional_oracle
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/conditional_oracle.py)
set_tests_properties(toolchain.conditional_oracle PROPERTIES
                     LABELS "toolchain;fast" TIMEOUT 120)
add_test(NAME toolchain.g11_evidence
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/g11_evidence.py
                 --selftest)
add_test(NAME toolchain.frontend_memory_contract
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_contract.py
                 --selftest)
add_test(NAME toolchain.frontend_performance_contract
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_performance_contract.py
                 --selftest)
add_test(NAME toolchain.frontend_performance_evidence
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_performance_evidence.py
                 selftest)
add_test(NAME toolchain.frontend_performance_fixtures
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_performance_boundary_check.py
                 --tc-vm $<TARGET_FILE:tc-vm>
                 --tc-aot $<TARGET_FILE:tc-aot>
                 --unit $<TARGET_FILE:tc_frontend_performance_policy_unit>
                 --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend_performance_boundary)
set_tests_properties(toolchain.frontend_performance_fixtures PROPERTIES
                     FIXTURES_SETUP frontend-performance-fixtures)
add_test(NAME toolchain.frontend_memory_evidence
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_evidence.py
                 --selftest)
add_test(NAME toolchain.frontend_memory_attestation
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_attestation.py
                 --selftest --repo owner/repo
                 --workflow .github/workflows/ci.yml
                 --ref refs/tags/v0.0.52 --commit 0000000000000000000000000000000000000000)
add_test(NAME toolchain.frontend_memory_fixtures
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_fixtures.py
                 --check --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend_memory)
set_tests_properties(toolchain.frontend_memory_fixtures PROPERTIES
                     FIXTURES_SETUP frontend-memory-fixtures)
add_test(NAME adversarial.frontend_memory
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/frontend_memory_adversary.py)
add_test(NAME adversarial.frontend_memory_lifecycle
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/frontend_memory_lifecycle_adversary.py
                 --vm $<TARGET_FILE:tc-vm> --aot $<TARGET_FILE:tc-aot>)
set_tests_properties(adversarial.frontend_memory_lifecycle PROPERTIES
                     LABELS "toolchain;fast" TIMEOUT 300)
add_test(NAME frontend.memory_preflight_fd
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_preflight_fd.py
                 --tc-aot $<TARGET_FILE:tc-aot>)
set_tests_properties(frontend.memory_preflight_fd PROPERTIES
                     LABELS "toolchain;fast" TIMEOUT 180)
if(TC_FRONTEND_MEMORY_STATS)
    add_test(NAME frontend.performance_unit COMMAND tc_frontend_performance_unit)
    set_tests_properties(frontend.performance_unit PROPERTIES
                         LABELS "unit;toolchain;fast" TIMEOUT 120)
    add_test(NAME frontend.performance_scale
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_performance_reports.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --phase B2 --report-kind deterministic_core
                     --check-thresholds
                     --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-performance-scale
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-performance-scale-work)
    set_tests_properties(frontend.performance_scale PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 1800
                         FIXTURES_REQUIRED frontend-performance-fixtures)
    add_test(NAME frontend.performance_source_files
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_performance_reports.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --phase B3 --fixture FP-IMPORT-256
                     --profile aarch64-linux-user
                     --report-kind deterministic_core --check-thresholds
                     --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-performance-source-files
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-performance-source-files-work)
    set_tests_properties(frontend.performance_source_files PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 300
                         RESOURCE_LOCKS tc-heavy
                         FIXTURES_REQUIRED frontend-performance-fixtures)
    add_test(NAME frontend.performance_time
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_performance_time.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --time-build-dir ${TC_FRONTEND_PERFORMANCE_TIME_BUILD}
                     --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-performance-time
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-performance-time-work
                     --jobs ${TC_TEST_JOBS} --phase B2)
    set_tests_properties(frontend.performance_time PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 1800
                         FIXTURES_REQUIRED frontend-performance-fixtures)
    add_test(NAME frontend.performance_final
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_performance_final.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --time-build-dir ${TC_FRONTEND_PERFORMANCE_TIME_BUILD}
                     --output-dir ${PROJECT_SOURCE_DIR}/.tmp/g16c-reports/Bfc
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/g16c-reports/Bfc-work
                     --jobs ${TC_TEST_JOBS})
    set_tests_properties(frontend.performance_final PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 1800
                         FIXTURES_REQUIRED frontend-performance-fixtures)
    add_test(NAME frontend.performance_reproducible
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_performance_reports.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --phase B2 --report-kind deterministic_core
                     --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-performance-reproducible
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-performance-reproducible-work)
    set_tests_properties(frontend.performance_reproducible PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 1800
                         FIXTURES_REQUIRED frontend-performance-fixtures)
    add_test(NAME adversarial.frontend_performance
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/frontend_performance_adversary.py
                     --build-dir ${CMAKE_BINARY_DIR})
    set_tests_properties(adversarial.frontend_performance PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 600
                         FIXTURES_REQUIRED frontend-performance-fixtures)
    set(TC_FRONTEND_MEMORY_REPORTS
        "Bfa:FM-00:deterministic_core"
        "Bfa:FM-00:observational_full"
        "Bfa:FM-SMALL:deterministic_core"
        "Bfa:FM-SMALL:observational_full"
        "Bfa:FM-14:deterministic_core"
        "Bfa:FM-14:observational_full"
        "Bfa:FM-15:deterministic_core"
        "Bfa:FM-15:observational_full"
        "Bfb:FM-14:deterministic_core"
        "Bfb:FM-14:observational_full"
        "Bfb:FM-15:deterministic_core"
        "Bfb:FM-15:observational_full")
    set(TC_FRONTEND_MEMORY_BASELINE_DIR
        ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-gate)
    set(TC_FRONTEND_MEMORY_BASELINE_FIXTURES "")
    foreach(tc_memory_report IN LISTS TC_FRONTEND_MEMORY_REPORTS)
        string(REPLACE ":" "." tc_memory_report_name "${tc_memory_report}")
        add_test(NAME frontend.memory_baseline.${tc_memory_report_name}
                 COMMAND ${Python3_EXECUTABLE}
                         ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_gate_reports.py
                         --build-dir ${CMAKE_BINARY_DIR}
                         --output-dir ${TC_FRONTEND_MEMORY_BASELINE_DIR}
                         --repeat 2
                         --report ${tc_memory_report})
        set_tests_properties(frontend.memory_baseline.${tc_memory_report_name}
                             PROPERTIES
                             TIMEOUT 600
                             FIXTURES_REQUIRED frontend-memory-fixtures
                             FIXTURES_SETUP frontend-memory-baseline-${tc_memory_report_name})
        if(tc_memory_report MATCHES "observational_full$")
            set_tests_properties(frontend.memory_baseline.${tc_memory_report_name}
                                 PROPERTIES RUN_SERIAL TRUE)
        endif()
        list(APPEND TC_FRONTEND_MEMORY_BASELINE_FIXTURES
             frontend-memory-baseline-${tc_memory_report_name})
    endforeach()
    add_test(NAME frontend.memory_baseline
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_gate_reports.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --output-dir ${TC_FRONTEND_MEMORY_BASELINE_DIR}
                     --repeat 2
                     --aggregate)
    set_tests_properties(frontend.memory_baseline PROPERTIES
                         TIMEOUT 300
                         FIXTURES_REQUIRED "${TC_FRONTEND_MEMORY_BASELINE_FIXTURES}")
    add_test(NAME toolchain.frontend_memory_gate_reports
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_gate_reports.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --output-dir ${TC_FRONTEND_MEMORY_BASELINE_DIR}
                     --selftest)
    set_tests_properties(toolchain.frontend_memory_gate_reports PROPERTIES TIMEOUT 120)
    add_test(NAME frontend.memory_time
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_gate_reports.py
                     --build-dir ${CMAKE_BINARY_DIR}
                      --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-time
                     --time-only --time-repeat 5)
    set_tests_properties(frontend.memory_time PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 600 RUN_SERIAL TRUE
                         FIXTURES_REQUIRED frontend-memory-fixtures)
    add_test(NAME frontend.memory_reproducible
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_reproducible.py
                       --build-dir ${CMAKE_BINARY_DIR}
                      --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-reproducible
                     --jobs ${TC_TEST_JOBS})
    set_tests_properties(frontend.memory_reproducible PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 1200
                         FIXTURES_REQUIRED frontend-memory-fixtures)
    add_test(NAME frontend.memory_stress
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_stress.py
                      --build-dir ${CMAKE_BINARY_DIR}
                      --output-dir ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-stress
                      --repeat 2 --verify-repeat --jobs ${TC_TEST_JOBS})
    set_tests_properties(frontend.memory_stress PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 900
                         FIXTURES_REQUIRED frontend-memory-fixtures)
    add_test(NAME frontend.memory_di
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_di.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --require-m2
                      --fuzz-count 64
                      --output ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-di.json)
    set_tests_properties(frontend.memory_di PROPERTIES
                         LABELS "unit;toolchain;fast" TIMEOUT 300
                         FIXTURES_REQUIRED frontend-memory-fixtures)
    add_test(NAME frontend.memory_di_w32
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_di.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --profile arm32-baremetal
                     --require-m2
                     --fuzz-count 64
                     --output ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-di-w32.json)
    set_tests_properties(frontend.memory_di_w32 PROPERTIES
                         LABELS "unit;toolchain;fast" TIMEOUT 300
                         FIXTURES_REQUIRED frontend-memory-fixtures)
    add_test(NAME frontend.memory_lifecycle
             COMMAND tc_frontend_memory_lifecycle)
    set_tests_properties(frontend.memory_lifecycle PROPERTIES
                         LABELS "unit;toolchain;fast" TIMEOUT 120)
    add_test(NAME frontend.memory_preflight
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_preflight.py
                     --build-dir ${CMAKE_BINARY_DIR}
                      --fixture FM-00
                      --output ${PROJECT_SOURCE_DIR}/.tmp/frontend-memory-preflight.json
                      --jobs ${TC_TEST_JOBS})
    set_tests_properties(frontend.memory_preflight PROPERTIES
                         LABELS "toolchain;slow" TIMEOUT 600
                         FIXTURES_REQUIRED frontend-memory-fixtures)
    add_test(NAME frontend.memory_stats_isolation
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/frontend_memory_stats_isolation.py
                     --build-dir ${CMAKE_BINARY_DIR}
                     --fixture FM-00)
    set_tests_properties(frontend.memory_stats_isolation PROPERTIES
                         LABELS "unit;toolchain;fast" TIMEOUT 180
                         FIXTURES_REQUIRED frontend-memory-fixtures)
endif()
add_test(NAME adversarial.frontend_performance_mutations
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/frontend_performance_mutations.py
                 --jobs ${TC_TEST_JOBS}
                 --output-dir ${PROJECT_SOURCE_DIR}/.tmp/g16c-mutations)
set_tests_properties(adversarial.frontend_performance_mutations PROPERTIES
                     LABELS "toolchain;slow" TIMEOUT 1800)
set_tests_properties(toolchain.frontend_memory_contract
                     toolchain.frontend_memory_fixtures
                     toolchain.frontend_memory_attestation
                     adversarial.frontend_memory
                     toolchain.frontend_performance_contract
                     toolchain.frontend_performance_fixtures
                     toolchain.frontend_performance_evidence
                     PROPERTIES LABELS "toolchain;fast" TIMEOUT 180)
add_test(NAME toolchain.runtime_size_fixtures
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/runtime_size_baseline.py
                 --check-fixtures
                 --fixtures ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/runtime_size)
add_test(NAME toolchain.backend_efficiency_manifest
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_manifest.py
                 --selftest)
add_test(NAME toolchain.backend_efficiency_report
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_report.py
                 --selftest)
add_test(NAME toolchain.inline_asm_fd
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_gate.py
                 --selftest)
add_test(NAME adversarial.inline_asm_gate
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/inline_asm_gate_adversary.py)
add_test(NAME adversarial.inline_asm_m0b
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/inline_asm_m0b_adversary.py
                 --tc-aot $<TARGET_FILE:tc-aot>
                 --build-dir ${CMAKE_BINARY_DIR})
add_test(NAME toolchain.arena_prototype
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/tools/arena_capacity_check.py
                 --cc ${CMAKE_C_COMPILER}
                 --core $<TARGET_FILE:tc_core>
                 --source-root ${PROJECT_SOURCE_DIR}
                 --probe ${CMAKE_CURRENT_SOURCE_DIR}/tools/arena_capacity_probe.c
                 --work-dir ${PROJECT_SOURCE_DIR}/.tmp/arena-prototype
                 --output ${CMAKE_BINARY_DIR}/arena-prototype.json)
set_tests_properties(toolchain.runtime_size_fixtures toolchain.arena_prototype
                     PROPERTIES TIMEOUT 120)
set_tests_properties(toolchain.arena_prototype PROPERTIES
                     ENVIRONMENT "TC_ARENA_CFLAGS=${CMAKE_C_FLAGS};TC_ARENA_LDFLAGS=${CMAKE_EXE_LINKER_FLAGS}")
add_test(NAME contract.dump_codes COMMAND tc_dump_codes)
add_test(NAME conformance.s2s3_cases
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/static/s2s3_cases.py --check)
add_test(NAME conformance.s1_cases
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/static/s1_cases.py --check)

add_test(NAME conformance.s4_cases
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/static/s4_cases.py --check)

add_test(NAME conformance.s5_cases
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/static/s5_cases.py --check)

add_test(NAME conformance.s6_cases
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/runtime/s6_cases.py --check)

add_test(NAME conformance.s6_static_cases
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/static/s6_static_cases.py
                 --check)
add_test(NAME conformance.module_path
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/module_path_cases.py
                 --check $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)
set_tests_properties(conformance.module_path PROPERTIES LABELS "conformance;toolchain;fast" TIMEOUT 180)
add_test(NAME vm.enum
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/enum_cases.py
                 --suite vm --check $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)
set_tests_properties(vm.enum PROPERTIES LABELS "conformance;toolchain;fast" TIMEOUT 180)
add_test(NAME conformance.enum
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/enum_cases.py
                 --suite conformance --check $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)
set_tests_properties(conformance.enum PROPERTIES LABELS "conformance;toolchain;slow" TIMEOUT 900)
add_test(NAME conformance.conditional
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/conditional_cases.py
                 --check $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)
set_tests_properties(conformance.conditional PROPERTIES LABELS "conformance;toolchain;slow" TIMEOUT 900)

add_test(
    NAME docs.cleanup
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/tools/docs_cleanup_check.py
            ${PROJECT_BINARY_DIR})
add_test(
    NAME toolchain.implementation_evidence
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/tools/implementation_evidence_check.py
            --selftest)
add_test(
    NAME toolchain.source_size
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/tools/source_size_check.py
            --selftest)
set_tests_properties(toolchain.source_size PROPERTIES
    LABELS "toolchain;fast" TIMEOUT 120)

add_test(
    NAME cli.contract
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/cli_contract_test.py
            $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot> $<TARGET_FILE:tc>)
add_test(
    NAME t1.observe
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/t1_observe_test.py
            $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)
add_test(
    NAME t4.diag
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/t4_diag_test.py
            $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)
add_test(
    NAME toolchain.diag_json
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/t4_diag_test.py
            $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)
add_test(
    NAME toolchain.presets
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/presets_test.py
            ${PROJECT_BINARY_DIR})
add_test(
    NAME toolchain.acceptance
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/acceptance_test.py
            ${PROJECT_BINARY_DIR})
add_test(
    NAME toolchain.reduce
    COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tools/reduce_test.py
            ${PROJECT_BINARY_DIR}/src/driver/tc-reduce
            $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>)

# --- traceability / golden / harness checks ----------------------------------

set(TC_TRACE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/traceability)
set(TC_GOLDEN_DIR ${CMAKE_CURRENT_SOURCE_DIR}/golden)

add_test(NAME trace.gen_codes
         COMMAND ${Python3_EXECUTABLE} ${TC_TRACE_DIR}/gen_codes.py --check)
add_test(NAME trace.gen_c_table
         COMMAND ${Python3_EXECUTABLE} ${TC_TRACE_DIR}/gen_c_table.py --check)
add_test(NAME trace.codes
         COMMAND ${Python3_EXECUTABLE} ${TC_TRACE_DIR}/check_codes.py
                 --c-table-dump $<TARGET_FILE:tc_dump_codes>)
add_test(NAME trace.coverage
         COMMAND ${Python3_EXECUTABLE} ${TC_TRACE_DIR}/coverage.py --check)
add_test(NAME trace.case_ids
         COMMAND ${Python3_EXECUTABLE} ${TC_TRACE_DIR}/check_case_ids.py)
add_test(NAME trace.golden
         COMMAND ${Python3_EXECUTABLE} ${TC_GOLDEN_DIR}/validate.py)

set_tests_properties(
    trace.gen_codes trace.gen_c_table trace.codes trace.coverage trace.case_ids
    trace.golden
    PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

add_test(NAME harness.selftest
         COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/harness/selftest.py)
add_test(NAME harness.selftest_stress
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/harness/selftest_stress.py
                 --repeat 4 --jobs ${TC_TEST_JOBS})
add_test(NAME adversarial.harness_timeout
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/harness_timeout_adversary.py)
add_test(NAME adversarial.acceptance
         COMMAND ${Python3_EXECUTABLE}
                 ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/acceptance_adversary.py)
add_test(NAME trace.harness_codes
         COMMAND ${Python3_EXECUTABLE} ${TC_TRACE_DIR}/check_harness_codes.py)
set_tests_properties(harness.selftest_stress PROPERTIES TIMEOUT 240)
set_tests_properties(harness.selftest trace.harness_codes conformance.s1_cases
                     conformance.s2s3_cases conformance.s4_cases
                     conformance.s5_cases conformance.s6_cases
                     conformance.s6_static_cases
                     PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

add_test(NAME golden.selftest
         COMMAND ${Python3_EXECUTABLE} ${TC_GOLDEN_DIR}/selftest.py)
add_test(NAME golden.run
         COMMAND ${Python3_EXECUTABLE} ${TC_GOLDEN_DIR}/run.py
                 $<TARGET_FILE:tc-vm>)
set_tests_properties(golden.selftest golden.run PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

# --- S7 AArch64 backend, ABI, toolchain and differential --------------------
#
# These tests need an AArch64 ELF toolchain and qemu.  qemu-user is not
# available on every host (design §11 allows qemu-system as the fallback).  A
# gate build must not silently omit them: configure fails unless the tools are
# present, or the user explicitly disables the suite with
# -DTC_ENABLE_AOT_TESTS=OFF.

find_program(TC_LLD NAMES ld.lld HINTS /opt/homebrew/opt/llvm/bin
             /usr/local/opt/llvm/bin /opt/homebrew/bin)
find_program(TC_LLVM_DWARFDUMP NAMES llvm-dwarfdump
             HINTS /opt/homebrew/opt/llvm/bin /usr/local/opt/llvm/bin)
find_program(TC_LLVM_NM NAMES llvm-nm
             HINTS /opt/homebrew/opt/llvm/bin /usr/local/opt/llvm/bin)
find_program(TC_GDB NAMES gdb-multiarch gdb)
option(TC_ENABLE_AOT_TESTS "Register S7 AArch64/qemu conformance tests" ON)
if(TC_ENABLE_AOT_TESTS AND
   (NOT TC_QEMU_SYSTEM_AARCH64 OR NOT TC_QEMU_SYSTEM_ARM OR
    NOT TC_QEMU_SYSTEM_RISCV32 OR NOT TC_LLD OR NOT TC_LLVM_DWARFDUMP OR
    NOT TC_LLVM_NM OR NOT TC_GDB))
    message(FATAL_ERROR
        "S7/S9/S10 and T2/T3 AOT tests need qemu-system-aarch64, "
        "qemu-system-arm, qemu-system-riscv32, ld.lld, llvm-dwarfdump, "
        "llvm-nm and gdb; install them or configure with -DTC_ENABLE_AOT_TESTS=OFF")
endif()

set(TC_TOOLCHAIN_MANIFEST "${CMAKE_BINARY_DIR}/tc-toolchain.json")
set(TC_TOOLCHAIN_ENTRIES)
if(TC_TARGET_CLANG)
    list(APPEND TC_TOOLCHAIN_ENTRIES "clang=${TC_TARGET_CLANG}")
endif()
if(TC_LLVM_ARCHIVER)
    list(APPEND TC_TOOLCHAIN_ENTRIES "llvm-ar=${TC_LLVM_ARCHIVER}")
endif()
if(TC_LLVM_NM)
    list(APPEND TC_TOOLCHAIN_ENTRIES "llvm-nm=${TC_LLVM_NM}")
endif()
if(TC_LLD)
    list(APPEND TC_TOOLCHAIN_ENTRIES "ld.lld=${TC_LLD}")
endif()
if(TC_LLVM_DWARFDUMP)
    list(APPEND TC_TOOLCHAIN_ENTRIES "llvm-dwarfdump=${TC_LLVM_DWARFDUMP}")
endif()
if(TC_QEMU_SYSTEM_AARCH64)
    list(APPEND TC_TOOLCHAIN_ENTRIES
         "qemu-system-aarch64=${TC_QEMU_SYSTEM_AARCH64}")
endif()
if(TC_QEMU_SYSTEM_ARM)
    list(APPEND TC_TOOLCHAIN_ENTRIES
         "qemu-system-arm=${TC_QEMU_SYSTEM_ARM}")
endif()
if(TC_QEMU_SYSTEM_RISCV32)
    list(APPEND TC_TOOLCHAIN_ENTRIES
         "qemu-system-riscv32=${TC_QEMU_SYSTEM_RISCV32}")
endif()
if(TC_GDB)
    list(APPEND TC_TOOLCHAIN_ENTRIES "gdb=${TC_GDB}")
endif()
execute_process(
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/tools/write_toolchain_manifest.py
            --output ${TC_TOOLCHAIN_MANIFEST} --print-path
            ${TC_TOOLCHAIN_ENTRIES}
    RESULT_VARIABLE TC_TOOLCHAIN_RESULT
    OUTPUT_VARIABLE TC_TEST_PATH
    ERROR_VARIABLE TC_TOOLCHAIN_ERROR
    OUTPUT_STRIP_TRAILING_WHITESPACE)
if(NOT TC_TOOLCHAIN_RESULT EQUAL 0)
    message(FATAL_ERROR
        "cannot write test toolchain manifest: ${TC_TOOLCHAIN_ERROR}")
endif()
if(TC_TEST_PATH STREQUAL "")
    set(TC_TEST_PATH "$ENV{PATH}")
else()
    string(APPEND TC_TEST_PATH ":$ENV{PATH}")
endif()

if(TC_ENABLE_AOT_TESTS)
    add_test(NAME toolchain.inline_asm_m0a
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_probe.py
                     --check
                     --clang ${TC_TARGET_CLANG}
                     --lld ${TC_LLD}
                     --llvm-ar ${TC_LLVM_ARCHIVER}
                     --llvm-nm ${TC_LLVM_NM}
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-m0a
                     --output ${CMAKE_BINARY_DIR}/inline-asm-m0a.json
                     --timeout 120)
    set_tests_properties(toolchain.inline_asm_m0a PROPERTIES TIMEOUT 600)
    set_tests_properties(toolchain.inline_asm_m0a PROPERTIES
                         FIXTURES_SETUP inline-asm-m0a)
    add_test(NAME toolchain.inline_asm_b0
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_b0.py
                     --check --selftest
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --clang ${TC_TARGET_CLANG}
                     --lld ${TC_LLD}
                     --llvm-ar ${TC_LLVM_ARCHIVER}
                     --llvm-nm ${TC_LLVM_NM}
                     --m0a-report ${CMAKE_BINARY_DIR}/inline-asm-m0a.json
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-b0
                     --output ${CMAKE_BINARY_DIR}/inline-asm-b0.json
                     --timeout 120)
    set_tests_properties(toolchain.inline_asm_b0 PROPERTIES
                         TIMEOUT 600
                         FIXTURES_REQUIRED inline-asm-m0a)
    add_test(NAME frontend.inline_asm
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_frontend.py
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --tc-vm $<TARGET_FILE:tc-vm>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-frontend)
    set_tests_properties(frontend.inline_asm PROPERTIES TIMEOUT 120)
    add_test(NAME ir.asm_intrinsics
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_ir.py
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-ir)
    set_tests_properties(ir.asm_intrinsics PROPERTIES TIMEOUT 120)
    add_test(NAME backend.inline_asm_shape
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_backend.py
                     --mode shape --tc-aot $<TARGET_FILE:tc-aot>
                     --tc-aot-allowlist $<TARGET_FILE:tc_asm_allowlist_test>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-backend/shape)
    set_tests_properties(backend.inline_asm_shape PROPERTIES TIMEOUT 300)
    add_test(NAME backend.asm_execution
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_backend.py
                     --mode execution --tc-aot $<TARGET_FILE:tc-aot>
                     --tc-aot-allowlist $<TARGET_FILE:tc_asm_allowlist_test>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-backend/execution)
    set_tests_properties(backend.asm_execution PROPERTIES TIMEOUT 600)
    add_test(NAME runtime.intrinsics
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/runtime_intrinsics.py
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --tc-vm $<TARGET_FILE:tc-vm>
                     --intrinsic-driver $<TARGET_FILE:tc_intrinsic_ir_driver>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/runtime-intrinsics
                     --jobs ${TC_TEST_JOBS})
    set_tests_properties(runtime.intrinsics PROPERTIES TIMEOUT 600)
    add_test(NAME conformance.s12_inline_asm
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_backend.py
                     --mode conformance --tc-aot $<TARGET_FILE:tc-aot>
                     --tc-aot-allowlist $<TARGET_FILE:tc_asm_allowlist_test>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-backend/conformance)
    set_tests_properties(conformance.s12_inline_asm PROPERTIES TIMEOUT 600)
    add_test(NAME determinism.s12
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_backend.py
                     --mode determinism --tc-aot $<TARGET_FILE:tc-aot>
                     --tc-aot-allowlist $<TARGET_FILE:tc_asm_allowlist_test>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-backend/determinism)
    set_tests_properties(determinism.s12 PROPERTIES TIMEOUT 300)
    add_test(NAME adversarial.inline_asm
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/inline_asm_backend.py
                     --mode adversarial --tc-aot $<TARGET_FILE:tc-aot>
                     --tc-aot-allowlist $<TARGET_FILE:tc_asm_allowlist_test>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/inline-asm-backend/adversarial)
    set_tests_properties(adversarial.inline_asm PROPERTIES TIMEOUT 300)
    add_test(NAME toolchain.debug_elf
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/debug_elf_test.py
                     $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>
                     ${TC_LLVM_DWARFDUMP} "${TC_GDB}")
    set_tests_properties(toolchain.debug_elf PROPERTIES TIMEOUT 120)
    add_test(NAME release.layout
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/release_layout_test.py
                     $<TARGET_FILE:tc-aot> $<TARGET_FILE:tc> $<TARGET_FILE:tc-vm>
                     ${TC_LLD})
    set_tests_properties(release.layout PROPERTIES TIMEOUT 180)
    add_test(NAME toolchain.performance_baseline
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/performance_baseline.py
                     --tc-vm $<TARGET_FILE:tc-vm>
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --output ${CMAKE_BINARY_DIR}/performance-baseline.json
                     --profile aarch64-baremetal
                     --iterations 10 100 --repeat 2
                     --qemu ${TC_QEMU_SYSTEM_AARCH64})
    set_tests_properties(toolchain.performance_baseline PROPERTIES TIMEOUT 180)
    add_test(NAME toolchain.backend_efficiency_fp
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_fp_probe.py
                     --check
                     --clang ${TC_TARGET_CLANG}
                     --lld ${TC_LLD}
                     --qemu ${TC_QEMU_SYSTEM_RISCV32}
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-fp
                     --output ${CMAKE_BINARY_DIR}/backend-efficiency-fp.json)
    set_tests_properties(toolchain.backend_efficiency_fp PROPERTIES TIMEOUT 180)
    add_test(NAME toolchain.backend_efficiency_fp_state
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_fp_state.py
                     --check
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --clang ${TC_TARGET_CLANG}
                     --lld ${TC_LLD}
                     --llvm-nm ${TC_LLVM_NM}
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --timeout 120
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-fp-state
                     --output ${CMAKE_BINARY_DIR}/backend-efficiency-fp-state.json)
    set_tests_properties(toolchain.backend_efficiency_fp_state PROPERTIES
                         TIMEOUT 600)
    add_test(NAME toolchain.backend_efficiency_perf
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_perf.py
                     --check
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --clang ${TC_TARGET_CLANG}
                     --llvm-ar ${TC_LLVM_ARCHIVER}
                     --lld ${TC_LLD}
                     --gdb "${TC_GDB}"
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --calibration ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/calibration.json
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-perf
                     --output ${CMAKE_BINARY_DIR}/backend-efficiency-perf.json
                     --jobs ${TC_TEST_JOBS}
                     --timeout 180)
    set_tests_properties(toolchain.backend_efficiency_perf PROPERTIES TIMEOUT 1800)
    add_test(NAME backend.execution
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_fixtures.py
                     --check
                     --tc-vm $<TARGET_FILE:tc-vm>
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --fixtures ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-fixtures)
    set_tests_properties(backend.execution PROPERTIES TIMEOUT 300)
    add_test(NAME backend.asm_shape
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_m1.py
                     --check
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-m1)
    set_tests_properties(backend.asm_shape PROPERTIES TIMEOUT 600)
    add_test(NAME backend.frame_abi
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_m2.py
                     --check
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-m2)
    set_tests_properties(backend.frame_abi PROPERTIES TIMEOUT 600)
    add_test(NAME backend.float_fuzz
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_m3.py
                     --check
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --seeds 8
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-m3)
    set_tests_properties(backend.float_fuzz PROPERTIES TIMEOUT 900)
    add_test(NAME backend.report_cli
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_m4.py
                     --check
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-m4)
    set_tests_properties(backend.report_cli PROPERTIES TIMEOUT 300)
    set(TC_BACKEND_PERF_PROFILES
        aarch64-linux-user aarch64-baremetal arm32-baremetal riscv32-baremetal)
    set(TC_BACKEND_PERF_DIR ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-bf)
    add_test(NAME backend.perf.environment
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_stage.py
                     --check
                     --stage Bf
                     --prepare-baseline
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --clang ${TC_TARGET_CLANG}
                     --llvm-ar ${TC_LLVM_ARCHIVER}
                     --lld ${TC_LLD}
                     --gdb "${TC_GDB}"
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --baseline ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/b0.json
                     --calibration ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/calibration.json
                     --work-dir ${TC_BACKEND_PERF_DIR}/environment-work
                     --output ${TC_BACKEND_PERF_DIR}/baseline.json
                     --cmake ${CMAKE_COMMAND}
                     --jobs 1
                     --timeout 180)
    set_tests_properties(backend.perf.environment PROPERTIES
                         TIMEOUT 1800
                         FIXTURES_SETUP backend-perf-environment)
    foreach(tc_perf_profile IN LISTS TC_BACKEND_PERF_PROFILES)
        add_test(NAME backend.perf.${tc_perf_profile}
                 COMMAND ${Python3_EXECUTABLE}
                         ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_stage.py
                         --check
                         --stage Bf
                         --profile ${tc_perf_profile}
                         --tc-aot $<TARGET_FILE:tc-aot>
                         --clang ${TC_TARGET_CLANG}
                         --llvm-ar ${TC_LLVM_ARCHIVER}
                         --lld ${TC_LLD}
                         --gdb "${TC_GDB}"
                         --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                         --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                         --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                         --baseline ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/b0.json
                         --calibration ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/calibration.json
                         --shared-baseline ${TC_BACKEND_PERF_DIR}/baseline.json
                         --work-dir ${TC_BACKEND_PERF_DIR}/work-${tc_perf_profile}
                         --output ${TC_BACKEND_PERF_DIR}/${tc_perf_profile}.json
                         --cmake ${CMAKE_COMMAND}
                         --jobs 1
                         --timeout 180)
        set_tests_properties(backend.perf.${tc_perf_profile} PROPERTIES
                             TIMEOUT 1800
                             FIXTURES_REQUIRED backend-perf-environment
                             FIXTURES_SETUP backend-perf-${tc_perf_profile})
    endforeach()
    add_test(NAME backend.perf
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_stage.py
                     --check
                     --stage Bf
                     --aggregate
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --clang ${TC_TARGET_CLANG}
                     --llvm-ar ${TC_LLVM_ARCHIVER}
                     --lld ${TC_LLD}
                     --gdb "${TC_GDB}"
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --baseline ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/b0.json
                     --calibration ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/calibration.json
                     --work-dir ${TC_BACKEND_PERF_DIR}
                     --partial-dir ${TC_BACKEND_PERF_DIR}
                     --output ${CMAKE_BINARY_DIR}/backend-efficiency-bf.json
                     --cmake ${CMAKE_COMMAND}
                     --jobs 1
                     --timeout 180)
    set_tests_properties(backend.perf PROPERTIES
                         TIMEOUT 120
                         FIXTURES_REQUIRED "backend-perf-aarch64-linux-user;backend-perf-aarch64-baremetal;backend-perf-arm32-baremetal;backend-perf-riscv32-baremetal")
    add_test(NAME toolchain.backend_efficiency_stage
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/backend_efficiency_stage.py
                     --check --stage Bf
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --clang ${TC_TARGET_CLANG}
                     --llvm-ar ${TC_LLVM_ARCHIVER}
                     --lld ${TC_LLD}
                     --gdb "${TC_GDB}"
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --baseline ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/b0.json
                     --calibration ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/backend_efficiency/perf_workloads/calibration.json
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/backend-efficiency-stage-selftest
                     --output ${CMAKE_BINARY_DIR}/backend-efficiency-stage-selftest.json
                     --selftest)
    set_tests_properties(toolchain.backend_efficiency_stage PROPERTIES TIMEOUT 120)
    add_test(NAME toolchain.size_baseline
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/performance_baseline.py
                     --tc-vm $<TARGET_FILE:tc-vm>
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --fixtures ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/runtime_size
                     --output ${CMAKE_BINARY_DIR}/runtime-size-final.json
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/runtime-size-baseline
                     --repeat 2
                     --kind final
                     --compare-b1 ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/runtime_size/b1.json
                     --jobs ${TC_TEST_JOBS}
                     --llvm-nm ${TC_LLVM_NM})
    set_tests_properties(toolchain.size_baseline PROPERTIES
                         TIMEOUT 600)
    add_test(NAME toolchain.runtime_layout
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/runtime_layout_test.py
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --clang ${TC_TARGET_CLANG}
                     --llvm-ar ${TC_LLVM_ARCHIVER}
                     --llvm-nm ${TC_LLVM_NM}
                     --ld ${TC_LLD}
                     --fixtures ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/runtime_size
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/runtime-layout
                     --jobs ${TC_TEST_JOBS})
    set_tests_properties(toolchain.runtime_layout PROPERTIES TIMEOUT 180)
    add_test(NAME conformance.s11_artifact
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s11_artifact_cases.py
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --fixtures ${CMAKE_CURRENT_SOURCE_DIR}/fixtures/runtime_size
                     --output ${CMAKE_BINARY_DIR}/s11-artifact.json
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/s11-artifact
                     --jobs ${TC_TEST_JOBS})
    set_tests_properties(conformance.s11_artifact PROPERTIES TIMEOUT 600)
    add_test(NAME conformance.s11_runtime_alloc
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s11_runtime_alloc.py
                     --tc-aot $<TARGET_FILE:tc-aot>
                     --qemu-aarch64 ${TC_QEMU_SYSTEM_AARCH64}
                     --qemu-arm ${TC_QEMU_SYSTEM_ARM}
                     --qemu-riscv ${TC_QEMU_SYSTEM_RISCV32}
                     --output ${CMAKE_BINARY_DIR}/s11-runtime-alloc.json
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/s11-runtime-alloc
                     --jobs ${TC_TEST_JOBS})
    set_tests_properties(conformance.s11_runtime_alloc PROPERTIES TIMEOUT 600)
    add_test(NAME determinism.s11
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s11_determinism.py
                     --check --tc-aot $<TARGET_FILE:tc-aot>
                     --output ${CMAKE_BINARY_DIR}/s11-determinism.json
                     --work-dir ${PROJECT_SOURCE_DIR}/.tmp/determinism-s11)
    set_tests_properties(determinism.s11 PROPERTIES TIMEOUT 600)
    add_test(NAME adversarial.runtime_layout
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/adversarial/runtime_layout_adversary.py)
    set_tests_properties(adversarial.runtime_layout PROPERTIES
                         TIMEOUT 1800 RESOURCE_LOCKS tc-heavy)
    add_test(NAME p4a.debug
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/p4a_debug_cases.py
                     --check $<TARGET_FILE:tc_debug_fixture>
                     ${TC_LLVM_DWARFDUMP})
    add_test(NAME t2.debug
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/t2_debug_test.py
                     $<TARGET_FILE:tc-vm> $<TARGET_FILE:tc-aot>
                     ${TC_LLVM_DWARFDUMP})
    add_test(NAME t2.gdb
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/t2_gdb_test.py
                     $<TARGET_FILE:tc-aot> ${TC_QEMU_SYSTEM_AARCH64}
                     "${TC_GDB}" --profile=aarch64-baremetal)
    add_test(NAME t2.gdb.arm32
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/t2_gdb_test.py
                     $<TARGET_FILE:tc-aot> ${TC_QEMU_SYSTEM_ARM}
                     "${TC_GDB}" --profile=arm32-baremetal)
    add_test(NAME t2.gdb.riscv32
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/t2_gdb_test.py
                     $<TARGET_FILE:tc-aot> ${TC_QEMU_SYSTEM_RISCV32}
                     "${TC_GDB}" --profile=riscv32-baremetal)

    add_test(NAME vm.gdb.e2e
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/vm_gdb_e2e.py
                     $<TARGET_FILE:tc-vm> "${TC_GDB}")
    set_tests_properties(vm.gdb.e2e PROPERTIES TIMEOUT 120)
    add_test(NAME project.paths_aot
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/project/path_aot_test.py --check
                     $<TARGET_FILE:tc-aot> ${TC_LLD} ${TC_QEMU_SYSTEM_AARCH64})
    add_test(NAME conformance.s7_diff
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/diff/s7_cases.py
                     --check)
    add_test(NAME conformance.s7_fuzz
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/diff/s7_fuzz.py
                     --check)
    add_test(NAME conformance.s7_abi
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/abi/s7_abi_cases.py
                     --check)
    add_test(NAME conformance.s7_tools
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s7_toolchain_cases.py
                     --check)
    add_test(NAME determinism.s7
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s7_determinism.py
                     --check)
    add_test(NAME conformance.s7_static_parity
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s7_static_parity.py
                     --check)
    add_test(NAME conformance.s8_diff
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/diff/s8_cases.py
                     --check)
    add_test(NAME conformance.s8_abi
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/abi/s8_abi_cases.py
                     --check)
    add_test(NAME conformance.s8_abi_fuzz
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/diff/s8_abi_fuzz.py
                     --check --seeds 64)
    add_test(NAME conformance.s8_layout_fuzz
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/diff/s8_layout_fuzz.py
                     --check --seeds 64)
    add_test(NAME conformance.s8_mem_fuzz
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/diff/s8_mem_fuzz.py
                     --check --seeds 64)
    add_test(NAME conformance.s8_fp_fuzz
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/diff/s8_fp_fuzz.py
                     --check --seeds 64)
    add_test(NAME conformance.s8_interop
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/abi/s8_interop_cases.py
                     --check)
    add_test(NAME conformance.s8_checked
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/checked/s8_checked_cases.py
                     --check)
    add_test(NAME conformance.s8_consistency
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/consistency/s8_consistency_cases.py
                     --check)
    add_test(NAME conformance.s8_artifact
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s8_artifact_cases.py
                     --check)
    add_test(NAME determinism.s8
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s8_determinism.py
                     --check)
    # --- S9 freestanding / ARM32 ------------------------------------------
    add_test(NAME conformance.s9_baremetal
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/platform/s9_baremetal_cases.py
                     --check)
    add_test(NAME conformance.s9_arm32
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/platform/s9_arm32_cases.py
                     --check --jobs ${TC_TEST_JOBS})
    add_test(NAME conformance.s9_arm32_interop
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/abi/s9_arm32_interop.py
                     --check)
    add_test(NAME conformance.abi_reverse
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/abi/reverse_interop_cases.py
                     --check)
    add_test(NAME conformance.s9_static_parity
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s9_static_parity.py
                     --check)
    add_test(NAME conformance.s9_profiles
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/platform/s9_profiles.py
                     --check)
    add_test(NAME determinism.s9
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s9_determinism.py
                     --check)
    # --- S10 RISC-V 32 target admission and long-term regression ----------
    add_test(NAME conformance.s10_riscv32
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/platform/s10_riscv32_cases.py
                     --check --jobs ${TC_TEST_JOBS})
    add_test(NAME conformance.s10_interop
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/abi/s10_riscv32_interop.py
                     --check)
    add_test(NAME conformance.s10_reverse_interop
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/abi/s10_reverse_interop.py
                     --check)
    add_test(NAME conformance.s10_static_parity
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s10_static_parity.py
                     --check)
    add_test(NAME determinism.s10
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s10_determinism.py
                     --check)
    add_test(NAME conformance.s10_longterm
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/longterm/s10_longterm.py
                     --check)
    add_test(NAME conformance.s10_abi_fuzz
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/abi/s10_abi_fuzz.py
                     --check --seeds 32 --jobs ${TC_TEST_JOBS})
    add_test(NAME conformance.s10_limits
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/platform/s10_limits_cases.py
                     --check)
    add_test(NAME conformance.s10_static_fuzz
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s8_static_fuzz.py
                     --check --profile=riscv32-baremetal)
    add_test(NAME conformance.s10_frontend_scale
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s10_frontend_scale.py
                     --check)
    add_test(NAME conformance.s10_checked
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/checked/s10_checked_cases.py
                     --check)
    add_test(NAME conformance.s10_long_branch
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/conformance/platform/s10_long_branch.py
                     --check)
    set_tests_properties(conformance.s10_long_branch PROPERTIES
                         TIMEOUT 1800 RESOURCE_LOCKS tc-heavy)
    add_test(NAME release.t6_repro
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/determinism/t6_reproducibility.py
                     --check)
    add_test(NAME release.s10_audit
             COMMAND ${Python3_EXECUTABLE}
                     ${CMAKE_CURRENT_SOURCE_DIR}/tools/s10_release_audit.py
                     --check)

    set_tests_properties(
        conformance.s7_diff conformance.s7_fuzz conformance.s7_abi
        conformance.s7_tools determinism.s7 conformance.s7_static_parity
        conformance.s8_diff conformance.s8_abi conformance.s8_checked
        conformance.s8_consistency conformance.s8_artifact determinism.s8
        conformance.s8_abi_fuzz conformance.s8_layout_fuzz
        conformance.s8_mem_fuzz conformance.s8_fp_fuzz
        conformance.s8_interop conformance.s9_baremetal
        conformance.s9_arm32 conformance.s9_arm32_interop
        conformance.abi_reverse conformance.s9_static_parity
        conformance.s9_profiles determinism.s9 conformance.s10_riscv32
        conformance.s10_interop conformance.s10_reverse_interop
        conformance.s10_static_parity determinism.s10
        conformance.s10_longterm conformance.s10_abi_fuzz
        conformance.s10_limits conformance.s10_static_fuzz
        conformance.s10_frontend_scale conformance.s10_checked
        conformance.s10_long_branch release.t6_repro release.s10_audit
        PROPERTIES
        WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
        ENVIRONMENT "TC_PROJECT=$<TARGET_FILE:tc>;TC_VM=$<TARGET_FILE:tc-vm>;TC_AOT=$<TARGET_FILE:tc-aot>;TC_AOT_QEMU_SYSTEM=${TC_QEMU_SYSTEM_AARCH64};TC_AOT_QEMU_SYSTEM_ARM=${TC_QEMU_SYSTEM_ARM};TC_AOT_QEMU_SYSTEM_RISCV32=${TC_QEMU_SYSTEM_RISCV32};TC_AOT_LINKER=${TC_LLD}")
endif()

# --- LEX/SYN front-end conformance ------------------------------------------
#
# The adapter is configured with this build tree's tool paths.  The runner is
# a hard gate: every selected case must pass; not_implemented is never allowed.

set(TC_VM_PATH ${CMAKE_BINARY_DIR}/src/driver/tc-vm)
set(TC_AOT_PATH ${CMAKE_BINARY_DIR}/src/driver/tc-aot)
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/adapters/tc_adapter.py.in
    ${CMAKE_BINARY_DIR}/tc_adapter.py
    @ONLY)

add_test(
    NAME adapter.selftest
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/adapters/adapter_selftest.py
            ${CMAKE_BINARY_DIR}/tc_adapter.py)
set_tests_properties(adapter.selftest PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

add_test(
    NAME determinism.s1
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s1_determinism.py
            $<TARGET_FILE:tc-vm>
            ${CMAKE_BINARY_DIR}/tc_adapter.py
            ${CMAKE_CURRENT_SOURCE_DIR}/conformance
            ${CMAKE_BINARY_DIR}/determinism --jobs ${TC_TEST_JOBS})
set_tests_properties(determinism.s1 PROPERTIES
    WORKING_DIRECTORY ${CMAKE_SOURCE_DIR} TIMEOUT 1800)

add_test(
    NAME determinism.s1_runner
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s1_determinism_unit.py
            $<TARGET_FILE:tc-vm> ${CMAKE_BINARY_DIR}/tc_adapter.py)
set_tests_properties(determinism.s1_runner PROPERTIES
    WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
    LABELS "determinism;toolchain;fast")

add_test(
    NAME determinism.s2s3
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s2s3_determinism.py
            $<TARGET_FILE:tc-vm>
            ${CMAKE_BINARY_DIR}/tc_adapter.py
            ${CMAKE_CURRENT_SOURCE_DIR}/conformance
            ${CMAKE_BINARY_DIR}/determinism --jobs ${TC_TEST_JOBS})
set_tests_properties(determinism.s2s3 PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

add_test(
    NAME determinism.s5
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s5_determinism.py
            $<TARGET_FILE:tc-vm>
            ${CMAKE_BINARY_DIR}/tc_adapter.py
            ${CMAKE_CURRENT_SOURCE_DIR}/conformance
            ${CMAKE_BINARY_DIR}/determinism --jobs ${TC_TEST_JOBS})
set_tests_properties(determinism.s5 PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

add_test(
    NAME determinism.s6
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s6_determinism.py
            $<TARGET_FILE:tc-vm>
            ${CMAKE_BINARY_DIR}/tc_adapter.py
            ${CMAKE_CURRENT_SOURCE_DIR}/conformance
            ${CMAKE_BINARY_DIR}/determinism --jobs ${TC_TEST_JOBS})
set_tests_properties(determinism.s6 PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

add_test(
    NAME determinism.s4
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/determinism/s4_determinism.py
            $<TARGET_FILE:tc-vm>
            ${CMAKE_BINARY_DIR}/tc_adapter.py
            ${CMAKE_CURRENT_SOURCE_DIR}/conformance
            ${CMAKE_BINARY_DIR}/determinism --jobs ${TC_TEST_JOBS})
set_tests_properties(determinism.s4 PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

add_test(
    NAME conformance.s8_static_fuzz
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/conformance/tools/s8_static_fuzz.py
            --check)
set_tests_properties(conformance.s8_static_fuzz PROPERTIES
                     WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
                     ENVIRONMENT "TC_VM=$<TARGET_FILE:tc-vm>;TC_AOT=$<TARGET_FILE:tc-aot>")

add_test(
    NAME harness.conformance
    COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/harness/runner.py
            ${CMAKE_CURRENT_SOURCE_DIR}/conformance
            --adapter ${CMAKE_BINARY_DIR}/tc_adapter.py
            --json-out ${CMAKE_BINARY_DIR}/harness-report.json
            --jobs ${TC_TEST_JOBS})
set_tests_properties(harness.conformance PROPERTIES WORKING_DIRECTORY ${CMAKE_SOURCE_DIR})

# CTest and direct scripts consume the same configure-time toolchain manifest.
# tc-aot itself still resolves tools from PATH so release bundles stay relocatable.
set(TC_INTERNAL_PARALLEL_TESTS
    adversarial.module_path
    adversarial.enum
    adversarial.conditional
    adversarial.frontend_performance_mutations
    harness.selftest_stress
    frontend.performance_scale
    frontend.performance_time
    frontend.performance_final
    frontend.performance_reproducible
    frontend.memory_reproducible
    frontend.memory_stress
    frontend.memory_preflight
    toolchain.size_baseline
    toolchain.runtime_layout
    toolchain.backend_efficiency_perf
    conformance.s11_artifact
    conformance.s11_runtime_alloc
    conformance.s9_arm32
    conformance.s10_riscv32
    conformance.s10_abi_fuzz
    determinism.s1
    determinism.s2s3
    determinism.s4
    determinism.s5
    determinism.s6
    harness.conformance
    toolchain.acceptance)
get_property(tc_test_names DIRECTORY PROPERTY TESTS)
foreach(tc_test_name IN LISTS tc_test_names)
    set(tc_labels "")
    if(tc_test_name MATCHES "^(contract|frontend|sem|ct|ir|linemap|vm|aot|oom)\\.unit$")
        list(APPEND tc_labels unit)
    elseif(tc_test_name MATCHES "^gdb_(journal|rsp)\\.unit$")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name MATCHES "^vm\\.gdb\\.")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name MATCHES "^project\\.")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name STREQUAL "cli.contract")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name STREQUAL "toolchain.diag_json")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name MATCHES "^toolchain\\.")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name MATCHES "^(t1|t4)\\.")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name MATCHES "^(t2|p4a)\\.")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name MATCHES "^conformance\\.")
        list(APPEND tc_labels conformance)
    elseif(tc_test_name STREQUAL "determinism.s1_runner")
        list(APPEND tc_labels determinism toolchain)
    elseif(tc_test_name MATCHES "^determinism\\.")
        list(APPEND tc_labels conformance)
    elseif(tc_test_name MATCHES "^(trace|golden|harness|adapter)\\.")
        list(APPEND tc_labels conformance)
    elseif(tc_test_name MATCHES "^release\\.")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name STREQUAL "docs.cleanup")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name STREQUAL "frontend.memory_preflight_fd")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name STREQUAL "frontend.memory_di" OR
           tc_test_name STREQUAL "frontend.memory_di_w32")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name STREQUAL "frontend.memory_lifecycle")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name STREQUAL "frontend.performance_unit")
        list(APPEND tc_labels unit toolchain)
    elseif(tc_test_name MATCHES "^frontend\\.performance_(scale|time|reproducible|source_files|final)$")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name STREQUAL "frontend.memory_time" OR
           tc_test_name STREQUAL "frontend.memory_reproducible")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name STREQUAL "frontend.memory_stress")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name STREQUAL "adversarial.frontend_memory_lifecycle")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name STREQUAL "adversarial.semantics_oracle")
        list(APPEND tc_labels unit)
    elseif(tc_test_name MATCHES "^adversarial\\.(diagnostics|pointer_state)$")
        list(APPEND tc_labels conformance)
    elseif(tc_test_name MATCHES "^adversarial\\.(filesystem|security_hardening|release_workflow|runtime_size|runtime_layout|harness_timeout|mutation(_sharding|(\\.[0-9]+))?|test_speedup|inline_asm|inline_asm_gate|inline_asm_m0b|backend_efficiency_m0a|backend_efficiency_m0b|backend_efficiency_m1|backend_efficiency_m2|backend_efficiency_m3|backend_efficiency_m4|acceptance|frontend_performance|frontend_performance_mutations|frontend_local_index|frontend_member_index|frontend_source_file)$")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name MATCHES "^backend\\.(opt_facts|frame_analysis|report)$")
        list(APPEND tc_labels unit)
    elseif(tc_test_name MATCHES "^backend\\.(execution|asm_shape|inline_asm_shape|asm_execution|frame_abi|float_fuzz|report_cli)$")
        list(APPEND tc_labels conformance)
    elseif(tc_test_name MATCHES "^backend\\.perf(\\.[a-z0-9-]+)?$")
        list(APPEND tc_labels toolchain)
    elseif(tc_test_name MATCHES "^frontend\\.memory_baseline(\\.[A-Za-z0-9_.-]+)?$")
        list(APPEND tc_labels toolchain)
    else()
        list(APPEND tc_labels unit)
    endif()

    if(tc_test_name STREQUAL "backend.perf" OR
       tc_test_name STREQUAL "toolchain.backend_efficiency_perf" OR
       tc_test_name MATCHES "^frontend\\.memory_(baseline|time|reproducible|stress|preflight)$")
        list(APPEND tc_labels evidence)
        if(tc_test_name STREQUAL "backend.perf")
            list(APPEND tc_labels evidence-lane-0)
        elseif(tc_test_name STREQUAL "frontend.memory_stress")
            list(APPEND tc_labels evidence-lane-1)
        elseif(tc_test_name STREQUAL "frontend.memory_preflight")
            list(APPEND tc_labels evidence-lane-2)
        else()
            list(APPEND tc_labels evidence-lane-3)
        endif()
    endif()

    set(tc_is_aot FALSE)
    if(tc_test_name MATCHES "^toolchain\\.(debug_elf|aot_debug|debug_smoke|codegen_invariance)$" OR
       tc_test_name MATCHES "^p4a\\.debug$" OR
       tc_test_name MATCHES "^t2\\.(debug|gdb)" OR
       tc_test_name MATCHES "^vm\\.gdb\\.e2e$" OR
       tc_test_name STREQUAL "project.paths_aot" OR
       tc_test_name MATCHES "^conformance\\.s(7|8|9|10|12)_" OR
       tc_test_name STREQUAL "conformance.enum" OR
       tc_test_name STREQUAL "conformance.conditional" OR
       tc_test_name STREQUAL "conformance.abi_reverse" OR
       tc_test_name MATCHES "^determinism\\.s(7|8|9|10|11|12)$" OR
       tc_test_name MATCHES "^conformance\\.s11_(artifact|runtime_alloc)$" OR
       tc_test_name STREQUAL "toolchain.performance_baseline" OR
       tc_test_name MATCHES "^toolchain\\.backend_efficiency_(fp|fp_state|perf)$" OR
       tc_test_name MATCHES "^toolchain\\.inline_asm_(m0a|b0)$" OR
       tc_test_name MATCHES "^backend\\.(execution|asm_shape|inline_asm_shape|asm_execution|frame_abi|float_fuzz|report_cli|perf(\\.[a-z0-9-]+)?)$" OR
       tc_test_name STREQUAL "toolchain.size_baseline" OR
       tc_test_name STREQUAL "toolchain.runtime_layout" OR
       tc_test_name MATCHES "^adversarial\\.(runtime_layout|inline_asm|frontend_source_file)$" OR
       tc_test_name MATCHES "^adversarial\\.backend_efficiency_m(2|4)$" OR
       tc_test_name MATCHES "^release\\.(layout|t6_repro|s10_audit)$")
        set(tc_is_aot TRUE)
        list(APPEND tc_labels aot)
    endif()

    set(tc_is_slow FALSE)
    if(tc_test_name STREQUAL "adversarial.mutation" OR
       tc_test_name MATCHES "^adversarial\\.mutation\\.[0-9]+$" OR
       tc_test_name MATCHES "^frontend\\.performance_(scale|time|reproducible|source_files|final)$" OR
       tc_test_name STREQUAL "adversarial.frontend_performance" OR
       tc_test_name STREQUAL "adversarial.frontend_performance_mutations" OR
       tc_test_name MATCHES "^frontend\\.memory_baseline(\\.[A-Za-z0-9_.-]+)?$" OR
       tc_test_name STREQUAL "frontend.memory_time" OR
       tc_test_name STREQUAL "frontend.memory_reproducible" OR
       tc_test_name STREQUAL "frontend.memory_stress" OR
       tc_test_name STREQUAL "frontend.memory_preflight" OR
       tc_test_name MATCHES "long_branch|longterm|frontend_scale|fuzz|release\\.s10_audit" OR
       tc_test_name STREQUAL "toolchain.size_baseline" OR
       tc_test_name MATCHES "^toolchain\\.backend_efficiency_(fp|fp_state|perf)$" OR
       tc_test_name MATCHES "^toolchain\\.inline_asm_(m0a|b0)$" OR
       tc_test_name MATCHES "^backend\\.(execution|asm_shape|inline_asm_shape|asm_execution|frame_abi|float_fuzz|report_cli|perf(\\.[a-z0-9-]+)?)$" OR
       tc_test_name STREQUAL "toolchain.runtime_layout" OR
       tc_test_name MATCHES "^conformance\\.s11_(artifact|runtime_alloc)$" OR
       tc_test_name MATCHES "^determinism\\.s(11|12)$" OR
       tc_test_name STREQUAL "conformance.s12_inline_asm" OR
       tc_test_name STREQUAL "conformance.enum" OR
       tc_test_name STREQUAL "conformance.conditional" OR
        tc_test_name MATCHES "^adversarial\\.(runtime_layout|inline_asm|frontend_source_file|module_path)$" OR
       tc_test_name STREQUAL "adversarial.enum" OR
       tc_test_name STREQUAL "adversarial.conditional" OR
       tc_test_name MATCHES "^adversarial\\.backend_efficiency_m(2|4)$" OR
       tc_test_name STREQUAL "harness.selftest_stress" OR
       tc_test_name STREQUAL "toolchain.arena_prototype" OR
       tc_test_name MATCHES "^gdb_(journal|rsp)\\.unit$" OR
       tc_test_name MATCHES "^vm\\.gdb\\.(protocol|semantics)$")
        set(tc_is_slow TRUE)
        list(APPEND tc_labels slow)
    endif()

    if(NOT tc_is_aot AND NOT tc_is_slow)
        list(APPEND tc_labels fast)
    endif()
    list(REMOVE_DUPLICATES tc_labels)
    string(REPLACE ";" ";" tc_labels "${tc_labels}")
    set(tc_test_resources "cpus:1")
    if(tc_test_name IN_LIST TC_INTERNAL_PARALLEL_TESTS)
        set(tc_test_resources "cpus:${TC_TEST_JOBS}")
    endif()
    set_tests_properties(${tc_test_name} PROPERTIES
        LABELS "${tc_labels}"
        RESOURCE_GROUPS "${tc_test_resources}")

    get_test_property(${tc_test_name} ENVIRONMENT tc_test_environment)
    if(tc_test_environment STREQUAL "NOTFOUND")
        set(tc_test_environment "PATH=${TC_TEST_PATH}")
    else()
        set(tc_test_environment
            "${tc_test_environment};PATH=${TC_TEST_PATH}")
    endif()
    set_tests_properties(${tc_test_name} PROPERTIES
        ENVIRONMENT
        "${tc_test_environment};TC_TOOLCHAIN_JSON=${TC_TOOLCHAIN_MANIFEST};TC_BUILD_DIR=${CMAKE_BINARY_DIR};TMPDIR=${PROJECT_SOURCE_DIR}/.tmp")
endforeach()
