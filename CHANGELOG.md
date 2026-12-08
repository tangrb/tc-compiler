# Changelog

## [0.0.49]

### 文档

- 后端执行效率设计与开发测试计划已冻结，覆盖字段访问、小结构体复制、栈帧/调用、AArch64 F32/F64、ARM32 F32 与 RISC-V32 F/D 快速路径。
- ARM32 F64 保持软件实现；语言、51 opcode、80 诊断码、公开 ABI 与平台映射不变。
- 明确 M0a/M0b 拆分、固定性能口径、报告契约、fixture 追溯与 G13 门禁。
- 补齐根 README、贡献指南、源码/测试索引与门禁导航中的 0.0.49 当前状态、FP 验证覆盖和变异计数。

### M0a

- 新增严格 fixture manifest/追溯、`tc-opt-report-v1` 与 required-native 矩阵草案、RISC-V32 FP 状态探针，以及四 profile dynamic-insn/ELF 测量原型。
- FD-02 明确迭代数取同时满足 ≥1,000,000 guest 指令与 startup≤1% 的最小值；FD-05 改为 QEMU `-accel tcg,one-insn-per-tb=on -d exec -D`，解析器忽略 TCG TB-chain 连续重复 PC，计数截至目标退出指令、不计 QEMU 关闭尾，保留独立 `Trace` 解析、三次重复与失败关闭要求。
- 修复 ARM32 函数返回时未平衡帧表的问题，新增 600 次循环调用与 int64 返回回归及对应源码变异。

### M0b

- 新增 `target_caps`、`opt_facts`、`frame_analysis`、`opt_report` 宿主模块与 reason code/JSON 契约；M0b 基线阶段不改变 lowering，最终由 M1–M4 接入。
- 登记 `backend.opt_facts`、`backend.frame_analysis`、`backend.report`、`backend.execution` 与 `backend.perf`，完成 fixture 静态/运行期望和四 profile B0 跨根确定性验证。

### M1–M4

- M1 接入四 profile 字段直接访问、1–16 字节小结构体 `copy` 内联、静态基址/offset 复用与 checked 回退；`memmove` 保持 helper。
- M2 接入保守帧分析、`TcRtFrameTable` 内联 registry、容量溢出回退、machine-leaf/saved-mask 报告、AArch64 strict int32 快速路径与深度 `D` 的 `call_indirect` null 优先级。
- M3 接入 AArch64 F32/F64、ARM32 F32、RISC-V32 F/D 原生算术/比较与 FP 状态保存恢复；NaN、异常、strict trap、`mod` 和未证明场景回退 helper，ARM32 F64 保持软件实现。
- M4 接入 `tc-aot --opt-report[=<path>]`，复用输出身份检查与原子发布；Bf 四 profile 动态指令和 ELF 体积门槛全部通过。
- 审查修复 AArch64 内联帧表步长与 ARM32 F32 NaN 比较 helper ABI；三后端标量宽度统一消费 `opt_facts`，报告验证器补齐版本、符号和顶层源名校验。
- 修复 CTest 工具发现顺序与帧分析单测入口；三后端生成代码 FP 状态测试覆盖 F32/F64 正常、NaN/Inf helper 回退、strict trap、返回值、调用者状态与实际 helper 命中，并贯穿子进程超时；修复 RISC-V32 `mstatus` 保存被 `fcsr` 读取覆盖及 `fcsr`/`mstatus.FS` 恢复顺序。
- 强化 C/H 实现失败关闭：语义核支持宿主 NULL trap 并拒绝非法宽度，帧分析与优化报告拒绝缺失对象/profile 事实，VM 调用返回检查、测试 runner errno 保持、AArch64 semihosting clobber、ARM32 复制寄存器别名与 RISC-V32 零长度复制均有回归覆盖。

### 工程与测试基建

- 性能阶段报告强制校验冻结 calibration 与 B0 的摘要/provenance 绑定；工具链版本变化时使用当前工具链从冻结 B0 源码提交重建同环境基线，拒绝混比。
- 0.0.49 在线文档由冻结 Markdown 生成，`docs.cleanup` 校验源 SHA-256；审查证据按统一 schema 采集，强制绑定当前身份，并严格拒绝重复 JSON 键、非有限数、矛盾结果计数、未清洁 worktree、SKIP、空/嵌套/仅计数 JUnit、隐藏失败节点、非法时间与带尾随换行的摘要。
- 测试工具从 `TC_BUILD_DIR` 发现产品二进制；manifest 严格校验、构建树/清单根一致且显式工具覆盖失败关闭，root 权限负向测试切换到 `nobody`，release-layout 的 detached 根目录保持可遍历，不以 SKIP 跳过。
- LEX fuzz 改为 8×25 确定性分片，保持原 200 trials 随机序列并报告全局 trial；harness 当前为 880/880。

### 测试与发布

- 当前注册 141 项 CTest（68 fast），完整 CTest 141/141、对抗 15/15、ASan/UBSan 140/140 与 closeout 51/51 通过；27 个关键源码/证据变异与 44 个布局变异全部杀死。CI 预设排除资源密集的 long-branch 用例后运行 140 项。

### 状态

- [v0.0.49](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) 已正式发布；M0a–M4 开发完成，G13 PASS。发布流程见 [TC 发布流程](docs/TC发布流程.md)。

## [0.0.48]

### 交付

- 工具链版本为 0.0.48，语言与契约版本保持 0.0.46/1；G0–G12 PASS，[v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) 已正式发布。
- 四 profile ELF 统一 4 KiB 对齐，启用 section GC、精确根集合与 `--icf=none`。
- 运行时按模块与类型专用 helper 拆分，TC 函数、描述符和汇编使用独立 section。
- 帧表采用 `D+1`，输入与十进制转换分别使用 64 KiB/384 KiB arena；Token 上限为 16 KiB 加 NUL。
- 真实分配器统一 16 字节 header/payload 对齐，并提供直接单元测试与四 profile 最大 token/混合读取门禁。
- 新增 S11 产物、确定性、运行时分配器与 B1→最终 ELF/BSS 体积门槛。

### 测试与发布

- `tests/closeout.py --base <revision>` 检查已提交分支差异；Release workflow 以最近稳定 release tag 为权威基线。
- 对抗审查证据使用统一 schema，并由 `toolchain.presets` 与 `release.s10_audit` 校验。
- 标准构建命令显式使用 Clang；宿主 ASan/UBSan 与 freestanding 目标测试分别验证。
- 正式发布流程固化在 [TC 发布流程](docs/TC发布流程.md)，包括签名证据、master 快进、tag、自动 Release 与资产验收。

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
