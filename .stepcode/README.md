# StepCode 项目资源

本目录存放 TC-Compiler 的 StepCode 项目技能与提示词。项目规则以根目录
[AGENTS.md](../AGENTS.md) 为准；0.0.54 实现的语言语义、诊断与平台档案以
[TC 语言及编译器标准 0.0.54](../docs/standards/TC语言及编译器标准-0.0.54.md) 为唯一权威，
clean-sheet 实现基线见 [TC 语言及编译器标准 0.0.46](../docs/standards/TC语言及编译器标准-0.0.46.md)。

## 技能

| 技能 | 触发场景 | 入口 |
| ---- | -------- | ---- |
| `tc-architecture` | 定位模块、调用链、诊断或应读文档 | [SKILL.md](skills/tc-architecture/SKILL.md) |
| `add-compiler-feature` | 新增或修改语言、编译器、运行时或后端能力 | [SKILL.md](skills/add-compiler-feature/SKILL.md) |
| `run-tests` | 构建、运行测试、排查失败或选择验证入口 | [SKILL.md](skills/run-tests/SKILL.md) |
| `review-tc-code` | 代码审查、PR 审查或合并前检查 | [SKILL.md](skills/review-tc-code/SKILL.md) |

技能可通过 `/skill:<name>` 显式调用，也会在任务匹配时按需加载。项目级技能与提示词
只在 StepCode 信任项目后加载；修改本目录或 `AGENTS.md` 后执行 `/reload`。技能只提供
工作流和路由，当前能力、限制与测试计数应从 [src/README.md](../src/README.md)、
[src/CONTRACTS.md](../src/CONTRACTS.md) 与 [tests/README.md](../tests/README.md) 获取。

## 约束

| 约束 | 用途 | 入口 |
| ---- | ---- | ---- |
| 实现证据优先 | 禁止以文档结构、字段名或编号关系推断实现；要求真实文件、可执行 harness、独立探针或产品测试证据 | [implementation-evidence.md](constraints/implementation-evidence.md) |
| Token 效率 | 禁止轮询后台任务、合并细碎命令、限制工具输出，并在长任务中主动 checkpoint | [token-efficiency.md](constraints/token-efficiency.md) |
| 收尾清单 | 阶段/分支收尾的固定顺序、完整验证命令与 51 项检查 | [closeout.md](constraints/closeout.md) |

上述约束是项目工作规则的一部分，由 `AGENTS.md`、功能实现/测试/审查技能和 `/closeout` 共同执行。
`toolchain.implementation_evidence` 负责检查实现证据约束的文件与关键工作流接线，不替代具体实现审查。

## 配置

项目级 [config.toml](config.toml) 按 key 覆盖 `~/.stepcode/config.toml`，只对信任后的本仓库生效。
当前配置启用 v2 原生 compaction、重复工具调用保护和缓存未命中提示；`tokenLimit` 与 step-5 的
1,024,000 token 上下文窗口对齐，并显式关闭上下文投影模式。修改配置或本目录资源后执行 `/reload`。

## 参考

| 参考 | 用途 | 入口 |
| ---- | ---- | ---- |
| 项目当前状态 | 当前版本、gate 状态、已交付范围、测试计数与实现边界 | [project-state.md](reference/project-state.md) |
| 项目导航 | 模块、测试、证据、发布与平台入口 | [navigation.md](reference/navigation.md) |

`AGENTS.md` 只保留始终加载的基线与规则；详细事实按需从上述文件读取，避免重复和过期。

## 提示词

| 提示词 | 用途 | 入口 |
| ------ | ---- | ---- |
| `checkpoint` | 为长会话生成可恢复检查点，然后压缩上下文 | [checkpoint.md](prompts/checkpoint.md) |
| `closeout` | 按 `AGENTS.md` 同步文档、执行对抗测试与代码审查，并完成收尾验证 | [closeout.md](prompts/closeout.md) |

阶段实现提示词结束后会按 `AGENTS.md` 自动执行对抗测试、自审与收尾门禁，无需额外提示；
`/closeout` 用于显式触发或限制范围，例如 `/closeout 只做文档，不运行全量测试`。

## 使用顺序

1. 先按 [AGENTS.md](../AGENTS.md) 确认项目规则与收尾要求；
2. 需要当前事实时读取项目状态与导航，收尾时读取详细清单；
3. 按任务选择技能或 `/checkpoint`、`/closeout` 提示词；
4. 从权威文档与当前实现约定获取事实，不把技能说明当作能力清单；
5. 修改技能、配置或 `AGENTS.md` 后执行 `/reload`。

## 权威文档

- 项目工作规则与收尾清单：[AGENTS.md](../AGENTS.md)
- 0.0.54 语言语义、诊断与平台档案：[TC 语言及编译器标准 0.0.54](../docs/standards/TC语言及编译器标准-0.0.54.md)
- clean-sheet 实现基线：[TC 语言及编译器标准 0.0.46](../docs/standards/TC语言及编译器标准-0.0.46.md)
- 目标架构与模块边界：[TC 原生编译器设计说明书 0.0.46](../docs/designs/TC原生编译器设计说明书-0.0.46.md)
- 当前实现约定：[src/CONTRACTS.md](../src/CONTRACTS.md)
- 工具链与工程模型：[TC 开发调试工具链 0.0.47](../docs/designs/TC开发调试工具链-0.0.47.md)、
  [TC 工程模型 0.0.47](../docs/designs/TC工程模型-0.0.47.md)
- 0.0.48 开发测试计划与运行时模块化设计：
  [TC 开发计划 0.0.48](../docs/plans/TC开发计划-0.0.48.md)、
  [TC 运行时模块化设计 0.0.48](../docs/designs/TC运行时模块化设计-0.0.48.md)
- 0.0.50 内联汇编与运行时 intrinsics：
  [详细设计](../docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md)、
  [开发测试计划](../docs/plans/TC开发计划-0.0.50.md)
- 测试入口与门禁：[tests/README.md](../tests/README.md)、
  [docs/gates/README.md](../docs/gates/README.md)
- 正式发布流程：[TC 发布流程](../docs/process/TC发布流程.md)
