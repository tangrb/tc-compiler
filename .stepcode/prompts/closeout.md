---
description: Synchronize documentation, run adversarial tests and code review, then execute the repository closeout gates.
argument-hint: "[scope or constraints]"
---

对本仓库执行一次收尾同步。附加范围或限制优先：$ARGUMENTS

以 [AGENTS.md](../../AGENTS.md) 的“收尾工作”为总清单，并读取
[详细收尾清单](../constraints/closeout.md) 中的完整命令与 51 项检查，遵循以下边界：

1. 先检查 `git status --short`，保留所有已有未提交改动，不覆盖用户文件。
2. 以当前 `src/`、`tests/`、构建脚本和实际命令结果为实现事实源；语言语义与诊断以
   [TC 语言及编译器标准 0.0.54](../../docs/standards/TC语言及编译器标准-0.0.54.md) 为准。
3. 只修改与本次范围相关的文档和注释；不改运行语义，不顺手重构，不修复无关 bug。
4. 删除或改写陈旧路径、符号、命令、版本、链接和重复事实；无法确认的问题列入遗留清单，
   不猜测、不擅自改规范。
5. 保持规范文档冻结；实现约定写入 `src/CONTRACTS.md`，当前能力与测试入口写入对应 README。
6. 按 `/skill:review-tc-code` 审查本次 diff，并执行
   [实现证据优先约束](../constraints/implementation-evidence.md)：不得把文档、manifest、生成器或计数检查
   当作实现证据；逐项确认真实产物、可执行消费者、负向变异与独立观察。先评估并补齐
   `tests/adversarial/` 覆盖；PR 运行 fast/受影响对抗，候选与分支收尾运行全套
   `ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure`。发现问题后修复并重跑。
7. 按 `AGENTS.md` 执行完整验证；先通过 `tests/acceptance.py --phase ctest` 生成 core 证据，
   `python3 tests/closeout.py --build-dir .tmp/build` 默认自动执行
   `git diff --check HEAD`、全套对抗测试与 51 项收尾检查（48 项复用 CTest 证据、3 项独立审计并行）。若用户明确限制验证范围，准确记录未运行项，
   不得声称全量通过。
8. 不提交构建产物、覆盖率数据或临时文件。不要自动提交、推送或改写 Git 历史，除非用户明确要求。
9. 长命令遵守 [Token 效率约束](../constraints/token-efficiency.md)：不得轮询后台任务；合并相关探针，
   限制输出，并在长任务阶段边界主动 checkpoint/compact。

最终报告包含：

- 初始工作区状态与收尾范围；
- 改动文件及其原因；
- 冲突或事实来源的裁决；
- 对抗覆盖评估、新增/更新的负向用例与全套对抗测试结果；
- `review-tc-code` 自审发现、修复情况与剩余风险；
- 每条验证命令的准确结果；
- 耗时与缓存统计（如提供）需注明 `duration_s`、`effective_duration_s`、`shard_duration_s` 的区别，并明确当前无端到端总计时器；
- 未解决问题、未运行检查和环境限制；
- 建议的提交信息（仅建议，不自动提交）。
