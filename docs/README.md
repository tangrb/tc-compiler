# 文档地图

本目录保留 0.0.46 标准、设计、开发测试计划、0.0.47 工具链与工程模型、以及当前门禁状态。
English: [README.en.md](README.en.md)。

## 核心文档

| 文档 | 用途 |
| ---- | ---- |
| [TC 语言及编译器标准-0.0.46.md](TC语言及编译器标准-0.0.46.md) | 0.0.46 语法、语义、诊断、编译器实现要求与平台档案的唯一权威（§0–§14；80 码） |
| [TC 原生编译器设计说明书-0.0.46.md](TC原生编译器设计说明书-0.0.46.md) | 目标架构：扁平 TAC IR、语义运行时、平台档案、后端与分期路线 |
| [TC开发测试计划-0.0.46.md](TC开发测试计划-0.0.46.md) | S0–S10 阶段、门禁、80 码/opcode/章节覆盖与可追溯性 |
| [TC 开发调试工具链-0.0.47.md](TC开发调试工具链-0.0.47.md) | 0.0.47 工具链范围、接口契约与当前能力；语言语义仍为 0.0.46 |
| [TC 工程模型-0.0.47.md](TC工程模型-0.0.47.md) | 0.0.47 工程布局、`tc.project`、`tc` 初始化/测试、根锚点与路径规则 |
| [门禁状态](gates/README.md) | 已完成门禁的当前结论与证据入口 |
| [ABI 规则矩阵](../tests/conformance/abi/README.md) | AAPCS64/AAPCS32/RISC-V ILP32 参考版本、双向 C/TC 互操作、规则覆盖与明确范围限制 |

## 当前状态

- 工具链版本为 0.0.47，语言与契约版本保持 0.0.46/1；G0–G11 全部通过。
  CTest 注册总数 100（fast 48），收尾检查 51 项；0.0.46 覆盖矩阵为 636/636。
- 当前能力包括三个私有入口、完整工程模型、`tc --init-project`、`tc.project` v1、
  `tc --test`、canonical/显示路径分离、共享确定性行表、VM/AOT 观测与源级调试、
  诊断 JSONL、VM GDBstub、四种档案的调试 ELF、统一测试运行器与确定性缩减。
  证据入口包括 `t1.observe`、`t2.debug`、`t2.gdb`、`gdb_journal.unit`、
  `gdb_rsp.unit`、`vm.gdb.protocol`（451 checks）、`vm.gdb.semantics`、
  `vm.gdb.e2e`、`toolchain.debug_elf`、`toolchain.g11_evidence`、`t4.diag`、
  `toolchain.diag_json`、`toolchain.presets`、`toolchain.reduce` 与
  `release.t6_repro`。
- 编译器已实现前端、CT/IR（含 arena 支持的指令数组几何扩容）、运行时语义核、
  参考 VM、W=64 AArch64、W=32 ARM32 与 W=32 RISC-V 全量后端/工具链、checked build、
  ELF/区布局、复位入口 BSS 清零、
  远距离分支长跳转，以及 `aarch64-baremetal`/`arm32-baremetal`/`riscv32-baremetal`
  平台实例；全部 51 个 opcode、四设备策略、32/64 分档案隔离、差分/ABI/一致性/
  产物/确定性套件、生成式 ABI fuzz、长期回归与发布审计均可用。
- 宿主实现使用严格 C11 与 POSIX 2008；特性测试宏按翻译单元收窄，`realpath`
  使用 X/Open 700。允许的编译器扩展、平台接口与可移植实现约定见
  [`src/CONTRACTS.md`](../src/CONTRACTS.md#implementation-language-and-host-boundary)。
- RTOS、中断与并发移交 0.0.48；可选优化管线（SSA/regalloc/内联）未实现。
- 不提供 C 宿主公共库、嵌入 API/ABI；私有入口仅为 `tc`/`tc-vm`/`tc-aot`。
- 32/64 位均为目标；`usize`/`isize` 为平台字长类型（§13.2.1/§13.2.2）。

## 仓库级文档

| 文档 | 用途 |
| ---- | ---- |
| [README.md](../README.md)（[English](../README.en.md)） | 项目入口、构建与当前状态 |
| [CHANGELOG.md](../CHANGELOG.md)（[English](../CHANGELOG.en.md)） | 0.0.46 实现与 0.0.47 当前交付状态 |
| [CONTRIBUTING.md](../CONTRIBUTING.md)（[English](../CONTRIBUTING.en.md)） | 贡献流程 |
| [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md)（[English](../CODE_OF_CONDUCT.en.md)） | 行为准则 |
| [SECURITY.md](../SECURITY.md)（[English](../SECURITY.en.md)） | 安全问题报告 |
| [AGENTS.md](../AGENTS.md) | Agent 工作指南 |

历史实现与旧设计文档只在 git tag 中，不在本分支维护。
