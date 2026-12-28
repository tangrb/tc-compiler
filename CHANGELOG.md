# Changelog

## [Unreleased]

### 交付

- 新增 0.0.53/G16c 编译性能架构与算法复杂度门禁，并将其设为 G17 标准库实现的强制前置；R1/`v0.0.52` 范围不变。
- 完成 G16c M0–M2：冻结 40 个规模 fixture、17 个语义边界 fixture、B0 报告、15 个正式门槛与 PhaseSpec；实现 SEM/IRGen 局部索引、SEM 成员/字段/声明映射、CT 函数/声明/局部映射、IR 函数/静态对象映射、标签索引与 IMPORT 冲突预检。M2 已冻结于 `7323c28918dd224bea0194378eb72227a7bc4875`。
- M2 的 40 份 B2 deterministic_core 报告与 11 项阶段阈值通过；34 个产品对抗用例、14 个 M2 源码变异与 96 个注册源码/证据变异全部通过。
- 完整 CTest 184/184、全套对抗选择 26/26（25 个对抗入口加 1 个 fixture setup）、ASan/UBSan 聚焦 7/7 与 closeout 静态检查 51/51 通过。
- AOT 动态 source-file 表仍由 M3 实现；M4 完成配对性能验证、正式变异证据与 G16c 门禁。

## [0.0.52]

### 交付

- 交付前端内存优化、私有统计构建、确定性 fixture/PhaseSpec/schema、Parse 热点瘦身、SEM DI 稀疏化与前端生命周期分层。
- G16a/G16b PASS，active annotated tag 为 `gate-v0.0.52-g16a-corrective-9` 与 `gate-v0.0.52-g16b-corrective-5`；[v0.0.52](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.52) 已正式发布。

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
