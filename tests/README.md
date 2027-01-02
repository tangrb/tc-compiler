# Tests

测试层级、覆盖清单与门禁要求见
[TC 开发测试计划 0.0.46](../docs/plans/TC开发测试计划-0.0.46.md)；当前门禁状态见
[门禁状态](../docs/gates/README.md)。本页是测试入口与复现命令的统一索引。

## 快速开始

```sh
# 快速回归
python3 tests/run.py --preset fast
python3 tests/run.py --preset ci
ctest --test-dir .tmp/build -L '^fast$' -j 4 --output-on-failure

# macOS 日常验证：Release statistics，最多 4 个 CTest 并行
python3 tests/run.py --preset macos-dev --parallel
# 可选：Ninja + 自动发现 ccache/sccache（需要本机安装 Ninja）
python3 tests/run.py --preset macos-dev-cache --parallel
# macOS 完整验证；独立构建使用内部 2 并发，CTest 默认 2 路并行
python3 tests/run.py --preset macos-dev-full --parallel
# 该 preset 同时构建 <build-dir>-time（Stats OFF），供 frontend.performance_time 使用
# 复用已有构建，只跑 fast
python3 tests/run.py --build-dir .tmp/build-macos-ci --no-build --parallel -L '^fast$'

# PR 影响分析；共享契约、CMake、测试基建或工作流变更自动回退全量
python3 tests/tools/test_impact.py --base <base-sha> --head HEAD --build-dir .tmp/build
# 本地未提交改动：合并 base...head、staged、unstaged 与 untracked 文件
python3 tests/tools/test_impact.py --worktree --build-dir .tmp/build

# 全套对抗测试
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure

# 文档清理门禁
python3 tests/tools/docs_cleanup_check.py

# 完整收尾门禁
python3 tests/closeout.py --build-dir .tmp/build
```

常用选择入口：

| 目标 | 入口 |
| --- | --- |
| 工程模型与路径 | `ctest -R '^project\.'` |
| 观测与诊断 | `ctest -R '^(t1\.observe|t4\.diag|toolchain\.diag_json)$'` |
| 调试与 GDB | `ctest -R '^(linemap\.unit|p4a\.debug|t2\.|toolchain\.debug_elf|gdb_|vm\.gdb\.)'` |
| 0.0.49 后端效率 | `ctest -R '^(backend\.|toolchain\.backend_efficiency_)'` |
| 测试提速基建 | `ctest -R '^(adversarial\.mutation.*|adversarial\.test_speedup|toolchain\.backend_efficiency_stage|toolchain\.frontend_memory_gate_reports)$'` |
| 0.0.50 inline asm/intrinsics | `ctest -R '^(frontend\.inline_asm|ir\.asm_intrinsics|backend\.(inline_asm_shape|asm_execution)|runtime\.intrinsics|conformance\.s12_inline_asm|determinism\.s12|adversarial\.inline_asm)$'` |
| 0.0.52 前端内存 | `ctest -R '^(frontend\.memory_.*|toolchain\.frontend_memory_|adversarial\.frontend_memory)'` |
| 0.0.53 G16c | `ctest -R '^(toolchain\.frontend_performance_.*|frontend\.performance_.*|adversarial\.frontend_(local_index|member_index|source_file|performance))$'` |
| 0.0.54 G17a | `ctest -R '^(frontend\.module_path|project\.module_path|conformance\.module_path|adversarial\.module_path)$'` |
| 0.0.54 G17b/G17c | `ctest -R '^(frontend\.(enum|conditional)|ct\.enum|ir\.enum|vm\.enum|project\.conditional|conformance\.(enum|conditional)|adversarial\.(enum|conditional)|toolchain\.conditional_oracle)$'` |
| S1 确定性分片反馈 | `python3 tests/determinism/s1_determinism.py ... --phase repeated --shard-index 0 --shard-count 8` |

CTest 标签使用 CTest 正则表达式语法；筛选表达式应加引号。
`--parallel` 默认将构建与 fast CTest 并行度上限设为 4；`macos-dev-full` 的 CTest 默认 2 路并行。
可用 `--jobs`/`--test-jobs` 显式覆盖。
日常源码改动可先用 `tests/tools/test_impact.py` 生成受影响测试正则，再交给 `ctest -R` 执行。

## 测试层级与套件索引

| Suite | Location | Level | Content |
| --- | --- | --- | --- |
| Project | `project/` | L0/L2 | `tc.project`、初始化、路径身份、`tc --test`、共享行表与源级调试 |
| Contract/unit | `unit/` | L0/L1/L2 | 契约、前端、SEM、CT、IR、运行时、VM、AArch64 lowering、OOM 与 GDB 单元 |
| Conformance | `conformance/` | L3/L4/L5/L6 | 静态一致性、VM 运行时、VM↔AOT 差分、ABI、checked、产物与平台套件 |
| Harness | `harness/` | — | 元数据解析、7 判定器、失败关闭自测、并发压力与 adapter |
| Traceability | `traceability/` | — | 0.0.54 95 码表、结构覆盖矩阵、生成器与 case id 交叉检查 |
| Golden | `golden/` | L3/L4 | 规范推导期望；`validate.py` 校验元数据/推导，`run.py` 执行 W32/W64 |
| Fixtures | `fixtures/` | — | 0.0.48 运行时规模、0.0.49 后端效率、0.0.50 inline asm、0.0.52 前端内存、0.0.53 前端性能固定语料 |
| Tools | `tools/` | L6 | CLI、观测、诊断、调试、发布审计、性能与规模工具 |
| Determinism | `determinism/` | L7 | 重复执行、哈希种子/顺序扰动、跨根与 O0/O2 产物一致性 |
| Adversarial | `adversarial/` | L0–L6 | 独立 Oracle、身份攻击、失败关闭、变异与发布门禁负向测试 |
| Docs | `tools/docs_cleanup_check.py` | — | 文档清理、外部证据边界、每版本单一 gate 文档、门禁记录长度与 StepCode 资源检查 |

更细的目录说明见 [conformance/README.md](conformance/README.md)、
[unit/README.md](unit/README.md)、[harness/README.md](harness/README.md)、
[adversarial/README.md](adversarial/README.md) 与 [traceability/README.md](traceability/README.md)。

## 套件说明

### 工程模型、工具链与调试（0.0.47）

0.0.47 套件覆盖三入口 CLI 契约、OOM 与输出/报告失败、工程模型、路径身份、共享行表、
VM/AOT 观测、诊断 JSONL、GDB RSP、调试 ELF、测试基建与可复现发布。

| 范围 | 主要入口 |
| --- | --- |
| CLI 与工程模型 | `cli.contract`、`project.manifest`、`project.init`、`project.init_fault`、`project.paths_unit`、`project.paths`、`project.paths_aot`、`project.test_runner` |
| 观测与诊断 | `t1.observe`、`t4.diag`、`toolchain.diag_json` |
| 行表与源级调试 | `linemap.unit`、`p4a.debug`、`t2.debug`、`t2.gdb`、`t2.gdb.arm32`、`t2.gdb.riscv32` |
| GDBstub 与调试 ELF | `gdb_journal.unit`、`gdb_rsp.unit`、`vm.gdb.protocol`、`vm.gdb.semantics`、`vm.gdb.e2e`、`toolchain.debug_elf` |
| 测试与发布工具 | `toolchain.presets`、`toolchain.source_size`、`toolchain.reduce`、`toolchain.release_catalog`、`toolchain.release_evidence`、`toolchain.g17_contract`、`toolchain.g11_evidence`、`release.t6_repro`、`release.s10_audit`；直接入口 `tests/tools/release_gate_evidence.py` |
| 前端内存与 G16a/G16b 验收框架 | `toolchain.frontend_memory_contract`、`toolchain.frontend_memory_evidence`、`toolchain.frontend_memory_attestation`、`toolchain.frontend_memory_fixtures`、`adversarial.frontend_memory`、`frontend.memory_unit`、`frontend.memory_di`、`frontend.memory_di_w32`、`frontend.memory_lifecycle`、`frontend.memory_baseline`、`frontend.memory_time`、`frontend.memory_reproducible`、`frontend.memory_stress`、`frontend.memory_preflight`、`frontend.memory_preflight_fd`、`frontend.memory_stats_isolation`、`conformance.s10_long_branch` |
| 0.0.54 冻结契约 | `toolchain.g17_contract`、`toolchain.release_catalog`、`toolchain.release_evidence`；直接校验入口 `tests/tools/g17_evidence.py`、`tests/tools/gate_evidence.py`、`tests/tools/release_gate_evidence.py` |

- 0.0.54 已注册 G17a 套件 `frontend.module_path`、`project.module_path`、`conformance.module_path`、
  `adversarial.module_path`，G17b 套件 `frontend.enum`、`ct.enum`、`ir.enum`、`vm.enum`、
  `conformance.enum`、`adversarial.enum`，以及 G17c 套件 `frontend.conditional`、
  `project.conditional`、`conformance.conditional`、`adversarial.conditional` 与独立
  `toolchain.conditional_oracle`。G17d 目标套件 `runtime.heap`、`vm.heap`、
  `conformance.std_mem` 和 `adversarial.g17` 已在 PhaseSpec 中冻结，尚未实现。
- 0.0.54 冻结契约可通过 `python3 tests/tools/g17_contract.py --selftest`、
  `python3 tests/tools/g17_evidence.py --selftest`、`python3 tests/tools/gate_evidence.py --selftest`
  与 `python3 tests/tools/release_gate_evidence.py --selftest` 验证；它们覆盖失败证据、缺项、脏工作树、错误 rollback tag、contract 文件集/schema、provenance 产物哈希、artifact 漂移、未知 gate 拒绝、条件项 completed/N/A 与条件 gate N/A。G17 直接校验还验证 annotated tag 精确指向 evidence commit。
- 工程模型回归包括 manifest/根发现、初始化模板与故障回滚、canonical/显示路径、模块身份、
  非阻塞有界读取、严格侧车、私有快照、fork worker、超时、流捕获、结构化结果与退出映射。
- 调试回归包括共享 JSON v3 行表、`.loc`/源注释/DWARF v4、VM 合成地址、真实 qemu/gdb
  断点与单步、原子 stdout journal、可恢复 stdin、四种档案调试 ELF、GDB 协议与语义。
- `vm.gdb.protocol` 覆盖 RSP 协议。T3 的 journal/RSP/协议/语义测试为
  `unit`/`toolchain`/`slow`；`vm.gdb.e2e` 为 `unit`/`toolchain`/`aot` 且不属于 fast。
- 发布回归覆盖产物布局、跨根确定性、证据校验与发布审计，包括自动/手动 tag 的 commit/tag
  绑定、签名证据双文件、门禁输出复用、action SHA 固定、默认只读权限、`pull_request_target`/
  失败开放禁令、commit 绑定查询与候选目录限定清理。
- 所有临时脚本、fixture 与编译产物置于项目 `.tmp/`；版本控制测试源仍位于 `tests/`。

### 0.0.54 Package 模型与模块路径（G17a）

| 入口 | 覆盖 |
| --- | --- |
| `frontend.module_path` | source root、规范包路径、目录 fd、身份、前缀树、共享根预算 |
| `project.module_path` | `tc.project` v2、`--source`、`tc --test`、AOT 预扫描与诊断/显示路径 |
| `conformance.module_path` | 正负向、首匹配、旧 import、循环/重复、`std` 保留根与 VM/AOT 一致性 |
| `adversarial.module_path` | source root 顺序/预算、硬链接/symlink 身份、静态存储共享、别名重复、最长前缀、`std` 保留根、悬空候选失败关闭、v1 延迟绑定、AOT 嵌套输入别名与 `tc --test` 每测试隔离；包含七项正式源码变异 |

扩展对抗探针可直接运行：

```sh
python3 tests/adversarial/module_path_adversary.py --surface-only \
  --tc-vm .tmp/build/src/driver/tc-vm \
  --tc .tmp/build/src/driver/tc \
  --aot .tmp/build/src/driver/tc-aot
```

### 0.0.54 最小核心枚举（G17b）

| 入口 | 覆盖 |
| --- | --- |
| `frontend.enum` | 枚举 SYN/SEM、名义类型、可见性与三个 SEM 诊断 |
| `ct.enum` | 默认/显式/前向值、重复、越界、自动递增与 CT 诊断 |
| `ir.enum` | 枚举字段、常量和对象到底层整数的冻结 IR lowering |
| `vm.enum` | W32/W64 正负向、导入/私有、比较/cast/switch/指针与全部位模式 |
| `conformance.enum` | 四 AOT profile 执行、ABI、汇编确定性与 VM 一致性 |
| `adversarial.enum` | 全部底层类型、符号/后缀/范围、const_expr、哈希碰撞、跨模块 CT 顺序、精确诊断、名义/可见性、比较/switch/sizeof、四 profile AOT ABI 边界与 `G17-MUT-14`–`G17-MUT-18` 正式变异 |

| 入口 | 覆盖 |
| --- | --- |
| `frontend.conditional` | 条件集合、`cond_expr`、directive 状态机、64/65 深度、Token mask、raw asm/注释边界、位置与首诊 |
| `project.conditional` | manifest/CLI 条件输入、内建真值表、条件导入、AOT 预扫描、`tc --test`、诊断 JSON 与确定性 |
| `conformance.conditional` | W32/W64、四 AOT profile、checked、static/VM/AOT 模式、条件导入、linemap/DWARF/source-file 与产物确定 |
| `adversarial.conditional` | raw asm 结束边界、未选中字符集/首诊顺序、表达式与条件组深度、256/257 条件集合、宿主/cwd/优化隔离、SEM/CT 抑制、模块传播、嵌套 AOT 预扫描与 `G17-MUT-19`–`G17-MUT-24` 正式变异 |
| `toolchain.conditional_oracle` | `G17-OR-13`–`G17-OR-16` 独立条件环境、选择、模块图与诊断顺序模型 |

G17d 的 `runtime.heap`、`vm.heap`、`conformance.std_mem` 和 `adversarial.g17` 已在
PhaseSpec 中冻结，尚未实现。

### 运行时模块化（S11）

固定语料位于 `fixtures/runtime_size/`，对应
[0.0.48 开发测试计划](../docs/plans/TC开发计划-0.0.48.md)与
[运行时模块化设计](../docs/designs/TC运行时模块化设计-0.0.48.md)。

| 入口 | 覆盖 |
| --- | --- |
| `toolchain.runtime_size_fixtures` | 15 个 case、目录、严格侧车与计划追溯 |
| `toolchain.size_baseline` | 四 profile asm/obj/elf/flat、重复 ELF、VM 期望、ELF section/BSS 与归档闭包 |
| `toolchain.runtime_layout` | 4 KiB `PT_LOAD`、`--gc-sections`、`--icf=none`、RISC-V `--no-relax`、根集合与 link map |
| `toolchain.arena_prototype` | 双 allocator、16 KiB Token、混合读取与 restart/replay |
| `runtime.unit`、`runtime.allocator` | 类型专用 helper、真实分配器对齐/拆分/复用/realloc/容量边界 |
| `conformance.s11_artifact`、`conformance.s11_runtime_alloc` | 四 profile 产物与运行时分配门禁 |
| `determinism.s11` | asm/ELF/flat 重复、跨根一致与 checked/release 分离 |

### 后端执行效率（0.0.49）

fixture 根目录为 `fixtures/backend_efficiency/`，对应
[后端执行效率设计](../docs/designs/TC后端执行效率设计-0.0.49.md)与
[0.0.49 开发测试计划](../docs/plans/TC开发计划-0.0.49.md)。

| 入口 | 覆盖 |
| --- | --- |
| `toolchain.backend_efficiency_*` | manifest、报告、calibration、FP、FP 状态与性能证据 |
| `backend.opt_facts`、`backend.frame_analysis`、`backend.report` | 访问事实、保守帧分析与报告契约 |
| `backend.execution`、`backend.asm_shape`、`backend.frame_abi` | 字段/复制、发射形态与调用 ABI |
| `backend.float_fuzz`、`backend.report_cli`、`backend.perf` | 四 profile 浮点、`--opt-report` 与动态指令/ELF 测量 |

`backend.perf` 保留为证据父项，`backend.perf.environment` 先生成共享同环境基线，4 个
`backend.perf.<profile>` fixture 子项再并行测量，父项聚合并验证完整四 profile 报告；
可直接运行父项，CTest 会自动包含所需子项。

聚焦回归：

```sh
ctest --test-dir .tmp/build --output-on-failure \
  -R '^toolchain\.backend_efficiency_(manifest|report|fp|fp_state|perf)$'
ctest --test-dir .tmp/build --output-on-failure \
  -R '^backend\.(opt_facts|frame_analysis|report|execution|asm_shape|frame_abi|float_fuzz|report_cli|perf)$'
```

`toolchain.backend_efficiency_fp_state` 在三后端生成代码中检查 F32/F64 正常值、NaN/Inf
helper 回退、strict trap、返回位模式、调用者 FP 状态与实际 helper 命中，并覆盖编译、链接和
QEMU 子进程超时；超时清理终止整个进程组并回收继承管道，对应负向变异由 `adversarial.mutation` 执行。

### 内联汇编与私有 intrinsics（S12）

`fixtures/inline_asm/` 使用 schema 2，从 50 个 case、135 个真实源码/descriptor 与 sidecar
生成 manifest，覆盖 100 项结构要求并登记诊断位置样本。

| 入口 | 覆盖 |
| --- | --- |
| `toolchain.inline_asm_fd`、`toolchain.inline_asm_m0a`、`toolchain.inline_asm_b0` | 冻结追溯、外部探针、对象审计与 B0 身份 |
| `adversarial.inline_asm_gate`、`adversarial.inline_asm_m0b` | fixture/descriptor/位置/词法/覆盖与 B0 失败关闭 |
| `frontend.inline_asm` | 冻结子用例与扩展对抗样本 |
| `ir.asm_intrinsics` | 51 个有效 fixture、字段输出、负立即数、256 标签规模与确定性 |
| `backend.inline_asm_shape`、`backend.asm_execution` | 三后端形态、执行、clobber/ABI、大偏移写回与对象符号审计 |
| `runtime.intrinsics` | 12 个 intrinsic-IR 子用例、四 profile、checked/O2 与损坏/缺失/错配负向测试 |
| `conformance.s12_inline_asm`、`determinism.s12`、`adversarial.inline_asm` | DWARF、跨根确定性与负向变异 |

`write` 使用 `uint64` 零扩展位模式；顶层 `br_if` EOF 显式生成 platform exit。
`adversarial.security_hardening` 覆盖巨型布局、导入/诊断预算、100k 成员与 20k 标签线性查重、
二进制侧车上限和 GDB 同 UID/GID 与跨用户访问。跨用户负向检查在普通非 root CTest 中明确记为
`NOT_RUN`，并由 CI 的 `test-gdb-peer` 特权作业通过 `--require-cross-user` 强制执行。

### 静态一致性与 harness

- S1/S2/S3/S4/S5 用例表分别由 `conformance/static/s1_cases.py`、`s2s3_cases.py`、
  `s4_cases.py`、`s5_cases.py` 生成并 `--check`。
- S6 运行时用例表由 `conformance/runtime/s6_cases.py` 生成；逐 opcode 静态形状用例由
  `conformance/static/s6_static_cases.py` 生成。
- S4 接受用例使用 `--sem-only`；编译用例与 S5 接受用例使用 `--static-only`；S6 运行用例调用
  `tc-vm` 并断言 stdout 字节、首个 `TC_RE_*`、退出状态与终止方式。
- harness 要求 adapter，不允许 `not_implemented`；缺失、跳过、超时、崩溃均为失败。
  一致性期望必须引用标准条款，不得由编译器输出回填。
- `adapter.selftest` 使用 fake `tc-vm` 脚本证明 adapter 对错误文件、垃圾 stderr、stdout 和
  property 路径失败关闭。

### 差分、ABI 与平台套件

#### S7/S8 AArch64

| 套件 | 文件 | 覆盖 |
| --- | --- | --- |
| S7 差分 | `diff/s7_cases.py`、`s7_fuzz.py` | 子集差分与整数 fuzz |
| S7 ABI | `abi/s7_abi_cases.py` | AAPCS64 整数子集、递归与 `D` |
| S7 工具链 | `tools/s7_toolchain_cases.py`、`s7_static_parity.py` | `.s`/`.o`/ELF、显式拒绝、静态首诊一致 |
| S7 确定性 | `determinism/s7_determinism.py` | O0/O2、重复构建与执行 |
| S8 全量差分 | `diff/s8_cases.py` | 全部 51 个基础 opcode 与全部值类型 |
| S8 ABI/互操作 | `abi/s8_abi_cases.py`、`s8_interop_cases.py` | 全量 AAPCS64、汇编形态与 33 个 C caller 用例 |
| S8 生成式 | `diff/s8_abi_fuzz.py`、`s8_layout_fuzz.py`、`s8_mem_fuzz.py`、`s8_fp_fuzz.py` | 固定种子生成式对抗 |
| S8 静态/checked | `tools/s8_static_fuzz.py`、`checked/s8_checked_cases.py` | 静态变异与 checked/必选 trap 分离 |
| S8 一致性/产物 | `consistency/s8_consistency_cases.py`、`tools/s8_artifact_cases.py` | §13.4 八项、ELF/符号/静态字节/ICF |
| S8 确定性 | `determinism/s8_determinism.py` | O0/O2 与重复产物 |

S8 生成式套件 CTest 每个 family 运行 64 seeds；脚本缺省为 48 seeds，可显式扩大样本。
例如 `python3 tests/conformance/diff/s8_abi_fuzz.py --check --seeds 256`；layout/mem/fp 套件同理。

#### S9 freestanding / ARM32

| 范围 | 入口与规模 |
| --- | --- |
| AArch64 bare-metal | `platform/s9_baremetal_cases.py`：ELF/flat、PL011 UART、trap、静态字节、四设备策略与符号审计 |
| ARM32 语义/语料 | `platform/s9_arm32_cases.py`：31 个固定用例 + 306 个 S6/S8 同档案 VM↔AOT 差分 |
| AAPCS32 C caller | `abi/s9_arm32_interop.py`：14 个用例 |
| 反向 ABI | `abi/reverse_interop_cases.py`：总计 19 个，其中 ARM32 9 个 |
| 静态一致/档案隔离 | `tools/s9_static_parity.py`：1072 个静态源 × 2 个裸机档案；`platform/s9_profiles.py` |
| 确定性 | `determinism/s9_determinism.py` |

#### S10 RISC-V32 与长期回归

| 范围 | 入口与规模 |
| --- | --- |
| RISC-V 平台/语义 | `platform/s10_riscv32_cases.py`：31 个固定用例 + 306 个 S6/S8 同档案差分 |
| C caller / 反向 ABI | `abi/s10_riscv32_interop.py`：32 个；`abi/s10_reverse_interop.py`：14 个 |
| 生成式 ABI | `abi/s10_abi_fuzz.py`：CTest 32 seeds × 3 目标 × 2 方向，共 192 个 |
| 静态一致/规模 | `tools/s10_static_parity.py`：1072 个静态源；`tools/s10_frontend_scale.py`：800-case switch |
| 边界/checked/长跳转 | `platform/s10_limits_cases.py`、`checked/s10_checked_cases.py`、`platform/s10_long_branch.py` |
| 长期回归/确定性 | `longterm/s10_longterm.py`、`determinism/s10_determinism.py` |
| 发布审计 | `tools/s10_release_audit.py` |

S10 补充覆盖 240 个 RISC-V 静态变异源、39 个 checked UB 用例、30000 指令 far-branch，以及
div-by-inf、binade 字面量、注解矩阵、closed stdout/broken pipe 与非法 UTF-8 回归。
AAPCS64/AAPCS32/RISC-V ABI 的参考版本、规则矩阵与明确不支持形态见
[conformance/abi/README.md](conformance/abi/README.md)。

### 对抗测试

对抗套件默认注册 35 个入口：21 个 fast；`adversarial.backend_efficiency_m2`、
`adversarial.backend_efficiency_m4`、`adversarial.mutation`、`adversarial.inline_asm`、
`adversarial.runtime_layout`、`adversarial.frontend_performance`、
`adversarial.frontend_performance_mutations`、`adversarial.frontend_source_file`、
`adversarial.module_path`、`adversarial.enum` 与 `adversarial.conditional` 为 slow。
统计构建注册 36 项（fast 21、slow 15）。`adversarial.mutation` 保留父级聚合，4 个 mutant
shard 作为 fixture setup；按 `adversarial.*` 选择时 CTest 还会自动包含所需 fixture setup。

`adversarial.frontend_memory` 覆盖 PhaseSpec、fixture manifest、确定性报告与 G16 证据的缺失、
重复、路径逃逸、弱证据集合、profile/冻结 commit 漂移、分配次数与结构体尺寸门槛失败、
RSS 混入 core、类型化 stress/可复现/ASan/长分支证据漂移、closeout 空日志/无效 JUnit、
回滚 tag 未精确绑定 evidence commit 和条件项缺失；对应正常路径由
`toolchain.frontend_memory_contract` 与 `toolchain.frontend_memory_fixtures` 验证。

`adversarial.frontend_performance` 覆盖 G16c 报告总数/profile、计数器饱和、fixture 哈希、缺失文件集、
空冻结阈值、规模阈值超限、可复现基线漂移、时间聚合漂移、阈值身份漂移、边界 sentinel 与错误 fixture；
正常路径由 `toolchain.frontend_performance_contract` 和
`toolchain.frontend_performance_fixtures` 验证。

`adversarial.frontend_source_file` 覆盖重复 source-file 引用、强制 FNV-1a 碰撞链与扩容、257 文件动态扩容、
四 profile 首次观察顺序、trap/location 标签引用、跨根与对象产物确定性、特殊显示名转义，以及独立解码器拒绝顺序变异。

`adversarial.module_path` 覆盖 G17a source root/package 身份、首匹配与共享预算、硬链接/symlink、
静态存储共享、别名重复、最长前缀、`std` 保留根、悬空候选失败关闭、v1 隐式 source root 延迟绑定、
AOT 嵌套 import 输出别名，以及 `tc --test` 预扫描的首匹配和每测试目录/include/source root 隔离。

`adversarial.enum` 使用独立枚举值、字面量/const_expr、哈希碰撞、跨模块 CT 启动顺序、
精确诊断位置、名义类型、可见性、比较/switch/sizeof 与四 profile ABI 边界模型，并执行
`G17-MUT-14`–`G17-MUT-18` 正式源码变异；证据写入 `.tmp/g17b-mutations/`。

`adversarial.conditional` 使用独立条件环境与选择模型，覆盖 raw asm 精确结束边界、
未选中分支字符集与首诊顺序、表达式/条件组 64/65 深度、256/257 条件集合与长名称、
宿主/cwd/优化隔离、SEM/CT 抑制、条件跨模块传播、根/导入诊断顺序及嵌套 AOT 预扫描，
并执行 `G17-MUT-19`–`G17-MUT-24` 正式源码变异；证据写入 `.tmp/g17c-mutations/`。

### 前端内存与 Parse 热点（0.0.52）

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52
python3 tests/tools/frontend_memory_fixtures.py --check
python3 tests/tools/frontend_memory_baseline.py \
  --build-dir .tmp/build-0.0.52 --phase B0 --fixture FM-00 \
  --output .tmp/frontend_memory/B0-FM-00.json --verify-repeat --check-thresholds
python3 tests/tools/frontend_memory_stage_reports.py \
  --output-dir .tmp/frontend_memory/stages --jobs 4 --repeat 2
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(frontend\.memory_baseline|frontend\.memory_time|frontend\.memory_reproducible)$'
```

`TC_FRONTEND_MEMORY_STATS` 默认关闭；启用后只构建宿主私有探针统计，不改变产品 CLI 或目标运行时。
`frontend.memory_baseline` 仅在统计构建中注册，保留为证据父项，12 个 report fixture 子项覆盖
FM-00/FM-SMALL Bfa 与 FM-14/FM-15 Bfa/Bfb。deterministic report 可并行，observational report
继续独占执行；父项聚合并验证全部报告，可直接运行父项由 CTest 自动包含子项。B1/B2/B3 由
`frontend_memory_stage_reports.py` 从对应 annotated
stage tag 重建。`frontend.memory_time` 仅在非 sanitizer 的 `--time-only` 模式执行严格时间双阈值，
并校验冻结 5 次迭代与 B0 工具链身份；`frontend.memory_reproducible` 读取 CMake 实际编译器和参数，
比较候选与两次独立 Release 统计构建的探针二进制及确定性报告，并保留两份报告文件；G16b 使用
`--phase Bfb --fixture FM-14`。G16a/G16b bundle v2
将 stress、可复现构建和 ASan/UBSan 作为类型化补充证据，Release 验证器重新检查其语义、文件身份和
八项聚焦 JUnit（另 1 项 fixture setup）；核心阈值 CTest 可跨工具链比较冻结数值门槛，正式证据仍要求
B0 工具链身份、时间带与 `time_sampling`，CMake 实际编译器路径必须与工具链清单一致。
ASan/UBSan 构建跳过 time-only 墙钟报告，baseline 报告只采样一次，但保留全部内存与语义检查；正式 G16 证据只从非 sanitizer
Release 构建生成。`frontend.memory_preflight` 在同一统计构建中运行 125 组 stdin/stdout/stderr 组合，
覆盖普通文件、pipe、`/dev/null`、关闭和终端，并验证 `/dev/null` 同源别名仍按既有身份规则返回用法错误。
candidate acceptance bundle 与 G16a/G16b 的 full-regression JUnit 会合并 macOS 隔离的 `frontend.memory_time` 与 G16c host-bound 性能证据，确保 Release 验证的 ctest item set 完整。
ASan acceptance bundle 验证会排除 sanitizer 不支持的 `frontend.memory_reproducible` 与 host-only 性能测试集合，候选 bundle 仍校验完整 item set。
`frontend.memory_stats_isolation`
验证预检后阶段恢复、空统计路径不写文件、启用后的快照形状、符号链接/输入别名拒绝，
以及写入失败时保留旧快照并清理临时文件。
`frontend.memory_preflight_fd` 验证多导入预检在低 `RLIMIT_NOFILE` 下逐项重开输入描述符，
诊断与有效 AOT 产物均不随描述符上限变化；raw asm 正文中的 import 文本不得进入模块队列，
raw asm 后的真实导入仍须参与输出身份保护。

`frontend.memory_lifecycle` 验证 SEM scratch、function scratch、CT 与 IR builder 的释放时机，retained lookup 在 ParseArena 释放后仍稳定，逐项检查最终 IR 的数组、字符串、operand field path、raw asm aux 与 init image 均归属冻结 IR arena，并核对 IR copied-byte 下界与 `parse_other` 向量遥测。

`frontend.memory_unit` 覆盖 SmallVec 0/1/4/5、ChunkVec 255/256/257、精确冻结失败原子性、
字符串 intern、token 跨 chunk、parse union 种类与错误 kind 断言，以及 source/token/raw asm
文本生命周期。驱动预检逐行回收 token arena。当前结论与限制见
[G16 记录](../docs/gates/TC-G16门禁报告-0.0.52.md)。

#### 前端内存对抗覆盖

- 独立算术/诊断/指针 Oracle、文件身份与输出发布攻击。
- 发布工作流、审查证据 JSON/JUnit/worktree/输出身份与工具链失败关闭。
- 后端效率证据、四 profile 深度 `D` trap 优先级、链接布局与运行时缓冲失败关闭。
- 注册的关键源码/证据变异与布局变异必须全部被杀。
- 每次实现默认评估并补齐对抗覆盖；候选与分支收尾运行全套对抗并完成 `review-tc-code` 自审。

完整入口与覆盖快照见 [adversarial/README.md](adversarial/README.md)。

#### 规模与双 bundle 复现

G16b 使用 FM-14/FM-15 的 Bfa/Bfb 报告、M4 `not_applicable` 决策和 Bfb/FM-14 可复现构建。
正式证据仍要求干净候选提交、签名 CI/ASan evidence 与精确绑定 evidence commit 的 annotated
gate tag；本地通过不等于 G16b PASS。

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52
python3 tests/tools/frontend_memory_gate_reports.py \
  --build-dir .tmp/build-0.0.52 --output-dir .tmp/g16b-reports --gate G16b
python3 tests/tools/frontend_memory_reproducible.py \
  --build-dir .tmp/build-0.0.52 --output-dir .tmp/g16b-repro \
  --phase Bfb --fixture FM-14 --jobs 4
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(frontend\.memory_(baseline|time|reproducible|stress)|toolchain\.frontend_memory_(contract|evidence|attestation)|adversarial\.frontend_memory)$'
python3 tests/closeout.py --build-dir .tmp/build-0.0.52
TC_BUILD_DIR=.tmp/build-0.0.52 \
TC_TOOLCHAIN_JSON=.tmp/build-0.0.52/tc-toolchain.json \
python3 tests/tools/s10_release_audit.py --check
```

`frontend_memory_evidence.py --gate G16b` 生成 G16b bundle，`--m4-decision` 校验流式 Lexer
条件项；`frontend_memory_attestation.py --gate G16b` 验证 bundle 与 CI attestation。Release
通过 catalog 的不可变 gate evidence 引用和 `gate_evidence.py` 分发验证 G16a/G16b/G16c，
不再直接下载旧 G16 bundle；任一缺失、身份漂移或签名失败均失败关闭。完整结论见
[G16 门禁报告](../docs/gates/TC-G16门禁报告-0.0.52.md)。

### 编译性能架构与算法复杂度（0.0.53/G16c）

G16c 的[详细设计](../docs/designs/TC编译性能架构与算法复杂度设计-0.0.53.md)、
[开发测试计划](../docs/plans/TC开发计划-0.0.53.md)、
[PhaseSpec](../docs/plans/TC-PhaseSpec-0.0.53.json)与
[验收方案](../docs/plans/TC-G16c验收方案-0.0.53.md)已冻结。G16c M0–M3 已冻结，回滚点为 `m3-v0.0.53`：确定性 fixture/报告、
前端局部/成员/字段/CT/IR/标签索引、直接映射、性能遥测，以及三后端动态有序 source-file 表与确定性 hash 已交付。
M4 的 Bfc 规模/拟合、正式变异与 evidence bundle 已交付；G16c 已 PASS，active evidence commit 为 `9849e3f56884e9772332f6a8f2d0571094b5acd4`，annotated rollback tag 为 `gate-v0.0.53-g16c-corrective-4`。

```sh
cmake -S . -B .tmp/build-0.0.53 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake -S . -B .tmp/build-0.0.53-time -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=OFF
cmake --build .tmp/build-0.0.53
cmake --build .tmp/build-0.0.53-time
python3 tests/tools/frontend_performance_fixtures.py --check
python3 tests/tools/frontend_performance_boundary_fixtures.py --check
python3 tests/tools/frontend_performance_model.py --selftest
python3 tests/tools/frontend_performance_contract.py --check
ctest --test-dir .tmp/build-0.0.53 --output-on-failure \
  -R '^(toolchain\.frontend_performance_.*|frontend\.performance_.*|adversarial\.frontend_(local_index|member_index|source_file|performance.*))$'
```

Bfc 与正式证据可在干净候选提交上按以下入口生成；`rollback_tag` 必须精确指向同一提交：

```sh
ctest --test-dir .tmp/build-0.0.53 --output-on-failure \
  -R '^(frontend\.performance_final|adversarial\.frontend_performance_mutations)$'
python3 tests/tools/frontend_performance_evidence.py generate \
  --build-dir .tmp/build-0.0.53 --time-build-dir .tmp/build-0.0.53-time \
  --reports-dir .tmp/g16c-reports --mutations-dir .tmp/g16c-mutations \
  --acceptance-dir .tmp/g16c-acceptance --asan-build-dir .tmp/build-asan \
  --asan-log .tmp/g16c-asan.log --asan-junit .tmp/g16c-asan.xml \
  --output-dir .tmp/g16c-evidence --rollback-tag gate-v0.0.53-g16c
python3 tests/tools/frontend_performance_evidence.py verify --bundle .tmp/g16c-evidence
```

- `toolchain.frontend_performance_contract`：PhaseSpec、fixture manifest、B0 报告、独立 retained-index
  模型与热点接线校验；selftest 覆盖 8 类失败关闭。
- `toolchain.frontend_performance_fixtures`：40 个规模 fixture 与 17 个语义边界 fixture 的真实文件集、拓扑、SHA-256 与编译器行为校验。
- `frontend.performance_unit`：私有计数器、饱和/重置，真实 SEM/IRGen 局部、成员/字段、CT、IR 与标签索引/直接映射探针，以及共享 AOT source-file 表的 257 文件边界、顺序与统计探针。
- `frontend.performance_scale`：deterministic_core 报告、重复一致性、冻结局部门槛与索引资源统计。
- `frontend.performance_time`：自动确保 `<build-dir>-time` Stats OFF Release 伴随构建，生成 B2 observational_full 原始样本、中位数与 CV。
- `frontend.performance_reproducible`：B2 deterministic_core 重复样本与构建身份一致性。
- `frontend.performance_final`：40 个 fixture 的 Bfc deterministic/observational 报告、9 类规模拟合、B0/Bfc 配对内存与时间观测，以及 Bfc 硬门槛。
- `frontend.performance_source_files`：B3 `FP-IMPORT-256` deterministic_core 报告与冻结 source-file 操作数门槛。
- `toolchain.frontend_performance_evidence`：G16c evidence schema、JUnit、artifact reference、test summary 与条件项的失败关闭自测。
- `adversarial.frontend_performance_mutations`：在私有仓库副本中执行 `G16c-MUT-01`–`G16c-MUT-16`，保存逐项 killed 结果与 SHA-256 证据。
- `toolchain.frontend_performance_fixtures` 还解码 255/256/257 个源文件在四 profile 下的有序标签、trap/location 引用与重复构建确定性。
- B1/B2/B3/Bfc 报告通过 `frontend_performance_reports.py --phase <phase> --check-thresholds` 按 PhaseSpec 冻结门槛判定；局部门槛使用独立 hash/直接映射模型。
- `adversarial.frontend_performance`：报告总数/profile、fixture 哈希、缺失文件集与空冻结阈值。
- `adversarial.frontend_source_file`：重复引用、强制 FNV-1a 碰撞链/扩容、257 文件边界、四 profile 产物顺序/引用、跨根与对象确定性、特殊显示名转义，以及顺序变异拒绝。

对应 schema 为
[前端性能 PhaseSpec](../docs/gates/schemas/frontend-performance-phase-spec.schema.json)、
[前端性能报告](../docs/gates/schemas/frontend-performance-report.schema.json)、
[前端性能 fixture manifest](../docs/gates/schemas/frontend-performance-fixture-manifest.schema.json)、
[前端性能语义边界 manifest](../docs/gates/schemas/frontend-performance-boundary-manifest.schema.json)
与 [G16c evidence](../docs/gates/schemas/g16c-evidence.schema.json)。当前结论与限制见
[G16c 记录](../docs/gates/TC-G16c门禁报告-0.0.53.md)。

## 运行与证据

### 工具链环境

CMake 配置时生成 `.tmp/build/tc-toolchain.json`，记录实际选定的 clang、llvm-ar、llvm-nm、
lld、QEMU 与调试工具。CTest 和直接脚本通过 `tests/toolchain.py` 消费同一份清单；无需手动
前置 PATH，也不会回退到仓库根 `build/`。

```sh
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/s9_capacity_report.py --check
```

AOT 测试默认要求 `clang`、`llvm-ar`（或对应 target ar）、`llvm-nm`、`ld.lld`、
`qemu-system-aarch64`、`qemu-system-arm` 与 `qemu-system-riscv32`；DWARF 校验另需
`llvm-dwarfdump`，真实 gdb 冒烟另需 `gdb`（或 `gdb-multiarch`）。缺失时配置失败。
`-DTC_ENABLE_AOT_TESTS=OFF` 只关闭 lld/qemu 测试项；运行时构建仍需 clang 与 llvm-ar。

可选构建加速依赖：

```sh
# macOS
brew install ninja ccache
# 或：brew install ninja sccache

# Debian/Ubuntu
sudo apt-get install ninja-build ccache

# 验证
ninja --version
ccache --version        # 或 sccache --version
python3 tests/run.py --preset macos-dev-cache --parallel
ccache --show-stats     # 或 sccache --show-stats
```

`macos-dev-cache` 需要 Ninja，并通过 `TC_COMPILER_CACHE=AUTO` 优先发现 ccache，其次发现
sccache。若 preset 目录已用其他生成器配置，使用新的构建目录或按 CMake 提示重新配置。
编译器 launcher 记录在 `CMakeCache.txt`，不进入 `tc-toolchain.json`，避免改变冻结工具链身份。
前端内存可复现检查会继承候选构建的 CMake generator 与 compiler launcher，确保独立构建使用
等价的链接命令和产物身份。
正式证据构建默认 `TC_COMPILER_CACHE=OFF`；缓存只加速 C 编译，不缓存 QEMU、CTest 或 mutation
测试执行。未安装这些可选依赖时，普通 `macos-dev`/`macos-dev-full` 与手动 CMake 构建不受影响。
- ASan 本地运行使用 `ASAN_OPTIONS="$(sh .github/scripts/asan-options.sh)"`；脚本在 Linux 启用
  leak detection，在 macOS 自动关闭，其他平台失败关闭。

### 测试基建契约

- `tests/toolchain.py` 从 `TC_BUILD_DIR/src/driver` 发现 `tc`/`tc-vm`/`tc-aot`/`tc-reduce`。
- `toolchain.presets` 负责严格 C11/POSIX 静态守卫：校验 CMake 与目标运行时编译模式、局部特性
  测试宏、`realpath` 的 X/Open 700 声明、禁用接口、format/冻结 section attribute，以及构建树
  工具链清单与 `tests/run.py --exec` 的失败关闭行为。
- root 权限负向测试通过 `harness/privilege.py` 切换到 `nobody`；缺少账户、fixture 不可遍历或
  降权失败均失败关闭，非 root 执行保持不变，`toolchain.presets` 运行 UID selftest。
- 审查证据由 `tools/review_evidence_collect.py` 按统一 schema 采集，支持 CTest JUnit、构建树
  工具链清单和产物哈希；校验器拒绝 SKIP、disabled、空/嵌套/仅计数套件、隐藏失败与输出/输入别名。
- 性能阶段报告在测量前校验冻结 calibration、当前工具链与基线的摘要/provenance 绑定；环境 B0
  只允许在冻结迭代数之上增加迭代，并用同一组迭代数比较 B0/Bf。
- LEX fuzz 使用 `TC-FZ-LEX-0001`～`0008` 共 8 个确定性分片，每片 25 trials、统一 seed；
  适配器保持原 200 trials 随机序列，counterexample 记录全局 trial 与分片身份。
- `toolchain.implementation_evidence` 校验实现证据优先约束及其接线，不替代具体实现审查。
- `toolchain.source_size` 扫描工作树 C/H 文件：硬阈值 2,500 行/120 KiB，软阈值 1,500 行/80 KiB；当前 233 个文件、0 个硬违规、0 个 allowlist、13 个软提醒。
- 真实测试超时仍然失败，不使用 `until-pass` 或 `after-timeout` 掩盖挂死。
- `harness.selftest_stress` 与 `adversarial.harness_timeout` 覆盖高负载时序、PID 复用、快照失败、
  deadline/清理与进程身份失败关闭。

### 确定性与分片

`determinism.s1` 默认保持完整验证；`--phase=repeated|harness|order` 可单独运行重复执行、
哈希种子或顺序扰动阶段，`--shard-index`/`--shard-count` 对源与用例确定性分片并输出进度。
分片报告使用独立文件名，不能替代完整门禁；`determinism.s1_runner` 覆盖分片、阶段与非法参数行为。

### 调试与发布证据

- `toolchain.debug_elf` 独立解码 ELF/DWARF，校验四种档案映射、符号/行表与共享 linemap
  全序一致、空函数与顶层单元边界、CLI/输出身份/写失败，并以真实 gdb 验证四种 profile。
  调试产物使用根相对路径与 `DW_AT_comp_dir=.`，并验证重复/跨根字节一致。
- 合成 `tc_ir_pc` 使用 64 位 `uint64`，架构 pc 仍为 `code_ptr`；ARM/RISC-V Z0 kind=2 已接受。
  ARM 客户端需 `set arm force-mode thumb`；ARM/RISC-V 合成 IR 单步通过 maintenance packet `s`
  与 flush register-cache 验证同一 RSP 单步。
- `toolchain.g11_evidence` 校验证据 schema、transcript 逐用例断言、SKIP、artifact 摘要与
  provenance 源提交；发布审计可通过 `--require-g11-evidence=<artifact-dir>` 强制校验签名证据。
- 对抗审查证据由 `tests/tools/review_evidence_check.py` 校验统一 schema，正负向测试由
  `toolchain.presets` 与 `release.s10_audit` 执行；它不替代签名 G11 证据。
- 审查证据采集支持 CTest JUnit、构建树工具链清单和产物哈希，强制绑定当前 origin/branch/HEAD，
  并拒绝重复键、非有限数、SKIP、disabled、空/嵌套/仅计数套件、隐藏失败与输出/输入别名。

### 手动审计工具

以下工具不进入 CTest，直接运行时会加载构建树工具链清单，也可通过 `tests/run.py --exec` 执行：

- `tests/tools/abi_mutation_audit.py --check`
- `tests/tools/s9_capacity_report.py --check`
- `tests/tools/s9_softfloat_audit.py --check`

后者扫描 ARM32 运行时对象，确认 binary64 不含 `d` 寄存器浮点指令。

## 性能与规模

### 性能基线

`tools/performance_baseline.py` 生成固定循环工作负载的 JSON 报告，包含 VM 静态编译、AOT
汇编/ELF、汇编与 ELF 字节数、VM 执行，以及可选 QEMU 原生执行。`--iterations` 支持规模曲线，
`--repeat` 控制执行采样；退出状态、stdout 和正常 TC 退出记录必须匹配，时间和 RSS 不作为门禁阈值。

```sh
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/performance_baseline.py \
  --tc-vm .tmp/build/src/driver/tc-vm --tc-aot .tmp/build/src/driver/tc-aot \
  --output .tmp/performance-baseline.json --profile aarch64-baremetal \
  --iterations 100 1000 10000 --repeat 3 --qemu qemu-system-aarch64
```

CTest 入口 `toolchain.performance_baseline` 运行小规模 AArch64 裸机报告；省略 `--qemu` 时只
验证编译与 VM 执行。其它 profile 可显式选择 `arm32-baremetal`、`riscv32-baremetal` 或
`aarch64-linux-user`。

### 0.0.48 规模、布局与运行时缓冲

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
arena 原型只要求几何增长满足 64 KiB/384 KiB；时间和 RSS 不作为阈值。

### 并行与观测

耗时脚本支持有界并行，CTest 对适用入口传入 `--jobs ${TC_TEST_JOBS}`；该值默认取
`min(4, 逻辑核数)`，可通过 `-DTC_TEST_JOBS=N` 覆盖。CTest 同时生成默认资源规格，内部并行
测试申请全部 CPU 槽，避免 CTest `-j` 与脚本内部并发嵌套。

- `tests/harness/runner.py --jobs N`：按 case 分叉 worker，报告仍按 case id 排序；进程树使用
  Linux procfs/macOS libproc 原生快照，保留 `ps` 回退；case deadline 与清理 deadline 分离。
- `harness.selftest_stress`：4 个 selftest 并发重复，覆盖进程启动/清理在高负载下的行为。
- `determinism/s1_determinism.py`、`s2s3_determinism.py`、`s4_determinism.py`、
  `s5_determinism.py`、`s6_determinism.py --jobs N`：并行直接重复阶段，并传给 harness。
- `runtime_size_baseline.py`、`runtime_layout_test.py`、`s9_arm32_cases.py`、
  `s10_riscv32_cases.py`、`s10_abi_fuzz.py --jobs N`：并行独立 case/profile，结果保持原顺序。
- mutation 脚本删除受影响 object、`libtc_core.a` 与目标二进制做定向增量构建，并验证目标二进制
  或暂存 linker script 确实更新。
- `adversarial.mutation` 的 96 个 mutant 按 target 确定性分为 4 个独立仓库/构建 shard，父级校验
  精确覆盖、重复、提交身份与 kill 记录后聚合 JSONL；shard 之间可并行。
- 时间测量继续使用 `RUN_SERIAL`；重建、长跳转等重负载项共享 `tc-heavy` `RESOURCE_LOCKS`，
  其余测试使用独立 workdir 与 CTest CPU 资源规格。
- `TC_COMPILER_CACHE=OFF|AUTO|CCACHE|SCCACHE` 可为开发构建接入编译器缓存；正式证据构建默认 `OFF`。

设置 `TC_TEST_METRICS=1` 后，size baseline 与 runtime layout 输出观测性的 `TEST-METRICS`
（耗时与子进程数）；时间和 RSS 仍不作为门禁阈值。

### 耗时统计与缓存观测

`tests/tools/acceptance_report.py` 为每个 acceptance 项输出耗时与慢项排名：

```sh
python3 tests/tools/acceptance_report.py --report-dir .tmp/acceptance \
  --phase ctest --shard-count 4 --top 20 --check
```

状态与报告字段的含义：

| 字段 | 含义 |
| --- | --- |
| `duration_s` | 测试项自身的 JUnit 耗时 |
| `fixture_duration_s` | 归属到该父项的 fixture setup 耗时 |
| `effective_duration_s` | `duration_s + fixture_duration_s`，用于观察长尾和调度权重 |
| `shard_duration_s` | 整个 CTest 批次的墙钟耗时；`--mode single` 下同一批次记录共享该值 |

阶段墙钟时间应读取状态 JSON 中 `shard_duration_s` 的唯一值，而不是把各项
`effective_duration_s` 相加；后者可能重复计入共享 fixture，且不等于端到端墙钟时间。
当前尚未提供覆盖“构建 → core → gates → closeout → 静态清单”的单命令总计时器，干净构建
与独立静态清单的总耗时也不会自动汇总到 acceptance 报告。

编译器缓存统计独立观察：

```sh
ccache --show-stats
# 或：sccache --show-stats
```

缓存命中率、阶段耗时与慢项排名都只作观测，不改变 PASS/FAIL、语义超时或覆盖集合。

## 验收、续跑与 CI

### 分阶段验收

`tests/acceptance.py` 将验收拆为 `ctest`、`gates`、`closeout` 三个阶段，按稳定 ID 和 CTest
元数据做确定性分片。`--weight-mode auto` 使用版本化的 `tests/acceptance_durations.json`，
也可用 `--duration-model` 指定固定模型或 `--weight-mode history` 使用历史记录。耗时模型同时
参与分片权重、执行顺序和软预算判断，其 SHA-256 纳入证据身份；`--weight-mode timeout` 可显式
回退到 CTest `TIMEOUT`。模型不改变测试语义、deadline、PASS/FAIL 或覆盖集合。

`--mode auto` 在全量运行中使用 `itemized`：每个 CTest 项单独执行，完成后立即原子写入 JSON
状态与日志/JUnit 证据；分片内按耗时权重降序执行，长项优先获得完整预算。外部超时或中断最多
损失当前项，`--resume` 会复用此前已通过项，只重跑未完成项。显式 `--mode single` 保留单次批量
CTest，`--mode sharded` 保留按分片批量执行。
CTest fixture setup 由 `--show-only=json-v1` 声明；当父项被选中时，setup 不再作为独立 acceptance
项重复调度，而是随父项执行并计入有效耗时。itemized 证据只允许这些附带 testcase，且 setup
必须通过，未声明的额外 testcase 仍失败关闭。
`--max-seconds` 提供软时间预算，在项与项之间检查，并把剩余预算传给当前子进程；预算耗尽时
终止当前项、返回 124；若剩余预算小于下一项的耗时模型估计，则在本轮开始前延后该项，避免长项
反复启动后被预算切断。同一命令加 `--resume` 即可继续。证据身份绑定 HEAD、工作区差异、
构建目录、工具链清单、选择条件、分片数与耗时模型摘要。

```sh
# 核心 CTest：默认逐项执行、逐项 checkpoint；可用软预算避免外层硬超时
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards \
  --max-seconds 540 --resume

# 需要按分片批量执行时显式使用 sharded
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode sharded

# 可选：显式单次批量执行，不提供逐项中断保护
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single

# CI matrix 只执行一个分片；aggregate 在下载并合并全部分片后验证完整身份集合
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --exclude '^conformance\.s10_long_branch$' \
  --shard-index 0 --shard-count 4 --mode itemized
python3 tests/acceptance.py --build-dir .tmp/build --phase aggregate \
  --target-phase ctest --shard-count 4 \
  --exclude '^adversarial\.' --exclude '^conformance\.s10_long_branch$'

# diff 与全套 adversarial：单独执行，避免与核心 CTest 重复
python3 tests/acceptance.py --build-dir .tmp/build --phase gates \
  --shard-count 2 --all-shards

# 51 项收尾义务：复用 48 项 CTest 证据，3 项独立审计并行
python3 tests/acceptance.py --build-dir .tmp/build --phase closeout \
  --shard-count 4 --all-shards

# 中断后续跑未完成分片
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --shard-index 2 --resume

# 遥测报告：只观察，不自动修改超时；--check 才要求全部通过
python3 tests/tools/acceptance_report.py --report-dir .tmp/acceptance \
  --phase ctest --shard-count 4 --top 20 --check
```

### Closeout

完整收尾门禁默认执行 `git diff --check HEAD`、全套对抗测试与 51 项收尾检查；指定 `--base` 时
增加已提交分支差异检查。51 项义务保持不变，其中 48 项在身份匹配时复用已完成的 CTest 证据，
3 项独立审计有界并行。gates 与收尾检查均通过 `tests/acceptance.py` 写入身份绑定的逐项证据；
单次调用被中断后，使用同一命令即可复用已完成项并续跑。

为让 48 项 CTest 证据可复用，先运行 core acceptance，再运行 closeout：

```sh
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
python3 tests/closeout.py --build-dir .tmp/build
```

```sh
python3 tests/closeout.py --build-dir .tmp/build
# 发布候选同时检查相对基线的已提交分支差异；基线由发布流程提供
python3 tests/closeout.py --build-dir .tmp/build --base "$TC_RELEASE_BASE_REF"
# 仅运行自动化对抗/差异门禁
python3 tests/closeout.py --build-dir .tmp/build --gates-only
# 中断后续跑；--no-resume-static 可强制重跑全部收尾检查
python3 tests/closeout.py --build-dir .tmp/build --phase static
python3 tests/closeout.py --build-dir .tmp/build --phase static --no-resume-static
# 强制重跑原始 gates
python3 tests/closeout.py --build-dir .tmp/build --no-reuse-gates
```

### CI 分层

- PR 使用 `tests/tools/test_impact.py` 选择 fast 与受影响测试；共享契约、CMake、测试基建和
  工作流变更自动升级为全量，并复用同一 Linux statistics build artifact；全量回退使用单批 CTest，
  ctest/gates/closeout 的软预算分别为 1100/400/100 秒。
- push/`workflow_dispatch` 在 Linux 复用一次构建，构建以带 SHA-256 校验的 tar 归档传递并保留可执行权限；
  core 拆为 4 个 correctness 分片和 4 个 evidence 分片，gates 运行 2 个矩阵分片；aggregate job 下载并合并报告，
  验证同一 HEAD/worktree/build/toolchain 身份、完整 8-shard 集合、无重复或隐藏失败。
   Linux statistics 构建固定为 `Release`；Linux core 排除绑定 macOS B0 工具链的 `frontend.memory_time`
   与 G16c `frontend.performance_(scale|time|final|source_files)`。macOS 生成隔离 host acceptance、B1–Bfc
   报告、Stats-OFF companion 与 G16c ASan 证据；Linux 按 macOS build artifact 身份校验后组装并签名
   G16a/G16b/G16c bundle。ASan core 同时排除 `frontend.memory_reproducible` 与 host-only 性能测试集合。
- evidence lane 使用显式固定归属：`backend.perf`、`frontend.memory_stress`、`frontend.memory_preflight`
  各占一个分片，`toolchain.backend_efficiency_perf` 与其余慢速前端内存门禁共享第四个分片；
  `backend.perf` 由 4 个 profile fixture 子项并行、父级聚合，`frontend.memory_stress` 按 fixture 并行，`frontend.memory_preflight`
  按 125 个 stdio case 并行，报告仍按固定顺序聚合。
- closeout job 下载 core acceptance 证据并复用 48 项 CTest 检查，只执行 3 项独立审计；macOS 构建与 host
   冒烟合并为单个 macOS job，host CTest 使用 `-j2`，并在同一 runner 上完成 G16 reports、stress/reproducible、
   G16c B1–Bfc 报告与 ASan 准备，避免多次获取 hosted macOS arm64 runner；最终 G16a/G16b/G16c bundle 在 Linux 上组装、签名和上传。
   `workflow_dispatch` 可运行完整测试验证；普通 dispatch 不生成 candidate bundle，`release_evidence=true` 模式会生成 candidate bundle 与 GDB peer 证据，macOS host 可通过 `TC_RELEASE_MACOS_RUNNER` 选择专用 runner，未设置时使用 `macos-15`。
- ASan 工作流同样只构建一次并使用校验归档，core 运行 4/4 个 correctness/evidence 分片、gates 运行
  2 个矩阵分片后聚合，再生成签名 ASan bundle。
- core/evidence 分片软预算为 1500 秒，gates 为 900 秒；aggregate 同时生成 `timing.json`，用于观察关键路径，
  不改变单项 CTest 的语义超时或验收阈值。
- CI/ASan 为 push 生成签名的 candidate/ASan acceptance bundle。Release 使用 Release Evidence 记录的候选分支 ref 与 run ID，
  `tests/tools/acceptance_bundle.py verify --build-dir <build>` 校验同一提交的 workflow、ref、
    内容身份、证据哈希、完整记录集合与 attestation；Release Evidence 按 catalog 的不可变引用验证列车全部 gate evidence，
    再复跑长分支、分支 diff 和发布审计；Release tag 不重复完整 CI/ASan。
- 性能、longterm 和扩展 fuzz 由 `.github/workflows/nightly.yml` 运行；`conformance.s10_long_branch`
  在 macOS `test-host` 隔离运行，日志/JUnit 纳入签名 G16a/G16b bundle，Release 仍独立复跑。
- `UBScan` 不是当前仓库配置的工作流；UBSan 已包含在 `ASan` 工作流中。

## 当前验证状态

- 默认构建注册 204 项 CTest（fast 108）；`TC_FRONTEND_MEMORY_STATS=ON` 统计构建注册 233 项。
- 测试提速改造已通过 core acceptance 177/177、gates 33/33、closeout 51/51 与独立静态清单 51/51；core 与 gates 合并覆盖 209 个有效 CTest 项，无缺失、重复或额外项。
- Ninja + ccache 缓存构建已通过同一套完整验证；缓存统计与耗时报告只作观测。
- 源码模块化拆分已完成：SEM、IRGen、工程测试 runner、AOT 驱动、三后端 emitter 与 GDBstub 均按职责拆分；`toolchain.source_size` 无硬门禁违规。
- 收尾包含 2 项自动门禁与 51 项收尾检查；G0–G16c 全部通过，v0.0.52 已正式发布。
- 0.0.53/G16c 已 PASS：前端索引、性能遥测、三后端动态 source-file 表、Bfc、正式变异与 evidence bundle 均已交付；active evidence commit 为 `9849e3f56884e9772332f6a8f2d0571094b5acd4`，annotated rollback tag 为 `gate-v0.0.53-g16c-corrective-4`。
- 0.0.54/G17 M0 v2 已冻结，M1a/G17a 已关闭；M1b/G17b 已实现枚举前端、CT、诊断与底层整数 lowering，六项聚焦 CTest、独立 Oracle、五项正式变异、本地全量 CTest、closeout 与全套对抗验证通过。扩展对抗覆盖全部底层类型、符号/后缀/范围、const_expr、哈希碰撞、跨模块 CT 启动顺序、精确诊断位置、比较/switch/sizeof 与四 profile AOT ABI 边界。annotated gate tag `gate-v0.0.54-g17b-r2` 已创建；签名 CI evidence 已通过，catalog 中 G17b 为 passed；M2/G17c 条件编译产品、四项聚焦 CTest、独立 Oracle 与六项正式变异已实现，未创建 gate tag；M3–M5/G17d 动态内存产品实现尚未开始。
- 墙钟时间只作观测，不声明全场景编译时间提升；Bfc 报告保留配对时间、内存、原始样本与规模拟合。
- S9：31 个 ARM32 固定用例、306 个 S6/S8 语料、14 个 AAPCS32 C caller、33 个 AAPCS64 C caller、
  19 个反向 ABI 与 1072×2 个静态源一致性。
- S10：31 个 RISC-V 固定用例、306 个同档案语料、32 个 C caller、14 个反向 ABI、1072 个静态源
  一致性与 154×2 个长期回归静态源。

每次阶段/分支收尾还必须通过 `docs.cleanup`（见 [AGENTS.md](../AGENTS.md) 的“收尾工作”和
[详细收尾清单](../.stepcode/constraints/closeout.md)）。

## 参考

- [0.0.46 开发测试计划](../docs/plans/TC开发测试计划-0.0.46.md)
- [0.0.50 开发测试计划](../docs/plans/TC开发计划-0.0.50.md)
- [0.0.53 开发测试计划](../docs/plans/TC开发计划-0.0.53.md)
- [0.0.53 G16c 验收方案](../docs/plans/TC-G16c验收方案-0.0.53.md)
- [0.0.54 开发计划](../docs/plans/TC开发计划-0.0.54.md)
- [0.0.54 模块路径与枚举设计](../docs/designs/TC模块路径与枚举设计-0.0.54.md)
- [0.0.54 动态内存设计](../docs/designs/TC动态内存与宿主对象详细设计-0.0.54.md)
- [0.0.50 语言标准](../docs/standards/TC语言及编译器标准-0.0.50.md)
- [0.0.54 语言标准](../docs/standards/TC语言及编译器标准-0.0.54.md)
- [门禁状态](../docs/gates/README.md)
- [发布流程](../docs/process/TC发布流程.md)
