# Changelog

## [Unreleased]

### 交付

- 实现 0.0.54 M1a/G17a：`tc.project` v2 与 `--source`、有序 source root/fd 解析、规范包身份、点号 import、共享/最长前缀、旧单组件 import 兼容、`std.*` 私有保留根，以及 SEM/IRGen、AOT 预扫描、`tc --test`、诊断 JSON 和显示路径同步；新增四项 G17a CTest、独立 Oracle 与七项正式源码变异。
- 扩展 G17a 对抗面，覆盖硬链接/symlink 身份、静态存储共享、source root 预算与首匹配、悬空候选失败关闭、AOT 嵌套 import 输出别名和 `tc --test` 每测试隔离；修复 v1 未使用点号 import 时被隐式 `src` 阻断，以及测试预扫描越过首匹配并跨测试目录污染的问题。
- G17a reopen 的签名 evidence 已通过，annotated revision tag `gate-v0.0.54-g17a-r2` 已绑定 evidence commit `9d6aabb6`，release catalog 已将 G17a 标记为 `passed`。
- 冻结 0.0.54/G17 M0 v2 契约：语言 0.0.54/契约 3 新增 source root/规范包身份、点号模块路径和最小枚举；枚举 `switch` 按底层整数值映射，裸指针不承诺地址复用后的 provenance；G17c 增加显式堆/metadata 预算、per-profile 类型描述符、内部槽位代际和 `std.mem` 具体 API。
- G17 拆为 G17a/G17b/G17c，M1 拆为可并行的 M1a/M1b，G17c 只依赖 M1a；PhaseSpec、schema、release catalog 与 `toolchain.g17_contract` 同步为三 gate 结构，91 码诊断表、版本常量与 traceability 已迁移。
- 发布模型升级为 Gate/Phase/Release Evidence 分层：release catalog 记录不可变 gate evidence 引用，新增通用 gate evidence 语义校验和 measurement host report 派生，支持单 gate/子 gate revision tag；0.0.54 M4 不生成正式 Release Evidence，R2 终点才生成。
- 新增 `tests/tools/g17_evidence.py` 与 `tests/tools/gate_evidence.py`，对失败证据、缺项、脏工作树、错误 tag、artifact 漂移和伪造宿主身份失败关闭。
- 修复 0.0.54 G17 机器契约：evidence 支持 revision tag 并区分失败证据，release catalog/evidence 拒绝 0.0.54 起的 corrective tag，私有契约 schema 补齐模块路径、SLI、metadata 与 allocator 约束，校验器绑定 contract/provenance/closeout/tag 身份。
- 闭合语言 0.0.54 标准的续行、BOM、指令后缀、枚举 CT、诊断优先级与 EBNF/Token 形态语义，并将内部实现契约迁至 `src/CONTRACTS.md`；同步修复 0.0.54–0.0.61 的 gate tag、条件 N/A、发布证据、宿主身份、安全路径和工作流顺序一致性。
- G16c 已 PASS，active evidence commit 为 `9849e3f56884e9772332f6a8f2d0571094b5acd4`，annotated rollback tag 为 `gate-v0.0.53-g16c-corrective-4`；G17 前置条件已满足。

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
