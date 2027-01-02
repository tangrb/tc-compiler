# 项目当前状态参考

本文件供按需读取，不属于始终加载上下文。当前能力、限制、测试入口与计数以本文件和
[src/README.md](../../src/README.md)、[src/CONTRACTS.md](../../src/CONTRACTS.md)、
[tests/README.md](../../tests/README.md) 为准；技能不得复制这些事实后逐渐过期。

## 1. 权威文档

- 当前语言契约：`docs/standards/TC语言及编译器标准-0.0.54.md`（已冻结，契约 3）。
- 已交付语言增量：`docs/standards/TC语言及编译器标准-0.0.50.md`（v0.0.50 已正式发布）。
- clean-sheet 实现基线：`docs/standards/TC语言及编译器标准-0.0.46.md`。
- 原生编译器目标设计：`docs/designs/TC原生编译器设计说明书-0.0.46.md`。
- 发布目录与证据模型：`docs/designs/TC发布目录与证据模型-0.0.54.md`；列车目录为 `docs/releases/trains.json`。

## 2. 当前开发状态

- 当前开发分支为 `tc-0.0.54`；0.0.54/G17 M0 已冻结。
- G16c M0–M4 已 PASS，G17 前置条件满足。
- G17a/G17b 已关闭；G17c 产品行为已实现但 gate 尚未关闭；G17d 尚未实现。
- SEM、IRGen、工程测试 runner、AOT 驱动、三后端 emitter 与 GDBstub 已按职责拆分；`toolchain.source_size` 当前无 allowlist、无硬门禁违规。
- 0.0.54 起使用 release catalog、Release Evidence 和远程 tag 校验，不再创建 milestone/corrective tag。
- 正式发布必须遵循 `docs/process/TC发布流程.md`；未关闭当前 gate 不得启动其依赖的下一 gate。

## 3. 已交付范围

- 0.0.47：工具链/语言版本拆分、三入口 CLI、工程模型、`tc --init-project`、`tc --test`、诊断 JSONL、确定性行表、VM/AOT 观测、GDBstub/调试 ELF、presets、`tc-reduce` 与可复现发布门禁。
- 0.0.48：运行时模块化、四 profile 4 KiB 对齐、section GC、`D+1` 帧表、双 arena 与 S11 产物/确定性门禁。
- 0.0.49：字段/小结构体复制、帧/调用、三后端浮点快速路径与 `--opt-report`。
- 0.0.50：AOT-only raw asm、私有 intrinsics、三后端 lowering、raw-line 调试数据与来源审计。
- 0.0.51：发布编排、annotated gate tag、Release 查询、draft 恢复、tag CI/ASan 有界等待与重复发布拒绝。
- 0.0.52：核心前端内存优化、严格时间门禁、候选绑定可复现构建、W32 DI 自动化与证据 bundle v2。
- 0.0.53：SEM/IRGen 局部索引、成员/字段/CT/IR/标签索引、动态 AOT source-file 表、性能遥测、Bfc 报告与正式变异。
- 0.0.54：source root/package 模型、点号模块路径、最小枚举、条件编译、条件导入、caller 条件输入、原始 span 与条件诊断。

## 4. 编译器与运行时实现范围

- 前端实现契约、LEX/SYN、扁平 parse IR、IMPORT、名称/类型/转换/布局、静态指令形状、const_expr、CFG/可达性/DI、调用顺序/安全、CT 求值、IR 最终化/冻结与打印。
- 参考 VM 实现五区/对象与字段子对象、指针状态、51 个基础源码 opcode、私有 intrinsics、调用/`D`、I/O、必选 trap、提交语义与 checked 检测；raw asm 为 AOT-only。
- AArch64、ARM32 与 RISC-V32 后端覆盖全部 51 个基础 opcode、raw asm/private intrinsics lowering、checked build、平台启动与退出；32/64 档案显式处理。
- `tc-aot` 支持 `--emit=asm|obj|elf|flat`，具备 VM↔AOT 差分、ABI/互操作、产物、确定性与长期回归套件。
- 0.0.47 工具链能力包括私有 AOT `.loc`/源注释、最小 DWARF v4 CU、`tc-vm --gdb`、`tc-vm --gdb-elf-out`、`tc-aot --debug`、结构化 trap 上下文与确定性观测。
- AOT 临时工作区由 `src/driver/aot_workspace.c` 私有模块负责；S1 runner 支持 phase、shard 与进度输出；性能基线只报告观测，不设未约定阈值。

## 5. 测试与自动化

- 默认构建注册 CTest 204 项（fast 108）；统计构建注册 233 项。收尾包含 2 项自动门禁与 51 项收尾检查（48 项复用 CTest 证据、3 项独立审计并行）。
- `toolchain.source_size` 扫描工作树 C/H 文件：硬阈值 2,500 行/120 KiB，软阈值 1,500 行/80 KiB；当前 233 个文件、0 个硬违规、0 个 allowlist、13 个软提醒。
- 默认对抗套件注册 35 项，其中 fast 21 项、slow 14 项；统计构建注册 36 项，其中 fast 21 项、slow 15 项。`adversarial.mutation` 保留父级聚合，4 个 mutant shard 作为 fixture setup。
- harness 在 Linux 使用 procfs、macOS 使用缓存 libproc 绑定读取进程树，并保留 `ps` 回退；case 与清理 deadline 分离，进程/watcher join 有界，清理失败失败关闭。
- PR 运行 fast/受影响测试；共享契约、CMake、测试基建或工作流变更自动回退全量。push/`workflow_dispatch` 运行 Linux core/gates/closeout 与 macOS host-bound 证据。
- macOS 日常验证使用 `macos-dev` 或可选的 `macos-dev-cache`（Ninja + ccache/sccache 自动发现）；可选依赖安装命令见 `tests/README.md`。完整验证使用 `macos-dev-full`，不为 QEMU 盲目提高 CTest 并发。
- `tests/acceptance.py` 提供确定性分片、版本化耗时模型、身份绑定续跑、JUnit/JSON 证据与聚合；`backend.perf` 与 `frontend.memory_baseline` 使用父级聚合加并行 fixture 子项，时间测量继续独占。性能、longterm 和扩展 fuzz 由 nightly 工作流运行。
- 测试提速改造已通过 core acceptance 177/177、gates 33/33、closeout 51/51 与独立静态清单 51/51；core/gates 合并覆盖 209 个有效 CTest 项，无缺失、重复或额外项。
- `tests/tools/acceptance_report.py` 区分测试项耗时、fixture 有效耗时与阶段批次墙钟；当前无端到端总计时器。ccache/sccache 命中率只作观测，缓存 launcher 不进入语义工具链清单。

## 6. 发布与证据契约

- G16 passing evidence 要求 annotated rollback tag 精确指向 evidence commit；长分支日志/JUnit 纳入签名 G16a/G16b bundle，G16c bundle 绑定 B0–Bfc、host acceptance、正式变异与 ASan。
- 最终候选另生成签名 Release Evidence，绑定所有 passed gate、`not_applicable` gate 的 N/A record、CI/ASan/G11、host matrix 与 artifact 哈希。
- Release tag 必须登记在 release catalog，本地 tag 不得作为事实源；CI 顶层默认 `contents: read`。
- 发布工作流变更必须通过 `adversarial.release_workflow` 与 `release.s10_audit`，不得绕过签名证据门禁。

## 7. 实现边界

- 版本：0.0.54 工具链、0.0.54 语言与契约 3；工具链版本不参与语言契约检查。
- 实现语言为严格 C11，宿主构建要求 Clang，工具要求 POSIX 2008；编译器扩展与平台接口见 `src/CONTRACTS.md`。
- 未实现可选优化管线（SSA/regalloc/inline）；0.0.46 基线保持零 pass。
- 不提供 C 宿主公共库、嵌入 API/ABI；三个入口只链接私有静态 `tc_core`。
- 实现级退出码只由 `tc_impl_error_exit` 映射：OK→0、USAGE→2、IO/UNAVAILABLE/OOM→70、INTERNAL→71。
- 文档化上限：单源文件 4 MiB、单 Token 16 KiB、CT 常量镜像 64 MiB、类型/块嵌套 256 层、导入闭包 8192 个模块/256 层深度、诊断 4096 条；超出为实现错误，不是语言诊断。
- `tc --test` 的 `stdout.bin`/`stdin.bin` 各最多 64 MiB；AOT 还检查 `frame_total*(D+1) <= stack_size`，ARM32 代码窗口 1 MiB。
- 0.0.54 诊断表为 95 个（80 `TC_CE_*` + 15 `TC_RE_*`）；32/64 位均为目标，`usize`/`isize` 为平台字长类型。

## 8. 当前验证入口

- 调试与 GDB：`t2.debug`、`t2.gdb`、`vm.gdb.protocol`、`vm.gdb.semantics`、`vm.gdb.e2e`、`toolchain.debug_elf`。
- 平台与长期回归：S10、`riscv32`、`s10_*`、`determinism.s10`、`release.s10_audit`。
- 前端性能：`toolchain.frontend_performance_*`、`frontend.performance_*`、`adversarial.frontend_performance*`。
- 完整导航见 [navigation.md](navigation.md)。
