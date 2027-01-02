# TC-Compiler

TC 编译器将 TC 源码编译为参考 VM 指令或目标架构机器码。语言采用带类型的三地址码/伪汇编，
执行模型确定、可观察行为明确，支持 32/64 位档案与 AArch64、ARM32、RISC-V32 原生后端。

## 项目状态

| 项目 | 当前状态 |
| ---- | -------- |
| 语言版本 | `0.0.54` |
| 契约版本 | `3` |
| 工具链版本 | `0.0.54` |
| 已交付范围 | 编译器、参考 VM、三个 AOT 后端、工程模型、开发调试工具链、运行时模块化、后端执行效率快速路径、0.0.50 AOT-only raw asm 与私有运行时 intrinsics、0.0.51 发布编排与发布安全加固、0.0.52 核心前端内存优化与 G16a/G16b 证据/安全加固、0.0.54 M1a source root/package 与点号模块路径、M1b 最小枚举、M2 条件编译与扩展对抗加固、源码模块化与 source-size 门禁 |
| 门禁 | G0–G15 PASS；G16a/G16b/G16c PASS；G17a M1a 已通过签名 evidence，catalog 为 passed；G17b M1b 已实现并完成本地验证，annotated gate tag `gate-v0.0.54-g17b-r2` 已创建，签名 CI evidence 已通过，catalog 为 passed；G17c M2 已通过签名 evidence，annotated gate tag `gate-v0.0.54-g17c` 已创建，catalog 为 passed |
| 当前阶段 | v0.0.52 已正式发布，G16a/G16b PASS；`tc-0.0.53` 的 G16c 已 PASS，rollback tag 为 `gate-v0.0.53-g16c-corrective-4`；`tc-0.0.54` 的 M1a/G17a、M1b/G17b、M2/G17c 均已通过签名 evidence 与 catalog 验收；M3–M5/G17d 动态内存契约已冻结，尚未实现；巨型源码文件拆分与 source-size 门禁已完成 |

0.0.47 在语言语义、51 个 opcode、80 个诊断码与 ABI 不变的前提下交付了工程模型和开发调试
工具链。0.0.48 交付四 profile 4 KiB 对齐、运行时模块化、section GC、`D+1` 帧表、双 arena 与
S11 产物/确定性门禁；0.0.49 交付字段/小结构体复制、帧/调用和浮点快速路径，ARM32 F64 保持
软件实现。两版均已正式发布并分别关闭 G12、G13。后续版本顺序见
[TC 开发目标规划 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md)。

0.0.50 的[语言标准](docs/standards/TC语言及编译器标准-0.0.50.md)、
[内联汇编与运行时 intrinsics 设计](docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md)和
[开发测试计划](docs/plans/TC开发计划-0.0.50.md)已冻结，规定 AOT-only raw asm、52 个源码 opcode、
53 个内部 IR opcode、87 个诊断码与私有 intrinsics 边界；G14-A–G14-H 已通过，v0.0.50 已正式发布。当前工程约定还包括性能
基线的工具链与 calibration 绑定、审查证据 JSON/JUnit/worktree/输出身份完整性校验、构建树
产品工具发现、root 权限负向测试，以及保持总覆盖不变的 LEX fuzz 确定性分片。发布门禁还覆盖
raw asm literal pool/mapping symbol 来源审计、ELF REL addend、raw-line/label 规模回归、CI
必需工具与 fixture tracked 检查，以及 performance 环境 B0 的向上迭代校准。

0.0.50 标准是唯一规范权威；intrinsics registry 只使用 TC 核心类型，helper 调用方式不属于 ABI
契约。raw asm directive 边界覆盖标签、语句分隔符和块注释，对象符号审计按 raw asm/编译器
来源区分。当前入口为 `frontend.inline_asm`、`ir.asm_intrinsics`、`backend.inline_asm_shape`、
`backend.asm_execution`、`runtime.intrinsics`、`conformance.s12_inline_asm`、
`determinism.s12` 与 `adversarial.inline_asm`。

## 快速开始

### 构建与测试

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
# 直接运行全套 CTest（诊断用；证据化完整验证见下方 acceptance + closeout）
ctest --test-dir .tmp/build --output-on-failure -j 4

# macOS 日常 fast 验证（Release statistics，最多 4 路 CTest 并行）
python3 tests/run.py --preset macos-dev --parallel
# 可选：Ninja + 自动发现 ccache/sccache（先安装下方可选依赖）
python3 tests/run.py --preset macos-dev-cache --parallel
# macOS 完整验证（独立构建，内部 2 并发，CTest 2 路并行）
python3 tests/run.py --preset macos-dev-full --parallel

# 使用 CMake 配置的工具链环境执行手工脚本
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/s9_capacity_report.py --check

# PR 影响分析（共享契约、CMake、测试基建或工作流变更自动回退全量）
python3 tests/tools/test_impact.py --base <base-sha> --head HEAD --build-dir .tmp/build
# 本地 staged、unstaged 与 untracked 改动
python3 tests/tools/test_impact.py --worktree --build-dir .tmp/build
# 完整验证：先生成 core 证据，再由 closeout 执行/复用 gates 与 51 项检查
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
# 完整收尾门禁（2 项自动门禁 + 51 项收尾检查；48 项复用 CTest 证据）
python3 tests/closeout.py --build-dir .tmp/build
# 仅运行 51 项收尾检查（已完成 gates 时使用）
python3 tests/closeout.py --build-dir .tmp/build --phase static
# 中断后使用同一命令续跑；--no-resume-static 可强制重跑收尾检查
python3 tests/closeout.py --build-dir .tmp/build --phase static --no-resume-static
# 仅运行自动对抗/差异门禁；--no-reuse-gates 强制重新执行原始 gates
python3 tests/closeout.py --build-dir .tmp/build --gates-only --no-reuse-gates
```

构建要求：Clang（严格 C11，禁用 GNU 语言扩展）、CMake 3.16+、Python 3、POSIX 2008 环境。
宿主特性宏、可移植算术与文件/进程接口约定见
[`src/CONTRACTS.md`](src/CONTRACTS.md#implementation-language-and-host-boundary)。

可选构建加速依赖为 Ninja 与 ccache/sccache，只影响开发构建，不改变测试语义：

```sh
# macOS（Homebrew）
brew install ninja ccache
# 或：brew install ninja sccache

# Debian/Ubuntu
sudo apt-get install ninja-build ccache
```

`macos-dev-cache` 使用 Ninja，并通过 `TC_COMPILER_CACHE=AUTO` 优先发现 ccache，其次发现
sccache。正式证据构建默认 `TC_COMPILER_CACHE=OFF`。缓存只加速 C 编译，不缓存 QEMU 或 CTest 执行。
编译器 launcher 记录在 `CMakeCache.txt`，不进入语义 `tc-toolchain.json`；可复现检查继承候选
generator 与 launcher。可用 `ccache --show-stats` 或 `sccache --show-stats` 观察命中率，缓存统计
不参与门禁判定。

常用验证入口：

```sh
# 快速单元、工具链与一致性回归
ctest --test-dir .tmp/build -L '^fast$' -j 4 --output-on-failure

# 源码规模预算（新 C/H 文件硬阈值 2,500 行或 120 KiB）
ctest --test-dir .tmp/build -R '^toolchain\.source_size$' --output-on-failure

# 对抗测试（默认 21 个 fast + 14 个 slow；统计构建 slow 为 15）
ctest --test-dir .tmp/build -R '^adversarial\.' -j 4 --output-on-failure

# 0.0.49 后端执行效率聚焦门禁
ctest --test-dir .tmp/build --output-on-failure \
  -R '^(backend\.(opt_facts|frame_analysis|report|execution|asm_shape|frame_abi|float_fuzz|report_cli|perf)|toolchain\.backend_efficiency_(manifest|report|fp|fp_state|perf))$'

# 有界并行与观测性性能计数（不改变门禁语义）
ctest --test-dir .tmp/build -R '^harness\.conformance$' --output-on-failure
TC_TEST_METRICS=1 ctest --test-dir .tmp/build \
  -R '^toolchain\.runtime_layout$' --output-on-failure

# S1 确定性单阶段/分片反馈（不能替代完整 determinism.s1）
python3 tests/determinism/s1_determinism.py .tmp/build/src/driver/tc-vm \
  .tmp/build/tc_adapter.py tests/conformance .tmp/determinism-shard \
  --phase repeated --shard-index 0 --shard-count 8

# 编译、产物大小与 VM/QEMU 执行基线；时间与 RSS 不作为门禁阈值
python3 tests/tools/performance_baseline.py \
  --tc-vm .tmp/build/src/driver/tc-vm --tc-aot .tmp/build/src/driver/tc-aot \
  --output .tmp/performance-baseline.json --profile aarch64-baremetal \
  --iterations 100 1000 10000 --repeat 3 --qemu qemu-system-aarch64
```

### 测试依赖

S7/S8/S9/S10 差分与工具链测试默认要求 `clang`、`llvm-ar`（或对应 target ar）、
`llvm-nm`、`ld.lld`、`qemu-system-aarch64`、`qemu-system-arm` 与 `qemu-system-riscv32`；
DWARF 校验另需 `llvm-dwarfdump`，真实 gdb 冒烟另需 `gdb`（或 `gdb-multiarch`）。缺失时配置失败。

`-DTC_ENABLE_AOT_TESTS=OFF` 只关闭依赖 lld/qemu 的 CTest 项；构建目标运行时仍需要 clang 与
llvm-ar（或对应 target ar）。

CMake 配置时生成 `.tmp/build/tc-toolchain.json`，记录实际选定的 clang、LLVM、lld、QEMU
与调试工具。CTest 和直接脚本通过 `tests/toolchain.py` 消费同一份清单；无需手动前置 PATH。
发布版 `tc-aot` 仍从 PATH 发现工具，以保持发布包可重定位。

## 工具入口

| 入口 | 用途 |
| ---- | ---- |
| `tc` | 工程初始化与工程内测试 |
| `tc-vm` | 静态检查后执行参考 VM |
| `tc-aot` | 静态检查后发射汇编或生成目标产物 |

```sh
# 初始化工程
tc --init-project demo

# 运行工程测试
tc --test

# 执行参考 VM
tc-vm --profile=aarch64-baremetal program.tc

# 生成 AArch64 裸机 ELF
tc-aot --profile=aarch64-baremetal --emit=elf --output=program.elf program.tc
```

### 公共检查与观测开关

- `--syntax-only`：只做 LEX/SYN。
- `--sem-only`：执行 LEX/SYN/IMPORT/SEM。
- `--static-only`：执行全部静态阶段，包括 CT 与 IR 最终化。
- `--dump-ir[=<path>]`：输出最终 IR。
- `--dump-linemap[=<path>]`：输出共享 JSON v3 行表。
- `--stats`：输出编译或运行时统计；`--stats-out=<path>` 指定独立输出。
- `--diag-format=text|json`：选择诊断格式。

任一 partial check 退出 0 都不表示程序有效；普通 `tc-vm` 调用才会执行程序，普通 `tc-aot`
调用才会生成目标产物。

### 工程工具 `tc`

- `tc --init-project [--] <name>`：在当前 canonical 目录生成完整模板，仅创建缺失目标，
  支持身份预检与失败回滚。
- `tc --test [--test-timeout=<seconds>] [--] [test_name...]`：在工程根内执行
  `tests/*/main.tc`，按名称字节序串行运行并报告通过/失败；空 `tests/` 目录报告
  `0 tests`；缺省或 `0` 超时不设期限。

### 参考 VM `tc-vm`

普通调用在静态阶段通过后执行参考 VM：正常终止退出 0，首个 `TC_RE_*` trap 退出 1。

- `--profile=w32` 选择 32 位静态档案；其他 profile 见下表。
- `--checked` 增加 UB 访问检查，不改变必选 trap。
- `--opt=O0|O2` 当前为零 pass 基线，语义一致。
- `--trace=ir,call,mem,io,trap` 支持 text/jsonl、limit 与独立输出。
- `--gdb`（兼容 `--gdb=0`）启动本机 GDBstub：Linux 和 macOS 均使用 `0700` 私有目录内的 Unix socket，
  Linux 通过 `SO_PEERCRED`、macOS 通过 `getpeereid` 执行同 UID/GID 校验；非零端口为用法错误。
  必须同时给出 `--gdb-stdout-journal=<dir>`。默认只读，`--gdb-allow-write` 开放受限写入。

### 原生后端 `tc-aot`

普通调用在静态阶段通过后发射目标汇编。`--emit=asm|obj|elf|flat` 分别生成汇编、ELF 目标文件、
ELF 可执行文件与裸二进制；`--output=<path>` 指定产物路径。

- `--checked` 生成 checked build。
- `--opt=O0|O2` 当前为零 pass 基线。
- `--profile=` 选择目标档案。
- `--device=reject|read|readwrite|volatile` 覆盖平台实例设备区策略。
- `--debug` 发射 `.loc`、源注释与最小 DWARF v4 调试信息；flat 不含最终调试节。
- 无后端或工具链映射的档案显式退出 70，不发布错误产物。

## 当前能力

### 编译器与参考 VM

- 完整 LEX/SYN、模块发现/IMPORT、名称/类型/转换/布局、静态指令形状检查。
- CFG、可达性、确定初始化、返回、调用顺序、安全上下文与注解矩阵。
- CT 按需求值、缓存、严格错误映射与静态初值。
- 扁平 IR 最终化、冻结、确定性打印与几何扩容。
- W 相关运行时语义核：整数、浮点、转换、精确格式化与输入。
- 参考 VM：五区、对象与字段子对象、指针状态、51 个基础源码 opcode 与私有 intrinsics
  （raw asm 为 AOT-only）、调用/`D`、I/O、
  必选 trap、提交语义与 checked 检查。
- 布局、帧、临时区和参数拷贝使用不回绕运算；VM 字段访问执行对象区间检查。
  导入闭包、诊断数量、成员/字段/标签查重和二进制测试侧车均有显式资源预算。
- 32/64 档案隔离；VM 可执行 `aarch64-linux-user`、`aarch64-baremetal`、
  `arm32-baremetal`、`riscv32-baremetal` 与 `w32`。

### AOT 目标

| Profile | 架构与 ABI | 平台实例 |
| ------- | ---------- | -------- |
| `aarch64-linux-user` | AArch64 / AAPCS64 | qemu-system-aarch64 + semihosting |
| `aarch64-baremetal` | AArch64 / AAPCS64 | PL011 UART0 stdout/stdin、UART1 退出记录、PSCI |
| `arm32-baremetal` | Cortex-M7 / AAPCS32 ILP32 softfp | MPS2 AN500、semihosting stdout、CMSDK UART0 退出记录 |
| `riscv32-baremetal` | RV32IMAFDC / ILP32 soft-float ABI | QEMU virt、NS16550A UART0、semihosting 退出记录、SiFive finisher |

三个原生后端均覆盖全部 51 个基础源码 opcode 与 AOT-only raw asm，并支持私有 intrinsics lowering；
均支持 checked build、多尺寸与未对齐访问、静态区、
复位入口、BSS 清零、ELF/flat 产物与远距离分支。ABI 规则与范围限制见
[ABI 规则矩阵](tests/conformance/abi/README.md)。
三后端共享动态有序 source-file 表与确定性 hash 索引，不再存在固定 256 文件上限；
255/256/257 边界与 trap/location 元数据由四 profile 产物测试覆盖。

0.0.49 后端执行效率快速路径已接入：四 profile 字段直接访问与 1–16 字节小结构体 `copy`、
保守帧分析与内联帧表、AArch64 F32/F64、ARM32 F32 与 RISC-V32 F/D 原生算术/比较；
ARM32 F64 保持软件 helper，`mod`、float↔整数 cast 和未证明场景继续回退 helper。
`tc-aot --opt-report[=<path>]` 输出稳定 JSON 报告，复用输出身份检查与原子发布。

### 调试、观测与工程能力

- IR dump、VM trace、统计、结构化 trap 上下文与诊断 JSONL。
- 共享确定性行表、AOT `.loc`/源注释/DWARF v4、VM 合成地址与调试 ELF。
- 源级调试证据入口：`t2.debug`、`t2.gdb`；VM 协议回归入口：`vm.gdb.protocol`。
- VM GDBstub：断点、单步、继续、monitor、extended restart、原子 stdout journal 与可恢复 stdin。
- `tc.project` v1、canonical 根、有序 include 根、工程根相对显示路径与 fd 锚定模块身份。
- `tc --init-project` 与 `tc --test` 的原子写入、回滚、私有快照、超时与有界流捕获。
- CMake presets、统一 `tests/run.py`（含 `--exec`）、`tests/acceptance.py` 单进程/分片调度与版本化耗时模型、
  `tests/closeout.py` 51 项收尾义务复用、`tests/tools/acceptance_bundle.py` 候选证据打包/验证、
  `tests/tools/test_impact.py` PR 影响分析、`tests/tools/acceptance_report.py` 遥测、构建树工具链清单、
  `tc-reduce`、确定性分片与性能/规模基线；CI/ASan/Release 共享候选证据，nightly 独立运行性能与长规模套件。
   macOS 日常验证使用 `macos-dev`/`macos-dev-cache`/`macos-dev-full` preset 与 `tests/run.py --parallel`；CI 使用固定
  correctness/evidence lane、构建归档复用、单 macOS build/host/G16 准备 job 与软墙钟预算，aggregate 输出 `timing.json`。
- 测试基建支持有界 `--jobs` 并行、Linux procfs/缓存 macOS libproc 进程快照、mutation 定向增量构建，
  以及 `TC_TEST_METRICS=1` 的观测性耗时/子进程计数；harness case/清理 deadline 分离，
  进程/watcher join 有界，并提供并发压力与进程身份对抗入口。
- 测试提速基建已落地：`adversarial.mutation` 的 96 个 mutant 分为 4 个独立 shard；`backend.perf`
  使用共享环境基线加 4 个 profile 子项；`frontend.memory_baseline` 使用 12 个 report 子项；
  `RUN_SERIAL` 从 40 项降至 7 项，重负载测试使用 CPU resource groups 与 `tc-heavy` 资源锁。
- 耗时统计使用 `tests/tools/acceptance_report.py --top N` 输出慢项；`duration_s` 是测试项自身耗时，
  `effective_duration_s` 包含归属 fixture，`shard_duration_s` 才是阶段批次墙钟时间。当前没有覆盖
  构建、core、gates、closeout 与静态清单的端到端总计时器，时间和缓存命中率都只作观测。
- 独立算术/诊断/指针 Oracle、文件身份攻击、发布工作流负向变异、工具/模块/运行时缓冲失败关闭、
   harness deadline/清理/进程身份检查、44 个布局变异与 96 个关键源码/证据变异测试。
- 真实运行时分配器统一 16 字节 header/payload 对齐；`runtime.allocator` 覆盖对齐、拆分、复用、realloc
  与容量边界，`conformance.s11_runtime_alloc` 覆盖四 profile 16 KiB float token 与混合读取。
- `tests/closeout.py --base <revision>` 增加分支提交差异的 `git diff --check` 门禁；对抗审查证据使用
  [统一 schema](docs/gates/schemas/adversarial-review-evidence.schema.json)，可由 `tests/tools/review_evidence_collect.py`
  从 CTest JUnit、构建树工具链清单与产物哈希采集。校验器强制 RFC3339 时间、commit/SHA 精确长度、
  JSON 唯一键/有限数、结果计数不变量、JUnit 汇总与 testcase/结果节点一致、clean worktree 与输出身份，
  并拒绝 SKIP、disabled、空/嵌套/仅计数和隐藏失败报告。
- 测试工具从 `TC_BUILD_DIR`
  发现产品二进制，严格校验 manifest、构建树/清单根一致性与显式工具覆盖；root 权限负向测试
  切换到 `nobody`；LEX fuzz 使用 8×25 确定性分片并报告全局 trial。
- 自动/手动 tag 发布统一校验 commit/tag 与签名证据，并强制 action SHA 固定、默认只读权限、
  禁止 `pull_request_target` 与失败开放步骤。0.0.51 发布编排还要求 candidate bundle 依赖 macOS host、
  Release gate 有界等待 tag CI/ASan 均成功，并拒绝重复发布已正式发布的 Release。
  0.0.54 起 Release 由签名 Release Evidence 触发并创建 tag，tag 不再重复完整 CI/ASan。

### 验证状态

- 默认构建注册 204 项 CTest，其中 fast 108；`TC_FRONTEND_MEMORY_STATS=ON` 统计构建注册 233 项。收尾包含 2 项自动门禁与 51 项收尾检查，其中 48 项在身份匹配时复用 CTest 证据、3 项独立审计并行执行。
- 测试提速改造已通过 core acceptance 177/177、gates 33/33、closeout 51/51 与独立静态清单 51/51；core 与 gates 合并覆盖 209 个有效 CTest 项，无缺失、重复或额外项。
- Ninja + ccache 缓存构建已通过同一套 core/gates/closeout/静态清单验证；缓存命中率与阶段耗时只作观测，不改变证据身份或门禁结论。
- 源码模块化已完成：SEM、IRGen、工程测试 runner、AOT 驱动、三后端 emitter 与 GDBstub 均按职责拆分；`toolchain.source_size` 当前扫描 233 个 C/H 文件，0 个硬门禁违规、0 个 allowlist、13 个软阈值提醒。
- PR 运行 fast 与受影响测试，全量回退使用单批 CTest；push/`workflow_dispatch` 在 Linux Release statistics 构建上运行完整 core/gates/closeout，push 另跑特权 GDB peer 门禁，macOS 运行并行 fast、代表性 AOT 冒烟与隔离的 `conformance.s10_long_branch`；Linux core 排除绑定 macOS B0 工具链的 `frontend.memory_time`，macOS 以独立 acceptance 记录该测试，Linux 按 macOS build artifact 身份校验后合入 G16a/G16b bundle；ASan core 排除要求非 sanitizer Release 候选的 `frontend.memory_reproducible` 与 `frontend.performance_time`；长分支日志/JUnit 纳入签名 G16a/G16b bundle，Release 仍独立复跑；Release tag 不重复完整矩阵。
- 0.0.46 baseline harness 880/880（608 编译、131 工具、133 运行、8 属性），当前覆盖矩阵 681/683。
- 独立 `GDB Evidence` 工作流为四种 profile 生成真实 gdb 签名证据，并通过发布审计。
- **G0–G16c PASS；v0.0.52 已正式发布**。当前开发分支语言/契约为 0.0.54/3。
- 0.0.53/G16c 已关闭：前端局部/成员/字段/CT/IR/标签索引、动态 AOT source-file 表、性能遥测、Bfc 规模/拟合、16 项正式变异与 evidence bundle 均已交付；active evidence commit 为 `9849e3f56884e9772332f6a8f2d0571094b5acd4`，rollback tag 为 `gate-v0.0.53-g16c-corrective-4`。
- 0.0.54/G17 M0 v2 已冻结，M0 v3 已增补条件编译并重新冻结；M1a 已实现 source root/package、点号 import、共享/最长前缀、旧单组件 import 兼容、`std.*` 保留根及 VM/AOT/`tc --test`/诊断同步；四项 G17a CTest、独立 Oracle 与七项正式变异通过。扩展对抗覆盖硬链接/symlink 身份、静态存储共享、根预算、首匹配、v1 隐式 source root 延迟绑定和每测试预扫描隔离。annotated gate tag `gate-v0.0.54-g17a-r2` 已创建；本地全量 CTest/closeout 已通过；签名 CI evidence 已通过，catalog 中 G17a 为 passed。枚举 `switch` 按底层整数映射；裸指针不承诺地址复用后的 provenance；G17d 增加显式堆/metadata 预算、per-profile 类型描述符和内部槽位代际；Gate/Phase/Release Evidence 已分层，release catalog 记录不可变 gate evidence 引用并支持条件 gate `not_applicable`，host matrix 从 measurement host report 派生。
- M1b/G17b 已实现枚举 SYN/SEM/CT/IR lowering、四个枚举诊断、W32/W64 与四 AOT profile 一致性；六项聚焦 CTest、独立 Oracle、`G17-MUT-14`–`G17-MUT-18` 正式变异、本地全量 CTest、closeout 与全套对抗验证通过。扩展对抗覆盖全部底层类型、符号/后缀/范围、const_expr、哈希碰撞、跨模块 CT 启动顺序、精确诊断位置、比较/switch/sizeof 与四 profile AOT ABI 边界。annotated gate tag `gate-v0.0.54-g17b-r2` 已创建；签名 CI evidence 已通过，catalog 中 G17b 为 passed。
- M2/G17c 已实现封闭布尔条件环境、`cond_expr`、directive 状态机、Token mask、条件导入、manifest/CLI 条件输入、AOT/`tc --test`/`tc-reduce` 同步、原始 span 保持与四个条件诊断；不改变 opcode/IR/ABI。独立 Oracle 与 `G17-MUT-19`–`G17-MUT-24` 正式变异已通过；扩展对抗覆盖 raw asm 精确结束边界、未选中字符集/首诊顺序、表达式与条件组深度、256/257 条件集合、宿主/cwd/优化隔离、SEM/CT 抑制、模块传播与嵌套 AOT 预扫描。annotated gate tag `gate-v0.0.54-g17c` 已创建；签名 CI evidence 已通过，catalog 中 G17c 为 passed。M3–M5/G17d 动态内存契约已冻结，尚未实现。
- 0.0.52 G16a/G16b 已通过并随 v0.0.52 正式发布；active rollback tag 记录在 PhaseSpec 中。
- 当前门禁契约：rollback tag 精确绑定 evidence commit；Gate/Phase/Release Evidence 分层，catalog 记录不可变 gate evidence 引用，host matrix 从 measurement host report 派生；R2 最终候选生成签名 Release Evidence，绑定列车全部 passed gate、`not_applicable` gate 的 N/A record、CI/ASan/G11、host matrix 与 artifact 哈希；Release tag 必须登记在 release catalog；CI 默认 token 权限为只读；AOT 工作区记录父目录 fd、叶子名和目录身份，替换时失败关闭。`release.layout` 覆盖 symlinked TMPDIR 路径脱敏。
- 默认开发流程自动评估并补齐对抗覆盖：PR 运行 fast/受影响对抗，候选与分支收尾运行全套对抗测试，并执行 `review-tc-code` 自审；审查以 `src/**/*.c` 与 `src/**/*.h` 实现代码为主，Python 脚本仅作为测试、证据与工具链支撑。
- CI/ASan 为 push 生成签名的 candidate/ASan acceptance bundle；CI 的 macOS `test-host` job 在同一 runner 上完成构建、host 冒烟、隔离的 `frontend.memory_time` acceptance、长分支证据与 G16 reports、stress/reproducible、ASan 准备，并生成 measurement host report，避免多次获取 hosted macOS arm64 runner；Linux `g16-evidence` job 校验 macOS acceptance 的 commit/worktree/toolchain/cache/build-artifact 身份后组 bundle、签名和上传。stress、可复现构建和 ASan/UBSan 为类型化补充证据，`time_sampling` 绑定冻结迭代数、warmup 数与候选/基线观测报告哈希。Release 使用 Release Evidence 记录的候选分支 ref 与 run ID 验证 candidate/ASan/G11，并按 catalog 不可变引用验证列车全部 passed gate evidence 与 `not_applicable` gate 的 N/A record，再复跑长分支、分支 diff 与发布审计。PR 模板记录影响分析与对抗覆盖，不再要求每次 PR 重复完整套件。
- 当前证据入口与复现命令见 [门禁状态](docs/gates/README.md)、
  [0.0.53 G16c 记录](docs/gates/TC-G16c门禁报告-0.0.53.md)、
  [0.0.54 G17 记录](docs/gates/TC-G17门禁报告-0.0.54.md)、
  [0.0.52 G16 记录](docs/gates/TC-G16门禁报告-0.0.52.md)、
  [G12 记录](docs/gates/TC-G12门禁报告-0.0.48.md)、
  [G13 记录](docs/gates/TC-G13门禁报告-0.0.49.md)、
  [G14 记录](docs/gates/TC-G14门禁报告-0.0.50.md)、
  [G15 记录](docs/gates/TC-G15门禁报告-0.0.51.md) 与 [tests/README.md](tests/README.md)。

## 开发路线

| 版本 | 主题 | Gate |
| ---- | ---- | ---- |
| 0.0.48 | 裸机瘦身与运行时模块化 | G12 |
| 0.0.49 | 后端执行效率：结构体、栈帧/调用、AArch64/ARM32 F32 与 RISC-V32 F/D 快速路径 | G13 |
| 0.0.50 | 内联汇编与隐藏 runtime intrinsics | G14 |
| 0.0.51 | 发布编排、gate tag 与发布安全加固 | G15 |
| 0.0.52 | 编译器前端内存与编译性能优化 | G16a/G16b |
| 0.0.53 | 前端算法复杂度、编译性能架构与 AOT 源文件定位 | G16c |
| 0.0.54 | Package 模型、点号模块路径、枚举、条件编译、SLI、per-profile 类型描述符、metadata、内部槽位代际与 typed allocator | G17a/G17b/G17c/G17d |
| 0.0.55 | 帧内 scratch 与固定深度 Region Allocator | G18 |
| 0.0.56 | G19a 调用方缓冲 I/O 与 G19b Region 格式化 | G19a/G19b |
| 0.0.57 | ISR 事件队列、安全点分发与确定性中断 | G20 |
| 0.0.58 | TaskDesc、schedule table、RAM manifest 与静态任务 | G21 |
| 0.0.59 | 持续目标 manifest 与私有链接边界冻结 | G22 |
| 0.0.60 | G23a 执行事实层与 G23b VM 运行态池化 | G23a/G23b |
| 0.0.61 | 确定性 TAC 优化器 | G24 |

每个必需 gate 生成不可变回滚 tag：R0/G15 历史单 gate 使用 `gate-vX.Y.Z`，0.0.54 起所有 gate 统一使用 `gate-vX.Y.Z-g<gate>`；条件子 gate 未启动时 catalog 记为 `not_applicable` 并记录显式 N/A。正式 Release 按 R0–R4 发布列车批量执行，列车成员由 release catalog 统一登记，并验证所有 passed gate tag 为最终候选提交的祖先、N/A record 已绑定及最终候选的签名 Release Evidence。
G16c 是 G17 标准库实现的强制前置；R1/`v0.0.52` 范围不变，G16c 纳入 R2。G19a 不依赖 G18，G24 只依赖 G23a，G23b 未证明收益时不进入产品路径。后续设计必须满足
A1–A10 设计准入约束；固定缓冲区标准库、字符串标准库、核心数组、核心字符串/字面量、
源码级 C FFI、通用并发和 SSA/regalloc/inline 不在主线。

完整依赖、里程碑、风险与退出条件见
[TC 开发目标规划 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md)。

## 契约与限制

- **32/64 位均为目标**；`usize`/`isize` 为平台字长类型，`ptr<T>`/`fnptr` 宽度为 `usize`。
- **诊断码闭集**：0.0.54 表为 95 个（80 个 `TC_CE_*` + 15 个 `TC_RE_*`）；7 个 asm 专用诊断、4 个枚举诊断与 4 个条件编译诊断均已实现发射。
- 当前保持零 pass；可选 SSA/regalloc/内联优化未实现。
- 不提供 C 宿主公共库、嵌入 API/ABI；私有入口为 `tc`/`tc-vm`/`tc-aot`。
- 实现级错误统一映射：`OK`→0、`USAGE`→2、`IO/UNAVAILABLE/OOM`→70、`INTERNAL`→71。
- 实现上限：单源文件 4 MiB、单 Token 16 KiB、CT 常量镜像 64 MiB、类型/块嵌套 256 层；
  导入闭包最多 8192 个模块、256 层深度，诊断最多 4096 条；超出为实现错误（退出 71），不是语言诊断。
- `tc --test` 的 `stdout.bin`/`stdin.bin` 各最多 64 MiB，超出为用法错误（退出 2）。
- AOT 额外检查 `frame_total*(D+1) <= stack_size`；ARM32 代码窗口为 1 MiB。
- 目标选择、ABI、区基址、运行时缝与测试口径见
  [src/CONTRACTS.md](src/CONTRACTS.md) 与 [tests/README.md](tests/README.md)。

### AOT 资源布局

`tc-aot` 默认从实际可执行文件旁的 `resources/runtimes/` 与 `resources/linker-scripts/`
解析资源。每个发布包包含三个入口与完整 `resources/`，移动整包后仍可生成 ELF。发布包不包含
编译器工具链；`tc-aot` 从 `PATH` 解析 `clang` 与 `ld.lld`。

## 文档

| 文档 | 内容 |
| ---- | ---- |
| [TC 语言及编译器标准 0.0.46](docs/standards/TC语言及编译器标准-0.0.46.md) | clean-sheet 实现基线的语言语义、诊断、编译器实现要求与平台档案 |
| [TC 语言及编译器标准 0.0.50](docs/standards/TC语言及编译器标准-0.0.50.md) | 0.0.50 语言增量与 G14 实现的规范权威 |
| [TC 原生编译器设计说明书 0.0.46](docs/designs/TC原生编译器设计说明书-0.0.46.md) | 扁平 TAC IR、运行时、平台档案、后端与分期路线 |
| [TC 开发测试计划 0.0.46](docs/plans/TC开发测试计划-0.0.46.md) | 阶段、门禁、覆盖与可追溯性 |
| [TC 开发调试工具链 0.0.47](docs/designs/TC开发调试工具链-0.0.47.md) | 工具链范围、接口契约与当前能力 |
| [TC 工程模型 0.0.47](docs/designs/TC工程模型-0.0.47.md) | 工程布局、`tc.project`、初始化/测试、根锚点与路径规则 |
| [TC 开发目标规划 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md) | 后续版本目标、里程碑、依赖、风险与验收门槛 |
| [TC 开发计划 0.0.48](docs/plans/TC开发计划-0.0.48.md) | 0.0.48 开发测试计划与 G12 门禁 |
| [TC 运行时模块化设计 0.0.48](docs/designs/TC运行时模块化设计-0.0.48.md) | 0.0.48 模块、私有 API、构建/链接与 arena 详细设计 |
| [TC 后端执行效率设计 0.0.49](docs/designs/TC后端执行效率设计-0.0.49.md) | 字段/复制、帧/调用、浮点、报告与后端能力契约 |
| [TC 开发计划 0.0.49](docs/plans/TC开发计划-0.0.49.md) | M0a–M4、性能口径、测试体系与 G13 门禁 |
| [TC 内联汇编与运行时 Intrinsics 设计 0.0.50](docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) | raw asm、IR、后端、行表与私有 intrinsics 详细设计 |
| [TC 开发计划 0.0.50](docs/plans/TC开发计划-0.0.50.md) | M0a–M4、四 profile 能力、测试体系与 G14 门禁 |
| [TC 前端内存优化设计 0.0.52](docs/designs/TC前端内存优化设计-0.0.52.md) | 前端生命周期、容器、parse、DI、retained index、IR 所有权与遥测 |
| [TC 开发计划 0.0.52](docs/plans/TC开发计划-0.0.52.md) | M0–M5、内存基线、专项测试、对抗与 G16a/G16b 门禁 |
| [TC 编译性能架构与算法复杂度设计 0.0.53](docs/designs/TC编译性能架构与算法复杂度设计-0.0.53.md) | 前端热路径、字段/CT/标签索引、确定性直接映射、遥测与 AOT 源文件定位 |
| [TC 发布目录与证据模型 0.0.54](docs/designs/TC发布目录与证据模型-0.0.54.md) | Release catalog、gate tag、Release Evidence、CI 分层与跨宿主身份 |
| [TC 语言及编译器标准 0.0.54](docs/standards/TC语言及编译器标准-0.0.54.md) | 0.0.54 已冻结：source root/package 模型、点号模块路径、最小枚举、条件编译、95 诊断与契约 3 |
| [TC 模块路径与枚举详细设计 0.0.54](docs/designs/TC模块路径与枚举设计-0.0.54.md) | G17a source root、规范包身份、点号 import、旧 import 兼容、命名空间与 G17b 枚举 lowering |
| [TC 条件编译详细设计 0.0.54](docs/designs/TC条件编译详细设计-0.0.54.md) | G17c 条件环境、Token 选择、条件导入、诊断与确定性 |
| [TC 动态内存与宿主对象详细设计 0.0.54](docs/designs/TC动态内存与宿主对象详细设计-0.0.54.md) | G17d typed allocator、内部槽位代际、metadata 预算与 `std.mem` |
| [TC 开发计划 0.0.54](docs/plans/TC开发计划-0.0.54.md) | G17a/G17b/G17c/G17d 范围、里程碑、Oracle 与验收 |
| [TC PhaseSpec 0.0.54](docs/plans/TC-PhaseSpec-0.0.54.json) | G17 机器可读范围、API、预算、依赖与回滚契约 |
| [0.0.54 G17 记录](docs/gates/TC-G17门禁报告-0.0.54.md) | G17a/G17b M1a/M1b 实现、扩展对抗覆盖、证据入口与当前限制 |
| [TC 开发计划 0.0.53](docs/plans/TC开发计划-0.0.53.md) | G16c fixture、指标、采样、CTest、16 项变异、阶段出口与回滚 |
| [TC PhaseSpec 0.0.53](docs/plans/TC-PhaseSpec-0.0.53.json) | G16c 机器可读范围、指标、fixture、AC/Oracle/变异、条件项与回滚契约 |
| [TC G16c 验收方案 0.0.53](docs/plans/TC-G16c验收方案-0.0.53.md) | G16c 证据等级、独立 Oracle、硬门槛、证据验证器与签署清单 |
| [0.0.53 G16c 记录](docs/gates/TC-G16c门禁报告-0.0.53.md) | G16c PASS 结论、evidence commit、rollback tag、证据入口与当前限制 |
| [0.0.52 G16 记录](docs/gates/TC-G16门禁报告-0.0.52.md) | G16a/G16b 核心前端内存与规模扩展门禁、Bfa/Bfb、M4 N/A、证据 bundle 与正式发布状态 |
| [G12 门禁报告](docs/gates/TC-G12门禁报告-0.0.48.md) | 0.0.48 门禁结论与当前限制 |
| [G13 门禁报告](docs/gates/TC-G13门禁报告-0.0.49.md) | 0.0.49 门禁结论与当前限制 |
| [G14 门禁报告](docs/gates/TC-G14门禁报告-0.0.50.md) | 0.0.50 门禁结论与当前限制 |
| [G15 门禁报告](docs/gates/TC-G15门禁报告-0.0.51.md) | 0.0.51 发布编排与本地门禁结论 |
| [门禁状态](docs/gates/README.md) | G0–G16c PASS 与 G17a 当前实现/证据状态 |
| [对抗性测试与审查方案](docs/process/对抗性测试与审查方案.md) | 独立 Oracle、变异、文件身份、发布门禁与审查清单 |
| [测试指南](tests/README.md) | CTest 入口、标签、证据、确定性与性能基线 |
| [文档地图](docs/README.md) | 文档入口与阅读顺序 |

## 仓库结构

```text
docs/                 standards/、designs/、plans/、process/、gates/
src/
  base/               断言、版本、canonical/显示路径上下文
  contract/           契约检查与零 pass 策略
  diagnostic/         95 码闭集、生成表与首诊选择
  frontend/           input num lex parse module sem* ct irgen* mem_stats vec string_pool
  ir/                 type type_width instr operand block span region object address structs
                      pointer_state asm intrinsic print linemap
  runtime/            alloc io trap profile module_loader rt_config rt_memory rt_status wide；
                      semantics semantics_float32 format input
  vm/                 解释器、内存、观测、gdb* 协议/监控/执行模块与调试 ELF
  backend/common      目标无关 freestanding 运行时、ABI/帧/优化报告/asm 审计、source-file 表与 target 描述
  backend/aarch64     AArch64 后端与 semihosting/PL011 平台实例
  backend/arm32       Cortex-M7 后端与 MPS2 平台实例
  backend/riscv32     RISC-V32 后端与 QEMU virt 平台实例
  driver/             tc/tc-vm/tc-aot、profile 选择、aot_* 驱动模块、临时工作区与 test_runner_*
  project/            名称校验、manifest/根发现、路径绑定与原子初始化
tests/                单元、一致性、差分/ABI/平台、harness、golden、确定性、adversarial
```

## 参与

- [CONTRIBUTING.md](CONTRIBUTING.md)（[English](CONTRIBUTING.en.md)）
- [SECURITY.md](SECURITY.md)（[English](SECURITY.en.md)）
- [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)（[English](CODE_OF_CONDUCT.en.md)）
- [CHANGELOG.md](CHANGELOG.md)（[English](CHANGELOG.en.md)）

## 许可

见 [LICENSE](LICENSE)。
