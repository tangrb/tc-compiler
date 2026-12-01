# Changelog

## [0.0.47]

### 语言与契约基线

- 工具链版本为 0.0.47，语言与契约版本仍为 0.0.46/1。
- [0.0.46 语言及编译器标准](docs/TC语言及编译器标准-0.0.46.md)与
  [原生编译器设计](docs/TC原生编译器设计说明书-0.0.46.md)继续作为语义和后端基线；
  实现保持零 pass，不提供 C 宿主公共库、嵌入 API/ABI。

### 宿主实现基线

- 宿主实现严格使用 C11，CMake 禁用 GNU 语言扩展；三套目标运行时也以 `-std=c11` 编译。
- POSIX 2008 特性测试宏按翻译单元收窄；`realpath` 使用 X/Open 700，Linux
  `_GNU_SOURCE` 仅用于 `getauxval(AT_EXECFN)`。
- 可移植实现替代溢出/CLZ 内建、`__int128`、`noreturn`/`aligned` 属性以及
  `mkstemps`/`renameatx_np`/`MSG_NOSIGNAL`；编译器扩展仅保留 format attribute
  与目标平台受限内联汇编。
- IR 指令数组使用 arena 支持的几何扩容；冻结 `TcBlock` 布局不变，长基本块构造
  不再按指令数平方级复制。

### 工具链与工程能力

- 三个私有入口为 `tc`、`tc-vm` 与 `tc-aot`，仅链接私有静态 `tc_core`。
- 交付完整[工程模型](docs/TC工程模型-0.0.47.md)：`tc --init-project`、`tc.project` v1
  与 `tc --test` 已实现；编译器消费工程 manifest、include/profile、canonical 根与
  工程根相对显示路径。
- [开发调试工具链](docs/TC开发调试工具链-0.0.47.md)已实现 IR/行表输出、观测与统计、
  诊断 JSONL、VM GDBstub、VM 调试 ELF、AOT 源级调试、可复现产物、统一测试运行器与
  确定性缩减。
- G0–G11 全部通过。

### 目标、诊断与退出契约

- 四个 AOT profile 为 `aarch64-linux-user`、`aarch64-baremetal`、
  `arm32-baremetal` 与 `riscv32-baremetal`；VM 另有 `w32` 静态档案。全部 51 个 opcode
  已实现。
- 诊断保持 80 码闭集：65 个 `TC_CE_*` 与 15 个 `TC_RE_*`。
- 实现级退出映射为 `OK=0`、`USAGE=2`、`IO/UNAVAILABLE/OOM=70`、
  `INTERNAL=71`。
- RTOS、中断与并发移交 0.0.48；可选 SSA/regalloc/内联优化未实现，继续保持零 pass。

### 验证口径

- CI 全量套件运行 99 项；本地收尾注册并运行 100 项 CTest，其中 48 项标记为 fast；
  收尾检查共 51 项。
- `vm.gdb.protocol` 当前为 451 checks。
