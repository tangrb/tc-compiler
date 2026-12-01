---
description: Synchronize documentation and comments with the current implementation, then run the repository closeout checks.
argument-hint: "[scope or constraints]"
---

对本仓库执行一次收尾同步。附加范围或限制优先：$ARGUMENTS

以 [AGENTS.md](../../AGENTS.md) 的“收尾工作”为固定清单，并遵循以下边界：

1. 先检查 `git status --short`，保留所有已有未提交改动，不覆盖用户文件。
2. 以当前 `src/`、`tests/`、构建脚本和实际命令结果为实现事实源；语言语义与诊断以
   [TC 语言及编译器标准 0.0.46](../../docs/TC语言及编译器标准-0.0.46.md) 为准。
3. 只修改与本次范围相关的文档和注释；不改运行语义，不顺手重构，不修复无关 bug。
4. 删除或改写陈旧路径、符号、命令、版本、链接和重复事实；无法确认的问题列入遗留清单，
   不猜测、不擅自改规范。
5. 保持规范文档冻结；实现约定写入 `src/CONTRACTS.md`，当前能力与测试入口写入对应 README。
6. 按 `AGENTS.md` 执行完整验证；若用户明确限制验证范围，准确记录未运行项，不得声称全量通过。
7. 不提交构建产物、覆盖率数据或临时文件。不要自动提交、推送或改写 Git 历史，除非用户明确要求。

最终报告包含：

- 初始工作区状态与收尾范围；
- 改动文件及其原因；
- 冲突或事实来源的裁决；
- 每条验证命令的准确结果；
- 未解决问题、未运行检查和环境限制；
- 建议的提交信息（仅建议，不自动提交）。
