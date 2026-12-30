# Changelog

## [Unreleased]

### 交付

- 完善 0.0.54 规划草案：语言标准升级为 0.0.54/契约 3，新增 source root/规范包身份、点号模块路径与最小枚举设计；G17 拆为 G17a/G17b/G17c，PhaseSpec、schema、release catalog 与 `toolchain.g17_contract` 同步为三 gate 结构，诊断目标集调整为 91 码。
- 新增 release catalog、Release Evidence manifest 与独立 `release-evidence.yml`：正式 Release tag 只允许列车目录登记版本，最终候选绑定所有 gate、CI/ASan/G11、host matrix 与 artifact 哈希；Release Evidence 主动调度候选 CI/ASan，并可通过 `TC_RELEASE_MACOS_RUNNER` 选择专用 macOS runner；Release 由证据成功后自动创建 tag 并发布，tag 不再重复完整 CI/ASan；0.0.54 起不再创建 milestone/corrective tag。
- 新增 0.0.53/G16c 编译性能架构与算法复杂度门禁，并将其设为 G17 标准库实现的强制前置；R1/`v0.0.52` 范围不变。
- G16c M0–M3 已冻结，回滚点为 `m3-v0.0.53`：交付编译性能架构、确定性 fixture/报告与前端索引；三后端共享动态有序 source-file 表与确定性 hash，移除固定 256 文件上限，并覆盖 255/256/257 产物边界、trap/location 引用、OOM/清理与产品对抗。
- M4 已实现 Bfc 规模/拟合与 B0/Bfc 配对报告、`G16c-MUT-01`–`G16c-MUT-16` 正式变异证据，以及绑定完整测量矩阵、严格 JUnit、closeout 与 annotated tag 的 G16c evidence bundle 生成/校验工具。
- G16c 已 PASS：干净候选提交 `e621cff2` 上的完整回归、正式变异、ASan/UBSan 与 evidence bundle 均通过；annotated rollback tag 为 `gate-v0.0.53-g16c`，G17 前置条件已满足。
- CI/Release 已扩展 G16c host-bound 性能证据、B1–Bfc 报告、正式变异与 ASan 装配链路，并增加 R2 跨版本 gate tag/N/A 校验。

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
