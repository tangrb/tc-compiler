# 门禁状态（0.0.46–0.0.49）

本目录只保留各阶段的当前门禁结论与可复现证据入口。逐轮审计、修复过程、历史 commit 与环境快照
不进入分支文档；需要追溯时使用 git 历史。

| 门禁 | 阶段 | 结论 | 记录 |
| ---- | ---- | ---- | ---- |
| G0 | S0 契约冻结与测试基建 | **PASS** | [G0](TC-G0门禁报告-0.0.46.md) |
| G1 | S1 LEX/SYN 与扁平 parse IR | **PASS** | [G1](TC-G1门禁报告-0.0.46.md) |
| G2 | S2 模块发现与 IMPORT | **PASS** | [G2](TC-G2门禁报告-0.0.46.md) |
| G3 | S3 名称、类型、转换与布局 | **PASS** | [G3](TC-G3门禁报告-0.0.46.md) |
| G4 | S4 CFG、DI、返回、调用、安全与注解 | **PASS** | [G4](TC-G4门禁报告-0.0.46.md) |
| G5 | S5 CT 与 IR 冻结 | **PASS** | [G5](TC-G5门禁报告-0.0.46.md) |
| G6 | S6 VM 参考实现（W=32/64） | **PASS** | [G6](TC-G6门禁报告-0.0.46.md) |
| G7 | S7 AArch64 子集后端、工具链与差分 | **PASS** | [G7](TC-G7门禁报告-0.0.46.md) |
| G8 | S8 全量语义、运行时与全量差分 | **PASS** | [G8](TC-G8门禁报告-0.0.46.md) |
| G9 | S9 freestanding/裸机与 32 位后端 | **PASS** | [G9](TC-G9门禁报告-0.0.46.md) |
| G10 | S10 多目标扩展与长期回归 | **PASS** | [G10](TC-G10门禁报告-0.0.46.md) |
| G11 | 0.0.47 工具链与工程模型 | **PASS** | [G11](TC-G11门禁报告-0.0.47.md) |
| G12 | 0.0.48 裸机瘦身与运行时模块化 | **PASS** | [G12 记录](TC-G12门禁报告-0.0.48.md)、[M4 记录](TC-M4集成对抗记录-0.0.48.md) |
| G13 | 0.0.49 后端执行效率 | **PASS** | [G13 记录](TC-G13门禁报告-0.0.49.md)、[M0a 记录](TC-M0a前置证据记录-0.0.49.md)、[M0b 记录](TC-M0b实施基线记录-0.0.49.md)、[M1 记录](TC-M1字段复制记录-0.0.49.md)、[M2 记录](TC-M2帧调用记录-0.0.49.md)、[M3 记录](TC-M3浮点记录-0.0.49.md)、[开发测试计划 §7](../TC开发计划-0.0.49.md)、[后端设计](../TC后端执行效率设计-0.0.49.md) |

## 当前结论

- G0–G13 全部通过。
- 0.0.49 后端执行效率设计与开发测试计划已冻结；M0a–M4 开发完成，Bf 与 G13 PASS；[v0.0.49 Release](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) 已正式发布。
- 0.0.48 开发测试计划与运行时模块化设计已冻结，固定 fixture 已登记；M0 基线、fixture
  验证与 arena 原型测量已通过，M1 的 4 KiB/GC/根集合与 B1、M2 的模块/函数 section 与 helper 隔离、M3 的 `D+1`/双 arena/输入缓冲已通过；M4 增加 S11 产物/确定性、真实分配器 16 字节对齐与四 profile 最大 token/混合读取门禁，M5 本地收尾已完成。[v0.0.48 Release](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) 已成功关闭 G12，发布流程见 [TC 发布流程](../TC发布流程.md)。
- 当前注册 141 项 CTest（fast 68）；收尾包含 2 项自动门禁与 51 项静态检查；CI 预设排除资源密集的
  `conformance.s10_long_branch` 后运行 140 项；`vm.gdb.protocol` 为 451 checks。
- 0.0.49 完整 CTest 141/141、对抗 15/15、ASan/UBSan 140/140 与 closeout 51/51 通过；27 个关键源码/证据变异与 44 个 M1–M4 布局变异全部杀死。[Release run 48028779874](https://github.com/tangrb/tc-compiler/actions/runs/48028779874) 的 Gate、双平台构建与 Publish 全部成功。
- 测试基建支持有界 `--jobs`、Linux procfs/缓存 macOS libproc 进程快照、mutation 定向增量构建，
  以及 `TC_TEST_METRICS=1` 观测性耗时/子进程计数；harness case/清理 deadline 分离，
  并行压力与 deadline/清理/进程身份对抗入口覆盖高负载行为。
- 性能阶段报告校验冻结 calibration、当前工具链与 B0 绑定；在线文档由冻结 Markdown 生成并
  校验源哈希；审查证据按统一 schema 采集并校验 JSON/JUnit/worktree/输出身份完整性；
  产品工具从 `TC_BUILD_DIR` 发现；
  root 权限负向测试切换到 `nobody`，缺少账户或 fixture 不可遍历均失败关闭；LEX fuzz 使用 8×25
  确定性分片并保持原 200 trials 序列。
- CMake 构建树工具链清单统一 CTest 与直接脚本环境；`tests/run.py --exec` 为手工执行入口，
  `tests/closeout.py` 自动执行差异/对抗门禁与 51 项静态检查，CI/ASan/Release 另有独立门禁步骤。
- 发布门禁校验自动/手动 tag 的 commit/tag 与签名证据，并强制 action SHA 固定、
  默认只读权限、禁止 `pull_request_target`/失败开放步骤、证据查询绑定 commit 与
  候选目录限定清理。
- 固定 Linux CI 的四 profile 真实 gdb 签名证据已通过发布审计；本地、SKIP 或不完整证据不能关闭 G11/G12。
- 当前能力、实现边界与完整复现命令见 [README](../../README.md)、[AGENTS](../../AGENTS.md) 与
  [tests/README](../../tests/README.md)。

## 0.0.49 M0a 证据入口

| 范围 | 当前证据 |
| --- | --- |
| fixture manifest/追溯、报告契约与能力矩阵 | `toolchain.backend_efficiency_manifest`、`toolchain.backend_efficiency_report` |
| RISC-V32 FP 状态探针 | `toolchain.backend_efficiency_fp` |
| 四 profile dynamic-insn/ELF 校准、重复与跨根协议 | `toolchain.backend_efficiency_perf`、`tests/fixtures/backend_efficiency/perf_workloads/calibration.json` |
| ARM32 帧表返回平衡 | `conformance.s9_arm32`、`conformance.s9_arm32_interop`、`determinism.s9`、`adversarial.mutation` |
| M0a 失败关闭 | `adversarial.backend_efficiency_m0a` |

结论、复现命令与当前限制见 [M0a 记录](TC-M0a前置证据记录-0.0.49.md)。

## 0.0.49 M0b 证据入口

| 范围 | 当前证据 |
| --- | --- |
| 宿主能力、访问事实、帧分析与报告契约 | `backend.opt_facts`、`backend.frame_analysis`、`backend.report` |
| fixture 静态/运行期望与结构断言 | `backend.execution` |
| 四 profile B0、asm/obj/ELF/flat 跨根确定性与 dynamic insns | `backend.perf`、`.tmp/build/backend-efficiency-b0.json` |
| M0b 失败关闭 | `adversarial.backend_efficiency_m0b` |

结论、复现命令与当前限制见 [M0b 记录](TC-M0b实施基线记录-0.0.49.md)。

## 0.0.49 M3 证据入口

| 范围 | 当前证据 |
| --- | --- |
| 四 profile 浮点执行、特殊位模式与固定种子 fuzz | `backend.float_fuzz` |
| 原生指令、helper 回退与 FP 状态保存恢复 | `backend.float_fuzz`、`toolchain.backend_efficiency_fp`、`toolchain.backend_efficiency_fp_state`（F32/F64 正常/NaN/Inf、strict trap、返回值、调用者状态、helper 命中与超时） |
| 四 profile B3 dynamic insn/ELF 门槛 | `backend.perf`、`.tmp/build/backend-efficiency-b3.json` |
| M3 失败关闭 | `adversarial.backend_efficiency_m3` |

结论、复现命令与当前限制见 [M3 记录](TC-M3浮点记录-0.0.49.md)。

## 对抗审查证据

对抗审查证据 JSON 使用
[统一 schema](schemas/adversarial-review-evidence.schema.json)，记录候选 commit、工具链版本、
本地/远端结果、额外测试命令、产物 SHA-256 与发现。`tests/tools/review_evidence_collect.py`
从构建树工具链清单、CTest JUnit 报告和产物文件采集证据，强制绑定当前 origin/branch/HEAD，
并拒绝 SKIP、disabled、空/嵌套/仅计数 JUnit、隐藏失败节点、非法时间与非法计数；
`tests/tools/review_evidence_check.py` 提供正负向校验，并由 `toolchain.presets` 与
`release.s10_audit` 消费。该证据是审查摘要，不替代 CTest transcript、
发布审计或签名 G11 证据。

## 门禁记录模板

每份门禁记录只保留当前结论与可复现证据，建议章节为：

1. 结论与范围；
2. 证据入口；
3. 复现命令；
4. 当前限制。

逐轮审计、修复过程、历史 commit 与环境快照留在 git 历史，不写入分支文档。

## 0.0.48 M0 证据入口

| 范围 | 当前证据 |
| ---- | ---- |
| 固定 fixture、侧车与 case id | `toolchain.runtime_size_fixtures` |
| 四 profile B0（M0 历史基线）、ELF/section/BSS/归档闭包 | `toolchain.size_baseline` |
| 双 allocator、16 KiB Token、混合读取与 restart/replay | `toolchain.arena_prototype` |
| 语义/输入、诊断、指针、文件身份、发布工作流与 M0 工具对抗 | `adversarial.semantics_oracle`、`adversarial.diagnostics`、`adversarial.pointer_state`、`adversarial.filesystem`、`adversarial.release_workflow`、`adversarial.runtime_size` |
| 关键源码变异 | `adversarial.mutation`（当前总数见“当前结论”） |

## 0.0.48 M1 证据入口

| 范围 | 当前证据 |
| ---- | ---- |
| 四 profile B1、4 KiB、GC、根集合、ICF、flat 重复 | `toolchain.size_baseline`、`toolchain.runtime_layout` |
| M1 失败关闭与负向变异 | `adversarial.runtime_layout` |
| 并行、进程快照、增量 mutation 与性能观测 | `tests/README.md`、`src/CONTRACTS.md` |

## 0.0.48 M2 证据入口

| 范围 | 当前证据 |
| ---- | ---- |
| 运行时模块、类型专用 helper 与混合读取 | `runtime.unit`、`toolchain.runtime_layout` |
| 函数/描述符 GC、模块闭包、helper 隔离与命名 section | `toolchain.runtime_layout`、`conformance.s8_artifact` |
| M2 模块/helper/section 对抗 | `adversarial.runtime_layout` |
| 自动对抗/差异门禁与静态收尾 | `tests/closeout.py --gates-only`、`tests/closeout.py` |

## 0.0.48 M3 与 harness 证据入口

| 范围 | 当前证据 |
| ---- | ---- |
| `D+1` 帧表、64/384 KiB 双 arena、16 KiB Token/replay 与十进制几何增长 | `runtime.unit`、`toolchain.runtime_layout`、`toolchain.arena_prototype` |
| M3 BSS/arena/状态码失败关闭 | `adversarial.runtime_layout` |
| harness deadline、清理预算、PID 复用、快照失败与 libproc 缓存 | `adversarial.harness_timeout` |
| harness 高负载并发重复 | `harness.selftest_stress` |

## 0.0.48 M4 证据入口

| 范围 | 当前证据 |
| ---- | ---- |
| 四 profile asm/obj/ELF/flat 与重复静态字节 | `conformance.s11_artifact` |
| 四 profile 重复/跨根/O0/O2/checked 分离 | `determinism.s11` |
| B1→最终 ELF/BSS 门槛 | `toolchain.size_baseline` |
| M4 失败关闭、S11 门禁与 allocator 内部错误/OOM 分离 | `adversarial.runtime_layout`（2 项故障注入） |
| 真实分配器对齐与四 profile 最大 token/混合读取 | `runtime.allocator`、`conformance.s11_runtime_alloc` |
| 分支提交差异空白与审查证据结构 | `tests/closeout.py --base`、[证据 schema](schemas/adversarial-review-evidence.schema.json) |

## 0.0.47 证据入口

| 范围 | 当前证据 |
| ---- | ---- |
| P0–P3 版本、CLI、初始化、manifest 与路径 | `cli.contract`、`project.manifest`、`project.init`、`project.init_fault`、`project.paths_unit`、`project.paths`、`project.paths_aot`、`project.test_runner` |
| P4a / T2 行表与源级映射 | `linemap.unit`、`p4a.debug`、`t2.debug`、`t2.gdb` |
| T1 观测 | `t1.observe` |
| T3 GDBstub | `gdb_journal.unit`、`gdb_rsp.unit`、`vm.gdb.protocol`、`vm.gdb.semantics`、`vm.gdb.e2e` |
| P4b / G11 调试 ELF 与签名证据 | `toolchain.debug_elf`、`toolchain.g11_evidence`、`release.s10_audit` |
| T4–T6 诊断、测试基建与可复现发布 | `t4.diag`、`toolchain.diag_json`、`toolchain.presets`、`toolchain.reduce`、`release.t6_repro`、`release.layout` |
| 开发反馈与度量 | `determinism.s1_runner`、`toolchain.performance_baseline`（时间与 RSS 仅作观测） |
| 对抗验证与发布门禁 | `adversarial.semantics_oracle`、`adversarial.diagnostics`、`adversarial.pointer_state`、`adversarial.filesystem`、`adversarial.release_workflow`、`adversarial.runtime_size`、`adversarial.mutation`、`release.audit_selftest`、`release.s10_audit` |

规范依据始终是 [标准](../TC语言及编译器标准-0.0.46.md)、
[设计](../TC原生编译器设计说明书-0.0.46.md) 与
[开发测试计划](../TC开发测试计划-0.0.46.md)；门禁记录不增加或放宽任何规范要求。
