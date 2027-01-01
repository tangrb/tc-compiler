# TC-Compiler — Agent 指南

0.0.46 为 clean-sheet 实现基线。实现与验证以标准/设计/测试计划为准；历史实现、工具与测试
已移除，只在 git tag 中保留。`tc-0.0.47` 分支已在语言语义不变的前提下交付开发调试工具链
（范围见 `docs/designs/TC开发调试工具链-0.0.47.md`）与工程模型（`docs/designs/TC工程模型-0.0.47.md`）；
两份设计已达到冻结条件，G0–G11 全部通过。
当前私有入口为 `tc`/`tc-vm`/`tc-aot`；`tc --init-project` 已实现完整模板、原子写入、
回滚与身份检查；`tc --test` 已实现一层发现/筛选、fd 锚定 beneath 解析、严格侧车、
私有只读快照、fork worker、超时、有界流捕获（实际 stdout 至多 1 MiB，完整比较不变）、
  结构化结果、报告与退出映射；空 `tests/` 目录安全报告 `0 tests`。
编译器已消费 `tc.project` v1/v2、canonical 根、有序 source/include 根、工程根相对显示路径与 v2 `condition` 条件集合。
后续 0.0.51–0.0.61 开发顺序见 `docs/plans/TC开发目标规划-0.0.51-0.0.61.md`；
每个必需 gate 生成不可变回滚 tag：R0/G15 历史单 gate 使用 `gate-vX.Y.Z`，0.0.54 起所有 gate 统一使用 `gate-vX.Y.Z-g<gate>`；条件子 gate 未启动时 catalog 记为 `not_applicable` 并记录显式 N/A。正式 Release 按 R0–R4 列车批量执行，列车成员与 tag/commit 由 `docs/releases/trains.json` 统一登记，并验证所有 passed gate tag 为最终候选提交的祖先、N/A record 已绑定及最终候选的签名 Release Evidence。0.0.52 分为
G16a/G16b；0.0.53 新增 G16c 编译性能架构与算法复杂度门禁，并作为 G17 的强制前置；0.0.54 分为 G17a source root/package 模型与点号模块路径、G17b 最小枚举、G17c 条件编译与 G17d SLI/类型描述符/metadata/内部槽位代际；0.0.55 建设固定深度 Region；
0.0.56 分为 G19a 调用方缓冲 I/O 与 G19b Region 格式化；0.0.57–0.0.58 仅保留确定性中断与静态任务；
0.0.59 冻结私有目标边界；0.0.60 分为 G23a 执行事实层与 G23b VM 运行态，0.0.61 交付 G24，且 G24 只依赖 G23a。
固定缓冲区标准库、字符串标准库、核心数组、核心字符串/字面量、源码级 C FFI、通用并发及
SSA/regalloc/inline 不在主线。
0.0.48 已交付四 profile 4 KiB 对齐、运行时模块化、section GC、`D+1` 帧表、双 arena 与 S11
产物/确定性门禁，G12 PASS 并已正式发布。0.0.49 已交付字段/小结构体复制、帧/调用与浮点
快速路径，ARM32 F64 保持软件实现，G13 PASS 并已正式发布。正式发布流程见
`docs/process/TC发布流程.md`。
0.0.50 的语言标准、内联汇编与运行时 intrinsics 设计、开发测试计划已冻结，规定 AOT-only
raw asm、52 个源码 opcode、53 个内部 IR opcode、87 个诊断码与私有 intrinsics 边界。G14-A–G14-H
已通过且分支收尾完成，v0.0.50 已正式发布；标准是唯一规范权威，intrinsics registry 只使用 TC 核心类型，helper 调用方式非 ABI。
raw asm directive 边界覆盖标签、语句分隔符和块注释，对象符号审计按来源区分。
0.0.51 已交付发布编排与发布安全加固：Release gate 校验 annotated gate tag、直接查询 Release、
仅允许手动恢复 draft、有界等待 tag CI/ASan，candidate bundle 依赖 macOS host，并拒绝重复发布；
G15 PASS，v0.0.51 已正式发布。
0.0.52 G16a/G16b PASS，v0.0.52 已正式发布；active rollback tag 记录在 PhaseSpec 中。
当前开发分支为 `tc-0.0.54`；
G16c M0–M4 已完成并 PASS：SEM/IRGen 局部、成员/字段、CT/IR/标签索引、动态 AOT source-file 表、
性能遥测、Bfc 规模/拟合、正式变异与 evidence bundle 均已交付。active evidence commit 为
`9849e3f56884e9772332f6a8f2d0571094b5acd4`，annotated rollback tag 为
`gate-v0.0.53-g16c-corrective-4`；G17 的前置条件已满足。0.0.54 起使用 release catalog、
Release Evidence 和远程 tag 校验，不再创建 milestone/corrective tag。
相关入口为 `toolchain.frontend_performance_*`、`frontend.performance_*`、
`adversarial.frontend_performance`、`adversarial.frontend_performance_mutations`、`adversarial.frontend_local_index`、
`adversarial.frontend_member_index` 与 `adversarial.frontend_source_file`。

## StepCode 项目资源

StepCode 始终加载本文件；按需工作流位于 `.stepcode/`，入口见
[.stepcode/README.md](.stepcode/README.md)。

| 场景 | 资源 |
| ---- | ---- |
| 定位模块、调用链、诊断或权威文档 | `/skill:tc-architecture` |
| 新增语言、编译器、运行时、后端或工具链能力 | `/skill:add-compiler-feature` |
| 构建、选择测试、排查失败或运行确定性/性能检查 | `/skill:run-tests` |
| 代码审查、PR 审查或合并前自检 | `/skill:review-tc-code` |
| 文档、注释与收尾验证 | `/closeout` |

技能只提供工作流与路由，不是事实源。当前能力、实现限制、测试入口与计数必须从
`README.md`、`src/README.md`、`src/CONTRACTS.md` 与 `tests/README.md` 获取；
不得在技能中复制后逐渐过期。

## 当前事实

### 版本与权威文档

- 当前已交付语言标准：`docs/standards/TC语言及编译器标准-0.0.50.md`（v0.0.50 已正式发布）。
- 0.0.54 语言标准：`docs/standards/TC语言及编译器标准-0.0.54.md`（已冻结，契约 3）。
- clean-sheet 实现基线：`docs/standards/TC语言及编译器标准-0.0.46.md`；0.0.50 为其语言增量。
- 原生编译器目标设计：`docs/designs/TC原生编译器设计说明书-0.0.46.md`。
- 发布目录与证据模型：`docs/designs/TC发布目录与证据模型-0.0.54.md`；机器可读列车目录为 `docs/releases/trains.json`。

### 编译器与运行时

- 已实现：契约、LEX/SYN 与扁平 parse IR、IMPORT、名称/类型/转换/布局、静态指令形状检查、
  const_expr 形态、CFG/可达性/DI、缺返回、调用顺序/安全、安全上下文与注解矩阵、CT 求值
  （按需求值/缓存、静态初值；与 VM 共用 `runtime/semantics.c`）、IR 最终化/冻结与打印、
  IR 指令数组几何扩容（冻结 `TcBlock` 布局不变）、W 相关运行时语义核、§11.2 精确格式化、§11.3 输入、参考 VM（五区/对象与字段子对象、
  指针状态、51 个基础源码 opcode 与私有 intrinsics（raw asm 为 AOT-only）、调用/`D`、I/O、必选 trap、提交语义、checked 越界/悬垂/
  未初始化检测）、32/64 档案；W=64 AArch64 全量后端（整数/位/比较/浮点/转换、指针/
  内存/struct、全部 51 个基础 opcode、AOT-only raw asm 与私有 intrinsics lowering、AAPCS64 复合/HFA/大复合按引用/大 struct 间接返回、`fnptr`/
  `call_indirect`、多尺寸与未对齐访问、checked build、复位入口/区基址/静态 `.data`/
  ELF/禁用 ICF）；freestanding 目标运行时核与平台缝（对象表/指针状态/必选定检/checked
  shadow、确定性 I/O、分配器、trap/退出）；`aarch64-baremetal` 平台实例（PL011
  UART0 stdout 与分帧 stdin、UART1 退出记录、PSCI SYSTEM_OFF、无 semihosting）；首个 32 位目标
  `arm32-baremetal`（Cortex-M7 MPS2 AN500、AAPCS32/ILP32 softfp、独立 ARM32 后端、
  int64/float64 辅助、未对齐访问、四设备策略、`qemu-system-arm`）；第二个 32 位目标
  `riscv32-baremetal`（RV32IMAFDC、ILP32 soft-float ABI、独立 RISC-V 32 后端、
  全部 51 个基础 opcode、AOT-only raw asm 与私有 intrinsics lowering、64 位除法辅助、NS16550A UART0 stdout/stdin、semihosting
  退出记录、SiFive test finisher、`qemu-system-riscv32` virt）；`tc-aot`
  `--emit=asm|obj|elf|flat`、clang/lld/qemu 驱动、全量 VM↔AOT 差分/ABI/一致性/产物/
  确定性套件、C caller/TC caller 双向 AAPCS64/AAPCS32/RISC-V ILP32 互操作、
  生成式 ABI fuzz、实现边界/checked/规模/长跳转回归、复位入口 BSS 清零与
  far-branch 长跳转、32/64 分档案隔离、S10 长期回归语料/发布审计；ABI 参考版本、规则矩阵
  与范围限制见 `tests/conformance/abi/README.md`。代码在 `src/frontend/`、`src/ir/`、
  `src/runtime/`、`src/vm/`、`src/backend/` 与 `src/driver/`。
- 0.0.47 当前实现：工具链/语言版本拆分、三入口 CLI 契约与私有 `TcImplError` 退出码映射；
  `tc --init-project` 的完整模板、原子写入、回滚与身份检查，以及 `tc.project` v1
  解析与最近根发现 API；manifest/include/profile 消费、canonical 与显示路径分离、
  父目录 fd 锚定的模块身份、非阻塞有界源读取和 import 候选绑定；`tc --test` 的
  一层发现/筛选、fd 锚定 beneath 解析、严格侧车、私有只读快照、fork worker、超时、
  有界流捕获、结构化结果、报告与退出映射；共享确定性行表、私有 AOT `.loc`/源注释、
  最小 DWARF v4 CU 与发布前 stdio/输入/输出身份保护；VM/AOT `--dump-ir`、
  VM `--trace=ir,call,mem,io,trap`、VM/AOT `--stats`、结构化 trap 上下文与确定性观测；
  VM/AOT `--dump-linemap[=<path>]`、公开 `tc-aot --debug` 与 qemu/gdb 源级断点/单步；
  `tc-vm --gdb`（兼容 `--gdb=0`；Linux/macOS 私有 Unix socket，Linux `SO_PEERCRED`、macOS `getpeereid`）、强制 `--gdb-stdout-journal=<dir>`、
  合成 IR 地址、`target.xml`、断点/单步/继续、monitor、extended restart、可恢复 stdin 与受限写入；
  `tc-vm --gdb-elf-out=<path>` 的私有调试 ELF writer，支持 AArch64、ARM32 与
   RISC-V32 档案并经四种 profile 的真实 gdb 验证；诊断 JSONL、CMake presets（含
   `macos-dev`/`macos-dev-full`）、固定标签、统一 `tests/run.py`（含 `--exec`/`--parallel`）、
   `tests/closeout.py`、构建树 `tc-toolchain.json`
  与 `tests/toolchain.py` 工具链解析、`tc-reduce` 及三架构调试产物重复/跨根确定性。证据入口为
  `t1.observe`、`t2.debug`、`t2.gdb`、`gdb_journal.unit`、`gdb_rsp.unit`、
  `vm.gdb.protocol`、`vm.gdb.semantics`、`vm.gdb.e2e`、
  `toolchain.debug_elf`、`toolchain.g11_evidence`、`t4.diag`、`toolchain.diag_json`、
  `toolchain.presets`、`toolchain.reduce` 与 `release.t6_repro`。AOT 临时工作区
  创建/身份校验/清理由 `driver/aot_workspace.c` 私有模块负责；S1 确定性 runner
  支持 `--phase`、`--shard-index`/`--shard-count` 与进度输出，`determinism.s1_runner`
  覆盖其接口；`toolchain.performance_baseline` 提供不设时间阈值的编译/产物/
  VM/QEMU 规模报告。发布工作流对自动/手动 tag 发布统一校验并导出 commit/tag，
  构建与发布复用门禁结果，且强制校验 G11 签名证据。发布审计还强制 action SHA 固定、
  默认只读权限、禁止 `pull_request_target`/失败开放步骤、证据查询绑定 commit 与
  候选目录限定清理。`tests/adversarial/` 提供独立算术/诊断/指针 Oracle、文件身份攻击、
    发布工作流负向变异与关键源码变异测试；push/`workflow_dispatch` 的 macOS `g16-evidence`
   与 `g16c-evidence` job 生成并签名 G16a/G16b/G16c bundle，reports、stress/reproducible、G16c B1–Bfc
   与 ASan 准备 job 同 Linux matrix 并行，Release 强制验证。`UBScan` 不是仓库工作流；UBSan 已包含在
  `ASan` 工作流中。合成 `tc_ir_pc` 使用
  64 位 `uint64`，架构 pc 仍为 `code_ptr`（AArch64 64 位，ARM32/RISC-V32 32 位），
  ARM/RISC-V 的 Z0 kind=2 已被接受；ARM 客户端需 `set arm force-mode thumb`。
  §6.10 独立 `GDB Evidence` 工作流的真实签名 artifact 已通过发布审计。

### 版本交付状态

- 0.0.48 已交付运行时模块化、4 KiB/GC/根集合、`D+1` 帧表、双 arena、真实分配器对齐与 S11
  产物/确定性门禁；`tests/closeout.py --base` 提供分支提交差异空白门禁。
- 0.0.49 已交付字段/复制、帧/调用、三后端浮点快速路径与 `--opt-report`；G13 PASS，v0.0.49 已正式发布。
- 0.0.49 工程约定：性能阶段报告强制校验冻结 calibration、当前工具链与 B0 绑定；审查证据由统一 schema 采集，校验 RFC3339 时间、
  commit/SHA 精确长度与 JUnit 汇总/testcase/结果节点一致性，拒绝 SKIP、disabled、空/嵌套/仅计数
  和隐藏失败报告；测试工具从 `TC_BUILD_DIR` 发现产品二进制；root 权限负向测试切换到 `nobody`，
  缺少账户或不可遍历 fixture 均失败关闭；property 支持确定性分片，`lex_random` 保持原随机序列并报告全局 trial。
- 0.0.51 已交付发布编排与发布安全加固；G15 PASS，v0.0.51 已正式发布。
- 0.0.52 G16a/G16b 已交付核心前端内存优化、严格时间门禁、候选绑定可复现构建、W32 DI 自动化与证据 bundle v2；G16a/G16b PASS，v0.0.52 已正式发布。
- 当前门禁契约：G16 passing evidence 要求 annotated rollback tag 精确指向 evidence commit；
  长分支日志/JUnit 纳入签名 G16a/G16b bundle，G16c bundle 绑定 B0–Bfc 报告、host acceptance、正式变异与 ASan；
  最终候选另生成签名 Release Evidence，绑定所有 passed gate、`not_applicable` gate 的 N/A record、CI/ASan/G11、host matrix 与 artifact 哈希；
  Release tag 必须登记在 release catalog，本地 tag 不得作为事实源。
  CI 顶层默认 `contents: read`；AOT 工作区清理记录父目录
  fd、叶子名和目录身份，替换时返回 70 并保留替换项。

### 测试与自动化

- 测试基建：harness 在 Linux 使用 procfs、macOS 使用缓存 libproc 绑定读取进程树，保留 `ps` 回退；
  case 与清理 deadline 分离，进程/watcher join 有界，清理失败失败关闭；`harness.selftest_stress`
  与 `adversarial.harness_timeout` 覆盖高负载时序、PID 复用与快照失败。harness、determinism、
  size/layout、S9/S10 与 ABI fuzz 支持有界 `--jobs`；mutation 使用定向增量构建并验证目标更新；
  `TC_TEST_METRICS=1` 输出观测性耗时与子进程计数。CTest 通过 `TC_TEST_JOBS` 与默认资源规格
  避免嵌套并发；`tests/acceptance.py` 提供确定性分片、身份绑定续跑、JUnit/JSON 证据与聚合，
  `tests/tools/acceptance_report.py` 提供耗时分位数和基础设施超时校准建议，不改变语义 deadline 或性能阈值。
- CI 分层：PR 通过 `tests/tools/test_impact.py` 运行 fast 与受影响测试，共享契约、CMake、测试基建或工作流变更自动回退全量，且全量回退使用单批 CTest；push/`workflow_dispatch` 复用校验过的 Linux Release statistics build，core 运行 4 个 correctness 与 4 个固定 evidence 分片，gates 运行 2 个分片；Linux core 排除绑定 macOS B0 工具链的 `frontend.memory_time` 与 G16c host-bound 性能测试，macOS 生成隔离 acceptance、B1–Bfc 报告与 ASan 证据，Linux 按 macOS build artifact 身份校验后合入 G16a/G16b/G16c bundle；ASan core 排除要求非 sanitizer Release 候选的 `frontend.memory_reproducible` 与 host-only 性能测试集合；macOS build、host、隔离长分支证据与 G16/G16c 准备合并为单个 job，避免多次获取 hosted runner，最终 bundle 在 Linux 组装、签名和上传；core/evidence/gates 使用 1500/1500/900 秒软预算并生成 `timing.json`。性能、longterm 和扩展 fuzz 由独立 nightly 工作流运行，长分支由 macOS 隔离证据与 Release 独立复跑覆盖。
- macOS 日常验证：`python3 tests/run.py --preset macos-dev --parallel` 运行 Release statistics fast 套件，构建与 CTest 最多 4 路并行；`python3 tests/run.py --preset macos-dev-full --parallel` 使用独立构建、内部 2 并发与 CTest 2 路并行，并自动构建 `<build-dir>-time` 的 Stats OFF 伴随构建供 G16c 观测报告使用。完整套件不盲目拉高 CTest 并发，避免 QEMU 资源争用。
- 自动化流程：每次实现默认评估并补齐对抗覆盖；PR 运行 fast/受影响对抗，候选与分支收尾运行全套对抗测试，并执行 `review-tc-code`
  自审；审查以 `src/**/*.c` 与 `src/**/*.h` 实现代码为主，Python 脚本仅作为测试、证据与工具链支撑。
   `tests/closeout.py` 默认验证并复用身份匹配的 acceptance gates 证据，再执行 51 项收尾检查；其中 48 项复用 CTest 证据，3 项独立审计有界并行。gates 与收尾检查均逐项保存证据，中断后可用同一命令续跑。`--phase static` 仅跑收尾检查，`--no-reuse-gates` 与 `--no-resume-static` 分别强制重跑对应门禁；`tests/acceptance.py --mode auto` 对全量运行使用逐项 CTest 调度、逐项 checkpoint 和身份绑定续跑，`--max-seconds` 可在项与项之间让出、延后历史耗时超过剩余预算的长项并终止超预算的当前子进程，CI/ASan/Release 与 PR 模板同步强制。

### 发布加固与当前开发

- 0.0.50 发布门禁加固：raw asm literal pool 与 mapping symbol 来源审计、mapping token 注释/字符串区分、ELF REL addend、raw-line/label/range/token 索引化与规模回归已实现；CI 必需工具和 inline asm fixture tracked 检查失败关闭；性能环境 B0 只允许在冻结迭代数之上校准。
- 0.0.50 实现安全边界：布局/帧/临时区/参数拷贝不回绕，VM 字段访问检查对象区间；导入闭包、诊断数量、成员/字段/标签查重和二进制测试侧车均有显式预算；`tc --test` 拒绝非目录 `tests` 根与 socket 命名项并失败关闭；GDB 仅接受同 UID/GID 对端，跨用户拒绝由 CI 特权作业强制执行。
- 0.0.51 已正式发布：Release gate 校验 annotated gate tag、直接查询 Release、仅允许手动恢复 draft、等待 tag CI/ASan，candidate bundle 依赖 macOS host，并拒绝重复发布。
- 0.0.52 已正式发布：G16a/G16b PASS，active rollback tag 记录在 PhaseSpec 中。
- 0.0.53 G16c 已 PASS：M0–M4 全部完成，active evidence commit 为 `9849e3f56884e9772332f6a8f2d0571094b5acd4`，annotated rollback tag 为 `gate-v0.0.53-g16c-corrective-4`；`e621cff2`/`gate-v0.0.53-g16c` 保留为历史证据。
- 0.0.54 发布重构已接入 Release Evidence 自动创建 tag/发布；Release Evidence 模式通过 `TC_RELEASE_MACOS_RUNNER` 选择专用 macOS runner，未设置时回退 `macos-15`。
- 0.0.54/G17 M0 已冻结，M1a/G17a 已关闭；M1b/G17b 已实现枚举 SYN/SEM/CT/IR lowering、四个枚举诊断、W32/W64 与四 AOT profile 一致性，六项聚焦 CTest、独立 Oracle、`G17-MUT-14`–`G17-MUT-18` 正式变异、本地全量 CTest、closeout 与全套对抗验证通过。扩展对抗覆盖全部底层类型、符号/后缀/范围、const_expr、哈希碰撞、跨模块 CT 启动顺序、精确诊断位置、比较/switch/sizeof 与四 profile AOT ABI 边界。annotated gate tag `gate-v0.0.54-g17b-r2` 已创建；签名 CI evidence 已通过，catalog 中 G17b 为 passed。枚举 `switch` 按底层整数映射，裸指针不承诺地址复用后的 provenance；M2/G17c 条件编译与 M3–M5/G17d 动态内存契约已冻结，产品行为尚未实现。Gate/Phase/Release Evidence 已分层，`g17_evidence.py`/`gate_evidence.py`/`release_gate_evidence.py` 提供语义校验，catalog 支持条件 gate `not_applicable` 与 N/A artifact。

- 0.0.54/M2 G17c 产品行为已实现：封闭条件环境、`cond_expr`、directive/Token 选择、条件导入、manifest/CLI 条件输入、AOT/`tc --test`/`tc-reduce` 同步、原始 span 与四个条件诊断均已落地；独立 Oracle 与 `G17-MUT-19`–`G17-MUT-24` 正式变异通过。未创建 G17c gate tag，gate 尚未关闭。

### 实现边界与门禁

- 版本：0.0.54 工具链、0.0.54 语言与契约 3 已落地；G17a/G17b/G17c 产品行为已实现，G17d 尚未实现。工具链版本不参与语言契约检查。
- 实现语言：严格 C11（`CMAKE_C_EXTENSIONS=OFF`）；宿主构建要求 Clang，工具要求 POSIX 2008。
  编译器扩展与平台接口见 `src/CONTRACTS.md`。
- 未实现：可选优化管线（SSA/regalloc/内联）；0.0.46 基线保持零 pass。
- 门禁：G0–G15 PASS；G16a/G16b/G16c PASS；
  0.0.48、0.0.49、0.0.50、0.0.51、0.0.52 均已正式发布。
   默认构建注册 CTest 总数 191（fast 104）；`TC_FRONTEND_MEMORY_STATS=ON` 统计构建注册 207 项。收尾包含 2 项自动门禁与 51 项收尾检查（48 项复用 CTest 证据、3 项独立审计并行）。
   PR 运行 fast/受影响测试；push/`workflow_dispatch` 在 Linux 运行完整 core/gates/closeout，macOS 运行并行 fast、代表性 AOT 冒烟、隔离长分支与 G16c host-bound 性能证据；长分支日志/JUnit 纳入签名 G16a/G16b bundle，Release 仍独立复跑；Release tag 不重复完整矩阵。默认对抗套件注册 29 项（19 fast、10 slow），统计构建注册 30 项（19 fast、11 slow）；按 `adversarial.*` 选择执行时另含 1 个 fixture setup，默认共 30 项、统计共 31 项，见 `docs/gates/README.md`。
- 诊断码：0.0.54 表为 95 个（80 `TC_CE_*` + 15 `TC_RE_*`）；asm 专用诊断、四个枚举诊断与四个条件编译诊断均已实现发射。
- 32/64 位均为目标；`usize`/`isize` 为平台字长类型。
- 不提供 C 宿主公共库、嵌入 API/ABI；不要重新引入。三个入口只链接私有静态 `tc_core`。
- 实现级退出码只由 `tc_impl_error_exit` 映射：OK→0、USAGE→2、IO/UNAVAILABLE/OOM→70、
  INTERNAL→71；源/输出 IO、能力不可用与实际 OOM 不得映射为 71。
- 文档化实现上限：单源文件 4 MiB、单 Token 16 KiB（源码与运行时输入）、
  CT 常量镜像 64 MiB、类型/块嵌套 256 层、导入闭包 8192 个模块/256 层深度、
  诊断 4096 条；超出是 `tc_error_internal`（退出 71），不是语言诊断。
  `tc --test` 的 `stdout.bin`/`stdin.bin` 各最多 64 MiB，超出为用法错误（退出 2）。
  AOT 还检查 `frame_total*(D+1) <= stack_size`（VM 宿主帧不受此限），ARM32 代码窗口
  1 MiB；单函数 30000 指令有 far-branch 回归，更大规模受宿主/工具链资源影响，
  不纳入门禁。

## 工作规则

1. **先读文档，再动骨架**：语义/诊断以标准为准，架构以设计说明书为准。
   **实现证据优先硬约束**：文档只定义义务，不构成实现证据。禁止从文档表格、字段名或编号关系
   直接外推源码、fixture、manifest、测试期望或产品行为；任何 `PASS`/准入结论必须由真实文件、
   可执行 harness、独立探针或产品测试锚定，并注明证据等级。完整判定、停止条件与审查清单见
   [.stepcode/constraints/implementation-evidence.md](.stepcode/constraints/implementation-evidence.md)。
2. **不要恢复旧实现**：不得从 git 历史或旧分支复制旧实现；0.0.46 按设计重写。
3. **标准规范不得反向依赖过程性文档或产物**：语言标准规范必须自包含，不得引用开发计划、
   门禁报告、测试计划、审计记录、CI、Release、Evidence 或具体源码、二进制、报告作为语义、
   诊断或合规依据；这些过程材料只能引用标准，不能反向定义或约束标准。
4. **文档改动最小化**：只改相关章节；不要凭旧实现行为反推语义。
5. **每版本单一 gate 文档**：`docs/gates/` 下每个版本只能保留一份 gate 文档；子 gate、子阶段和条件项必须作为该文档内的章节，不得另建独立文档。多 gate 版本使用父 gate 名称命名，例如 `TC-G0-G10门禁报告-0.0.46.md` 与 `TC-G16门禁报告-0.0.52.md`。
6. **32/64 同时考虑**：`usize`/`isize`、`sizeof`、`bitcast`/`trunc`、布局与诊断的字长差异
   必须显式处理。
7. **构建与测试**：`cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang && cmake --build .tmp/build && ctest --test-dir .tmp/build --output-on-failure`。
   CTest 将 `TMPDIR` 固定为项目 `.tmp/`；临时测试脚本、fixture 与编译产物均置于 `.tmp/`，
   版本控制测试源仍位于 `tests/`。不得提交 `build/`、`.tmp/` 或生成物。
   `--syntax-only`/`--sem-only`/`--static-only` 都是部分检查，退出 0 不表示程序有效；
   `--static-only` 含 CT 与 IR 最终化。普通 `tc-vm` 调用执行参考 VM（正常退出 0，
   trap 退出 1）；普通 `tc-aot` 调用发射目标汇编，`--emit=asm|obj|elf|flat` 经
   clang/lld 生成产物；`--profile=` 选择 `aarch64-linux-user`/`aarch64-baremetal`/
   `arm32-baremetal`/`riscv32-baremetal`（`w32` 仅 VM 静态档案），`--device=` 覆盖
   平台实例设备策略；
   无后端/工具链映射的档案显式退出 70 且不发布错误产物。不得把部分能力写成“已支持”。
   S7/S8/S9/S10 差分/工具链测试默认要求 `clang`、`llvm-ar`、`ld.lld`、
   `qemu-system-aarch64`、`qemu-system-arm` 与 `qemu-system-riscv32`；P4a DWARF 校验另需
   `llvm-dwarfdump`，T2/T3 真实 gdb 冒烟另需 `gdb`（或 `gdb-multiarch`）；缺失时配置失败。
   `-DTC_ENABLE_AOT_TESTS=OFF` 只关闭 lld/qemu 测试项；运行时构建仍需 clang 与
   llvm-ar（或对应 target ar），且不用于门禁。
   S1 长测试可用 `--phase`、`--jobs` 与分片做本地反馈，但不得替代完整 `determinism.s1`；
   性能报告只记录观测，不得把时间或 RSS 当成未约定的门禁阈值。
   对抗测试入口为 `ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure`；
   其中 `adversarial.backend_efficiency_m2`、`adversarial.backend_efficiency_m4`、
    `adversarial.mutation`、`adversarial.inline_asm`、`adversarial.runtime_layout`、
    `adversarial.frontend_performance`、`adversarial.frontend_performance_mutations`、
    `adversarial.frontend_source_file` 与 `adversarial.module_path` 为 slow，其余 19 项为 fast。发布工作流变更还必须通过
   `adversarial.release_workflow` 与 `release.s10_audit`，不得绕过签名证据门禁。
8. **临时文件隔离**：所有临时测试脚本、数据、fixture、日志与编译产物必须保存在项目根目录下的
   `.tmp/` 中；不得使用系统临时目录或其它项目外位置，避免污染系统目录。
9. **对抗与审查默认强制**：每次实现都必须评估是否新增或更新 `tests/adversarial/` 覆盖；
   语义、运行时、后端、工具链、文件身份或发布门禁变更不得以 N/A 跳过。PR 运行 fast/受影响对抗，
   候选与分支收尾运行 `ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure`，并按
   `/skill:review-tc-code` 审查本次 diff。候选/收尾自动执行全套对抗、自审与
   `tests/closeout.py` 的 `git diff --check`，无需用户再次输入 `/closeout` 或其它提醒。
10. **提交信息**：`docs(0.0.54): ...` 或 `chore(0.0.54): ...`。
11. **代码注释边界**：注释只解释代码本身、引用标准/设计条款或自包含事实；不得引用阶段编号、
   门禁报告、测试计划或审计结果。测试用例 id 只用于测试/覆盖追溯。
12. **收尾即清理**：每个阶段或分支收尾必须执行下方“收尾工作”；文档清理是门禁的一部分，
   不是可选的整理工作。
13. **正式发布**：必须遵循 `docs/process/TC发布流程.md`；最终候选提交、签名 Release Evidence、master、tag 与
    Release 必须一致。未关闭当前 gate 不得启动其依赖的下一 gate；未完成当前列车不得启动下一列车。
14. **语言标准自包含审查**：审查任何版本的语言标准时，只能以被审标准正文及其明确引用的国际标准或正式规范为
    依据；不得用设计文档、开发计划、PhaseSpec/schema、实现代码、测试、旧版本标准、门禁报告或审计记录补足、
    反向解释或裁定语义。标准自身未定义、冲突或不可判定的内容，必须作为标准问题报告，不得借助外部文档掩盖。

## 收尾工作

阶段/分支收尾按以下清单执行，顺序固定：

1. **冻结规范文档**：不改标准、设计、测试计划的语义条款；只允许修正链接或必要的
   交叉引用。
2. **清理过程/历史内容**：从 README、AGENTS、CONTRIBUTING、CHANGELOG、`docs/gates/`、
   `src/README.md`、`src/CONTRACTS.md`、`tests/*/README.md` 等非规范文档中删除：
   - 逐轮审计、首轮/复核、勘误、B1/B2/B3/B4 编号与修复日志；
   - reviewed commit、evidence version、环境快照与逐轮实测记录；
   - 把 GitHub Release、CI、Issue 或在线页面作为语义/验收权威的表述；外部记录只用于发布溯源；
   - 按日期堆叠的迭代 changelog 条目、过期的阶段状态/计数；
   - 已被当前实现取代的约定或“历史实现如何做”的叙述。
   详细过程保留在 git 历史中，不进入分支文档。
3. **收敛门禁记录**：`docs/gates/` 只保留 G 状态表与每版本一份 gate 文档；子 gate、子阶段和条件项作为文档内章节保留。每份 gate 文档只包含当前结论、范围、证据入口、复现命令与当前限制，不得复述审计过程。
4. **归并当前约定**：仍影响实现的诊断位置、边界裁定、已知限制与后续阶段移交事项写入
   `src/CONTRACTS.md`，不留在门禁过程记录中。
5. **同步当前状态**：更新 README/AGENTS/CONTRIBUTING/文档地图/测试 README 的当前能力、
   测试计数、门禁状态与链接；CHANGELOG 按发布版本收敛为当前条目。
6. **全量验证**：先执行
   `cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang && cmake --build .tmp/build && ctest --test-dir .tmp/build --output-on-failure`，
   再运行 `python3 tests/closeout.py --build-dir .tmp/build`；该命令默认验证并复用身份匹配的 acceptance gates 证据（不匹配或缺失时执行原始 gates），
   `git diff --check HEAD` 与全套 `adversarial.*` CTest，再完成下列 51 项收尾检查；gates 与收尾检查均支持中断后续跑，已完成 gates 时可用 `--phase static`，需要强制重跑原始门禁时使用 `--no-reuse-gates`，需要强制重跑收尾检查时使用 `--no-resume-static`；
   并确认 `tests/conformance/static/*_cases.py --check`、
   `tests/conformance/runtime/s6_cases.py --check`、
   `tests/conformance/static/s6_static_cases.py --check`、
   `tests/conformance/diff/s7_cases.py --check`、`tests/conformance/diff/s7_fuzz.py --check`、
   `tests/conformance/abi/s7_abi_cases.py --check`、
   `tests/conformance/tools/s7_toolchain_cases.py --check`、
   `tests/conformance/tools/s7_static_parity.py --check`、
   `tests/determinism/s7_determinism.py --check`、
   `tests/conformance/diff/s8_cases.py --check`、`tests/conformance/abi/s8_abi_cases.py --check`、
   `tests/conformance/abi/s8_interop_cases.py --check`、`tests/conformance/diff/s8_*_fuzz.py --check --seeds 64`、
   `tests/conformance/checked/s8_checked_cases.py --check`、
   `tests/conformance/tools/s8_static_fuzz.py --check`、
   `tests/conformance/consistency/s8_consistency_cases.py --check`、
   `tests/conformance/tools/s8_artifact_cases.py --check`、
   `tests/determinism/s8_determinism.py --check`、
   `tests/conformance/platform/s9_baremetal_cases.py --check`、
   `tests/conformance/platform/s9_arm32_cases.py --check`、
   `tests/conformance/abi/s9_arm32_interop.py --check`、
   `tests/conformance/abi/reverse_interop_cases.py --check`、
   `tests/tools/abi_mutation_audit.py --check`、
   `tests/tools/s9_capacity_report.py --check`、
   `tests/tools/s9_softfloat_audit.py --check`、
   `tests/conformance/tools/s9_static_parity.py --check`、
   `tests/conformance/platform/s9_profiles.py --check`、
   `tests/determinism/s9_determinism.py --check`、
   `tests/conformance/platform/s10_riscv32_cases.py --check`、
   `tests/conformance/platform/s10_limits_cases.py --check`、
   `tests/conformance/abi/s10_riscv32_interop.py --check`、
   `tests/conformance/abi/s10_reverse_interop.py --check`、
   `tests/conformance/abi/s10_abi_fuzz.py --check --seeds 32`、
   `tests/conformance/tools/s10_static_parity.py --check`、
   `tests/conformance/tools/s8_static_fuzz.py --check --profile=riscv32-baremetal`、
   `tests/conformance/tools/s10_frontend_scale.py --check`、
   `tests/conformance/checked/s10_checked_cases.py --check`、
   `tests/conformance/platform/s10_long_branch.py --check`、
   `tests/conformance/longterm/s10_longterm.py --check`、
   `tests/determinism/s10_determinism.py --check`、
   `tests/tools/s10_release_audit.py --check`、
   `tests/golden/validate.py`、
   `tests/golden/run.py .tmp/build/src/driver/tc-vm`、`tests/traceability/coverage.py --check`
   与 `tests/tools/docs_cleanup_check.py` 均通过。
7. **提交与洁净**：以 `docs(0.0.54): ...` 提交清理结果；确认 `git status` 干净，
   `build/`、`.tmp/` 与生成物未入库。

`docs.cleanup`（`tests/tools/docs_cleanup_check.py`）是上述清理的固定门禁：
出现审计/勘误/commit pin、门禁记录超长或 changelog 版本重复时失败。

## 导航

| 需求 | 位置 |
| ---- | ---- |
| 语言语义 / 诊断 / 平台档案 | 0.0.50 使用 `docs/standards/TC语言及编译器标准-0.0.50.md`；clean-sheet 实现基线见 `docs/standards/TC语言及编译器标准-0.0.46.md` |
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
| 测试工具链环境 / 手工执行 / 收尾 | `tests/toolchain.py`、`tests/run.py --exec`/`--parallel`、`macos-dev`/`macos-dev-full`、`tests/closeout.py`；清单由 CMake 生成为构建树 `tc-toolchain.json` |
| 工程名称 / manifest / 初始化 / 路径 | `src/project/name.h`、`manifest.h`、`init.h`、`paths.h`；P1 测试入口 `project.manifest`/`project.init`/`project.init_fault`，P2 入口 `project.paths_unit`/`project.paths`/`project.paths_aot` |
| 工程测试 runner / `tc --test` | `src/driver/test_runner.h`、`test_runner.c`；P3 入口 `project.test_runner` |
| 共享行表 / AOT 调试信息 | `src/ir/linemap.h`、`linemap.c`、`src/driver/aot_driver.c`；P4a 入口 `linemap.unit`/`p4a.debug`，T2 入口 `t2.debug`/`t2.gdb` |
| VM 调试 ELF / GDBstub | `src/vm/debug_elf.h`、`debug_elf.c`、`gdb.h`、`gdb.c`、`gdb_rsp.h`、`gdb_rsp.c`、`gdb_journal.h`、`gdb_journal.c`；P4b 入口 `toolchain.debug_elf`，T3 入口 `gdb_journal.unit`/`gdb_rsp.unit`/`vm.gdb.protocol`/`vm.gdb.semantics`/`vm.gdb.e2e` |
| G11 证据 / 发布审计 | `tests/tools/g11_evidence.py`、`s10_release_audit.py`；入口 `toolchain.g11_evidence`、`release.audit_selftest`、`release.s10_audit`；发布工作流约束见 `src/CONTRACTS.md` |
| G16 证据 / 前端内存 | `tests/tools/frontend_memory_contract.py`、`frontend_memory_evidence.py`、`frontend_memory_attestation.py`、`frontend_memory_reproducible.py`、`frontend_memory_stage_reports.py`；入口 `toolchain.frontend_memory_*`、`frontend.memory_*`、`adversarial.frontend_memory` |
| 对抗审查证据 schema | `docs/gates/schemas/adversarial-review-evidence.schema.json`、`tests/tools/review_evidence_collect.py`、`tests/tools/review_evidence_check.py`；校验身份、时间、commit/SHA、JSON/JUnit/worktree 与输出身份完整性，由 `toolchain.presets` 与 `release.s10_audit` 消费 |
| VM/AOT 观测 | `src/driver/observe.h`、`observe.c`、`src/vm/observe.h`、`observe.c`、`src/backend/common/emit_stats.h`、`emit_stats.c`；T1 入口 `t1.observe` |
| 诊断 JSON / 测试基建 / 可复现发布 | T4 入口 `t4.diag`/`toolchain.diag_json`；T5 入口 `toolchain.presets`/`toolchain.reduce`；T6 入口 `release.t6_repro` |
| 实现模块边界 | `src/README.md` |
| 冻结契约与实现约定 | `src/CONTRACTS.md` |
| 前端接口 | `src/frontend/parse.h`、`lex.h`、`input.h`、`module.h`、`sem.h`、`ct.h` |
| CT/IR 实现约定 | `src/CONTRACTS.md`（CT 顺序/缓存/错误映射、对象布局、IR 操作数） |
| IR 打印 | `src/ir/print.h`、`src/ir/print.c` |
| 运行时语义核 / 格式化 / 输入 | `src/runtime/semantics.h`、`format.h`、`input.h` |
| AArch64 后端 / 目标映射 | `src/backend/aarch64/emit.h`、`emit.c`、`platform_semihost.c`、`platform_baremetal.c`、`start.S`、`link.ld`；`src/backend/common/toolchain.h` |
| ARM32 后端 / 平台 | `src/backend/arm32/emit.h`、`emit.c`、`emit_abi.c`、`emit_ops.c`、`rt_helpers.c`、`aeabi.c`、`platform_mps2.c`、`start.S`、`link.ld` |
| RISC-V 32 后端 / 平台 | `src/backend/riscv32/emit.h`、`emit.c`、`emit_abi.c`、`emit_ops.c`、`rt_helpers.c`、`compiler_rt.c`、`platform_virt.c`、`semi.S`、`start.S`、`link.ld` |
| AOT source-file 表 | `src/backend/common/source_files.h`、`source_files.c`；入口 `frontend.performance_unit`、`frontend.performance_source_files`、`adversarial.frontend_source_file` |
| freestanding 运行时核 / 平台缝 | `src/backend/common/runtime_core.c`、`runtime_memory.c`、`runtime_input.c`、`runtime_scalar.c`、`io_*.c`、`rt_abi.h`、`rt_platform.h`；`src/backend/{aarch64,arm32,riscv32}/platform_*.c` |
| AOT 工具链驱动 | `src/driver/aot_driver.h`、`aot_driver.c`；私有临时工作区 `src/driver/aot_workspace.h`、`aot_workspace.c`；`src/driver/cli.h` |
| VM 接口 / 内存对象 / 解释器 | `src/vm/vm.h`、`src/vm/internal.h`、`src/vm/memory.c`、`src/vm/interp.c` |
| 测试基建 | `tests/README.md` |
| Harness 超时、清理与压力回归 | `tests/harness/README.md`、`tests/harness/selftest_stress.py`、`tests/adversarial/harness_timeout_adversary.py` |
| S1 确定性分片 / 性能基线 | `tests/determinism/s1_determinism.py`、`s1_determinism_unit.py`；`tests/tools/performance_baseline.py`；入口 `determinism.s1_runner`/`toolchain.performance_baseline`；`--jobs` 与 `TC_TEST_METRICS=1` 见 tests README |
| 对抗测试 / 变异测试 | `tests/adversarial/README.md`；入口 `adversarial.semantics_oracle`/`adversarial.diagnostics`/`adversarial.pointer_state`/`adversarial.filesystem`/`adversarial.release_workflow`/`adversarial.runtime_size`/`adversarial.mutation`/`adversarial.runtime_layout` |
| 门禁状态 | `docs/gates/README.md` |
| 文档收尾检查 | `tests/tools/docs_cleanup_check.py`（`docs.cleanup`） |
| 一致性用例表 | `tests/conformance/static/s1_cases.py`、`s2s3_cases.py`、`s4_cases.py`、`s5_cases.py`、`s6_static_cases.py`；`tests/conformance/runtime/s6_cases.py` |
| S7 差分 / ABI / 工具链 | `tests/conformance/diff/s7_cases.py`、`s7_fuzz.py`；`tests/conformance/abi/s7_abi_cases.py`；`tests/conformance/tools/s7_toolchain_cases.py`、`s7_static_parity.py`；`tests/determinism/s7_determinism.py` |
| S8 全量差分 / ABI / checked / 一致性 / 产物 | `tests/conformance/diff/s8_cases.py`；`tests/conformance/abi/s8_abi_cases.py`；`tests/conformance/abi/s8_interop_cases.py`；`tests/conformance/diff/s8_*_fuzz.py`；`tests/conformance/checked/s8_checked_cases.py`；`tests/conformance/tools/s8_static_fuzz.py`；`tests/conformance/consistency/s8_consistency_cases.py`；`tests/conformance/tools/s8_artifact_cases.py`；`tests/determinism/s8_determinism.py` |
| S9 freestanding / ARM32 | `tests/conformance/platform/s9_baremetal_cases.py`；`tests/conformance/platform/s9_arm32_cases.py`；`tests/conformance/abi/s9_arm32_interop.py`；`tests/conformance/tools/s9_static_parity.py`；`tests/conformance/platform/s9_profiles.py`；`tests/determinism/s9_determinism.py` |
| S10 RISC-V / 长期回归 / 发布审计 | `tests/conformance/platform/s10_riscv32_cases.py`、`s10_limits_cases.py`；`tests/conformance/abi/s10_riscv32_interop.py`、`s10_reverse_interop.py`、`s10_abi_fuzz.py`；`tests/conformance/tools/s10_static_parity.py`、`s10_frontend_scale.py`；`tests/conformance/checked/s10_checked_cases.py`、`tests/conformance/platform/s10_long_branch.py`；`tests/conformance/longterm/s10_longterm.py`；`tests/determinism/s10_determinism.py`；`tests/tools/s10_release_audit.py` |
| ABI 规则矩阵 / 双向互操作 | `tests/conformance/abi/README.md`；`tests/conformance/abi/s8_interop_cases.py`；`tests/conformance/abi/s9_arm32_interop.py`；`tests/conformance/abi/reverse_interop_cases.py` |
| ABI mutation / 容量 / 软浮点审计 | `tests/tools/abi_mutation_audit.py`；`tests/tools/s9_capacity_report.py`；`tests/tools/s9_softfloat_audit.py`（手动工具，不进入 ctest） |
| 运行时 golden | `tests/golden/w32/`、`tests/golden/w64/`、`tests/golden/run.py` |
| 文档地图 | `docs/README.md` |
| StepCode 技能 / 收尾提示词 | `.stepcode/README.md` |
| 贡献 / 安全 | `CONTRIBUTING.md` / `SECURITY.md` |
