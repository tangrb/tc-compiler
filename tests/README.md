# Tests

测试层级、覆盖清单与门禁要求见
[TC 开发测试计划 0.0.46](../docs/plans/TC开发测试计划-0.0.46.md)；当前门禁状态见
[门禁状态](../docs/gates/README.md)。

0.0.47 当前套件覆盖三入口 CLI 契约、OOM 与输出/报告失败、工程模型、路径身份、
`tc --test`、共享行表、VM/AOT 观测、诊断 JSONL、GDB RSP、调试 ELF、测试基建与
可复现发布。工程模型回归包括 manifest/根发现、初始化模板与故障回滚、canonical/
显示路径、模块身份、非阻塞有界读取、严格侧车、私有快照、fork worker、超时、
流捕获、结构化结果与退出映射；调试回归包括共享 JSON v3 行表、`.loc`/源注释与
DWARF v4、VM 合成地址、真实 qemu/gdb 断点与单步、原子 stdout journal、可恢复
stdin、四种档案的调试 ELF、GDB 协议与语义；发布回归覆盖产物布局、跨根确定性、
证据校验与发布审计。发布回归同时校验自动/手动 tag 发布的 commit/tag 绑定、签名证据
双文件要求、门禁输出复用与审计失败关闭；还校验 action SHA 固定、默认只读权限、
禁止 `pull_request_target`/失败开放步骤、证据查询绑定 commit 与候选目录限定清理。
`vm.gdb.protocol` 当前为 451 checks。
性能与规模基线记录编译、产物大小、VM/QEMU 执行和 RSS 高水位，不设置时间或内存阈值。
`toolchain.presets` 还负责严格 C11/POSIX 静态守卫：校验 CMake 与目标运行时编译模式、
局部特性测试宏、`realpath` 的 X/Open 700 声明、禁用接口、非 format/冻结 section attribute，以及
构建树工具链清单与 `tests/run.py --exec` 的失败关闭行为。
所有临时脚本、fixture 与编译产物置于项目 `.tmp/`，版本控制测试源仍位于 `tests/`。
T3 的 journal/RSP/协议/语义测试为 `unit`/`toolchain`/`slow`，`vm.gdb.e2e` 为
`unit`/`toolchain`/`aot` 且不属于 fast。上述入口依据
[工程模型 §9.1](../docs/designs/TC工程模型-0.0.47.md)与
[工具链 §7.1](../docs/designs/TC开发调试工具链-0.0.47.md)验收；未注册项不得作为当前套件或
PASS 证据。

0.0.48 的固定语料已登记在 `fixtures/runtime_size/`，对应
[开发测试计划](../docs/plans/TC开发计划-0.0.48.md)与
[运行时模块化设计](../docs/designs/TC运行时模块化设计-0.0.48.md)。当前入口包括
`toolchain.runtime_size_fixtures`、`toolchain.size_baseline`、`toolchain.runtime_layout`、
`toolchain.arena_prototype`、`runtime.unit`、`runtime.allocator`、`conformance.s11_artifact`、
`conformance.s11_runtime_alloc` 与 `determinism.s11`，覆盖 fixture/侧车追溯、四 profile ELF/归档
解析、4 KiB/GC/根集合、模块闭包/helper 隔离、`D+1` 帧表、双 arena、Token/replay、真实分配器
与 S11 产物/确定性。0.0.48 已正式发布且 G12 PASS；发布流程见
[TC 发布流程](../docs/process/TC发布流程.md)。

0.0.49 后端执行效率设计与开发测试计划已冻结，fixture 根目录为
`fixtures/backend_efficiency/`。当前入口包括 `toolchain.backend_efficiency_*`、
`backend.opt_facts`、`backend.frame_analysis`、`backend.report`、`backend.execution`、
`backend.asm_shape`、`backend.frame_abi`、`backend.float_fuzz`、`backend.report_cli` 与
`backend.perf`，覆盖字段/复制、帧/调用、四 profile 浮点 fuzz、`--opt-report`、FP 状态和
动态指令/ELF 测量；0.0.49 已正式发布且 G13 PASS。

0.0.50 的语言标准、内联汇编与运行时 intrinsics 设计、开发测试计划已冻结，FD–M4 与 G14 PASS，v0.0.50 已正式发布。
`fixtures/inline_asm/` 使用 schema 2，从 50 个 case、135 个真实源码/descriptor 与 sidecar 生成 manifest，覆盖 100 项结构要求并登记诊断位置样本，
逐 fixture 校验契约、selector/profile、VM/intrinsic 执行模式、正向 allowlist、导入闭包、stdout/终止性与诊断位置。
当前准入入口为 `toolchain.inline_asm_fd`、`toolchain.inline_asm_m0a`、`toolchain.inline_asm_b0`、
`adversarial.inline_asm_gate` 与 `adversarial.inline_asm_m0b`。`toolchain.implementation_evidence` 校验实现证据优先约束及其接线。
`frontend.inline_asm` 覆盖 113 个冻结子用例与 37 个扩展对抗样本；`ir.asm_intrinsics` 覆盖 51 个有效 fixture、字段输出、负立即数、256 标签规模与确定性。
`backend.inline_asm_shape`、`backend.asm_execution`、`conformance.s12_inline_asm`、`determinism.s12` 与 `adversarial.inline_asm` 覆盖三 profile 执行、clobber/ABI、大偏移写回、literal pool/mapping symbol/跨 section 对象审计、DWARF 与确定性。
`runtime.intrinsics` 覆盖 12 个冻结 intrinsic-IR 子用例、四 profile、checked/O2、损坏/缺失/错配/非零扩展负向测试；write 使用 `uint64` 零扩展位模式，顶层 `br_if` EOF 显式生成 platform exit。
`adversarial.security_hardening` 覆盖巨型布局失败关闭、导入/诊断预算、100k 成员与 20k 标签线性查重、二进制侧车上限和 GDB 同用户/跨用户访问；对应实现契约见 `src/CONTRACTS.md`。跨用户负向检查在普通非 root CTest 中明确记为 `NOT_RUN`，并由 CI 的 `test-gdb-peer` 特权作业通过 `--require-cross-user` 强制执行；子进程必须先证明已降权且连接已到达 peer 校验，连接失败或降权失败不计为拒绝证据。

审查证据由 `tools/review_evidence_collect.py` 按统一 schema
采集，支持 CTest JUnit、构建树工具链清单和产物哈希；身份强制绑定当前 origin/branch/HEAD，
JSON 重复键/非有限数、JUnit 重复 testcase/多结果节点、SKIP、disabled、空/嵌套/仅计数套件、隐藏失败节点、
矛盾结果计数、dirty readiness 与输出/输入别名均失败关闭。权限负向测试在 root 下通过
`harness/privilege.py` 切换到 `nobody` 执行；缺少账户、fixture 不可遍历或降权失败均失败关闭，非 root 执行保持不变，
`toolchain.presets` 运行 UID selftest，不以 SKIP 跳过。
性能阶段报告在测量前校验冻结 calibration、当前工具链与基线的摘要/provenance 绑定；环境 B0 只允许在冻结迭代数之上增加迭代，以保持动态指令目标与 1% startup 上限，并用同一组迭代数比较 B0/Bf。报告绑定 stage/measurement 脚本摘要，失败时也保留完整测量报告。
`tests/toolchain.py` 从 `TC_BUILD_DIR/src/driver` 发现 `tc`/`tc-vm`/`tc-aot`/`tc-reduce`。
LEX fuzz 使用 `TC-FZ-LEX-0001`～`0008` 共 8 个确定性分片，每片 25 trials、统一 seed；
适配器保持原 200 trials 随机序列，counterexample 记录全局 trial 与分片身份。

0.0.49 聚焦回归可先运行工具/报告与后端入口，再运行完整套件：

```sh
ctest --test-dir .tmp/build --output-on-failure \
  -R '^toolchain\.backend_efficiency_(manifest|report|fp|fp_state|perf)$'
ctest --test-dir .tmp/build --output-on-failure \
  -R '^backend\.(opt_facts|frame_analysis|report|execution|asm_shape|frame_abi|float_fuzz|report_cli|perf)$'
```

`toolchain.backend_efficiency_fp_state` 在三后端生成代码中检查 F32/F64 正常值、NaN/Inf
helper 回退、strict trap、返回位模式、调用者 FP 状态与实际 helper 命中，并覆盖编译、链接和
QEMU 子进程超时；超时清理终止整个进程组并回收继承管道，对应负向变异由 `adversarial.mutation` 执行。

`determinism.s1` 默认保持完整验证；`--phase=repeated|harness|order` 可单独运行
重复执行、哈希种子或顺序扰动阶段，`--shard-index`/`--shard-count` 对源与用例
确定性分片并输出进度。分片报告使用独立文件名，不能替代完整门禁；
`determinism.s1_runner` 覆盖分片、阶段与非法参数行为。

| Suite | Location | Level | Content |
| --- | --- | --- | --- |
| Project | `project/` | L0/L2 | P1：`project.manifest`（`tc.project` v1/缺省/错误/最近根发现）、`project.init`（完整模板、预检、身份/别名、报告失败）、`project.init_fault`（逐故障点原子回滚与清理残留）；P2：`project.paths_unit`、`project.paths`、`project.paths_aot`（路径显示/身份/源边界与 VM/AOT 消费者）；P3：`project.test_runner`（发现/筛选与空目录、根路径及命名项 file/FIFO/socket/symlink 类型、路径边界、严格侧车、私有快照/fork worker/超时/流捕获/结构化结果/报告与退出映射）；P4a/T2：`linemap.unit`、`p4a.debug`、`t2.debug`、`t2.gdb`（JSON v3/IR 行序/VM 合成地址/DWARF v4/跨根确定性/非 debug 字节/输出保护/真实 gdb）；P4a 标签 `unit`/`toolchain`/`fast`，T2 标签 `toolchain`/`aot` |
| Contract/unit | `unit/` | L0/L1/L2 | 契约检查；`tc_frontend_test`（LEX/SYN、parse IR、位置/限制）；`tc_sem_test`（类型身份、布局、W 尺寸、冻结、模块顺序/实例）；`tc_ct_test`（CT 向量/缓存/局部 const）；`tc_ir_test`（最终 IR 形态/CFG/打印、W32/W64 长基本块与指令/block 多次扩容、分配字节数线性增长回归）；`tc_runtime_test`（类型专用 float32/整数 helper、混合读取、16 KiB Token/restart、allocator 状态码）；`tc_rt_alloc_test`（真实分配器 16 字节对齐、free-list 拆分、复用、realloc 与容量边界）；`tc_vm_test`（语义核、格式化、输入、内存/指针、trap/位置、调用/`D`、设备策略、W 矩阵）；T3 `gdb_journal.unit`/`gdb_rsp.unit`（原子 journal、可恢复 stdin、RSP 编解码）；`tc_oom_test`（SEM、VM 与三后端逐分配点 OOM 故障注入、多 block/指令扩容及分配清理校验） |
| Conformance | `conformance/` | L3/L4/L5/L6 | 静态 LEX/SYN/IMPORT/SEM/CFG-DI/调用/安全/注解/CT 用例、接受工具用例、属性用例；VM 运行时用例（`runtime/`）；S7/S8 VM↔AOT 差分（`diff/`）、AAPCS64 ABI（`abi/`）、checked build（`checked/`）、§13.4 八项一致性（`consistency/`）、工具链/ELF/静态一致（`tools/`）；S9 freestanding/裸机与 ARM32 平台（`platform/`）、AAPCS32 互操作（`abi/s9_*`）、双档案静态一致（`tools/s9_*`）；S10 RISC-V 32 平台/ABI/静态一致、checked/规模/长跳转、长期回归语料（`platform/s10_*`、`abi/s10_*`、`tools/s10_*`、`checked/s10_*`、`longterm/`）；见 [conformance/README.md](conformance/README.md) |
| Harness | `harness/` | — | 元数据解析、7 判定器、失败关闭自测、root-module `--syntax-only`/`--static-only` adapter；`harness.selftest_stress` 并行重复自测，`adversarial.harness_timeout` 覆盖 deadline/清理/进程身份失败关闭 |
| Traceability | `traceability/` | — | 87 码表、结构性覆盖矩阵、生成器检查、矩阵 case id 存在性交叉检查 |
| Golden | `golden/` | L3/L4 | 规范推导的期望值及规范来源；`validate.py` 校验诊断与运行时 golden，`run.py` 执行 w32/w64 运行时 golden |
| Fixtures | `fixtures/` | — | 固定源码与侧车语料；`fixtures/runtime_size/` 为 0.0.48 体积与运行时依赖测试语料；`fixtures/backend_efficiency/` 登记 0.0.49 的 26 case/35 子用例、侧车、结构断言与四 profile calibration；`fixtures/inline_asm/` 为 0.0.50 的 50 个固定 fixture，已由 FD–M4 门禁与对抗测试消费 |
| Tools | `tools/` | L6 | CLI/观测/诊断/调试/发布审计入口；`toolchain.presets` 与 `toolchain.reduce`；`toolchain.performance_baseline`；0.0.48 规模/布局/arena/S11 入口；0.0.49 `toolchain.backend_efficiency_*` 与 `backend.*` 报告、帧分析、执行、ABI、浮点和性能入口 |
| Determinism | `determinism/` | L7 | 重复运行、哈希种子/顺序扰动、逐字节一致的 harness JSON（S1/S2-S3/S4/S5/S6）；S7/S8/S9/S10 零 pass/ELF 构建/执行稳定性与 checked/release 分离；S11 四 profile asm/ELF/flat 重复、跨根逐字节一致与 checked/release 分离；T6 三架构调试 asm/obj/elf/flat 重复与跨根字节一致性 |
| Docs | `tools/docs_cleanup_check.py` | — | 文档收尾门禁：无过程/历史叙事、规范/设计/计划/门禁记录不依赖外部 Release/CI/Issue 作为语义或验证权威、门禁记录简短、changelog 版本不重复；校验 StepCode 技能元数据与相对链接 |
| Adversarial | `adversarial/` | L0–L6 | 独立整数/浮点与输入 Oracle、诊断优先级与位置、指针状态矩阵、文件身份/输出发布、布局/资源预算/侧车上限/GDB 同用户与跨用户访问、发布工作流与审查证据 JSON/JUnit/worktree/输出身份完整性负向变异、harness deadline/清理/进程身份、工具失败关闭、后端效率证据与报告失败关闭、四 profile 深度 `D` trap 优先级、链接布局、S11 门禁、运行时缓冲失败关闭、目标内部错误/OOM 分离及 44 个布局变异、29 个关键源码/证据变异；见 [adversarial/README.md](adversarial/README.md) |

对抗套件共 20 个 CTest：15 个 fast，`adversarial.backend_efficiency_m2`、
`adversarial.backend_efficiency_m4`、`adversarial.mutation`、`adversarial.inline_asm` 与
`adversarial.runtime_layout` 为 slow；当前必须杀死 29 个关键
源码/证据变异和 44 个 M1–M4 链接布局变异。每次实现默认评估并补齐对抗覆盖：PR 运行
fast/受影响对抗，候选与分支收尾运行全套对抗测试并完成 `review-tc-code` 自审；审查以
`src/**/*.c` 与 `src/**/*.h` 实现代码为主，Python 脚本仅作为测试、证据与工具链支撑。
CI/ASan/Release 与 PR 模板按 PR、候选、发布层级共享同一门禁。`UBScan` 不是当前仓库配置的工作流；
UBSan 已包含在 `ASan` 工作流中。

运行：

```sh
python3 tests/run.py --preset fast
python3 tests/run.py --preset ci
# 工程模型、调试与发布回归
ctest --test-dir .tmp/build -R '^project\.|^linemap\.|^p4a\.|^toolchain\.(debug_elf|g11_evidence|diag_json|presets|reduce|performance_baseline)|^determinism\.s1_runner$|^t[124]\.|^gdb_|^vm\.gdb\.|^release\.(t6_repro|s10_audit|audit_selftest)' --output-on-failure
ctest --test-dir .tmp/build -L '^fast$' --output-on-failure
# 对抗测试（变异测试为 slow）
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
# S1 确定性分片（完整门禁仍运行不带分片参数的 determinism.s1）
python3 tests/determinism/s1_determinism.py .tmp/build/src/driver/tc-vm \
  .tmp/build/tc_adapter.py tests/conformance .tmp/determinism-shard \
  --phase repeated --shard-index 0 --shard-count 8
```

CMake 配置时生成 `.tmp/build/tc-toolchain.json`，记录实际选定的 clang、llvm-ar、
llvm-nm、lld、QEMU 与调试工具。CTest 和直接运行的测试脚本通过
`tests/toolchain.py` 消费同一份清单；无需手动前置 PATH，也不会回退到仓库根 `build/`。
任意手工命令可使用统一环境执行：

```sh
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/s9_capacity_report.py --check
```

完整收尾门禁使用（默认自动执行 `git diff --check HEAD`、全套对抗测试与 51 项收尾检查；指定 `--base` 时增加已提交分支差异检查）。51 项义务保持不变，其中 48 项在身份匹配时复用已完成的 CTest 证据，3 项独立审计有界并行。gates 与收尾检查均通过 `tests/acceptance.py` 写入身份绑定的逐项证据；单次调用被中断后，使用同一命令即可复用已完成项并续跑：

```sh
python3 tests/closeout.py --build-dir .tmp/build
# 发布候选同时检查相对基线的已提交分支差异；基线由发布流程提供
python3 tests/closeout.py --build-dir .tmp/build --base "$TC_RELEASE_BASE_REF"
# 仅运行自动化对抗/差异门禁
python3 tests/closeout.py --build-dir .tmp/build --gates-only
# 中断后续跑；--no-resume-static 可强制重跑全部收尾检查
python3 tests/closeout.py --build-dir .tmp/build --phase static
python3 tests/closeout.py --build-dir .tmp/build --phase static --no-resume-static
```

工程模型回归入口为 `cli.contract`、`project.manifest`、`project.init`、
`project.init_fault`、`project.paths_unit`、`project.paths`、`project.paths_aot`
与 `project.test_runner`；行表/输出保护入口为 `linemap.unit` 与 `p4a.debug`；
观测入口为 `t1.observe`；源级调试入口为 `t2.debug`、`t2.gdb`、
`t2.gdb.arm32`、`t2.gdb.riscv32`；GDB stub 回归入口为 `gdb_journal.unit`、
`gdb_rsp.unit`、`vm.gdb.protocol`、`vm.gdb.semantics` 与 `vm.gdb.e2e`；
调试 ELF、证据、诊断 JSON、preset/reducer 与可复现发布入口分别为
`toolchain.debug_elf`、`toolchain.g11_evidence`、`t4.diag`、
`toolchain.diag_json`、`toolchain.presets`、`toolchain.reduce` 与
`release.t6_repro`；确定性 runner 接口入口为 `determinism.s1_runner`，性能与规模
报告入口为 `toolchain.performance_baseline`。标签筛选使用 CTest 的标签匹配语法。

门禁使用 adapter 且不允许 `not_implemented`；缺失、跳过、超时、崩溃均为失败。
每次阶段/分支收尾还必须通过 `docs.cleanup`（见 `AGENTS.md` 的“收尾工作”）。
一致性用例按规范对象组织，期望必须引用标准条款，不得由编译器输出回填。
S1/S2/S3/S4/S5 用例表分别由 `tests/conformance/static/s1_cases.py`、
`s2s3_cases.py`、`s4_cases.py`、`s5_cases.py` 生成并 `--check`；S6 运行时用例表由
`tests/conformance/runtime/s6_cases.py`、逐 opcode 静态形状用例由
`tests/conformance/static/s6_static_cases.py` 生成并 `--check`。
S4 接受用例使用 `--sem-only`（SEM 阶段的部分检查）；编译用例与 S5 接受用例使用
`--static-only`（含 CT 与 IR 最终化）；S6 运行用例调用 `tc-vm` 并断言 stdout 字节、
首个 `TC_RE_*`、退出状态与终止方式。

AOT 差分用例调用 `tc-aot --emit=elf`，再用 qemu-system-aarch64 执行 ELF，比较程序
stdout、首个 trap 码与退出策略；`s7_cases.py`/`s7_fuzz.py` 覆盖子集与整数 fuzz，
`s7_abi_cases.py` 覆盖 AAPCS64 子集，`s7_toolchain_cases.py` 覆盖 `.s`/`.o`/ELF、
显式拒绝与静态一致，`s7_static_parity.py` 对全部静态 `.tc` 比较两个工具的首诊，
`s7_determinism.py` 覆盖 O0/O2、重复构建与重复执行。S8 套件在同一执行机制上
覆盖全部 51 个 opcode 与全部值类型：`s8_cases.py`（全量差分）、
`s8_abi_cases.py`（全量 ABI + 汇编形态）、`s8_interop_cases.py`（clang
AAPCS64 调用方互操作）、`s8_abi_fuzz.py`/`s8_layout_fuzz.py`/`s8_mem_fuzz.py`/
`s8_fp_fuzz.py`（生成式对抗用例）、`s8_static_fuzz.py`（静态变异双工具首诊）、
`s8_checked_cases.py`（checked/
必选 trap/合法集分离）、`s8_consistency_cases.py`（§13.4 八项）、
`s8_artifact_cases.py`（入口/区/符号/静态字节/ICF）与 `s8_determinism.py`。
S9 套件在 `conformance/platform/`、`conformance/abi/s9_arm32_interop.py`、
`conformance/abi/reverse_interop_cases.py`、`conformance/tools/s9_static_parity.py`
与 `determinism/s9_determinism.py`：
`aarch64-baremetal` 的 ELF/flat、PL011 UART0 输出与分帧输入、trap、静态字节、
四设备策略与符号审计，
`arm32-baremetal` 的 31 个固定语义/ABI 用例 + 306 个 S6/S8 语料同档案
VM↔AOT 差分、14 个 C 调用者 AAPCS32 互操作用例、19 个 TC caller → C callee
反向 ABI 用例、1072 个静态源 × 2 个裸机档案的 VM/AOT 首诊逐字节一致、
32/64 分档案隔离与重复构建/执行确定性。AAPCS64/AAPCS32 的参考版本、规则矩阵
与明确不支持的 over-aligned/bit-field/vector/variadic 形态见
[conformance/abi/README.md](conformance/abi/README.md)。
S10 套件在 `conformance/platform/s10_riscv32_cases.py`、
`conformance/abi/s10_riscv32_interop.py`、`conformance/abi/s10_reverse_interop.py`、
`conformance/abi/s10_abi_fuzz.py`、`conformance/platform/s10_limits_cases.py`、
`conformance/tools/s10_static_parity.py`、`conformance/tools/s10_frontend_scale.py`、
`conformance/checked/s10_checked_cases.py`、`conformance/platform/s10_long_branch.py`、
`conformance/longterm/s10_longterm.py`、
`determinism/s10_determinism.py` 与 `tools/s10_release_audit.py`：
`riscv32-baremetal` 的 ELF32/EM_RISCV/区符号/无动态依赖/无未定义符号审计、
31 个固定语义/ABI 用例 + 306 个 S6/S8 语料同档案 VM↔AOT 差分、四设备策略、
checked/必选 trap 分离、UART 分帧 stdin、flat 产物、1072 个静态源的 VM/AOT
首诊一致、32 个 C 调用者 RISC-V ILP32 互操作、14 个 TC caller → C callee 反向
ABI 用例、重复构建/执行与 O0/O2 确定性，以及标准条款/边界/差分/fuzz/平台长期
回归语料。RISC-V ABI 规则见 [conformance/abi/README.md](conformance/abi/README.md)。
AOT 构建/测试默认要求 `clang`、`llvm-ar`（或对应 target ar）、`llvm-nm`、`ld.lld`、
`qemu-system-aarch64`、`qemu-system-arm` 与 `qemu-system-riscv32`；P4a 的 DWARF
校验另需 `llvm-dwarfdump`，T2/T3 真实 gdb 冒烟另需 `gdb`（或 `gdb-multiarch`）；
缺失时 CMake 配置失败。
`-DTC_ENABLE_AOT_TESTS=OFF` 只关闭 lld/qemu 测试项；运行时构建仍需 clang 与
llvm-ar（或对应 target ar）。32/64 结果分档案保存；差分只在同一档案内比较 VM 与 AOT。
S8 生成式套件 CTest 每个 family 运行 64 seeds；脚本缺省仍为 48 seeds，手动长跑使用
`python3 tests/conformance/diff/s8_abi_fuzz.py --check --seeds 256`（layout/mem/fp
同理）扩大样本，不改变 ctest 的默认时间。

0.0.47 的 `toolchain.debug_elf` 独立解码 ELF/DWARF，校验四种档案映射、符号/行表与
共享 linemap 全序一致、空函数与顶层单元边界、CLI/输出身份/写失败，并以真实 gdb
验证四种 profile 的调试 ELF、源级断点、64 位 `tc_ir_pc` 读取、IR 单步与程序语义回归。
合成 `tc_ir_pc` 使用 64 位 `uint64`，架构 pc 仍为 `code_ptr`（AArch64 64 位，
ARM32/RISC-V32 32 位），ARM/RISC-V 的 Z0 kind=2 已被接受。ARM 客户端需
`set arm force-mode thumb`；ARM/RISC-V 合成 IR 单步通过 maintenance packet `s`
与 flush register-cache 验证同一 RSP 单步。
`toolchain.g11_evidence` 校验证据 schema、transcript 逐用例断言、SKIP、artifact 摘要与
provenance 源提交；发布审计可通过 `--require-g11-evidence=<artifact-dir>` 强制校验签名证据。
当前证据状态与限制见 [G11 门禁记录](../docs/gates/TC-G11门禁报告-0.0.47.md)。
对抗审查证据使用 `tests/tools/review_evidence_check.py` 校验统一 schema，正负向测试由
`toolchain.presets` 与 `release.s10_audit` 执行；它不替代签名 G11 证据。

## 性能与规模基线

`tools/performance_baseline.py` 生成固定循环工作负载的 JSON 报告，包含 VM 静态
编译、AOT 汇编/ELF、汇编与 ELF 字节数、VM 执行，以及可选 QEMU 原生执行。
`--iterations` 支持规模曲线，`--repeat` 控制执行采样；退出状态、stdout 和正常
TC 退出记录必须匹配，时间和 RSS 不作为门禁阈值。RSS 是子进程集合的 KiB
高水位，不是单次命令的精确峰值。

```sh
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/performance_baseline.py \
  --tc-vm .tmp/build/src/driver/tc-vm --tc-aot .tmp/build/src/driver/tc-aot \
  --output .tmp/performance-baseline.json --profile aarch64-baremetal \
  --iterations 100 1000 10000 --repeat 3 --qemu qemu-system-aarch64
```

CTest 入口 `toolchain.performance_baseline` 运行小规模 AArch64 裸机报告；
`--qemu` 省略时只验证编译与 VM 执行。其它 profile 可显式选择
`arm32-baremetal`、`riscv32-baremetal` 或 `aarch64-linux-user`。

### 0.0.48 规模、布局与运行时缓冲

`toolchain.runtime_size_fixtures`（fast）校验 15 个 case id、目录、严格侧车与计划附录。
`toolchain.size_baseline`（aot/slow）在四 profile 上运行固定语料，生成 asm/obj/elf/flat、
重复 ELF、VM 期望、独立 ELF section/program header/BSS 和归档依赖闭包报告。
`toolchain.runtime_layout`（aot/slow）通过测试专用 ld 包装器检查 4 KiB `PT_LOAD`、
`--gc-sections`、`--icf=none`、RISC-V `--no-relax`、归档成员回收与入口/`tc_main`/向量表/
`funcaddr` 根集合。
`toolchain.arena_prototype`（slow）在 `.tmp/` 中编译宿主探针，以独立整数/浮点 allocator
测量 16 KiB Token、混合读取与 restart/replay，并比较当前精确增长和几何增长原型。

```sh
ctest --test-dir .tmp/build --output-on-failure \
  -R '^toolchain\.(runtime_size_fixtures|size_baseline|runtime_layout|arena_prototype)$'

python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/performance_baseline.py \
  --tc-vm .tmp/build/src/driver/tc-vm --tc-aot .tmp/build/src/driver/tc-aot \
  --fixtures tests/fixtures/runtime_size \
  --output .tmp/runtime-size-final.json --work-dir .tmp \
  --repeat 2 --kind final --llvm-nm llvm-nm
```

规模报告 schema 为 1，`--kind` 选择基线或最终报告；ELF 解析不依赖 `tc-aot` 自报大小，归档闭包
来自对象未定义符号的传递成员图，实际 link map 由 `toolchain.runtime_layout` 独立检查。
`--qemu` 仅用于单 profile 原生执行，省略时仍完成
四 profile 编译与 VM 验证。arena 原型只要求几何增长满足 64 KiB/384 KiB；时间和 RSS
不作为阈值。当前证据与限制见
[M0 记录](../docs/gates/TC-M0基线记录-0.0.48.md)与
[M1 记录](../docs/gates/TC-M1链接布局记录-0.0.48.md)。

### 性能与并行

耗时脚本支持有界并行，CTest 对适用入口传入 `--jobs ${TC_TEST_JOBS}`；该值默认取
`min(4, 逻辑核数)`，可通过 `-DTC_TEST_JOBS=N` 覆盖。CTest 同时生成默认资源规格，
内部并行测试申请全部 CPU 槽，避免 CTest `-j` 与脚本内部并发嵌套：

- `tests/harness/runner.py --jobs N`：按 case 分叉 worker，报告仍按 case id 排序；进程树使用
  Linux procfs/macOS libproc 原生快照，保留 `ps` 回退；macOS libproc 绑定缓存，case deadline
  与清理 deadline 分离，清理超时失败关闭；
- `harness.selftest_stress`：4 个 selftest 并发重复，覆盖进程启动/清理在高负载下的行为；
- `determinism/s1_determinism.py`、`s2s3_determinism.py`、`s4_determinism.py`、
  `s5_determinism.py`、`s6_determinism.py --jobs N`：并行直接重复阶段，并传给 harness；
- `runtime_size_baseline.py`、`runtime_layout_test.py`、`s9_arm32_cases.py`、
  `s10_riscv32_cases.py`、`s10_abi_fuzz.py --jobs N`：并行独立 case/profile，结果保持原顺序；
- mutation 脚本删除受影响 object、`libtc_core.a` 与目标二进制做定向增量构建，
  并验证目标二进制或暂存 linker script 确实更新。

设置 `TC_TEST_METRICS=1` 后，size baseline 与 runtime layout 会输出观测性的
`TEST-METRICS`（耗时与子进程数）；时间和 RSS 仍不作为门禁阈值。

### 分阶段验收与续跑

`tests/acceptance.py` 将验收拆为 `ctest`、`gates`、`closeout` 三个阶段，按稳定 ID
做确定性加权分片。`--weight-mode auto` 优先使用报告目录中已通过项的历史最大耗时，
无历史时回退到 CTest `TIMEOUT`；也可用 `--duration-model` 指定固定模型。
权重只影响调度，不改变语义 deadline、PASS/FAIL 或证据复用身份。
`--mode auto` 在新建的全量运行中使用 `single`：只调用一次 CTest，
由 CTest 统一应用并行度和资源分组，再按加权分片生成虚拟证据；显式 `--mode sharded`
保留分进程执行与逐分片续跑。每个分片原子写入 JSON 状态与日志/JUnit 证据，身份绑定
HEAD、工作区差异、构建目录、工具链清单、选择条件与分片数；`--resume` 只复用身份一致且
证据完整的通过项。真实测试超时仍然失败，不使用 `until-pass` 或 `after-timeout`
掩盖挂死。

```sh
# 核心 CTest：默认 single 模式，一次 CTest 调用后生成 4 个虚拟分片
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards

# 需要分进程执行或逐分片续跑时显式使用 sharded
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode sharded

# diff 与全套 adversarial：单独执行，避免与核心 CTest 重复
python3 tests/acceptance.py --build-dir .tmp/build --phase gates \
  --shard-count 2 --all-shards

# 51 项收尾义务：复用 48 项 CTest 证据，3 项独立审计并行
python3 tests/acceptance.py --build-dir .tmp/build --phase closeout \
  --shard-count 4 --all-shards

# closeout 默认验证并复用身份匹配的 gates/收尾证据
python3 tests/closeout.py --build-dir .tmp/build --gate-shards 2
# 已完成 gates 时仅执行收尾检查；中断后同一命令自动续跑
python3 tests/closeout.py --build-dir .tmp/build --phase static
# 强制重跑收尾检查或原始 adversarial/diff gates
python3 tests/closeout.py --build-dir .tmp/build --phase static --no-resume-static
python3 tests/closeout.py --build-dir .tmp/build --no-reuse-gates

# 中断后续跑未完成分片
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --shard-index 2 --resume

# 遥测报告：只观察，不自动修改超时；--check 才要求全部通过
python3 tests/tools/acceptance_report.py --report-dir .tmp/acceptance \
  --phase ctest --shard-count 4 --check
```

CI/ASan 的 push 运行会分别生成并签名 candidate/ASan acceptance bundle。Release 使用
`tests/tools/acceptance_bundle.py verify --build-dir <build>` 校验同一提交的 workflow、ref、内容身份、
证据哈希、完整 CTest/gates/closeout 记录集合与 attestation，只补跑 release-only 长跳转、分支 diff 和
发布审计；bundle 缺失、损坏、记录缺项或身份不匹配均失败关闭。

PR 使用 `tests/tools/test_impact.py` 选择 fast 与受影响测试；共享契约、CMake、测试基建和工作流
变更自动升级为全量。push/tag 的完整 core/gates/closeout 在 Linux 执行，macOS 执行 fast 与
代表性 AOT 冒烟。性能、longterm、长跳转和扩展 fuzz 由 `.github/workflows/nightly.yml` 运行，
不进入 PR 或 Release 关键路径。

CTest 注册总数 158（fast 78），完整本地验证运行全部 158 项。PR 运行 fast 与受影响测试；push/tag 的 Linux 候选作业运行 core/gates/closeout 与特权 GDB peer 门禁，macOS 运行 fast 与代表性 AOT 冒烟；`conformance.s10_long_branch` 由 Release-only 与 nightly 覆盖。收尾包含 2 项自动门禁与 51 项收尾检查，G0–G14 全部通过。
0.0.49 完整 CTest 141/141、对抗 15/15、ASan/UBSan 140/140 与 closeout 51/51 通过；
27 个关键源码/证据变异与 44 个布局变异全部杀死。0.0.50 完整 CTest 158/158、
对抗 20/20、ASan/UBSan 聚焦 12/12 与 closeout 51/51 通过，分支收尾完成。
0.0.46 harness 880/880
（608 编译、131 工具、133 运行、8 属性）；单元检查 frontend 688、sem 107、ct 384、
ir 15440、vm 670、aot 181、oom 507。S9 平台套件另有 31 个固定 ARM32 用例、
306 个 S6/S8 语料、14 个 AAPCS32 互操作用例、33 个 AAPCS64 互操作用例、
19 个反向 ABI 用例与 1072×2 个静态源一致性检查；S10 另有 31 个固定 RISC-V
用例、306 个同档案语料、32 个 C 调用者用例、14 个反向 ABI 用例、1072 个 RISC-V
静态源一致性与 154×2 个长期回归静态源。
S10 补充套件包括：

- 192 个生成式 ABI 用例（CTest 32 seeds × 3 目标 × C→TC/TC→C；脚本缺省 8 seeds，可 `--seeds` 长跑）；
- 7 类实现边界/鲁棒性用例（帧/静态区预算、`D` 边界、设备窗口末端、空输入、
  flat 执行、长路径 trap 记录、栈深度）；
- 240 个 RISC-V 静态变异源；
- 800-case switch 前端规模回归；
- 39 个 RISC-V checked UB 用例（VM/AOT 一致）；
- 30000 指令 far-branch 回归（RISC-V auipc/jalr 长跳转）；
- 诊断/浮点/I/O 回归：div-by-inf 精确零、binade 字面量、注解矩阵
  （bare NAME 放置、多重注解、`ptr<Nope>` 对照）、closed stdout/broken pipe 的
  `TC_RE_IO`、非法 UTF-8 全诊断路径/畸形序列/导入/offset 0。
`tests/tools/abi_mutation_audit.py --check`、
`tests/tools/s9_capacity_report.py --check` 与
`tests/tools/s9_softfloat_audit.py --check` 是手动审计工具，不进入 ctest；
直接运行时会自动加载构建树工具链清单，也可通过 `tests/run.py --exec` 执行。
后者扫描 ARM32 运行时对象，确认 binary64 不含 `d` 寄存器浮点指令。
