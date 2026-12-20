# 门禁状态（0.0.46–0.0.51）

本目录只保留当前门禁结论与可复现证据入口。逐轮审计、修复过程、历史 commit 与环境快照保留在
git 历史中；GitHub Release、CI、Issue 与在线页面只用于发布溯源，不作为门禁或语义权威。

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
| G12 | 0.0.48 裸机瘦身与运行时模块化 | **PASS** | [G12](TC-G12门禁报告-0.0.48.md) |
| G13 | 0.0.49 后端执行效率 | **PASS** | [G13](TC-G13门禁报告-0.0.49.md) |
| G14 | 0.0.50 内联汇编与私有 intrinsics | **PASS** | [门禁报告](TC-G14门禁报告-0.0.50.md)、[开发测试计划](../plans/TC开发计划-0.0.50.md)、[详细设计](../designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) |
| G15 | 0.0.51 发布编排与发布安全 | **PASS** | [门禁报告](TC-G15门禁报告-0.0.51.md)、[开发测试计划](../plans/TC开发计划-0.0.51.md)、[详细设计](../designs/TC发布编排详细设计-0.0.51.md) |

## 当前结论

- G0–G15 全部通过；0.0.50 标准、设计与开发测试计划已冻结，G14-A–G14-H PASS 且分支收尾完成，v0.0.50 已正式发布。
- 0.0.51 已正式发布：工具链版本为 0.0.51，G15 PASS；candidate bundle 依赖 macOS host，Release gate 校验 annotated gate tag、直接查询 Release、仅允许手动恢复 draft、有界等待 tag CI/ASan，并拒绝重复发布。分支 CI/ASan、签名 G11 evidence、Release gate、双平台构建与 Publish 全部成功。
- 0.0.50 规定 AOT-only raw asm、52 个源码 opcode、53 个内部 IR opcode、87 个诊断码与私有
  intrinsics 边界；schema 2 manifest 从 50 个 case、135 个真实源码/descriptor 与 sidecar 生成，覆盖 100 项结构要求；`frontend.inline_asm`、`ir.asm_intrinsics`、`backend.inline_asm_shape`、`backend.asm_execution`、`runtime.intrinsics`、`conformance.s12_inline_asm`、`determinism.s12` 与 `adversarial.inline_asm` 均为真实产品套件。
- 0.0.50 registry 只使用 TC 核心类型，helper 调用方式非 ABI；directive 边界覆盖标签、语句
  分隔符和块注释，全部点号符号候选（包括 section symbol）被拒绝，对象符号审计覆盖
  `STT_SECTION`、LOCAL mapping symbol 与 raw 同名 GLOBAL UND 分类。
- 0.0.50 实现安全边界覆盖布局/帧/参数拷贝不回绕、VM 字段区间、导入与诊断预算、线性查重、二进制侧车上限和 GDB 同 UID/GID 与跨用户访问；空 `tests/` 目录安全报告 `0 tests`，非目录根与 socket 命名项返回 2，根路径竞态失败关闭。入口为 `adversarial.security_hardening` 与 `project.test_runner`。
- 当前注册 161 项 CTest（fast 81）；收尾包含 2 项自动门禁与 51 项收尾检查，其中 48 项复用 CTest 证据、3 项独立审计并行。PR 运行 fast/受影响测试；push/tag 在 Linux 运行完整 core/gates/closeout 与特权 GDB peer 门禁，macOS 运行 fast 与代表性 AOT 冒烟；`conformance.s10_long_branch` 由 Release-only 与 nightly 覆盖。`vm.gdb.protocol` 为 452 checks。0.0.50 M4 完整 CTest 158/158、对抗 20/20、ASan/UBSan 聚焦 12/12、closeout 51/51 通过。
- 0.0.49 完整 CTest 141/141、对抗 15/15、ASan/UBSan 140/140 与 closeout 51/51 通过；27 个关键
  源码/证据变异与 44 个布局变异全部杀死。
- 测试基建支持 `TC_TEST_JOBS`/CTest 资源分组、`tests/acceptance.py` 单进程/分片调度与历史耗时加权、
  身份绑定续跑、closeout 48/51 证据复用、`tests/tools/acceptance_bundle.py` 候选证据打包/验证、
  `tests/tools/test_impact.py` PR 影响分析、`tests/tools/acceptance_report.py` 遥测、Linux procfs/缓存 macOS libproc
  进程快照、mutation 定向增量构建与 `TC_TEST_METRICS=1` 观测性耗时/子进程计数；harness case/清理 deadline 分离。
- 性能报告校验冻结 calibration、当前工具链与基线绑定；环境 B0 只允许在冻结迭代数之上校准。审查证据按统一 schema 校验 JSON/JUnit/
  worktree/输出身份完整性；产品工具从 `TC_BUILD_DIR` 发现；root 权限负向测试切换到 `nobody`。
- raw asm 对象审计覆盖 literal pool 外部符号、精确 mapping symbol 分类、注释/字符串区分与 ELF REL addend；raw-line/label/range/token 查找已索引化，并有同 section 多 range、跨 section 与规模回归。CI 统一检查必需工具与 inline asm fixture tracked 状态，缺失时立即失败。
- 发布门禁校验自动/手动 tag 的 commit/tag、candidate/ASan acceptance bundle 与独立 `GDB Evidence` 签名证据，并强制 action SHA 固定、默认只读权限、禁止 `pull_request_target` 与失败开放步骤、证据查询绑定 commit 与候选目录限定清理。0.0.51 还要求 candidate bundle 依赖 macOS host、Release gate 有界等待 tag CI/ASan 均成功，并拒绝重复发布。Release 只补跑 release-only 长跳转、分支 diff 与发布审计；nightly 独立运行性能、longterm 与扩展 fuzz。
- 当前能力、实现边界与完整复现命令见 [README](../../README.md)、[AGENTS](../../AGENTS.md) 与
  [tests/README](../../tests/README.md)。

## 证据入口

| 版本 | 当前证据 |
| ---- | ---- |
| 0.0.47 | `cli.contract`、`project.*`、`linemap.unit`、`p4a.debug`、`t1.observe`、`t2.debug`、`t2.gdb`、`gdb_journal.unit`、`gdb_rsp.unit`、`vm.gdb.*`、`toolchain.debug_elf`、`toolchain.g11_evidence`、`t4.diag`、`toolchain.diag_json`、`toolchain.presets`、`toolchain.reduce`、`release.t6_repro` |
| 0.0.48 | `toolchain.runtime_size_fixtures`、`toolchain.size_baseline`、`toolchain.runtime_layout`、`toolchain.arena_prototype`、`runtime.unit`、`runtime.allocator`、`conformance.s11_artifact`、`conformance.s11_runtime_alloc`、`determinism.s11` |
| 0.0.49 | `toolchain.backend_efficiency_*`、`backend.opt_facts`、`backend.frame_analysis`、`backend.report`、`backend.execution`、`backend.asm_shape`、`backend.frame_abi`、`backend.float_fuzz`、`backend.report_cli`、`backend.perf` |
| 0.0.50 准入/M0b | `toolchain.inline_asm_fd`、`toolchain.inline_asm_m0a`、`toolchain.inline_asm_b0`、`adversarial.inline_asm_gate`、`adversarial.inline_asm_m0b` |
| 0.0.50 产品 | `frontend.inline_asm`、`ir.asm_intrinsics`、`backend.inline_asm_shape`、`backend.asm_execution`、`runtime.intrinsics`、`conformance.s12_inline_asm`、`determinism.s12`、`adversarial.inline_asm` |
| 0.0.50 发布加固 | `adversarial.release_workflow`、`adversarial.backend_efficiency_m0a`、`conformance.abi_reverse`、`tests/tools/abi_mutation_audit.py`、CI 必需工具与 fixture tracked 检查 |
| 0.0.50 实现安全 | `adversarial.security_hardening`、`vm.gdb.protocol`、`project.test_runner`、`src/CONTRACTS.md` |
| 0.0.50 验收基建 | `tests/acceptance.py`、`tests/closeout.py`、`tests/tools/acceptance_bundle.py`、`tests/tools/test_impact.py`、CI/ASan/GDB Evidence/nightly 工作流 |
| 0.0.51 发布编排 | `adversarial.release_workflow`、`release.s10_audit`、macOS `test-host` 依赖、annotated gate tag 身份/祖先校验、直接 Release 查询、draft 手动恢复、tag CI/ASan 有界等待与重复发布保护 |
| 0.0.52 M0 | [PhaseSpec](../plans/TC-PhaseSpec-0.0.52.json)、[开发测试计划](../plans/TC开发计划-0.0.52.md)、[PhaseSpec schema](schemas/frontend-memory-phase-spec.schema.json)、[fixture manifest schema](schemas/frontend-memory-fixture-manifest.schema.json)、[前端内存报告 schema](schemas/frontend-memory-report.schema.json)、[G16 证据 schema](schemas/g16-evidence.schema.json)；M0 已冻结，G16a/G16b 尚未验收 |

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
