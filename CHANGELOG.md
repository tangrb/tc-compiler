# Changelog

## [Unreleased]

### 交付

- 冻结 0.0.54/G17 M0 v2 契约，并以 M0 v3 增补条件编译、G17a/G17b/G17c/G17d 四 gate 结构、95 码诊断表与 Gate/Phase/Release Evidence 模型。
- 交付 M1a/G17a：source root/package、点号模块路径、`std.*` 保留根及工程、驱动、诊断同步；release catalog 已记为 `passed`。
- 交付 M1b/G17b：最小枚举、名义类型、CT/IR lowering、四个枚举诊断、W32/W64 与四 AOT profile 一致性，以及扩展对抗覆盖、正式源码变异、收尾验证和 Gate Evidence 工作流。
- G17b 签名 evidence 已通过，annotated revision tag `gate-v0.0.54-g17b-r2` 已绑定 evidence commit `574c7808`，release catalog 已将 G17b 标记为 `passed`。
- 交付 M2/G17c 条件编译：封闭条件环境、`cond_expr`、directive/Token 选择、条件导入、manifest/CLI 条件输入、AOT/`tc --test`/`tc-reduce` 同步、原始 span 与四个条件诊断；独立 Oracle 与 `G17-MUT-19`–`G17-MUT-24` 正式变异通过。
- G17c 签名 evidence 已通过，annotated tag `gate-v0.0.54-g17c` 已绑定 evidence commit，release catalog 已将 G17c 标记为 `passed`。
- 完成源码模块化与 agent 上下文预算治理：拆分 SEM、IRGen、工程测试 runner、AOT 驱动、三后端 emitter 与 GDBstub；新增 `toolchain.source_size`，当前 233 个 C/H 文件、0 个硬门禁违规、0 个 allowlist。
- 完成测试流程提速：mutation 四分片、`backend.perf` 共享基线与四 profile 子项、前端内存 12 个 report 子项、版本化耗时分片、worktree 影响分析、资源锁/CPU 调度、可选 Ninja/ccache/sccache preset 与耗时遥测；编译器缓存与语义工具链身份分离，可复现检查继承 generator/launcher；core/gates/closeout/静态清单全部通过。
- M3–M5/G17d 动态内存契约已冻结，尚未实现；R2 正式 Release 保持 `v0.0.56`。

## [0.0.52]

### 交付

- 交付前端内存优化、私有统计构建、确定性 fixture/PhaseSpec/schema、Parse 热点瘦身、SEM DI 稀疏化与前端生命周期分层。
- G16a/G16b PASS；[v0.0.52](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.52) 已正式发布。

## [0.0.51]

### 交付

- 交付发布编排与发布安全加固：annotated gate tag 身份校验、直接 Release 查询、draft 手动恢复、tag CI/ASan 有界等待、macOS host 依赖与重复发布保护。
- G15 PASS；[v0.0.51](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.51) 已正式发布。

## [0.0.50]

### 交付

- 冻结并交付 AOT-only raw asm、52 个源码 opcode、53 个内部 IR opcode、87 个诊断码与私有运行时 intrinsics 边界。
- G14 PASS；[v0.0.50](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.50) 已正式发布。

## [0.0.49]

### 交付

- 交付字段访问、小结构体复制、栈帧/调用、AArch64 F32/F64、ARM32 F32 与 RISC-V32 F/D 快速路径；ARM32 F64 保持软件实现。
- G13 PASS；[v0.0.49](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) 已正式发布。

## [0.0.48]

### 交付

- 交付四 profile 4 KiB 对齐、section GC、精确根集合、运行时模块化、`D+1` 帧表、双 arena 与 S11 产物/确定性门禁。
- G12 PASS；[v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) 已正式发布。

## [0.0.47]

### 交付

- 交付工程模型、开发调试工具链、共享行表、诊断 JSONL、VM GDBstub、调试 ELF、统一测试 runner 与可复现发布门禁。
- G0–G11 PASS；[v0.0.47](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.47) 已正式发布。
