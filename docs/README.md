# 文档地图

本目录保留 0.0.46 标准、设计、开发测试计划、0.0.47 工具链与工程模型、0.0.48–0.0.56
开发目标规划、0.0.48 开发测试计划与运行时模块化设计、0.0.49 后端执行效率设计与开发测试
计划，以及当前门禁状态。
English: [README.en.md](README.en.md)。

## 核心文档

| 文档 | 用途 |
| ---- | ---- |
| [TC 语言及编译器标准-0.0.46.md](TC语言及编译器标准-0.0.46.md) | 0.0.46 语法、语义、诊断、编译器实现要求与平台档案的唯一权威（§0–§14；80 码） |
| [TC 原生编译器设计说明书-0.0.46.md](TC原生编译器设计说明书-0.0.46.md) | 目标架构：扁平 TAC IR、语义运行时、平台档案、后端与分期路线 |
| [TC开发测试计划-0.0.46.md](TC开发测试计划-0.0.46.md) | S0–S10 阶段、门禁、80 码/opcode/章节覆盖与可追溯性 |
| [TC 开发调试工具链-0.0.47.md](TC开发调试工具链-0.0.47.md) | 0.0.47 工具链范围、接口契约与当前能力；语言语义仍为 0.0.46 |
| [TC 工程模型-0.0.47.md](TC工程模型-0.0.47.md) | 0.0.47 工程布局、`tc.project`、`tc` 初始化/测试、根锚点与路径规则 |
| [TC 开发目标规划-0.0.48-0.0.56.md](TC开发目标规划-0.0.48-0.0.56.md) | 后续版本目标、里程碑、依赖、风险与验收门槛 |
| [TC 开发计划-0.0.48.md](TC开发计划-0.0.48.md) | 0.0.48 开发测试计划：范围、质量目标、测试体系、阶段与 G12 门禁 |
| [TC 运行时模块化设计-0.0.48.md](TC运行时模块化设计-0.0.48.md) | 0.0.48 详细设计：模块、私有 API、构建/链接、arena 与错误模型 |
| [TC 后端执行效率设计-0.0.49.md](TC后端执行效率设计-0.0.49.md) | 0.0.49 详细设计：访问事实、帧/调用、浮点、报告与后端能力 |
| [TC 开发计划-0.0.49.md](TC开发计划-0.0.49.md) | 0.0.49 开发测试计划：M0a–M4、性能口径、测试体系与 G13 门禁 |
| [M0 基线记录](gates/TC-M0基线记录-0.0.48.md) | 四 profile B0、固定 fixture 与双 arena 原型的当前证据 |
| [M1 链接布局记录](gates/TC-M1链接布局记录-0.0.48.md) | 四 profile B1、4 KiB/GC/根集合与 M1 对抗证据 |
| [M2 运行时模块记录](gates/TC-M2运行时模块记录-0.0.48.md) | 模块、helper、section、函数/描述符 GC 与 M2 对抗证据 |
| [M3 运行时缓冲记录](gates/TC-M3运行时缓冲记录-0.0.48.md) | `D+1` 帧表、双 arena、有界输入/十进制缓冲与 M3 对抗证据 |
| [M4 集成对抗记录](gates/TC-M4集成对抗记录-0.0.48.md) | 四 profile 回归、S11 产物/确定性、分配器对齐与最大 token 门禁 |
| [G12 门禁报告](gates/TC-G12门禁报告-0.0.48.md) | 0.0.48 门禁结论、发布证据与当前限制 |
| [M0a 前置证据记录](gates/TC-M0a前置证据记录-0.0.49.md) | 0.0.49 fixture/报告/FP/性能协议证据与当前限制 |
| [M0b 实施基线记录](gates/TC-M0b实施基线记录-0.0.49.md) | 0.0.49 宿主接口、fixture 验证、四 profile B0 与当前限制 |
| [M1 字段复制记录](gates/TC-M1字段复制记录-0.0.49.md) | 0.0.49 四 profile 字段/复制快速路径、B1 与对抗证据 |
| [M2 帧调用记录](gates/TC-M2帧调用记录-0.0.49.md) | 0.0.49 内联帧表、调用快速路径、B2 与对抗证据 |
| [M3 浮点记录](gates/TC-M3浮点记录-0.0.49.md) | 0.0.49 三后端浮点快速路径、FP 状态、B3 与对抗证据 |
| [G13 门禁报告](gates/TC-G13门禁报告-0.0.49.md) | 0.0.49 M0a–M4/G13 结论、Bf、完整验证与当前限制 |
| [TC 发布流程](TC发布流程.md) | 候选提交、签名证据、master 快进、tag、自动 Release、资产验收与门禁关闭 |
| [对抗审查证据 schema](gates/schemas/adversarial-review-evidence.schema.json) | 审查证据的 commit、工具链、结果、产物摘要与发现结构；采集器为 `tests/tools/review_evidence_collect.py` |
| [0.0.49 文档站点源绑定](site/backend-efficiency-sources.json) | 在线设计文档与仓库权威 Markdown 的 SHA-256 绑定 |
| [门禁状态](gates/README.md) | 当前门禁结论、待开始门禁与证据入口 |
| [ABI 规则矩阵](../tests/conformance/abi/README.md) | AAPCS64/AAPCS32/RISC-V ILP32 参考版本、双向 C/TC 互操作、规则覆盖与明确范围限制 |
| [实现模块边界](../src/README.md) | 源码目录、模块所有权与目标无关/目标相关边界 |
| [冻结契约与实现约定](../src/CONTRACTS.md) | 诊断、IR、运行时、路径、输出、调试与开发度量约定 |
| [测试指南](../tests/README.md) | CTest 入口、标签、证据、确定性分片与性能基线 |
| [对抗性测试与审查方案](对抗性测试与审查方案.md) | 独立 Oracle、变异测试、文件身份、审查证据完整性、root 权限负向测试、发布门禁与当前边界 |

## 当前状态

当前能力、验证规模与限制统一维护在 [README.md](../README.md)；测试入口与证据入口见
[tests/README.md](../tests/README.md)，门禁结论见 [门禁状态](gates/README.md)。
本页只保留文档导航，不重复维护能力清单和测试计数。

证据速查：RISC-V/`riscv32` 平台见 S10 套件；源级调试见 `t2.debug`、`t2.gdb`；
VM 协议回归见 `vm.gdb.protocol`。完整入口与复现命令统一在 tests README。

- 当前工具链版本为 0.0.49，语言与契约版本保持 0.0.46/1；G0–G13 全部通过，0.0.49 尚未正式发布；[v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) 已正式发布。发布流程见 [TC 发布流程](TC发布流程.md)。
- CMake 配置生成构建树工具链清单，CTest 与直接脚本共用 `tests/toolchain.py`；手工命令使用
  `tests/run.py --exec`；`tests/closeout.py` 自动执行差异/对抗门禁与 51 项静态检查。
- 0.0.48 开发测试计划与运行时模块化设计已冻结，固定 fixture 已登记；M0 基线、fixture
  验证与 arena 原型测量已通过；M1 的 4 KiB/GC/根集合与 B1、M2 的运行时模块/函数 section 与 helper 隔离、
  M3 的 `D+1` 帧表、双 arena 与有界输入/十进制缓冲、M4 的 S11 门禁与真实分配器 16 字节对齐、
  四 profile 最大 token/混合读取与 M5 本地收尾均已完成；当前验证状态见 [README](../README.md)，门禁结论见 [门禁状态](gates/README.md)。
- 每次实现默认评估并补齐对抗覆盖、运行全套对抗测试并执行 `review-tc-code` 自审；审查以 `src/**/*.c` 与 `src/**/*.h` 实现代码为主，Python 脚本仅作为测试、证据与工具链支撑。CI/ASan/Release 与 PR 模板暴露同一门禁。
- 测试基建支持有界 `--jobs`、Linux procfs/缓存 macOS libproc 进程快照、mutation 增量构建与
  `TC_TEST_METRICS=1` 观测性计数；harness case/清理 deadline 分离，并提供并发压力与
  deadline/清理/进程身份对抗入口。产品工具从 `TC_BUILD_DIR` 发现，root 权限负向测试切换到
  `nobody`，LEX fuzz 使用保持总覆盖的确定性分片，见 [tests/README.md](../tests/README.md)。
- 宿主实现使用严格 C11 与 POSIX 2008；实现约定见
  [`src/CONTRACTS.md`](../src/CONTRACTS.md#implementation-language-and-host-boundary)。
- 0.0.49 后端执行效率设计与开发测试计划已冻结，M0a–M4 开发完成，G13 PASS；范围见
  [TC 开发目标规划](TC开发目标规划-0.0.48-0.0.56.md)。可选优化管线（SSA/regalloc/内联）未实现。
- 不提供 C 宿主公共库、嵌入 API/ABI；私有入口仅为 `tc`/`tc-vm`/`tc-aot`。
- 32/64 位均为目标；`usize`/`isize` 为平台字长类型（§13.2.1/§13.2.2）。

## README 组织约定

子目录 README 统一采用以下阅读顺序：

1. **用途与范围**：该目录负责什么、不负责什么；
2. **快速开始**：最少可运行的命令；
3. **结构与入口**：文件、脚本、CTest 或 API 入口；
4. **契约与规则**：必须遵守的语义、格式和失败策略；
5. **验证与证据**：报告位置、判定方式和复现命令；
6. **参考**：权威标准、设计与上层指南。

能力清单和测试计数只在 `README.md`、`src/README.md`、`src/CONTRACTS.md` 与
`tests/README.md` 维护；子目录 README 应链接这些事实源，避免复制后过期。

## 0.0.49 在线文档站点

在线站点由当前冻结 Markdown 生成，不使用独立维护的规范副本。生成器校验
[源文件 SHA-256](site/backend-efficiency-sources.json)，并在页面标注分支、提交和生成时间：

```sh
python3 tests/tools/backend_efficiency_docs_site.py --check
python3 tests/tools/backend_efficiency_docs_site.py --output .tmp/backend-efficiency-site
```

`docs.cleanup` 会执行源哈希检查；权威文档变化后必须同步源绑定清单。

## 仓库级文档

| 文档 | 用途 |
| ---- | ---- |
| [README.md](../README.md)（[English](../README.en.md)） | 项目入口、构建与当前状态 |
| [CHANGELOG.md](../CHANGELOG.md)（[English](../CHANGELOG.en.md)） | 当前交付状态与未发布规划 |
| [CONTRIBUTING.md](../CONTRIBUTING.md)（[English](../CONTRIBUTING.en.md)） | 贡献流程 |
| [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md)（[English](../CODE_OF_CONDUCT.en.md)） | 行为准则 |
| [SECURITY.md](../SECURITY.md)（[English](../SECURITY.en.md)） | 安全问题报告 |
| [AGENTS.md](../AGENTS.md) | Agent 工作指南 |
| [StepCode 项目资源](../.stepcode/README.md) | 按需技能与收尾提示词入口 |

历史实现与旧设计文档只在 git tag 中，不在本分支维护。
