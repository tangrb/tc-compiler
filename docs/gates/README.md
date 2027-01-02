# 门禁状态（0.0.46–0.0.54）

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
| G16c | 0.0.53 编译性能架构与算法复杂度 | **PASS** | [G16c 记录](TC-G16c门禁报告-0.0.53.md)、[开发测试计划](../plans/TC开发计划-0.0.53.md)、[详细设计](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json)、[验收方案](../plans/TC-G16c验收方案-0.0.53.md) |
| G17a/G17b/G17c/G17d | 0.0.54 Package 模型、模块路径、枚举、条件编译与动态内存 | **G17a 已通过签名 evidence，catalog 为 passed；G17b 已实现并完成本地验证，annotated gate tag `gate-v0.0.54-g17b-r2` 已创建，签名 CI evidence 已通过，catalog 为 passed；G17c/G17d 尚未关闭** | [G17 记录](TC-G17门禁报告-0.0.54.md)、[开发计划](../plans/TC开发计划-0.0.54.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.54.json) |

## 当前结论

- G0–G16c 全部通过，v0.0.52 已正式发布；已发布语言/契约为 0.0.50/2，当前开发分支为 0.0.54/3。
- G16a/G16b 已通过并随 v0.0.52 正式发布；签名 evidence、CI/ASan 与 Release 验收已完成。
- G16c 已 PASS：active evidence commit 为 `9849e3f56884e9772332f6a8f2d0571094b5acd4`，annotated rollback tag 为 `gate-v0.0.53-g16c-corrective-4`。G16c 是 G17 的强制前置，R1/`v0.0.52` 范围不变，G16c 纳入 R2。
- 0.0.54/G17 M0 v2 已冻结，M0 v3 已增补条件编译并重新冻结；M1a/G17a 已关闭；M1b/G17b 已实现枚举前端、CT、四个诊断与底层整数 lowering，六项聚焦 CTest、独立 Oracle、`G17-MUT-14`–`G17-MUT-18` 正式变异、本地全量 CTest、closeout 与全套对抗验证通过。扩展对抗覆盖全部底层类型、符号/后缀/范围、const_expr、哈希碰撞、跨模块 CT 启动顺序、精确诊断位置、比较/switch/sizeof 与四 profile AOT ABI 边界。annotated gate tag `gate-v0.0.54-g17b-r2` 已创建；签名 CI evidence 已通过，catalog 中 G17b 为 passed；M2/G17c 条件编译产品、独立 Oracle 与六项正式变异已完成，未创建 gate tag；M3–M5/G17d 动态内存尚未实现。
- 默认构建注册 204 项 CTest（fast 108）；统计构建注册 233 项。收尾包含 2 项自动门禁与 51 项收尾检查，其中 48 项复用 CTest 证据、3 项独立审计并行。
- 测试提速基建已落地并通过 core acceptance 177/177、gates 33/33、closeout 51/51 与静态清单 51/51：mutation 四分片、`backend.perf` 共享基线加四 profile 子项、前端内存 12 个 report 子项、版本化耗时分片、worktree 影响分析与资源锁调度；core/gates 合并覆盖 209 个有效 CTest 项。
- Ninja + ccache 缓存构建已通过同一套完整验证；缓存 launcher 不进入语义工具链清单，命中率与耗时只作观测。
- 源码模块化已完成：SEM、IRGen、工程测试 runner、AOT 驱动、三后端 emitter 与 GDBstub 均按职责拆分；`toolchain.source_size` 当前 233 个 C/H 文件、0 个硬违规、0 个 allowlist、13 个软提醒。
- 证据 bundle v2 校验阶段 tag/commit、源码/二进制/工具链身份、严格 JUnit、结构化变异记录、类型化 stress/可复现/ASan/长分支证据、`time_sampling`、closeout 日志/JUnit 与独立通过决策。
- 当前门禁契约：rollback tag 必须精确指向 evidence commit；Gate/Phase/Release Evidence 分层，catalog 记录不可变 gate evidence 引用，host matrix 从 measurement host report 派生；R2 最终候选生成签名 Release Evidence，绑定列车全部 passed gate、`not_applicable` gate 的 N/A record、CI/ASan/G11、host matrix 与 artifact 哈希；Release tag 必须登记在 release catalog；CI 默认 token 权限为只读；AOT 工作区替换失败关闭，symlinked TMPDIR 路径脱敏由 `release.layout` 覆盖。
- PR 运行 fast/受影响测试；push/`workflow_dispatch` 在 Linux 运行完整 core/gates/closeout，macOS 提供并行 fast、AOT 冒烟与隔离长分支证据。CI 分层、分片、平台证据边界与 bundle 组装细节见 [tests/README.md](../../tests/README.md)。
- 测试基建支持有界并行、身份绑定续跑、证据复用、候选 bundle、细粒度影响分析、进程树快照与定向增量 mutation；可选 `macos-dev-cache` 提供 Ninja/ccache/sccache 开发加速，正式证据构建默认关闭编译器缓存。缓存 launcher 不进入语义工具链清单，可复现检查继承 generator/launcher；`acceptance_report.py` 提供测试项、fixture 有效耗时与阶段墙钟统计，缓存命中率只作观测。性能报告只使用冻结 calibration 和当前工具链身份。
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
| 0.0.52 G16 | [G16 记录](TC-G16门禁报告-0.0.52.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.52.json)、[开发测试计划](../plans/TC开发计划-0.0.52.md)、[PhaseSpec schema](schemas/frontend-memory-phase-spec.schema.json)、[fixture manifest schema](schemas/frontend-memory-fixture-manifest.schema.json)、[前端内存报告 schema](schemas/frontend-memory-report.schema.json)、[G16 证据 schema](schemas/g16-evidence.schema.json)、`frontend.memory_*`、FM-14/FM-15 Bfa/Bfb、M4 N/A、`conformance.s10_long_branch`、`toolchain.frontend_memory_evidence`、`toolchain.frontend_memory_attestation`、完整 CTest、closeout、ASan/UBSan 与 catalog gate evidence Release 验证 |
| 0.0.53 G16c | [G16c 记录](TC-G16c门禁报告-0.0.53.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json)、[fixture manifest](../../tests/fixtures/frontend_performance/manifest.json)、[boundary manifest](../../tests/fixtures/frontend_performance/boundary/manifest.json)、`toolchain.frontend_performance_*`、`frontend.performance_*`、`adversarial.frontend_local_index`、`adversarial.frontend_member_index`、`adversarial.frontend_source_file`、`adversarial.frontend_performance`、`adversarial.frontend_performance_mutations` 与 `adversarial.mutation` |
| 0.0.54 G17 M0 v2/v3 | [G17 记录](TC-G17门禁报告-0.0.54.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.54.json)、[PhaseSpec schema](schemas/g17-phase-spec.schema.json)、[私有契约 schema](schemas/g17-contracts.schema.json)、[证据 schema](schemas/g17-evidence.schema.json)、`toolchain.g17_contract`、`g17_evidence.py`、`gate_evidence.py`；M1a/G17a 已通过聚焦测试/变异、本地全量 CTest、closeout 与全套对抗验证，annotated gate tag `gate-v0.0.54-g17a-r2` 已创建，签名 CI evidence 已通过且 catalog 中 G17a 为 passed；M1b/G17b 已实现六项聚焦 CTest、独立 Oracle、五项正式变异、扩展对抗覆盖、本地全量 CTest、closeout 与全套对抗验证，annotated gate tag `gate-v0.0.54-g17b-r2` 已创建；签名 CI evidence 已通过，catalog 中 G17b 为 passed；M2/G17c 已实现四项聚焦 CTest、独立 Oracle 与六项正式变异，未创建 gate tag；M3–M5/G17d 尚未实现 |
| 0.0.54 发布目录/证据 | [发布目录与证据模型](../designs/TC发布目录与证据模型-0.0.54.md)、[release catalog](../releases/trains.json)、[catalog schema](schemas/release-catalog.schema.json)、[evidence schema](schemas/release-evidence.schema.json)、[N/A schema](schemas/gate-na.schema.json)、[completed schema](schemas/gate-conditional.schema.json)、`toolchain.release_catalog`、`toolchain.release_evidence`、`release_gate_evidence.py`、`g17_evidence.py`、`gate_evidence.py`、`adversarial.release_workflow`、不可变 gate evidence 引用、条件 gate N/A、measurement host report、Release Evidence 触发 tag/发布与 tag 不重复完整矩阵 |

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
