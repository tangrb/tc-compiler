# 门禁状态（0.0.46–0.0.53）

本目录只保留当前门禁结论与可复现证据入口。逐轮审计、修复过程、历史 commit 与环境快照保留在
git 历史中；GitHub Release、CI、Issue 与在线页面只用于发布溯源，不作为门禁或语义权威。

## 文档组织规则

- 每个版本只能保留一份 gate 文档；子 gate、子阶段和条件项必须作为该文档内的章节，不得另建独立文档。
- 多 gate 版本使用父 gate 名称命名，例如 `TC-G0-G10门禁报告-0.0.46.md` 与 `TC-G16门禁报告-0.0.52.md`。
- `docs.cleanup` 按版本校验 gate 文档数量，发现多份时失败关闭。

| 门禁 | 阶段 | 结论 | 记录 |
| ---- | ---- | ---- | ---- |
| G0 | S0 契约冻结与测试基建 | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G1 | S1 LEX/SYN 与扁平 parse IR | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G2 | S2 模块发现与 IMPORT | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G3 | S3 名称、类型、转换与布局 | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G4 | S4 CFG、DI、返回、调用、安全与注解 | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G5 | S5 CT 与 IR 冻结 | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G6 | S6 VM 参考实现（W=32/64） | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G7 | S7 AArch64 子集后端、工具链与差分 | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G8 | S8 全量语义、运行时与全量差分 | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G9 | S9 freestanding/裸机与 32 位后端 | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G10 | S10 多目标扩展与长期回归 | **PASS** | [0.0.46 gate](TC-G0-G10门禁报告-0.0.46.md) |
| G11 | 0.0.47 工具链与工程模型 | **PASS** | [G11](TC-G11门禁报告-0.0.47.md) |
| G12 | 0.0.48 裸机瘦身与运行时模块化 | **PASS** | [G12](TC-G12门禁报告-0.0.48.md) |
| G13 | 0.0.49 后端执行效率 | **PASS** | [G13](TC-G13门禁报告-0.0.49.md) |
| G14 | 0.0.50 内联汇编与私有 intrinsics | **PASS** | [门禁报告](TC-G14门禁报告-0.0.50.md)、[开发测试计划](../plans/TC开发计划-0.0.50.md)、[详细设计](../designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) |
| G15 | 0.0.51 发布编排与发布安全 | **PASS** | [门禁报告](TC-G15门禁报告-0.0.51.md)、[开发测试计划](../plans/TC开发计划-0.0.51.md)、[详细设计](../designs/TC发布编排详细设计-0.0.51.md) |
| G16a | 0.0.52 核心前端内存 | **PASS** | [0.0.52 gate](TC-G16门禁报告-0.0.52.md)、[开发测试计划](../plans/TC开发计划-0.0.52.md)、[详细设计](../designs/TC前端内存优化设计-0.0.52.md) |
| G16b | 0.0.52 规模扩展 | **PASS** | [0.0.52 gate](TC-G16门禁报告-0.0.52.md)、[开发测试计划](../plans/TC开发计划-0.0.52.md) |
| G16c | 0.0.53 编译性能架构与算法复杂度 | M0 已冻结，M1 已实施，M2 已冻结 | [G16c 记录](TC-G16c门禁报告-0.0.53.md)、[开发测试计划](../plans/TC开发计划-0.0.53.md)、[详细设计](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json)、[验收方案](../plans/TC-G16c验收方案-0.0.53.md) |

## 当前结论

- G0–G16b 全部通过，v0.0.52 已正式发布，当前语言/契约为 0.0.50/2。
- G16a/G16b active annotated tag 为 `gate-v0.0.52-g16a-corrective-9` 与 `gate-v0.0.52-g16b-corrective-5`。
- G16a 覆盖 arena release 旧 block 链保留、严格时间门禁与冻结 5 次采样证明、候选编译器绑定的可复现构建、`parse_other`/IR copied-byte 遥测及 W32 DI 自动化；M1–M3 内存、复制字节、分配次数、结构体尺寸、DI 与生命周期目标全部满足。
- G16b Bfb 预算与 M4 N/A 均通过；签名 evidence、CI/ASan 与 Release 验收已完成。
- G16c M0 已冻结：40 个规模 fixture、17 个语义边界 fixture、80 份 B0 报告、24 个热点接线检查、15 个正式门槛与 PhaseSpec commit 绑定已完成；M1 局部索引已实施，M2 成员/字段/CT/IR/标签映射已冻结，AOT 动态 source-file 表仍待 M3。G16c 是 G17 标准库实现的强制前置，R1/`v0.0.52` 范围不变，G16c 纳入 R2。
- G16c M1 已实现 SEM/IRGen 局部名称索引与 SEM statement→local 直接映射；B1 规模、重复确定性与观测报告通过。11 个固定局部索引对抗用例与 3 个源码变异均通过；M3 与 G16c 最终门禁仍未完成。
- G16c M2 已冻结于提交 `7323c28918dd224bea0194378eb72227a7bc4875`：SEM 成员/字段索引、SEM/retained 声明映射、CT 函数/声明/局部结果映射、IR 函数/静态对象映射、SEM/IRGen 标签索引与 IMPORT 冲突预检索引均通过阶段验收；40 份 B2 deterministic_core 报告、11 项阶段阈值、完整 CTest 184/184、34 个产品对抗、14 个 M2 源码变异与全套对抗选择 26/26（25 个对抗入口加 1 个 fixture setup）通过，注册源码/证据变异 96/96 杀死。墙钟观测混合，M4/Bfc 须进一步配对验证；M3 与 G16c 最终门禁仍未完成。
- 默认构建注册 170 项 CTest（fast 90）；统计构建注册 184 项。收尾包含 2 项自动门禁与 51 项收尾检查，其中 48 项复用 CTest 证据、3 项独立审计并行。
- 证据 bundle v2 校验阶段 tag/commit、源码/二进制/工具链身份、严格 JUnit、结构化变异记录、类型化 stress/可复现/ASan/长分支证据、`time_sampling`、closeout 日志/JUnit 与独立通过决策。
- 当前门禁契约：rollback tag 必须精确指向 evidence commit；长分支日志/JUnit 纳入签名 G16a/G16b bundle；CI 默认 token 权限为只读；AOT 工作区替换失败关闭，symlinked TMPDIR 路径脱敏由 `release.layout` 覆盖。
- PR 运行 fast/受影响测试，全量回退使用单批 CTest；push/tag/`workflow_dispatch` 在 Linux Release statistics 构建上运行完整 core/gates/closeout，push/tag 另跑特权 GDB peer 门禁，macOS 运行并行 fast、代表性 AOT 冒烟与隔离长分支证据；Linux core 排除绑定 macOS B0 工具链的 `frontend.memory_time`，macOS 生成隔离 acceptance 证据，Linux 按 macOS build artifact 身份校验后合入 G16a/G16b bundle；ASan core 排除要求非 sanitizer Release 候选的 `frontend.memory_reproducible` 与 `frontend.performance_time`；core 使用 4 个 correctness 与 4 个固定 evidence 分片，macOS build、host、长分支证据与 G16 准备合并为单个 job，最终 bundle 在 Linux 组装、签名和上传，避免多次获取 hosted runner；长分支日志/JUnit 纳入签名 G16a/G16b bundle，Release 仍独立复跑。
- 测试基建支持有界并行、身份绑定续跑、证据复用、候选 bundle、影响分析、进程树快照与定向增量 mutation；性能报告只使用冻结 calibration 和当前工具链身份。
- 当前能力、实现边界与完整复现命令见 [README](../../README.md)、[AGENTS](../../AGENTS.md) 与
  [tests/README](../../tests/README.md)。

## 证据入口

| 版本 | 当前证据 |
| ---- | ---- |
| 0.0.46 | [G0–G10 记录](TC-G0-G10门禁报告-0.0.46.md)、`frontend.unit`、`sem.unit`、`ct.unit`、`ir.unit`、`vm.unit`、S1–S10 一致性/差分/ABI/平台套件、`release.s10_audit` |
| 0.0.47 | `cli.contract`、`project.*`、`linemap.unit`、`p4a.debug`、`t1.observe`、`t2.debug`、`t2.gdb`、`gdb_journal.unit`、`gdb_rsp.unit`、`vm.gdb.*`、`toolchain.debug_elf`、`toolchain.g11_evidence`、`t4.diag`、`toolchain.diag_json`、`toolchain.presets`、`toolchain.reduce`、`release.t6_repro` |
| 0.0.48 | `toolchain.runtime_size_fixtures`、`toolchain.size_baseline`、`toolchain.runtime_layout`、`toolchain.arena_prototype`、`runtime.unit`、`runtime.allocator`、`conformance.s11_artifact`、`conformance.s11_runtime_alloc`、`determinism.s11` |
| 0.0.49 | `toolchain.backend_efficiency_*`、`backend.opt_facts`、`backend.frame_analysis`、`backend.report`、`backend.execution`、`backend.asm_shape`、`backend.frame_abi`、`backend.float_fuzz`、`backend.report_cli`、`backend.perf` |
| 0.0.50 准入/M0b | `toolchain.inline_asm_fd`、`toolchain.inline_asm_m0a`、`toolchain.inline_asm_b0`、`adversarial.inline_asm_gate`、`adversarial.inline_asm_m0b` |
| 0.0.50 产品 | `frontend.inline_asm`、`ir.asm_intrinsics`、`backend.inline_asm_shape`、`backend.asm_execution`、`runtime.intrinsics`、`conformance.s12_inline_asm`、`determinism.s12`、`adversarial.inline_asm` |
| 0.0.50 发布加固 | `adversarial.release_workflow`、`adversarial.backend_efficiency_m0a`、`conformance.abi_reverse`、`tests/tools/abi_mutation_audit.py`、CI 必需工具与 fixture tracked 检查 |
| 0.0.50 实现安全 | `adversarial.security_hardening`、`vm.gdb.protocol`、`project.test_runner`、`src/CONTRACTS.md` |
| 0.0.50 验收基建 | `tests/acceptance.py`、`tests/closeout.py`、`tests/tools/acceptance_bundle.py`、`tests/tools/test_impact.py`、CI/ASan/GDB Evidence/nightly 工作流 |
| 0.0.51 发布编排 | `adversarial.release_workflow`、`release.s10_audit`、macOS `test-host` 依赖、annotated gate tag 身份/祖先校验、直接 Release 查询、draft 手动恢复、tag CI/ASan 有界等待与重复发布保护 |
| 0.0.52 G16 | [G16 记录](TC-G16门禁报告-0.0.52.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.52.json)、[开发测试计划](../plans/TC开发计划-0.0.52.md)、[PhaseSpec schema](schemas/frontend-memory-phase-spec.schema.json)、[fixture manifest schema](schemas/frontend-memory-fixture-manifest.schema.json)、[前端内存报告 schema](schemas/frontend-memory-report.schema.json)、[G16 证据 schema](schemas/g16-evidence.schema.json)、`frontend.memory_*`、FM-14/FM-15 Bfa/Bfb、M4 N/A、`conformance.s10_long_branch`、`toolchain.frontend_memory_evidence`、`toolchain.frontend_memory_attestation`、完整 CTest、closeout、ASan/UBSan 与双 bundle Release 验证 |
| 0.0.53 G16c | [G16c 记录](TC-G16c门禁报告-0.0.53.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json)、[fixture manifest](../../tests/fixtures/frontend_performance/manifest.json)、[boundary manifest](../../tests/fixtures/frontend_performance/boundary/manifest.json)、`toolchain.frontend_performance_*`、`frontend.performance_*`、`adversarial.frontend_local_index`、`adversarial.frontend_member_index`、`adversarial.frontend_performance` 与 `adversarial.mutation` |

0.0.50 产品入口均已实现为真实套件，G14 PASS，v0.0.50 已正式发布。各阶段结论、复现命令与当前限制见
[0.0.48 记录](TC-G12门禁报告-0.0.48.md)、[0.0.49 记录](TC-G13门禁报告-0.0.49.md)与
[0.0.50 准入记录](TC-G14门禁报告-0.0.50.md)；0.0.51 发布门禁结论见
[G15 记录](TC-G15门禁报告-0.0.51.md)。

## 对抗审查证据

对抗审查证据 JSON 使用[统一 schema](schemas/adversarial-review-evidence.schema.json)，记录候选
commit、工具链版本、结果、额外测试命令、产物 SHA-256 与发现。`tests/tools/review_evidence_collect.py`
从构建树工具链清单、CTest JUnit 报告和产物文件采集证据，强制绑定当前 origin/branch/HEAD，并拒绝
SKIP、disabled、空/嵌套/仅计数 JUnit、隐藏失败节点、非法时间与非法计数；
`tests/tools/review_evidence_check.py` 提供正负向校验，由 `toolchain.presets` 与 `release.s10_audit`
消费。该证据不替代 CTest transcript、发布审计或签名 G11 证据。

## 门禁记录模板

每份门禁记录只保留：

1. 结论与范围；
2. 证据入口；
3. 复现命令；
4. 当前限制。

规范依据始终是仓库内标准、设计、开发测试计划与独立 Oracle；门禁记录不增加或放宽规范要求。
