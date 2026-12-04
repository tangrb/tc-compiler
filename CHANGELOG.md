# Changelog

## [0.0.48]

### 开发规划

- 新增 [0.0.48–0.0.56 开发目标规划](docs/TC开发目标规划-0.0.48-0.0.56.md)：
  0.0.48 先做裸机瘦身与运行时模块化，RTOS/中断/并发规划至 0.0.53–0.0.54，
  C 互操作规划至 0.0.55。
- 冻结 [0.0.48 开发测试计划](docs/TC开发计划-0.0.48.md)与
  [运行时模块化设计](docs/TC运行时模块化设计-0.0.48.md)，登记 15 个固定 fixture；
  完成 M0 四 profile B0、fixture 验证与双 arena 原型测量，以及 M1 四 profile 4 KiB/GC/
  根集合与 B1、M2 运行时模块拆分、类型专用 helper、逐函数 section 与 `runtime.unit`，
  以及 M3 `D+1` 帧表、双 arena 与有界输入/十进制缓冲；M4 四 profile 集成对抗、S11 产物/确定性、B1→最终体积门槛与 M5 本地收尾已完成。工具链版本为 0.0.48；G12 待发布签名证据。

### 修复

- arena prototype 继承 CMake 编译与链接 flags，ASan/UBSan 构建不再缺少 sanitizer runtime。
- 修复零字段名称路径中的空指针 `+0` 运算，并增加 W32/W64 语义回归。
- 统一目标分配器 header 与 payload 的 16 字节对齐，新增真实分配器单测和四 profile 16 KiB 浮点 token/混合读取门禁。
- closeout 支持 `--base` 分支 diff 空白检查；标准构建命令显式使用 Clang，对抗审查证据增加统一 schema。
- 根据独立审查修复 S11 原生退出码与超时进程树清理，补齐分配器 realloc/ILP32 布局测试、CTest 属性与文档回退计数；Release workflow 以最近稳定 release tag 为权威分支基线。

### 测试基建

- 新增 0.0.48 M0 固定 fixture 基线、独立 ELF/section/BSS 与归档闭包解析，以及双
  allocator arena 几何增长原型；时间和 RSS 仍不作为阈值。
- 完成 M1 四 profile 4 KiB/GC/根集合与 B1；新增全 fixture 链接布局检查和
  `adversarial.runtime_layout`，49 项 M1 失败关闭检查与 20 个 M1 负向变异全部通过；M2 扩展为 75 项检查与 35 个 M1/M2 变异。
- 将对抗覆盖评估、全套对抗测试与 `review-tc-code` 自审固化为默认开发流程；`tests/closeout.py`
  自动执行差异与对抗门禁，CI/ASan/Release 增加独立门禁步骤，PR 模板强制勾选审查与对抗结果。
- 优化测试基建：harness 改用 Linux procfs/macOS libproc 进程快照，mutation 改为增量构建，
  size/layout、S9/S10、ABI fuzz 与 determinism 支持有界并行；可选 `TC_TEST_METRICS=1`
  输出观测性耗时与子进程计数。
- 扩大对抗覆盖：新增 M0 工具失败关闭入口，扩展输入 Token、指针状态、文件身份和
  发布工作流变异，并将关键源码变异增至 9 个；修复 ELF32 program-header 解析与
  arena 注入锚点失败关闭。
- 统一测试工具链环境：CMake 生成构建树工具链清单，CTest 与直接脚本共享同一组
  clang/LLVM/QEMU 路径；新增 `tests/run.py --exec` 与 `tests/closeout.py`，消除手工
  前置 PATH 导致的偶发失败。
- 优化 harness 正常退出清理路径，在无存活后代时跳过完整进程树 quiesce；case 与清理
  使用独立 deadline，进程/watcher join 有界，清理失败失败关闭。macOS libproc 绑定缓存，
  时序逻辑使用注入 clock/poller，真实进程测试使用 readiness 与身份复核；新增并行压力与
  `adversarial.harness_timeout` 入口。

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
  `mkstemps`/`renameatx_np`/`MSG_NOSIGNAL`；0.0.47 基线仅保留 format attribute
  与目标平台受限内联汇编，0.0.48 增加冻结运行时 section attribute。
- IR 指令数组使用 arena 支持的几何扩容；冻结 `TcBlock` 布局不变，长基本块构造
  不再按指令数平方级复制。
- AOT 临时工作区创建、身份校验与清理拆分为私有 `driver/aot_workspace.c` 模块，
  工具执行与产物发布仍由 `driver/aot_driver.c` 负责。

### 工具链与工程能力

- 三个私有入口为 `tc`、`tc-vm` 与 `tc-aot`，仅链接私有静态 `tc_core`。
- 交付完整[工程模型](docs/TC工程模型-0.0.47.md)：`tc --init-project`、`tc.project` v1
  与 `tc --test` 已实现；编译器消费工程 manifest、include/profile、canonical 根与
  工程根相对显示路径。
- [开发调试工具链](docs/TC开发调试工具链-0.0.47.md)已实现 IR/行表输出、观测与统计、
  诊断 JSONL、VM GDBstub、VM 调试 ELF、AOT 源级调试、可复现产物、统一测试运行器与
  确定性缩减。
- S1 确定性测试新增阶段选择、确定性分片与进度输出；完整门禁仍运行未分片套件。
- 新增 StepCode 项目级技能与收尾提示词；文档门禁校验技能元数据、目录名称与相对链接。
- 新增 `toolchain.performance_baseline`，记录编译、产物大小、VM/QEMU 执行与 RSS
  高水位；时间和内存不作为门禁阈值。
- 发布工作流支持手动 tag 触发，统一校验并导出 commit/tag，构建与发布复用门禁结果；
  自动与手动发布均强制校验 G11 签名证据，发布审计覆盖该门禁。审计还强制 action SHA
  固定、默认只读权限、禁止 `pull_request_target`/失败开放步骤、证据查询绑定 commit
  与候选目录限定清理。
- 新增 `tests/adversarial/` 对抗套件：独立算术/诊断/指针 Oracle、文件身份攻击、
  发布工作流负向变异和关键源码变异测试；S8 fuzz 每个 family 提升到 64 seeds，
  S10 ABI fuzz 提升到 32 seeds。
- G0–G11 全部通过。

### 目标、诊断与退出契约

- 四个 AOT profile 为 `aarch64-linux-user`、`aarch64-baremetal`、
  `arm32-baremetal` 与 `riscv32-baremetal`；VM 另有 `w32` 静态档案。全部 51 个 opcode
  已实现。
- 诊断保持 80 码闭集：65 个 `TC_CE_*` 与 15 个 `TC_RE_*`。
- 实现级退出映射为 `OK=0`、`USAGE=2`、`IO/UNAVAILABLE/OOM=70`、
  `INTERNAL=71`。
- 可选 SSA/regalloc/内联优化未实现，继续保持零 pass。

### 验证口径

- CI 全量套件排除资源密集的 `conformance.s10_long_branch`；本地收尾注册并运行完整
  CTest 套件。0.0.47 的 51 项静态检查保留，当前 closeout 另自动执行 2 项对抗/差异门禁。
- `vm.gdb.protocol` 当前为 451 checks。
