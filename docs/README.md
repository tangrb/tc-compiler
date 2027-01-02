# 文档地图

本目录按文档类别组织，保留语言标准、设计、开发计划、发布流程与门禁证据。
English: [README.en.md](README.en.md)。

## 目录结构

| 目录 | 内容 |
| --- | --- |
| [`standards/`](standards/) | 语言及编译器标准 |
| [`designs/`](designs/) | 编译器、运行时、工具链、工程模型与版本详细设计 |
| [`plans/`](plans/) | 开发目标规划与各版本开发测试计划 |
| [`releases/`](releases/) | 发布列车、正式版本与 gate 身份目录 |
| [`process/`](process/) | 发布流程、对抗测试与审查方案 |
| [`gates/`](gates/) | 门禁状态、按版本收敛的门禁报告与审查证据 schema |

## 文档权威与外部证据边界

- 语言语义、设计契约和验收期望以仓库内的标准、设计、测试计划与独立 Oracle 为准。
- GitHub Release、CI、Issue 与在线页面只用于发布溯源，不作为语义或验证权威。
- 外部稳定标准（如 IEEE 754、AAPCS、RISC-V ABI）可以作为规范引用。
- 门禁记录必须提供仓库内测试入口、复现命令和当前结论，不能依赖外部页面才能验证。

## 核心文档

### 语言标准

| 文档 | 用途 |
| --- | --- |
| [TC 语言及编译器标准 0.0.46](standards/TC语言及编译器标准-0.0.46.md) | clean-sheet 实现基线：语法、语义、诊断、编译器实现要求与平台档案（80 码） |
| [TC 语言及编译器标准 0.0.50](standards/TC语言及编译器标准-0.0.50.md) | 0.0.50 已冻结并发布：AOT 内联汇编、52 源码 opcode、87 诊断与私有 intrinsics 边界 |
| [TC 语言及编译器标准 0.0.54](standards/TC语言及编译器标准-0.0.54.md) | 0.0.54 已冻结：source root/package 模型、点号模块路径、最小枚举、条件编译、裸指针地址复用限制、95 诊断与契约 3 |

### 详细设计

| 文档 | 用途 |
| --- | --- |
| [TC 原生编译器设计说明书 0.0.46](designs/TC原生编译器设计说明书-0.0.46.md) | 扁平 TAC IR、语义运行时、平台档案、后端与分期路线 |
| [TC 开发调试工具链 0.0.47](designs/TC开发调试工具链-0.0.47.md) | 工具链范围、接口契约与当前能力 |
| [TC 工程模型 0.0.47](designs/TC工程模型-0.0.47.md) | 工程布局、`tc.project`、初始化/测试、根锚点与路径规则 |
| [TC 运行时模块化设计 0.0.48](designs/TC运行时模块化设计-0.0.48.md) | 模块、私有 API、构建/链接、arena 与错误模型 |
| [TC 后端执行效率设计 0.0.49](designs/TC后端执行效率设计-0.0.49.md) | 访问事实、帧/调用、浮点、报告与后端能力 |
| [TC 内联汇编与运行时 Intrinsics 设计 0.0.50](designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) | raw asm、诊断、IR、后端、行表与私有 intrinsics |
| [TC 前端内存优化设计 0.0.52](designs/TC前端内存优化设计-0.0.52.md) | 前端生命周期、容器、parse、DI、retained index、IR 所有权与遥测 |
| [TC 编译性能架构与算法复杂度设计 0.0.53](designs/TC编译性能架构与算法复杂度设计-0.0.53.md) | 前端热路径、字段/CT/标签索引、确定性直接映射、遥测与 AOT 源文件定位 |
| [TC 阶段共同契约 0.0.51–0.0.61](designs/TC阶段共同契约-0.0.51-0.0.61.md) | 跨阶段不变量、SLI、能力矩阵、确定性事件、资源记账、验收矩阵与 M0 冻结清单 |
| [TC 发布目录与证据模型 0.0.54](designs/TC发布目录与证据模型-0.0.54.md) | Release catalog、gate evidence 引用、Gate/Phase/Release Evidence 分层、CI 分层与测量宿主派生契约 |
| [TC 模块路径与枚举详细设计 0.0.54](designs/TC模块路径与枚举设计-0.0.54.md) | G17a source root、规范包身份、点号 import、旧 import 兼容、std 保留根与 G17b 枚举 lowering |
| [TC 条件编译详细设计 0.0.54](designs/TC条件编译详细设计-0.0.54.md) | G17c 条件环境、Token 选择、条件导入、诊断与确定性 |
| [TC 动态内存与宿主对象详细设计 0.0.54](designs/TC动态内存与宿主对象详细设计-0.0.54.md) | G17d 裸指针限制、槽位代际、显式堆/metadata 预算、per-profile 类型描述符、allocator 与 `std.mem` |

#### 0.0.51–0.0.61 阶段详细设计

| 版本 | 详细设计 |
| --- | --- |
| 0.0.51 | [TC 发布编排详细设计 0.0.51](designs/TC发布编排详细设计-0.0.51.md) |
| 0.0.52 | [TC 前端内存优化设计 0.0.52](designs/TC前端内存优化设计-0.0.52.md) |
| 0.0.53 | [TC 编译性能架构与算法复杂度设计 0.0.53](designs/TC编译性能架构与算法复杂度设计-0.0.53.md) |
| 0.0.54 | [TC 模块路径与枚举详细设计 0.0.54](designs/TC模块路径与枚举设计-0.0.54.md)、[TC 条件编译详细设计 0.0.54](designs/TC条件编译详细设计-0.0.54.md)、[TC 动态内存与宿主对象详细设计 0.0.54](designs/TC动态内存与宿主对象详细设计-0.0.54.md) |
| 0.0.55 | [TC 帧内 Region 详细设计 0.0.55](designs/TC帧内Region详细设计-0.0.55.md) |
| 0.0.56 | [TC 标准库 I/O 详细设计 0.0.56](designs/TC标准库IO详细设计-0.0.56.md) |
| 0.0.57 | [TC 确定性中断运行时详细设计 0.0.57](designs/TC确定性中断运行时详细设计-0.0.57.md) |
| 0.0.58 | [TC 静态任务与调度详细设计 0.0.58](designs/TC静态任务与调度详细设计-0.0.58.md) |
| 0.0.59 | [TC AOT 目标边界详细设计 0.0.59](designs/TC-AOT目标边界详细设计-0.0.59.md) |
| 0.0.60 | [TC 执行事实层详细设计 0.0.60](designs/TC执行事实层详细设计-0.0.60.md) |
| 0.0.61 | [TC TAC 优化器详细设计 0.0.61](designs/TC-TAC优化器详细设计-0.0.61.md) |

### 开发目标与测试计划

| 文档 | 用途 |
| --- | --- |
| [TC 开发测试计划 0.0.46](plans/TC开发测试计划-0.0.46.md) | S0–S10 阶段、门禁、覆盖与可追溯性 |
| [TC 开发目标规划 0.0.51–0.0.61](plans/TC开发目标规划-0.0.51-0.0.61.md) | 产品结果、子阶段、gate、依赖、发布列车与统一验收 |
| [TC 开发计划 0.0.48](plans/TC开发计划-0.0.48.md) | 0.0.48 开发测试计划与 G12 门禁 |
| [TC 开发计划 0.0.49](plans/TC开发计划-0.0.49.md) | M0a–M4、性能口径、测试体系与 G13 门禁 |
| [TC 开发计划 0.0.50](plans/TC开发计划-0.0.50.md) | M0a–M4、四 profile 能力、测试体系与 G14 门禁 |
| [TC 开发计划 0.0.51](plans/TC开发计划-0.0.51.md) | 发布身份、gate tag、R0 列车与 G15 验收 |
| [TC 开发计划 0.0.52](plans/TC开发计划-0.0.52.md) | M0–M5、内存基线、双阈值性能、G16a/G16b 验收 |
| [TC PhaseSpec 0.0.52](plans/TC-PhaseSpec-0.0.52.json) | G16a/G16b 机器可读范围、指标、fixture、验收、条件项与回滚契约 |
| [TC 开发计划 0.0.53](plans/TC开发计划-0.0.53.md) | G16c fixture、指标、采样、CTest、16 项变异、阶段出口与回滚 |
| [TC PhaseSpec 0.0.53](plans/TC-PhaseSpec-0.0.53.json) | G16c 机器可读范围、指标、fixture、AC/Oracle/变异、条件项与回滚契约 |
| [TC G16c 验收方案 0.0.53](plans/TC-G16c验收方案-0.0.53.md) | G16c 证据等级、独立 Oracle、硬门槛、证据验证器与签署清单 |
| [TC PhaseSpec 0.0.54](plans/TC-PhaseSpec-0.0.54.json) | G17a/G17b/G17c/G17d 已冻结范围、模块路径、枚举、条件编译、heap/metadata、API suffix、Oracle 适用性与回滚契约 |
| [TC 开发计划 0.0.54](plans/TC开发计划-0.0.54.md) | Package 模型、点号模块路径、枚举、条件编译、SLI、类型描述符、metadata、typed allocator 与四 gate 验收 |
| [TC 开发计划 0.0.55](plans/TC开发计划-0.0.55.md) | Region、固定 mark 深度、SLI 逃逸、预算与 G18 验收 |
| [TC 开发计划 0.0.56](plans/TC开发计划-0.0.56.md) | G19a 调用方缓冲 I/O、G19b Region 格式化与兼容性验收 |
| [TC 开发计划 0.0.57](plans/TC开发计划-0.0.57.md) | ISR 事件队列、安全点分发、录制/回放与 G20 验收 |
| [TC 开发计划 0.0.58](plans/TC开发计划-0.0.58.md) | TaskDesc、schedule table、RAM manifest、通道与 G21 验收 |
| [TC 开发计划 0.0.59](plans/TC开发计划-0.0.59.md) | 持续目标 manifest、独立产物解码与 G22 验收 |
| [TC 开发计划 0.0.60](plans/TC开发计划-0.0.60.md) | G23a 执行事实层、G23b VM 运行态与独立 go/no-go |
| [TC 开发计划 0.0.61](plans/TC开发计划-0.0.61.md) | 首批 TAC pass、分析失效、源观察映射与 G24 验收 |

0.0.50 规划入口为 `frontend.inline_asm`、`ir.asm_intrinsics`、`backend.inline_asm_shape`、
`backend.asm_execution`、`runtime.intrinsics`、`conformance.s12_inline_asm`、
`determinism.s12` 与 `adversarial.inline_asm`；上述入口均为当前产品套件。

### 流程与审查

| 文档 | 用途 |
| --- | --- |
| [TC 发布流程](process/TC发布流程.md) | 候选提交、签名证据、master 快进、tag、Release 与门禁关闭 |
| [Release catalog](releases/trains.json) | R0–R4 列车、正式 Release、phase/gate tag 与 commit 的唯一机器可读目录 |
| [对抗性测试与审查方案](process/对抗性测试与审查方案.md) | 独立 Oracle、变异、文件身份、审查证据与发布门禁 |

### 当前实现与测试入口

| 文档 | 用途 |
| --- | --- |
| [项目 README](../README.md) | 当前能力、构建测试命令、可选 Ninja/ccache/sccache 加速与验证状态 |
| [实现契约](../src/CONTRACTS.md) | 当前实现约定、测试调度、证据身份与工具链边界 |
| [测试指南](../tests/README.md) | CTest 入口、依赖安装、preset、分片、资源锁、耗时/缓存观测、验收与收尾命令 |

## 门禁与证据

| 文档 | 用途 |
| --- | --- |
| [门禁状态](gates/README.md) | 当前门禁结论与证据入口 |
| [G12 门禁报告](gates/TC-G12门禁报告-0.0.48.md) | 0.0.48 门禁结论、内部验证入口与当前限制 |
| [G13 门禁报告](gates/TC-G13门禁报告-0.0.49.md) | 0.0.49 M0a–M4/G13 结论、Bf、完整验证与当前限制 |
| [G14 门禁报告](gates/TC-G14门禁报告-0.0.50.md) | 0.0.50 raw asm/intrinsics/G14 结论、证据入口与当前限制 |
| [G15 门禁报告](gates/TC-G15门禁报告-0.0.51.md) | 0.0.51 发布编排/G15 本地结论、证据入口与当前限制 |
| [G17 门禁报告](gates/TC-G17门禁报告-0.0.54.md) | 0.0.54 G17 M0 冻结、G17a/G17b M1a/M1b 实现与扩展对抗覆盖、证据入口及当前限制 |
| [0.0.53 G16c 记录](gates/TC-G16c门禁报告-0.0.53.md) | G16c PASS 结论、evidence commit、rollback tag、证据入口与当前限制 |
| [0.0.52 G16 记录](gates/TC-G16门禁报告-0.0.52.md) | G16a/G16b 核心前端内存与规模扩展门禁、Bfa/Bfb、M4 N/A、证据 bundle 与正式发布状态 |
| [对抗审查证据 schema](gates/schemas/adversarial-review-evidence.schema.json) | 审查证据的 commit、工具链、结果、产物摘要与发现结构 |
| [Release catalog schema](gates/schemas/release-catalog.schema.json) | 发布列车、正式版本、phase/gate tag、commit、`not_applicable` gate 与不可变 gate evidence 引用的机器可读形状 |
| [Release evidence schema](gates/schemas/release-evidence.schema.json) | 最终候选、passed gate evidence、条件 gate N/A record、CI/ASan/G11、measurement host matrix、assembly host 与 artifact 哈希的总证据形状 |
| [Gate N/A schema](gates/schemas/gate-na.schema.json) | 条件 gate 或条件项未启动时的显式 N/A 决策记录 |
| [Conditional item completed schema](gates/schemas/gate-conditional.schema.json) | 普通条件项完成时的能力计数、证据路径与 SHA-256 绑定 |
| [G17 PhaseSpec schema](gates/schemas/g17-phase-spec.schema.json) | G17 M0 机器可读契约形状 |
| [G17 private contracts schema](gates/schemas/g17-contracts.schema.json) | SLI、per-profile 类型描述符、metadata、槽位代际记录与 heap-offset allocator 报告形状 |
| [G17 evidence schema](gates/schemas/g17-evidence.schema.json) | G17 gate evidence 的 profile、适用 Oracle/mutation、contract 文件表与 artifact 形状 |
| [候选验收 bundle manifest schema](gates/schemas/acceptance-bundle-manifest.schema.json) | candidate/ASan bundle 的内容身份、阶段汇总、证据与文件哈希 |
| [候选验收 bundle provenance schema](gates/schemas/acceptance-bundle-provenance.schema.json) | bundle 的仓库、工作流、run、event、ref、时间与 runner 身份 |
| [前端内存报告 schema](gates/schemas/frontend-memory-report.schema.json) | 0.0.52 确定性核心报告与完整观测报告的字段、类型和 RSS 边界 |
| [G16 证据 schema](gates/schemas/g16-evidence.schema.json) | G16a/G16b 的 PhaseSpec、fixture、测量、测试、变异、条件项与回滚身份 |
| [前端内存 PhaseSpec schema](gates/schemas/frontend-memory-phase-spec.schema.json) | 0.0.52 范围、指标、fixture、验收、条件项与回滚的机器可读形状 |
| [前端内存 fixture manifest schema](gates/schemas/frontend-memory-fixture-manifest.schema.json) | 生成器、真实 fixture 哈希、字节数与拓扑计数契约 |
| [前端性能 PhaseSpec schema](gates/schemas/frontend-performance-phase-spec.schema.json) | G16c 范围、指标、fixture、AC/Oracle/变异、冻结条件与回滚的机器可读形状 |
| [前端性能报告 schema](gates/schemas/frontend-performance-report.schema.json) | G16c 多文件来源、分索引统计、原始样本、聚合与时间/内存分层报告 |
| [前端性能 fixture manifest schema](gates/schemas/frontend-performance-fixture-manifest.schema.json) | G16c fixture 完整文件集、逐文件哈希、总字节数与拓扑契约 |
| [前端性能语义边界 manifest schema](gates/schemas/frontend-performance-boundary-manifest.schema.json) | G16c 空/重复/可见性/多模块/source-file/hash/sentinel 边界契约 |
| [G16c 证据 schema](gates/schemas/g16c-evidence.schema.json) | G16c PhaseSpec、fixture、测量、阈值、测试、AC、变异、条件项与回滚身份 |

门禁记录按版本收敛到 [`gates/`](gates/README.md) 内的单份报告，子 gate 与阶段作为文档内章节查阅。

## 当前状态

当前版本、门禁结论、验证规模与限制统一维护在 [README.md](../README.md)；测试入口与证据入口见
[tests/README.md](../tests/README.md)，门禁结论见 [门禁状态](gates/README.md)。
本页只保留文档导航，不重复维护能力清单、阶段状态或测试计数。

证据速查：RISC-V/`riscv32` 平台见 S10 套件；源级调试见 `t2.debug`、`t2.gdb`；
VM 协议回归见 `vm.gdb.protocol`；源码规模门禁见 `toolchain.source_size`。完整入口与复现命令统一在 tests README。

## README 组织约定

子目录 README 统一采用以下阅读顺序：

1. 用途与范围；
2. 快速开始；
3. 结构与入口；
4. 契约与规则；
5. 验证与证据；
6. 参考。

能力清单和测试计数只在 `README.md`、`src/README.md`、`src/CONTRACTS.md` 与
`tests/README.md` 维护；子目录 README 应链接这些事实源，避免复制后过期。

## 仓库级文档

| 文档 | 用途 |
| --- | --- |
| [README.md](../README.md)（[English](../README.en.md)） | 项目入口、构建与当前状态 |
| [CHANGELOG.md](../CHANGELOG.md)（[English](../CHANGELOG.en.md)） | 当前交付状态与未发布规划 |
| [CONTRIBUTING.md](../CONTRIBUTING.md)（[English](../CONTRIBUTING.en.md)） | 贡献流程 |
| [SECURITY.md](../SECURITY.md)（[English](../SECURITY.en.md)） | 安全问题报告 |
| [AGENTS.md](../AGENTS.md) | Agent 工作指南 |
| [StepCode 项目资源](../.stepcode/README.md) | 按需技能与收尾提示词入口 |
