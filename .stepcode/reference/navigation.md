# 项目导航

本文件供按需读取，不属于始终加载上下文。规则与当前状态见 [AGENTS.md](../../AGENTS.md) 和
[project-state.md](project-state.md)。

| 需求 | 位置 |
| ---- | ---- |
| 语言语义 / 诊断 / 平台档案 | 0.0.54 使用 `docs/standards/TC语言及编译器标准-0.0.54.md`；0.0.50 为已交付语言增量；clean-sheet 基线见 `docs/standards/TC语言及编译器标准-0.0.46.md` |
| IR / 运行时 / 后端 / 路线图 | `docs/designs/TC原生编译器设计说明书-0.0.46.md` |
| 阶段 / 覆盖 / 门禁要求 | `docs/plans/TC开发测试计划-0.0.46.md` |
| 0.0.47 工具链范围 / 契约 / 里程碑 | `docs/designs/TC开发调试工具链-0.0.47.md` |
| 0.0.47 工程模型 / tc / 测试布局 | `docs/designs/TC工程模型-0.0.47.md` |
| 0.0.51–0.0.61 开发目标 / 子阶段 / 发布列车 / 验收 | `docs/plans/TC开发目标规划-0.0.51-0.0.61.md` |
| 0.0.51–0.0.61 共同契约 / schema / 资源模型 | `docs/designs/TC阶段共同契约-0.0.51-0.0.61.md` |
| 0.0.48 开发测试计划 / G12 门禁 | `docs/plans/TC开发计划-0.0.48.md` |
| 0.0.48 运行时模块化详细设计 | `docs/designs/TC运行时模块化设计-0.0.48.md` |
| 0.0.49 后端执行效率详细设计 | `docs/designs/TC后端执行效率设计-0.0.49.md` |
| 0.0.49 开发测试计划 / G13 门禁 | `docs/plans/TC开发计划-0.0.49.md`；`docs/gates/TC-G13门禁报告-0.0.49.md` |
| 0.0.49 fixture / 追溯 | `tests/fixtures/backend_efficiency/`；manifest 字段见开发测试计划 §3.3 |
| 0.0.50 内联汇编 / intrinsics 详细设计 | `docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md` |
| 0.0.50 开发测试计划 / G14 门禁 | `docs/plans/TC开发计划-0.0.50.md` |
| 0.0.52 前端内存优化详细设计 | `docs/designs/TC前端内存优化设计-0.0.52.md` |
| 0.0.52 开发测试计划 / G16 门禁 | `docs/plans/TC开发计划-0.0.52.md`、`docs/gates/TC-G16门禁报告-0.0.52.md` |
| 0.0.53 编译性能架构 / G16c 门禁 | `docs/designs/TC编译性能架构与算法复杂度设计-0.0.53.md`、`docs/plans/TC开发计划-0.0.53.md`、`docs/plans/TC-PhaseSpec-0.0.53.json`、`docs/plans/TC-G16c验收方案-0.0.53.md`、`docs/gates/TC-G16c门禁报告-0.0.53.md`、`docs/gates/schemas/frontend-performance-*.schema.json`、`docs/gates/schemas/g16c-evidence.schema.json` |
| 0.0.54 发布目录 / Release Evidence | `docs/designs/TC发布目录与证据模型-0.0.54.md`、`docs/releases/trains.json`、`docs/gates/schemas/release-catalog.schema.json`、`docs/gates/schemas/release-evidence.schema.json`、`docs/gates/schemas/gate-na.schema.json`、`docs/gates/schemas/gate-conditional.schema.json`、`tests/tools/release_catalog.py`、`tests/tools/release_evidence.py`、`tests/tools/release_gate_evidence.py` |
| 0.0.54 语言 / G17a–G17d | `docs/standards/TC语言及编译器标准-0.0.54.md`、`docs/designs/TC模块路径与枚举设计-0.0.54.md`、`docs/designs/TC条件编译详细设计-0.0.54.md`、`docs/designs/TC动态内存与宿主对象详细设计-0.0.54.md`、`docs/plans/TC开发计划-0.0.54.md`、`docs/plans/TC-PhaseSpec-0.0.54.json`、`docs/gates/TC-G17门禁报告-0.0.54.md`、`docs/gates/schemas/g17-*.schema.json` |
| 0.0.54–0.0.61 详细设计 / 开发测试计划 | `docs/designs/` 与 `docs/plans/` 中对应版本文件；统一索引见路线图 §0 |
| 0.0.48 G12 / 当前证据 | `docs/gates/TC-G12门禁报告-0.0.48.md`、`docs/gates/schemas/adversarial-review-evidence.schema.json` |
| 正式发布 / master 快进 / tag / Release | `docs/process/TC发布流程.md` |
| 测试工具链环境 / 手工执行 / 收尾 | `tests/toolchain.py`、`tests/run.py --exec`/`--parallel`、`macos-dev`/`macos-dev-cache`/`macos-dev-full`、`tests/closeout.py`、`toolchain.source_size`；Ninja/ccache/sccache 安装、缓存接线与耗时字段见 `tests/README.md`，清单由 CMake 生成为构建树 `tc-toolchain.json` |
| 工程名称 / manifest / 初始化 / 路径 | `src/project/name.h`、`manifest.h`、`init.h`、`paths.h`；P1 测试入口 `project.manifest`/`project.init`/`project.init_fault`，P2 入口 `project.paths_unit`/`project.paths`/`project.paths_aot` |
| 工程测试 runner / `tc --test` | `src/driver/test_runner.h`、`test_runner_internal.h`、`test_runner*.c`；P3 入口 `project.test_runner` |
| 共享行表 / AOT 调试信息 | `src/ir/linemap.h`、`linemap.c`、`src/driver/aot_*.c`；P4a 入口 `linemap.unit`/`p4a.debug`，T2 入口 `t2.debug`/`t2.gdb` |
| VM 调试 ELF / GDBstub | `src/vm/debug_elf.h`、`debug_elf.c`、`gdb.h`、`gdb_internal.h`、`gdb*.c`、`gdb_rsp.h`、`gdb_rsp.c`、`gdb_journal.h`、`gdb_journal.c`；P4b 入口 `toolchain.debug_elf`，T3 入口 `gdb_journal.unit`/`gdb_rsp.unit`/`vm.gdb.protocol`/`vm.gdb.semantics`/`vm.gdb.e2e` |
| G11 证据 / 发布审计 | `tests/tools/g11_evidence.py`、`s10_release_audit.py`；入口 `toolchain.g11_evidence`、`release.audit_selftest`、`release.s10_audit`；发布工作流约束见 `src/CONTRACTS.md` |
| G16 证据 / 前端内存 | `tests/tools/frontend_memory_contract.py`、`frontend_memory_evidence.py`、`frontend_memory_attestation.py`、`frontend_memory_reproducible.py`、`frontend_memory_stage_reports.py`；入口 `toolchain.frontend_memory_*`、`frontend.memory_*`、`adversarial.frontend_memory` |
| 对抗审查证据 schema | `docs/gates/schemas/adversarial-review-evidence.schema.json`、`tests/tools/review_evidence_collect.py`、`tests/tools/review_evidence_check.py`；校验身份、时间、commit/SHA、JSON/JUnit/worktree 与输出身份完整性，由 `toolchain.presets` 与 `release.s10_audit` 消费 |
| VM/AOT 观测 | `src/driver/observe.h`、`observe.c`、`src/vm/observe.h`、`observe.c`、`src/backend/common/emit_stats.h`、`emit_stats.c`；T1 入口 `t1.observe` |
| 诊断 JSON / 测试基建 / 可复现发布 | T4 入口 `t4.diag`/`toolchain.diag_json`；T5 入口 `toolchain.presets`/`toolchain.reduce`；T6 入口 `release.t6_repro` |
| 实现模块边界 | `src/README.md` |
| 冻结契约与实现约定 | `src/CONTRACTS.md` |
| 前端接口 | `src/frontend/parse.h`、`lex.h`、`input.h`、`module.h`、`sem.h`、`ct.h` |
| CT/IR 实现约定 | `src/CONTRACTS.md`（CT 顺序/缓存/错误映射、对象布局、IR 操作数） |
| IR 打印 | `src/ir/print.h`、`print.c` |
| 运行时语义核 / 格式化 / 输入 | `src/runtime/semantics.h`、`semantics.c`、`format.h`、`input.h` |
| AArch64 后端 / 目标映射 | `src/backend/aarch64/emit.h`、`emit_internal.h`、`emit*.c`、`platform_semihost.c`、`platform_baremetal.c`、`start.S`、`link.ld`；`src/backend/common/toolchain.h` |
| ARM32 后端 / 平台 | `src/backend/arm32/emit.h`、`emit_internal.h`、`emit*.c`、`rt_helpers.c`、`aeabi.c`、`platform_mps2.c`、`start.S`、`link.ld` |
| RISC-V 32 后端 / 平台 | `src/backend/riscv32/emit.h`、`emit_internal.h`、`emit*.c`、`rt_helpers.c`、`compiler_rt.c`、`platform_virt.c`、`semi.S`、`start.S`、`link.ld` |
| AOT source-file 表 | `src/backend/common/source_files.h`、`source_files.c`；入口 `frontend.performance_unit`、`frontend.performance_source_files`、`adversarial.frontend_source_file` |
| freestanding 运行时核 / 平台缝 | `src/backend/common/runtime_core.c`、`runtime_memory.c`、`runtime_input.c`、`runtime_scalar.c`、`io_*.c`、`rt_abi.h`、`rt_platform.h`；`src/backend/{aarch64,arm32,riscv32}/platform_*.c` |
| AOT 工具链驱动 | `src/driver/aot_driver.h`、`aot_driver_internal.h`、`aot_*.c`；私有临时工作区 `src/driver/aot_workspace.h`、`aot_workspace.c`；`src/driver/cli.h` |
| VM 接口 / 内存对象 / 解释器 | `src/vm/vm.h`、`internal.h`、`memory.c`、`interp.c` |
| 测试基建 | `tests/README.md`；提速入口 `tests/acceptance.py`、`tests/tools/test_impact.py`、`tests/tools/acceptance_report.py`、`tests/adversarial/test_speedup_adversary.py`；耗时报告 `--top N` 与 `ccache/sccache --show-stats` 只作观测 |
| Harness 超时、清理与压力回归 | `tests/harness/README.md`、`tests/harness/selftest_stress.py`、`tests/adversarial/harness_timeout_adversary.py` |
| S1 确定性分片 / 性能基线 | `tests/determinism/s1_determinism.py`、`s1_determinism_unit.py`；`tests/tools/performance_baseline.py`；入口 `determinism.s1_runner`/`toolchain.performance_baseline`；`--jobs` 与 `TC_TEST_METRICS=1` 见 tests README |
| 对抗测试 / 变异测试 | `tests/adversarial/README.md`；入口 `adversarial.semantics_oracle`/`adversarial.diagnostics`/`adversarial.pointer_state`/`adversarial.filesystem`/`adversarial.release_workflow`/`adversarial.runtime_size`/`adversarial.mutation`/`adversarial.runtime_layout` |
| 门禁状态 | `docs/gates/README.md` |
| 文档收尾检查 | `tests/tools/docs_cleanup_check.py`（`docs.cleanup`） |
