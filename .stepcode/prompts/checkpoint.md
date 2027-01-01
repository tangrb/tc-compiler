---
description: Create a compact handoff checkpoint for a long TC-Compiler session, then compact context.
argument-hint: "[optional focus or constraints]"
---

为当前 TC-Compiler 会话生成一个可恢复检查点。附加范围或限制优先：$ARGUMENTS

1. 先读取 `git status --short` 和当前任务状态，保留所有未提交改动。
2. 不修改文件、不运行测试、不提交或推送，除非用户另行明确要求。
3. 只保留继续工作所需的信息，按以下结构输出：

```text
目标：
当前阶段：
已完成：
改动文件：
关键决定：
验证结果：
失败与未解决：
下一条命令：
继续工作的限制：
```

4. 明确区分已完成、失败、跳过和未运行项；不得把文档或静态检查写成行为证据。
5. 检查点完成后执行 `/compact`。若当前宿主不支持自动调用 slash command，则提示用户手动执行。
6. 后续会话从检查点恢复，不复制无关工具输出、完整日志或探索历史。
