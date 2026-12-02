# TC 0.0.48 开发、测试与验收计划

## 1. 文档定位

本计划将 [TC 开发目标规划 0.0.48–0.0.56](TC开发目标规划-0.0.48-0.0.56.md)
的 0.0.48 目标拆分为可执行工作包、验证步骤与 G12 验收标准。它是开发计划，不改变语言或
平台契约；语言语义仍以 [TC 语言及编译器标准 0.0.46](TC语言及编译器标准-0.0.46.md)
为唯一权威，目标架构以 [TC 原生编译器设计说明书 0.0.46](TC原生编译器设计说明书-0.0.46.md)
为准，既有测试要求以 [TC 开发测试计划 0.0.46](TC开发测试计划-0.0.46.md) 为准。

- 基线分支：`tc-0.0.48`。
- 交付基线：0.0.47 工具链与工程模型，G0–G11 已通过。
- 本版本工具链版本目标：`0.0.48`。
- 语言版本：保持 `0.0.46`；契约版本：保持 `1`。
- 验收门禁：G12。

## 2. 目标与验收结论

0.0.48 解决“最小程序也拉入整个运行时”的问题。实现后，未使用的格式化、输入、软件
binary64、帧表与 arena 不得进入无关程序的链接闭包；ELF 使用 4 KiB 最大页对齐；未引用
section 由链接期回收；运行时按 core、memory、io、scalar、float 与 softfloat64 等职责拆分。

G12 只有同时满足下列条件才可关闭：

1. 语言、51 个 opcode、80 个诊断码、公开 ABI、平台区基址与程序可观察语义不变；私有
   runtime helper 符号仅在 WP2“私有 helper/API 矩阵”的类型专用边界内调整。
2. 最小非 I/O、非浮点程序的链接映射中不含 format、input、softfloat64 与输入 arena；
   整数 `cast/trunc/bitcast/compare` 与 float32 算术/比较不得拉入 softfloat64。
3. 四种 AOT profile 的 ELF `PT_LOAD` 对齐均为 4 KiB。
4. 未引用 TC 函数、描述符和数据被回收；`_start`、向量表、`tc_main`、被调用函数及被
   `funcaddr` 引用的函数均保留。
5. 运行时归档成员依赖闭包符合模块边界，不存在一个目标对象无条件拉入全部运行时功能。
6. 帧表按 profile 的 `D+1` 配置；整数 read 使用 64 KiB `rt_alloc_int`，浮点 read 额外使用
   固定 384 KiB `rt_alloc_float`，非 read 程序不含 arena/input state；`format.c` 的十进制栈
   缓冲不得为缩小 BSS 而迁入 BSS。
7. 三种 AOT 架构、四个 profile 的差分、checked、确定性与发布审计全部通过，无 SKIP。
8. 体积基线报告包含 B0、4 KiB 对齐后 B1、最终产物三组数据，以及 ELF 字节、section 大小、
   flat 逻辑/磁盘占用、归档成员依赖与最小/I/O 体积差异；时间和 RSS 仍只作观测。
9. 最终 `min-int`、`struct`、`call-heavy` 的 ELF 字节不得大于同 profile 的 B1；最终
   `min-int` 与 `io-read-int` 的 `.bss` 不得大于 B1，且每个 profile 至少一个用例相对 B1
   有严格 BSS 下降。该门槛不接受例外；任何未达标项都必须先修订本计划并重新冻结，不得在
   实现后按结果反推阈值。

## 3. 范围与非目标

### 3.1 本版本范围

- 扩展 `tests/tools/performance_baseline.py`，建立固定工作负载的产物与运行时依赖基线。
- 为 AArch64、ARM32、RISC-V32 的 baremetal 链接引入 4 KiB 最大页对齐；AArch64 Linux
  user profile 使用同一链接脚本时一并验证。
- 在 AOT 链接中启用 `--gc-sections`，继续保留 `--icf=none`。
- 拆分 `src/backend/common/runtime.c` 与 `src/runtime/semantics.c` 的目标级依赖。
- 冻结并实现类型专用的私有 runtime helper/API 矩阵，避免 float32/整数路径通过活跃 dispatch
  函数拉入 softfloat64。
- 为目标运行时启用 `-ffunction-sections -fdata-sections`。
- 三个后端为 TC 函数、静态描述符、trap/input/frame 数据发射独立 section。
- 按 profile 配置帧表，并将整数 read 与浮点 read 的私有 arena、输入状态和十进制转换缓冲分离。
- 增加固定 fixture、traceability、宿主 runtime stub 单元测试、结构性质测、负向变异、四
  profile 回归与 G12 发布证据。

### 3.2 明确非目标

- 不引入 SSA、regalloc、内联、完整优化器或任何 IR pass。
- 不改变 TC 语法、类型系统、const_expr、诊断、opcode、公开 ABI 或退出码映射。
- 不冻结私有 `tc_rt_*` helper 的旧符号集合；允许按 WP2“私有 helper/API 矩阵”引入类型专用
  helper，但不得改变生成代码与运行时之间的调用约定、参数布局或 trap 语义。
- 不删除或弃用核心 I/O opcode；I/O 标准库迁移属于 0.0.52。
- 不引入动态内存标准库、GC、引用计数、finalizer 或自动回收。
- 不改变平台内存映射、区基址、栈位置、设备策略、code base 或复位入口语义；派生 `_start`
  数值地址允许按 WP1 口径在冻结窗口内移动。
- 不启用 ICF，不为缩小 flat 任意打包 section 或改变重置时的 BSS 清零规则。
- 不把 ARM32 `float64` 硬件化；不提前实现 0.0.49 的浮点快速路径。
- 不在 0.0.48 拆分 `num32`/`num64`；float32 read 可以包含宽度参数化的十进制转换代码，但不得
  因此拉入 softfloat64 算术。若后续体积门槛不足，再独立冻结拆分。
- 不新增公共 C 宿主库、嵌入 API、FFI 或内联汇编。

## 4. 当前实现差距

| 当前事实 | 0.0.48 影响 | 主要处理位置 |
| --- | --- | --- |
| `backend/common/runtime.c` 同时包含 trap、分配器、帧表、内存检查、标量/浮点辅助、I/O 与 libc 内存助手 | 单个归档成员即可拉入全部功能 | `src/backend/common/runtime*.c`、`src/CMakeLists.txt` |
| `runtime/semantics.c` 同时包含整数、binary32 与软件 binary64 | 非浮点程序仍可能拉入 softfloat64 | `src/runtime/semantics*.c`、`src/CMakeLists.txt` |
| `tc_rt_float_binop`、`tc_rt_float_compare`、`tc_rt_cast` 使用单一入口并在内部同时处理整数/float32/float64 | 活跃 dispatch 函数会引用 softfloat64，float32 与整数 cast 闭包无法达标 | `rt_abi.h`、`runtime*.c`、三个后端 `emit_ops.c` |
| 输入 Token 容量按 64 字节倍增，16 KiB 上限可能实际分配 32 KiB | arena 上界不能只按 16 KiB 计算 | `runtime/input.c`、read 运行时模块 |
| `num.c` 通过 `frontend/arena.c` 分配大整数，当前按精确容量增长且旧块不单独释放 | 浮点 read 的实际 arena 需求远大于 Token/临时缓冲本身 | `frontend/num.c`、`frontend/arena.c`、`rt_alloc_float` |
| `start.S`/`aeabi_glue.S` 使用通用 `.text`，多个汇编函数共享 section | `--gc-sections` 无法按函数回收，AEABI 包装可能拉入全部助手 | `backend/*/start.S`、`arm32/aeabi_glue.S`、`riscv32/semi.S` |
| 新 CTest 名称未纳入 AOT/slow 分类规则 | 四 profile 测试可能被误标为 fast | `tests/CMakeLists.txt` |
| 运行时归档按对象抽取，未启用函数/数据 section | 仅拆文件不足以证明链接闭包最小 | `src/CMakeLists.txt` |
| 三个后端把所有 TC 函数发射到 `.text`，描述符集中在 `.rodata` | 无法按函数/单元回收 | 三个 `backend/*/emit.c` |
| 链接脚本未设置 4 KiB 输出对齐，驱动未传 `--gc-sections` | ELF 页对齐和死代码回收缺失 | 三个 `backend/*/link.ld`、`src/driver/aot_driver.c` |
| `TC_RT_MAX_FRAMES=600`，arena 为 8 MiB/128 KiB | BSS 与 profile 的 `D` 和输入需求不匹配 | 运行时配置与按 profile 的归档构建 |
| AArch64 两 profile 的 `D` 分别为 512 和 256 | 单一 common 对象无法同时满足 `D+1` | AArch64 profile 专属配置对象或编译变体 |
| 性能基线只有循环工作负载 | 无法证明 format/input/softfloat64 依赖闭包 | `tests/tools/performance_baseline.py` 与结构性质测 |

## 5. M0：基线与冻结验证

本文件冻结 0.0.48 的范围、模块边界、私有 API、arena 容量、fixture、标签与验收门槛。M0
只负责建立 B0 基线、登记固定 fixture、验证结构断言在旧实现上失败，并确认冻结条件可复现；
M0 不再保留设计选项。M0 只允许基线工具、测试夹具、测试注册和计划文档改动，产品运行时
代码不得在 M0 修改。需要在 `.tmp/` 中进行的原型测量不得进入产品源码。

1. **profile 矩阵**：`aarch64-linux-user`、`aarch64-baremetal`、`arm32-baremetal`、
   `riscv32-baremetal`。W32/W64 VM 静态与运行时回归继续保留。
2. **工作负载语料**：最小 trap、最小整数（含整数 `cast/trunc/bitcast/compare`）、整数写/读、
   float32/float64 写/读、float32/float64 算术/比较/转换、struct、call-heavy、`funcaddr`
   保留、未引用函数/数据回收，以及 checked 变体。`funcaddr` fixture 使用顶层 `var` 保存
   fnptr，覆盖运行时静态存储；不引入静态 fnptr 初始化器或额外链接期根。
3. **固定 fixture 与 traceability**：fixture 位于 `tests/fixtures/runtime_size/`，case id 使用
   `TC-SIZE-S11-0001` 起始的连续编号；每个 fixture 固定源文件、stdin、stdout、首个 trap、
   退出状态和正常 TC-EXIT 记录。期望值引用标准条款或独立 Oracle，不得由当前编译器回填。
4. **产物 schema**：source SHA-256、工具版本、profile、构建模式、ELF 文件字节、
   `.text/.rodata/.data/.bss`、`PT_LOAD` 对齐、flat 逻辑字节、flat 磁盘占用、文件系统/block
   size、归档成员闭包、关键符号存在性、stdout/trap/exit。
5. **结构断言**：最小非 I/O、非浮点程序不得含 format/input/softfloat64/输入 arena；
   整数 `cast/trunc/bitcast/compare` 与 float32 算术/比较不得拉入 softfloat64；float64 必须
   拉入 softfloat64；整数 read 只含 `rt_alloc_int`，不得含 `num/frontend_arena/rt_alloc_float`；
   浮点 read 必须包含 `num → frontend_arena → rt_alloc_float`；写程序不得包含输入状态。
6. **根集合**：`_start`、ARM32 `.vectors`、`tc_main`、直接/间接调用目标、由活跃代码重定位
   保留的 `funcaddr` 目标、被保留函数引用的描述符和 trap 记录。`funcaddr` 不属于
   const_expr，0.0.48 不扩展静态 fnptr 初始化语法，也不为静态 fnptr 增加链接期根。禁止用
   `KEEP(*(.text.tc_function_*))` 保留全部函数。
7. **私有 helper/API 契约**：公开语言/ABI 不变；`rt_abi.h` 按 WP2 的精确符号与签名冻结。
   浮点算术、比较、cast、read/write 按源/目标类别选择 helper，任何活跃 dispatch 函数不得
   同时引用互斥模块。三个后端按静态类型选择 helper，input/format 的通用宿主 API 保持兼容。
   `tc_input_init_with_allocator`、`tc_arena_init_with_allocator` 和
   `tc_decimal_to_float_with_allocator` 必须显式注入非空 allocator，目标活跃 section 不得
   引用 `tc_allocator_libc`。
8. **profile 对象共享与配置策略**：帧表编译期容量为 `D+1`；AArch64 两 profile 的
   `runtime_memory` 使用不同编译变体，语义对象在同架构内共享，platform 按 profile 分离。
   `rt_alloc_int` 固定为 64 KiB，`rt_alloc_float` 固定为 384 KiB；不改变 `runtime/profile.c`
   中已冻结的区基址和映射。
9. **体积口径**：M0 记录改动前基线 B0；M1 在 4 KiB 对齐生效后、启用 `--gc-sections` 和
   模块化前记录 B1。G12 以 B1 为比较基线执行第 2 节“不得增大/严格 BSS 下降”门槛，同时
   报告 B0→B1→最终值的完整变化。时间和 RSS 不设门禁；flat 磁盘占用只要求同一文件系统内
   可重复。体积门槛不接受例外。
10. **CTest 标签**：第 7.1 节的五入口分别注册为 `aot`/`slow`，不得进入 fast；新增宿主
    `runtime.unit` 为 `unit`/`fast`。必须修改 `tests/CMakeLists.txt` 的 AOT/slow predicate，
    不能依赖名称偶然匹配。
11. **兼容性与诊断策略**：语言、opcode、80 码、公开 ABI、平台映射和可观察语义不变；链接、
    归档、脚本、外部工具和资源失败继续映射为退出 70；容量不足保持既有 `TC_RE_IO`/OOM
    映射。私有 `_with_allocator` 的空参数属于内部契约违例：宿主返回 `-1` 并由外层映射为
    `TC_IMPL_INTERNAL`（71），目标 helper 调用 `tc_rt_internal_error` 记录
    `TC-INTERNAL <message>` 并以 71 退出，不新增语言诊断或 `TC_RE_*` trap。
12. **验收命令**：第 9 节命令已冻结；新增 CTest 必须同步标签、计数、测试索引和发布审计。

M0 退出标准：四 profile B0 基线报告可重复生成，全部固定 fixture 与 case id 已登记，
WP2 的精确私有 API、profile 对象共享矩阵、64 KiB/384 KiB arena 和标签规则均与本文件
一致；所有结构断言已由测试代码表达但允许在旧实现上失败。M0 不得产生新的设计选项。

## 6. 工作包与实施步骤

### WP0：体积与依赖基线

**输入**：现有 `performance_baseline.py`、三后端运行时归档与固定 TC 语料。

**实施**：

1. 保留现有 `--iterations` 循环用例，增加 `--case` 工作负载选择，至少覆盖第 5 节语料；
   默认行为保持向后兼容。
2. 为每个 profile 生成 release 与 checked 报告；checked 与 release 分开保存，不互相比较大小。
3. 直接解析 ELF section/program header，或使用 `llvm-readelf`/`llvm-nm` 的稳定输出，记录：
   - ELF 文件字节与 `PT_LOAD` 的 `p_align`；
   - `.text`、`.rodata`、`.data`、`.bss` 的地址和大小；
   - flat 逻辑字节与 `st_blocks * 512` 的磁盘占用；
   - 文件系统类型、block size 和采样目录，明确磁盘占用只在同一文件系统内比较；
   - `_start`、`tc_main`、`tc_function_*`、format/input/softfloat64/frame/arena 符号；
   - 运行时归档成员及传递依赖闭包。
4. 归档依赖闭包至少由 `llvm-nm -u` 的未定义符号图计算；对关键用例使用测试专用 `--ld`
   包装器调用真实 `ld.lld` 并注入 `-Map=<private-map>`，复核实际抽取成员。包装器只存在于
   `.tmp/`，不得为采样向产品新增公共 CLI。
5. 报告写入 `.tmp/`，JSON 使用稳定键序并递增 schema 版本；源文件、命令、profile、工具
   版本和摘要进入报告。私有临时路径必须归一化或省略，不得破坏跨次重复报告的字节确定性。
6. 增加最小整数与 I/O 程序的体积差、float32 与 float64 的体积差，以及 BSS 中 frame/arena
   占比。
7. M0 保存 B0；M1 在 4 KiB 对齐生效后、启用 `--gc-sections` 前保存 B1。最终报告同时列出
   B0、B1 和最终值，并按第 2 节计算 ELF/BSS 门槛。门槛不接受例外；未达标必须先修订本计划
   并重新冻结，不得在实现后按结果反推。

**交付**：扩展后的基线工具、固定 fixture 与 case id、`toolchain.size_baseline` CTest、四
profile 的 B0/B1/最终基线 JSON。

**通过条件**：同一文件系统内重复报告除时间/RSS 外逐字节一致；报告可明确区分链接成员、
section 与文件磁盘占用；缺失工具或无法解析产物时失败，不输出 SKIP。

### WP1：4 KiB 对齐、链接期回收与根集合

**主要文件**：`src/backend/aarch64/link.ld`、`src/backend/arm32/link.ld`、
`src/backend/riscv32/link.ld`、`src/driver/aot_driver.c`。

**实施**：

1. 在 AOT 链接参数中加入 `-z max-page-size=4096`，并在链接脚本中对输出 section/段边界使用
   `ALIGN(0x1000)`；保持固定锚点、reset 语义和重叠 ASSERT 不变。对齐验证通过后立即保存
   B1，此时尚未启用 `--gc-sections` 或运行时模块拆分。
2. 在 `--icf=none` 之后加入 `--gc-sections`，确保死 section 回收且相同函数入口不合并。
3. 为 `_start`、ARM32 `.vectors`、`tc_main` 添加精确 `KEEP`；普通 TC 函数不全部 `KEEP`。
4. 依赖函数/数据 section 引用关系保留调用图、由活跃代码重定位保留的 `funcaddr` 目标、
   单元描述符、trap 记录和调试信息；不得通过全局保留 `.rodata`/`.bss` 规避回收。静态
   fnptr 初始化器不是 0.0.48 的根来源；未来若需要静态回调表，应使用后端 root 元数据或
   独立 section 的 `KEEP`，不得通过放宽 const_expr 实现。
5. 明确链接符号口径：code base、input image、stack、device、ARM32 向量表地址等固定锚点
   必须不变；`_start` 的数值地址、AArch64 派生的 `__tc_static_region` 等允许在既定窗口内
   移动，但符号、reset 语义和重叠 ASSERT 必须保持。所有地址变化进入 B0/B1/最终报告。
6. 保留实例特有 linker flags，特别是 RISC-V `--no-relax`；新增 4 KiB/GC 参数不得覆盖或
   删除现有目标参数。
7. 对 flat 继续使用 `--oformat=binary`，记录对齐孔洞导致的逻辑字节变化；不改变 startup 的
   BSS 清零顺序。
8. 为链接失败、归档缺失、脚本缺失保持现有退出 70 与“不发布错误产物”行为。

**测试**：

- 四 profile ELF 的 `PT_LOAD.p_align == 4096`。
- 未引用函数和未引用描述符不出现在最终符号/section 中。
- `funcaddr` 目标即使无直接调用也保留；`call`/`call_indirect` 可达函数保留。
- 两个函数体相同的函数入口地址仍不同。
- ARM32 向量表存在，`_start` 仍为 ELF entry，`tc_main` 存在。
- 固定锚点地址不变；派生符号只允许在冻结窗口内移动，且 reset、BSS 清零和重叠 ASSERT 保持。
- RISC-V 链接参数仍包含 `--no-relax`，四 profile 的既有目标参数均未丢失。

**通过条件**：结构质测在所有 profile 通过，现有 ABI、平台、差分与确定性套件无回归。

### WP2：运行时与语义核模块化

**目标模块**：至少 start、platform、core、memory、config、io、scalar、sem_common、float32、
softfloat64、format、input、num、frontend_arena、rt_alloc_int、rt_alloc_float、wide 与 type，
以避免归档成员重新耦合。

**模块边界与依赖**：

| 模块 | 职责 | 主要依赖 | 禁止依赖/说明 |
| --- | --- | --- | --- |
| `start` | 复位入口、BSS 清零、调用 `tc_main` 与正常退出 | core、生成代码 | 按架构编译；AArch64 两 profile 共享 |
| `platform` | stdout/stdin/record/exit 的平台实现 | 必要的 `rt_image` 或平台汇编 | 按 profile 分离，不放入通用 io |
| `core` | trap/exit、调用深度、平台 seam 调用 | platform | 不依赖 format/input/float |
| `memory` | 帧表、区域/对象检查、load/store/memmove/指针助手、内存复制 | core | 按 profile 编译变体，容量含 `D+1` |
| `config` | `D`、帧表容量、arena 容量等私有配置常量 | 无 | 宿主 profile 与目标编译共用事实源 |
| `io-read-int` | 整数 Token 读取与输入状态 | input、`rt_alloc_int` | 不得依赖 num/frontend_arena/rt_alloc_float/format |
| `io-read-float` | float32/float64 Token 读取 | input、num、frontend_arena、`rt_alloc_int`、`rt_alloc_float` | 不得依赖 format/softfloat64 算术 |
| `io-write-int` | 整数标量写 | format 的整数 API、platform | 不得依赖 input/arena/浮点格式化 |
| `io-write-float` | float32/float64 标量写 | format 的浮点 API、platform | 不得依赖 input/arena/softfloat64 算术 |
| `scalar` | 整数算术、整数 cast/trunc/bitcast | sem_common、wide、type | 不得依赖 float32/softfloat64 |
| `sem_common` | 类型宽度、掩码、符号扩展、`TcFpParts`、NaN/Inf 常量 | type | 只放共享事实，不放浮点算法 |
| `float32` | binary32 算术、比较、转换 | sem_common | 不得依赖 softfloat64 |
| `softfloat64` | 软件 binary64 算术、比较、转换 | sem_common、wide | 不得依赖 io/format/input |
| `format` | 确定性标量格式化，私有整数/float32/float64 API | sem_common、type | 不得依赖 input/backend runtime |
| `input` | Token 读取、整数/浮点解析私有 API | sem_common、type、`rt_alloc_int`；浮点路径依赖 num | 不得依赖 format |
| `num` | 精确十进制到 binary32/64 转换 | frontend_arena、`rt_alloc_float` | 不得依赖 io/format |
| `frontend_arena` | 精确十进制转换使用的通用 arena 块 | `rt_alloc_float` | 与 `rt_alloc_*` 分开命名，禁止复用 `arena.o` |
| `rt_alloc_int` | 输入 Token/replay/十进制临时缓冲，64 KiB | 无 | 只供 input 使用 |
| `rt_alloc_float` | num/frontend_arena 的私有 arena，固定 384 KiB | 无 | 只供浮点十进制转换使用 |
| `wide` | 128 位整数助手 | 无 | 不依赖 io/format/input |
| `type` | 共享类型谓词与布局宽度 | 无 | 不依赖 io/format/input |

**profile 对象共享矩阵**：

| 对象类别 | 编译粒度 | 共享关系 |
| --- | --- | --- |
| scalar、sem_common、float32、softfloat64、format、input、num、frontend_arena、wide、type、io helper | 按架构编译 | AArch64 两 profile 共享；ARM32 与 RISC-V32 各自独立，不跨 W/ISA 共享对象 |
| start | 按架构编译 | AArch64 两 profile 共享；ARM32/RISC-V32 独立 |
| platform | 按 profile 编译 | 四 profile 各自独立 |
| memory、config | 按 profile 编译变体 | 四 profile 各自独立；AArch64 两 profile 的 `D` 不同，禁止共享错误帧表 |
| `rt_alloc_int` | 按架构编译 | 四 profile 容量均为 64 KiB；AArch64 两 profile 可共享 |
| `rt_alloc_float` | 按架构编译 | 四 profile 容量均为 384 KiB；AArch64 两 profile 可共享 |

四个现有运行时归档名保持不变；profile 变体作为不同成员放入对应归档，不新增公开资源名。
`runtime_memory.c` 采用按 profile 编译变体，而不是把帧表数组放进共享 common 对象。

**编译 Flags 约束**：

- 将 `-ffunction-sections -fdata-sections` 加入 `TC_AARCH64_FLAGS`、`TC_ARM32_FLAGS`、
  `TC_RISCV32_FLAGS`；这些自定义编译命令不继承全局 `CMAKE_C_FLAGS`。
- 保留 AArch64 的 `aarch64-none-elf`、`-mstrict-align`，ARM32 的
  `thumbv7em-none-eabihf`/Cortex-M7/softfp/FPv5-D16，以及 RISC-V 的
  `rv32imafdc`/ILP32/`-mno-relax`/`-msmall-data-limit=0`/`-mstrict-align`。
- 保留所有现有 `-ffp-contract=off`、禁用向量化、禁用 stack protector 与严格 C11 设置。

**私有 helper/API 矩阵**：

| 操作类别 | 冻结符号 | 所在模块 | 不得拉入 |
| --- | --- | --- | --- |
| 整数算术、比较 | `tc_rt_int_binop`、`tc_rt_int_unop`、`tc_rt_int_compare` | scalar/sem_common | float32、softfloat64 |
| 整数 cast/trunc/bitcast | `tc_rt_cast_int`、`tc_rt_trunc`、`tc_rt_bitcast` | scalar/sem_common | float32、softfloat64 |
| float32 算术、比较 | `tc_rt_float32_binop`、`tc_rt_float32_compare` | float32 | softfloat64 |
| float64 算术、比较 | `tc_rt_float64_binop`、`tc_rt_float64_compare` | softfloat64 | io/format/input |
| int/bool→float32、float32→int/bool | `tc_rt_cast_float32` | float32 | softfloat64 |
| int/bool→float64、float64→int/bool | `tc_rt_cast_float64` | softfloat64 | io/format/input |
| float32→float64、float64→float32 | `tc_rt_cast_float32_to_float64`、`tc_rt_cast_float64_to_float32` | softfloat64 | 不得由 float32 helper 隐式转发 |
| 浮点一元运算 | `tc_rt_float_unop` | float32/sem_common | softfloat64 |
| 整数 read/write | `tc_rt_read_int`、`tc_rt_write_int` | io-read-int/io-write-int | num、frontend_arena、rt_alloc_float、浮点 format |
| float32/float64 read | `tc_rt_read_float32`、`tc_rt_read_float64` | io-read-float | format、softfloat64 算术 |
| float32/float64 write | `tc_rt_write_float32`、`tc_rt_write_float64` | io-write-float | input、arena、softfloat64 算术 |

私有 C 契约冻结如下；三个后端必须按静态类型选择符号，不得新增未列出的通用 dispatch：

```c
uint64_t tc_rt_int_binop(uint32_t op, uint32_t mode, uint32_t tag,
                         uint64_t a, uint64_t b, uint32_t line,
                         uint32_t column, const char *file);
uint64_t tc_rt_int_unop(uint32_t op, uint32_t mode, uint32_t tag,
                        uint64_t a, uint32_t line, uint32_t column,
                        const char *file);
uint64_t tc_rt_int_compare(uint32_t op, uint32_t tag,
                           uint64_t a, uint64_t b);

uint64_t tc_rt_float32_binop(uint32_t op, uint32_t mode, uint32_t tag,
                             uint64_t a, uint64_t b, uint32_t line,
                             uint32_t column, const char *file);
uint64_t tc_rt_float64_binop(uint32_t op, uint32_t mode, uint32_t tag,
                             uint64_t a, uint64_t b, uint32_t line,
                             uint32_t column, const char *file);
uint64_t tc_rt_float32_compare(uint32_t op, uint32_t tag,
                               uint64_t a, uint64_t b);
uint64_t tc_rt_float64_compare(uint32_t op, uint32_t tag,
                               uint64_t a, uint64_t b);
uint64_t tc_rt_float_unop(uint32_t op, uint32_t tag, uint64_t a);

uint64_t tc_rt_cast_int(uint32_t src_tag, uint32_t dst_tag, uint64_t bits,
                        uint32_t line, uint32_t column, const char *file);
uint64_t tc_rt_cast_float32(uint32_t src_tag, uint32_t dst_tag, uint64_t bits,
                            uint32_t line, uint32_t column, const char *file);
uint64_t tc_rt_cast_float64(uint32_t src_tag, uint32_t dst_tag, uint64_t bits,
                            uint32_t line, uint32_t column, const char *file);
uint64_t tc_rt_cast_float32_to_float64(uint32_t src_tag, uint32_t dst_tag,
                                      uint64_t bits, uint32_t line,
                                      uint32_t column, const char *file);
uint64_t tc_rt_cast_float64_to_float32(uint32_t src_tag, uint32_t dst_tag,
                                      uint64_t bits, uint32_t line,
                                      uint32_t column, const char *file);
uint64_t tc_rt_trunc(uint32_t src_tag, uint32_t dst_tag, uint64_t bits);
uint64_t tc_rt_bitcast(uint32_t dst_tag, uint64_t bits);

int tc_rt_read_int(uint32_t tag, uint64_t *out);
int tc_rt_read_float32(uint32_t tag, uint64_t *out);
int tc_rt_read_float64(uint32_t tag, uint64_t *out);
int tc_rt_write_int(uint32_t tag, uint32_t newline, uint64_t bits);
int tc_rt_write_float32(uint32_t tag, uint32_t newline, uint64_t bits);
int tc_rt_write_float64(uint32_t tag, uint32_t newline, uint64_t bits);

int tc_input_init_with_allocator(TcInput *input, const TcIoSrc *src,
                                 const TcAllocator *alloc);
int tc_arena_init_with_allocator(TcArena *arena, const TcAllocator *alloc);
int tc_decimal_to_float_with_allocator(const char *digits, size_t ndigits,
                                       int exp10, int negative,
                                       unsigned bit_width,
                                       const TcAllocator *alloc,
                                       uint64_t *out_bits,
                                       TcFloatRange *out_range);
const TcAllocator *tc_rt_allocator_int(void);
const TcAllocator *tc_rt_allocator_float(void);
_Noreturn void tc_rt_internal_error(const char *message);
```

`runtime/semantics.h`、`tc_input_read_scalar`、`tc_format_scalar` 等宿主通用 API 保持兼容；
目标运行时新增私有 `tc_input_read_int`/`tc_input_read_float32`/`tc_input_read_float64` 与
`tc_format_int`/`tc_format_float32`/`tc_format_float64`。所有 `_with_allocator` API 在
allocator 或必需参数为空时返回 `-1`，且不产生部分初始化；它们内部不得回退到
`tc_allocator_libc`。宿主 wrapper 可以在最外层提供默认 allocator，但目标 helper 不得直接
调用通用 wrapper。目标 helper 收到 `-1` 时调用 `tc_rt_internal_error`；该路径写入固定
`TC-INTERNAL <message>\n` 记录并以 71 退出，不产生 `TC_RE_*` 语言 trap。宿主单元测试断言
空 allocator 返回 `-1`，宿主外层映射为 `TC_IMPL_INTERNAL`（71）。

**实施规则**：

1. `src/CMakeLists.txt` 的 `tc_core` 继续链接全部语义对象；目标运行时归档只按成员抽取。
2. 依赖方向必须无环：start→core→platform；io→platform；num→frontend_arena→rt_alloc_float；
   scalar/float32/softfloat64→sem_common；任何模块不得反向依赖 start。
3. `rt_alloc_int` 固定 64 KiB，`rt_alloc_float` 固定 384 KiB。write-only 程序不得链接任何
   arena。
4. 对共享头部增加私有 include guard 和最小依赖；新增私有头文件必须加入
   `TC_RUNTIME_DEPENDENCIES`，不得暴露新的公共 C ABI。
5. 宿主通用 semantics/input/format dispatch 对象可以保留在 `tc_core`，但目标 helper 不得
   调用它们；目标归档中的 dispatch 成员即使存在也不得被任何活跃 section 引用。
6. `tc_input_init_with_allocator`、`tc_arena_init_with_allocator` 和
   `tc_decimal_to_float_with_allocator` 在 allocator 或必需参数为空时返回 `-1`，不得产生
   部分初始化；活跃目标 section 不得引用 `tc_allocator_libc`。目标 helper 收到 `-1` 时调用
   `tc_rt_internal_error`，宿主外层映射为 `TC_IMPL_INTERNAL`（71）。不得通过目标版
   `tc_allocator_libc` alias 掩盖 allocator 耦合。
7. platform 对象会因正常退出的 record/exit 始终被抽取；未使用的 stdout/read 函数及其
   数据必须依靠 `-ffunction-sections -fdata-sections` 与 `--gc-sections` 删除。闭包验收
   以最终 link map 和符号为准，不能只检查归档成员是否被抽取。
8. 新增宿主 `runtime.unit`，用平台 stub 覆盖模块包装、trap 映射、两种 allocator、混合整数/
   浮点读取与 helper 选择；该单元同时进入 ASan/UBSan 工作流。

**测试**：

- 既有 `frontend/sem/ct/ir/vm` 单元与 S6/S8 语义套件全部通过。
- `min-int` 覆盖整数 `cast/trunc/bitcast/compare`，归档闭包不含 io、format、input、float32、
  softfloat64。
- float32 算术/比较/转换闭包不含 softfloat64；float64 闭包包含 softfloat64。
- 整数 read 只含 `rt_alloc_int`，不含 `num/frontend_arena/rt_alloc_float`；浮点 read 必须
  包含 `num → frontend_arena → rt_alloc_float`；整数 write 不含浮点格式化 section。
- 四 profile 的归档成员清单符合对象共享矩阵；AArch64 两 profile 的 memory/config 变体不同，
  platform 不同，语义成员可共享。
- 运行 `llvm-nm -u` 检查归档依赖图，增加“活跃 dispatch 拉入 softfloat64/聚合对象/循环依赖”
  负向断言。
- 增加 target-like 链接测试：整数/浮点 read 的最终镜像不得有未解析或活跃的
  `tc_allocator_libc` 引用；`tc_rt_allocator_int` 与 `tc_rt_allocator_float` 分别只拉入
  对应 arena。
- `runtime.unit` 在普通构建与 ASan/UBSan 构建下通过，并覆盖混合整数/浮点读取。

**通过条件**：模块图、profile 对象共享矩阵与归档依赖图符合上表，私有 helper/API 矩阵已
冻结，且 VM/AOT 在四 profile 上逐字节一致。

### WP3：函数与数据 section 粒度

**主要文件**：`src/CMakeLists.txt`、三个 `backend/*/emit.c`、`backend/*/start.S`、
`backend/arm32/aeabi_glue.S`、`backend/riscv32/semi.S`、必要时
`backend/common/debug_emit.c` 与 `emit_stats.c`。

**实施**：

1. 所有 freestanding 目标运行时编译加入 `-ffunction-sections -fdata-sections`。
2. TC 函数发射独立 section：顶层使用 `.text.tc_main`，函数使用
   `.text.tc_function_<id>`；保持 `.type`、`.size`、`globl` 和地址唯一性。
3. 手工汇编同样逐函数分 section：
   - AArch64/ARM32 `start.S` 改为 `.text._start`，RISC-V 保持现有 `.text._start`；
   - `aeabi_glue.S` 的每个 `__aeabi_*` 包装使用 `.text.__aeabi_*`；
   - `semi.S` 使用 `.text.tc_rv32_semihost_write0`。
   禁止用 `-ffunction-sections` 代替手工汇编的 section 改造。
4. 单元对象描述符使用按单元独立的 `.rodata.tc_unit_<id>`；静态对象表、源字符串和 trap
   记录按引用关系独立 section。
5. frame table、input state、`rt_alloc_int`、`rt_alloc_float`、trap record 使用独立
   `.bss.*` section；静态语言区域仍按现有布局位于 `.data`，固定锚点不变，派生地址按 WP1
   口径记录。`format.c` 的 `TcDecBig`、digits、head 与输出缓冲继续作为栈上局部数据。
6. 调试 `.loc`、源注释、DWARF 和 linemap 继续跟随对应函数/section；`.debug_*` 不得意外
   进入 flat 或改变非 debug 产物字节。
7. 更新 assembly 统计解析，使其正确识别命名 section；`code_bytes` 仍只统计代码 section
    demand，不把数据/调试对齐计入。
8. 三后端使用同一命名规则，并增加跨后端结构一致性检查。

**测试**：

- 汇编中存在预期的函数/单元/数据 section，未引用函数可被单独回收。
- 仅引用一个 ARM32 AEABI 包装时，其他包装及其 64 位除法依赖不得进入最终映射。
- `_start` 位于 `.text._start`，`tc_main` 位于 `.text.tc_main`，精确 `KEEP` 与实际 section
  名称一致。
- `t2.debug`、`t2.gdb`、`toolchain.debug_elf`、linemap 与 stats 套件通过。
- 重复汇编、ELF、flat 和跨根构建保持确定性。
- checked/release 的 section 差异仅来自检查代码和 shadow 数据。

**通过条件**：C 与手工汇编的 section 级回收均生效，调试与统计契约无变化。

### WP4：按 profile 配置 BSS 与输入缓冲

**实施**：

1. 帧表容量定义为 `TC_RT_MAX_FRAMES = D + 1`，覆盖顶层单元与 `D` 个抽象调用帧。
2. `runtime_memory.c` 按 profile 编译变体，使用私有 `backend/common/rt_config.h` 作为唯一
   配置事实源；宿主 `runtime/profile.c` 与目标编译引用同一组 `D`/容量常量。AArch64 两
   profile 禁止共享帧表对象。
3. 容量配置冻结如下：

   | profile | `D` | 帧表容量 | `rt_alloc_int` | `rt_alloc_float` |
   | --- | ---: | ---: | ---: | --- |
   | `aarch64-linux-user` | 512 | 513 | 64 KiB | 384 KiB |
   | `aarch64-baremetal` | 256 | 257 | 64 KiB | 384 KiB |
   | `arm32-baremetal` | 32 | 33 | 64 KiB | 384 KiB |
   | `riscv32-baremetal` | 64 | 65 | 64 KiB | 384 KiB |

4. 将 Token 增长改为有界增长，`TC_INPUT_TOKEN_CAP = 16385`（16 KiB 内容加 NUL），不得因
   倍增分配到 32 KiB。replay 上界为 `16384 + 256 = 16640` 字节；浮点十进制临时缓冲上界
   为 16384 字节；分配器元数据保留 4096 字节。
5. `rt_alloc_int` 只服务 `TcInput` 的 Token、replay 和十进制临时缓冲，容量为：
   `16385 + 16640 + 16384 + 4096 = 53505` 字节，向上取整并固定为 `65536` 字节。增加静态
   断言 `TC_RT_INT_ARENA_SIZE >= 53505`，并用符号大小测试锁定 64 KiB。
6. `rt_alloc_float` 只服务 `num/frontend_arena` 的精确十进制转换，不承载 Token/replay，
   固定为 393216 字节（384 KiB）。M0 仅在 `.tmp/` 原型中记录 16 KiB 浮点 Token、混合读取和
   restart/replay 的峰值，验证该容量覆盖 `frontend/arena.c` 块大小与 `num.c` 几何增长；
   产品代码不得在 M0 修改。若原型峰值超过 384 KiB，必须停止并修订本计划，不得进入 M1。
7. 优化 `num.c` 的 `big_reserve`：采用几何增长和可行的缓冲复用，消除当前按精确容量反复
   分配、旧块全部留在 arena 导致的平方级内存增长。新增接受 allocator 的私有
   `tc_decimal_to_float_with_allocator`；宿主通用 `tc_decimal_to_float` 继续使用
   `tc_allocator_libc`，目标浮点 read 显式传入 `tc_rt_allocator_float()`。
8. 输入状态只保留一个 `TcInput`，位于 read 对象的 `.bss.tc_rt_input_state`，通过
   `tc_input_init_with_allocator` 显式绑定 `tc_rt_allocator_int()`；`num/frontend_arena`
   通过 `tc_arena_init_with_allocator` 显式绑定 `tc_rt_allocator_float()`。这些私有初始化
   API 不得回退到 `tc_allocator_libc`。混合整数/浮点读取不会丢失已消费输入状态；非 read
   程序不得包含 input state 或两种 arena。
9. `format.c` 的十进制大整数、digits、head 和输出缓冲继续位于栈上；不得迁入 BSS。新增
   栈预算测试，确认这些局部缓冲与既有 `frame_total*(D+1) <= stack_size` 检查兼容。
10. 8192 字节 trap record 继续由 core/trap 按引用保留，不并入任何 read arena，也不因非 trap
    程序无条件保留。
11. 不改变 profile 的 frame/static/device/code/heap 区基址、大小和 stack 配置。容量不足必须
    保持既有 `TC_RE_IO`/OOM 映射，不得新增诊断。
12. 为容量计算和 allocator 选择增加注释与测试，引用标准 §11.3 的 16 KiB Token 限制，不引用
    阶段编号。

**测试**：

- `llvm-nm -S` 解析验证帧表符号大小等于 `(D+1) * sizeof(TcRtFrame)`。
- `rt_alloc_int` 符号大小恰为 65536，`rt_alloc_float` 符号大小恰为 393216；Token 容量不超过
  16385，16 KiB Token 不触发 32 KiB 分配。
- 非 read 程序不含 arena/input state；整数 read 不含 `num/frontend_arena/rt_alloc_float`；
  浮点 read 包含 `num → frontend_arena → rt_alloc_float`。
- 16 KiB 整数/浮点 Token、短读、EOF、非法 Token、restart/replay、long float Token 全部
  通过；输入缓冲峰值不超过 `rt_alloc_int`，num/frontend_arena 转换峰值不超过固定
  `rt_alloc_float`（384 KiB）。
- `num.c` 几何增长后的峰值写入基线报告，禁止出现随 Token 长度平方级增长。
- 混合整数/浮点读取保持输入消费顺序和 restart 语义。
- `format.c` 栈缓冲峰值与既有栈预算检查通过，未新增 BSS。
- `D` 边界、递归、栈溢出和 checked 未初始化检测保持现有行为。
- 四 profile 的 BSS 符号清单进入 B0/B1/最终基线报告。

**通过条件**：两种 arena 的依赖和容量可按 profile 解释，浮点全路径有实测依据，且不牺牲
既有输入、栈、帧和 checked 语义。

### WP5：集成回归与对抗验证

1. 每个工作包完成后先运行 `runtime.unit` 和结构性质测，再运行相关 profile 套件。
2. 集成阶段运行四 profile 的 S7/S8/S9/S10 差分、ABI、checked、平台、长期回归和确定性。
3. 增加负向变异，至少覆盖：移除 `--gc-sections`、移除 4 KiB 设置、删除 `KEEP` 根、
   保留全部 TC 函数、把模块合并回单一对象、使用错误 `D+1`、让 write 拉入 input/arena、
   让整数 cast 或 float32 拉入 softfloat64、让整数 read 拉入 `num/frontend_arena/rt_alloc_float`、
   把 Token 容量扩到 32 KiB、把 `aeabi_glue.S` 合并回单一 `.text`、把 `num.c` 改回精确容量
   增长。
4. 每个变异必须被对应结构性质测杀死；变异测试只在 `.tmp/` 私有副本中运行。
5. 对链接映射、符号大小和产物字节使用独立解析器，不以当前编译器输出回填期望。
6. 在 `tests/CMakeLists.txt` 中显式更新 AOT/slow predicate：第 7.1 节五个四 profile 入口
   均为 `aot`/`slow`，`runtime.unit` 为 `unit`/`fast`；用 `ctest --show-only=json-v1`
   验证标签，禁止依赖名称偶然匹配。
7. 普通构建与 ASan/UBSan 构建都运行 `runtime.unit`；目标 freestanding 运行时继续由四
   profile QEMU 功能测试和结构性质测覆盖，并在 G12 记录中说明 sanitizer 不覆盖自定义目标
   运行时编译命令这一边界。

### WP6：版本、文档与发布收尾

1. 工具链版本升至 0.0.48；语言 `0.0.46` 与契约 `1` 不变。同步根 `CMakeLists.txt` 与
   `src/base/version.h`。
2. 新增 G12 当前记录，记录结论、范围、证据入口、复现命令与当前限制，并更新
   `docs/gates/README.md` 与英文门禁索引。
3. 同步 `README.md`、`README.en.md`、`AGENTS.md`、`CONTRIBUTING.md`、
   `CONTRIBUTING.en.md`、`src/README.md`、`src/CONTRACTS.md`、`tests/README.md`、
   `tests/conformance/README.md`、中英文文档地图、`CHANGELOG.md`、`CHANGELOG.en.md` 和发布
   审计中的版本/能力/计数。
4. 更新 `tests/tools/docs_cleanup_check.py` 的 CTest/fast/收尾计数常量；只更新实际发生变化的
   计数，新增测试不得绕过文档清理门禁。
5. 扩展发布审计，检查 0.0.48 版本、四 profile 运行时资源、归档模块布局、profile 对象共享
   矩阵、私有 helper/API 矩阵、fixture/traceability 和 G12 结构性质测入口。G12 使用普通 CTest/发布审计证据；G11 真实
   gdb 签名证据仍由 CI/发布工作流强制，本地不带 `--require-g11-evidence` 的审计不能替代
   签名门禁。
6. 按 `AGENTS.md` 的固定收尾清单执行全量验证；G12 未通过前不得启动 0.0.49 实现。

## 7. 测试计划

### 7.1 测试层级与入口

| 层级 | 计划入口 | 覆盖 |
| --- | --- | --- |
| 宿主运行时单元 | `runtime.unit` | core/memory/io/scalar/float32/softfloat64 包装、trap 映射、双 allocator、混合读取与 helper 选择；普通构建和 ASan/UBSan |
| 基线与度量 | `toolchain.size_baseline` | 四 profile 工作负载、B0/B1/最终 ELF/section/flat/归档依赖/BSS 报告；时间与 RSS 仅观测 |
| 结构性质测 | `toolchain.runtime_layout` | 4 KiB 对齐、GC 根、未引用符号回收、模块闭包、私有 helper/API、profile 对象共享、`D+1`、双 arena |
| 产物一致性 | `conformance.s11_artifact` | 四 profile ELF/flat、入口、区符号、ICF、描述符、section 命名与静态字节 |
| 确定性 | `determinism.s11` | 四 profile 重复汇编/ELF/flat、跨根构建、release/checked 分离 |
| 对抗验证 | `adversarial.runtime_layout` | 第 6 节负向变异全部被杀死 |
| 既有语义回归 | `frontend/sem/ct/ir/vm` 与 S6/S8 | 拆分不改变 CT/VM/AOT 语义、诊断、格式化与输入 |
| 差分与 ABI | S7/S8/S9/S10 套件 | 四 profile VM↔AOT、AAPCS64/AAPCS32/RISC-V ILP32、全部 opcode |
| checked | S8/S10 checked 套件 | 必选 trap、checked UB、shadow、帧与对象边界 |
| 平台与调试 | S9/S10、`t2.*`、`toolchain.debug_elf` | 裸机启动、设备、flat、DWARF/linemap/GDB |
| 发布 | `release.s10_audit`、`release.layout` | 版本、资源布局、私有 core、发布工作流与签名证据 |

新增入口名称为计划目标；实现时必须在 `tests/CMakeLists.txt` 注册并显式更新标签 predicate。
目标标签如下：

| 入口 | 必需标签 | 禁止标签 |
| --- | --- | --- |
| `runtime.unit` | `unit`、`fast` | `aot`、`slow` |
| `toolchain.size_baseline` | `toolchain`、`aot`、`slow` | `fast` |
| `toolchain.runtime_layout` | `toolchain`、`aot`、`slow` | `fast` |
| `conformance.s11_artifact` | `conformance`、`aot`、`slow` | `fast` |
| `determinism.s11` | `determinism`、`conformance`、`aot`、`slow` | `fast` |
| `adversarial.runtime_layout` | `toolchain`、`aot`、`slow` | `fast` |

现有 `tests/CMakeLists.txt` 只把 `conformance.s7`–`s10`、`determinism.s7`–`s10` 和少数
`toolchain.*` 归为 AOT；若不修改 predicate，上述新入口会被误标为 fast。注册后使用
`ctest --show-only=json-v1` 验证标签，任何缺失或错误均视为实现失败。

### 7.2 固定工作负载与期望

| 用例 | 程序内容 | 必须存在 | 必须不存在 |
| --- | --- | --- | --- |
| `min-trap` | 顶层直接 `trap` | core/trap、`tc_main`、`_start` | format、input、softfloat64、输入 arena |
| `min-int` | 整数算术、`cast/trunc/bitcast/compare` 与正常退出 | scalar、core、`tc_main` | format、input、float32、softfloat64、输入 arena |
| `io-write-int` | `write/writeln` 整数 | io-write-int、format 的整数路径 | input、输入状态、输入 arena、float32、softfloat64、浮点格式化 section |
| `io-read-int` | `read` 整数、整数运算后正常退出 | io-read-int、input、scalar、`rt_alloc_int` | format、float32、softfloat64、num、frontend_arena、`rt_alloc_float` |
| `io-read-float32` | `read float32` 后正常退出 | io-read-float、input、num、frontend_arena、两种 arena | format、softfloat64 算术 |
| `io-read-float64` | `read float64` 后正常退出 | io-read-float、input、num、frontend_arena、两种 arena | format、softfloat64 算术 |
| `io-write-float32` | `writeln float32` | io-write-float、format 的 float32 路径 | input、arena、softfloat64 算术 |
| `io-write-float64` | `writeln float64` | io-write-float、format 的 float64 路径 | input、arena、softfloat64 算术 |
| `float32` | binary32 算术、比较、转换 | float32、scalar 或必要 memory | softfloat64、format、input |
| `float64` | binary64 算术、比较、转换 | float64、softfloat64 | format、input |
| `struct` | struct make/copy/字段访问 | memory、必要 scalar | format、input、float32、softfloat64 |
| `call-heavy` | 多层直接调用与返回 | core、memory、scalar、完整调用图 | format、input、float32、softfloat64 |
| `funcaddr` | 顶层 `var` 保存 `funcaddr`/`call_indirect` 目标 | 目标函数 section 与符号 | 无直接调用的无关函数 |
| `unused` | 已定义但未引用的函数/描述符 | `_start`、`tc_main` | 未引用函数和未引用描述符 |
| `checked` | 对象边界、未初始化、帧/栈边界 | memory、checked shadow、frame table | 与 release 无关的额外 I/O/浮点模块 |

所有执行型用例同时断言 stdout、首个 trap、退出状态和正常 TC-EXIT 记录；结构断言不能取代
语义断言。

### 7.2.1 固定 fixture 与 traceability

fixture 根目录为 `tests/fixtures/runtime_size/`，每个用例一个子目录；`root.tc`、可选
`lib.tc`、`stdin.bin`、`stdout.bin`、`trap`、`exit` 组成严格侧车。case id 与目录名一一对应，
并在 `tests/traceability/` 中登记覆盖入口。以下源码用于固定测试语义，不增加语言规范。

| case id | 目录 | 固定输入/期望 |
| --- | --- | --- |
| `TC-SIZE-S11-0001` | `min_trap/` | `root.tc` 为 `#program` 后接 `_ = trap`；stdout 空，trap `TC_RE_TRAP`，退出 1 |
| `TC-SIZE-S11-0002` | `min_int/` | 覆盖整数 `add/cast/trunc/bitcast/eq`；结果正确则正常退出，stdout 空 |
| `TC-SIZE-S11-0003` | `io_write_int/` | `_ = writeln int32, 42`；stdout 为 `42\n`，正常退出 |
| `TC-SIZE-S11-0004` | `io_read_int/` | stdin 为 `41\n`；读取后计算 42 并自检，stdout 空，正常退出 |
| `TC-SIZE-S11-0005` | `float32/` | `1.5f + 2.25f == 3.75f`，并验证 `int32 3 -> float32 3.0f`；stdout 空，正常退出 |
| `TC-SIZE-S11-0006` | `float64/` | `1.5 + 2.25 == 3.75` 自检；stdout 空，正常退出 |
| `TC-SIZE-S11-0007` | `struct/` | struct make/copy/字段运算后自检；stdout 空，正常退出 |
| `TC-SIZE-S11-0008` | `call_heavy/` | 三层直接调用返回 11 并自检；stdout 空，正常退出 |
| `TC-SIZE-S11-0009` | `funcaddr/` | 顶层 `var` 保存 `funcaddr`，间接调用返回 42 并自检；stdout 空，正常退出 |
| `TC-SIZE-S11-0010` | `unused/` | 仅调用 used 函数；unused 函数与其描述符必须被 GC |
| `TC-SIZE-S11-0011` | `checked/` | checked 构建读取条件未初始化帧对象，trap `TC_RE_ADDR_UNAVAILABLE`，退出 1 |
| `TC-SIZE-S11-0012` | `io_read_float32/` | stdin 为 `1.5\n`；读取后自检，stdout 空，正常退出 |
| `TC-SIZE-S11-0013` | `io_read_float64/` | stdin 为 `1.5\n`；读取后自检，stdout 空，正常退出 |
| `TC-SIZE-S11-0014` | `io_write_float32/` | `_ = writeln float32, 1.5f`；stdout 为 `1.5\n`，正常退出 |
| `TC-SIZE-S11-0015` | `io_write_float64/` | `_ = writeln float64, 1.5`；stdout 为 `1.5\n`，正常退出 |

完整 fixture 源码如下，后续变更必须同步 case id、侧车期望与 traceability。`checked/`
使用 `tc-vm --checked` 执行，其余 fixture 使用普通 `tc-vm`。

#### TC-SIZE-S11-0001 `min_trap/`

```tc
/// min_trap/root.tc
#program
_ = trap
```

#### TC-SIZE-S11-0002 `min_int/`

```tc
/// min_int/root.tc
#program
var a: int32 = copy int32, 7
var b: int64 = cast int64, a
var c: int32 = trunc int32, b
var d: uint32 = bitcast uint32, c
var ok: bool = eq int32, c, 7
_ = br_if ok, done
_ = trap
label done:
```

#### TC-SIZE-S11-0003 `io_write_int/`

```tc
/// io_write_int/root.tc
#program
_ = writeln int32, 42
```

#### TC-SIZE-S11-0004 `io_read_int/`

```tc
/// io_read_int/root.tc
#program
var x: int32 = read int32
var y: int32 = add int32, x, 1
var ok: bool = eq int32, y, 42
_ = br_if ok, done
_ = trap
label done:
```

#### TC-SIZE-S11-0005 `float32/`

```tc
/// float32/root.tc
#program
var a: float32 = add float32, 1.5f, 2.25f
var n: int32 = copy int32, 3
var b: float32 = cast float32, n
var ok1: bool = eq float32, a, 3.75f
var ok2: bool = eq float32, b, 3.0f
var ok: bool = and bool, ok1, ok2
_ = br_if ok, done
_ = trap
label done:
```

#### TC-SIZE-S11-0006 `float64/`

```tc
/// float64/root.tc
#program
var a: float64 = add float64, 1.5, 2.25
var n: int32 = copy int32, 3
var b: float64 = cast float64, n
var ok1: bool = eq float64, a, 3.75
var ok2: bool = eq float64, b, 3.0
var ok: bool = and bool, ok1, ok2
_ = br_if ok, done
_ = trap
label done:
```

#### TC-SIZE-S11-0007 `struct/`

```tc
/// struct/root.tc
#program
struct S then
var a: int32
var b: int32
end
var s: S = make S, 3, 4
var t: S = copy S, s
t.a = add int32, t.a, 10
var ok1: bool = eq int32, s.a, 3
var ok2: bool = eq int32, t.a, 13
var ok3: bool = eq int32, t.b, 4
var ok12: bool = and bool, ok1, ok2
var ok: bool = and bool, ok12, ok3
_ = br_if ok, done
_ = trap
label done:
```

#### TC-SIZE-S11-0008 `call_heavy/`

```tc
/// call_heavy/root.tc
#program
import lib
var r: int32 = call lib.outer, 5
var ok: bool = eq int32, r, 11
_ = br_if ok, done
_ = trap
label done:
```

```tc
/// call_heavy/lib.tc
#lib
public func inner(x: int32) int32 then
var r: int32 = mul int32, x, 2
_ = return r
end
public func middle(x: int32) int32 then
var r: int32 = call Self.inner, x
var s: int32 = add int32, r, 1
_ = return s
end
public func outer(x: int32) int32 then
var r: int32 = call Self.middle, x
_ = return r
end
```

#### TC-SIZE-S11-0009 `funcaddr/`

```tc
/// funcaddr/root.tc
#program
import lib
var fp: fnptr<int32, int32> = funcaddr lib.add1
unsafe then
var r: int32 = call_indirect fp, 41
var ok: bool = eq int32, r, 42
_ = br_if ok, done
_ = trap
label done:
end
```

```tc
/// funcaddr/lib.tc
#lib
public func add1(x: int32) int32 then
var r: int32 = add int32, x, 1
_ = return r
end
```

#### TC-SIZE-S11-0010 `unused/`

```tc
/// unused/root.tc
#program
import lib
var r: int32 = call lib.used, 5
var ok: bool = eq int32, r, 6
_ = br_if ok, done
_ = trap
label done:
```

```tc
/// unused/lib.tc
#lib
public func used(x: int32) int32 then
var r: int32 = add int32, x, 1
_ = return r
end
public func unused(x: int32) int32 then
var r: int32 = mul int32, x, 2
_ = return r
end
```

#### TC-SIZE-S11-0011 `checked/`

```tc
/// checked/root.tc
#program
var flag: bool = lt int32, 0, 1
_ = br_if flag, Ldecl
var x: int32 = copy int32, 0
label Ldecl:
var p: ptr<int32> = addr int32, x
unsafe then
var v: int32 = load int32, p
_ = writeln int32, v
end
```

#### TC-SIZE-S11-0012 `io_read_float32/`

```tc
/// io_read_float32/root.tc
#program
var x: float32 = read float32
var ok: bool = eq float32, x, 1.5f
_ = br_if ok, done
_ = trap
label done:
```

#### TC-SIZE-S11-0013 `io_read_float64/`

```tc
/// io_read_float64/root.tc
#program
var x: float64 = read float64
var ok: bool = eq float64, x, 1.5
_ = br_if ok, done
_ = trap
label done:
```

#### TC-SIZE-S11-0014 `io_write_float32/`

```tc
/// io_write_float32/root.tc
#program
_ = writeln float32, 1.5f
```

#### TC-SIZE-S11-0015 `io_write_float64/`

```tc
/// io_write_float64/root.tc
#program
_ = writeln float64, 1.5
```

### 7.3 四 profile 验证矩阵

| 验证项 | AArch64 Linux user | AArch64 baremetal | ARM32 baremetal | RISC-V32 baremetal |
| --- | --- | --- | --- | --- |
| ELF/flat 构建与结构解析 | 必做 | 必做 | 必做 | 必做 |
| 4 KiB `PT_LOAD` 对齐 | 必做 | 必做 | 必做 | 必做 |
| GC 与根集合 | 必做 | 必做 | 必做 | 必做 |
| 运行时归档闭包 | 必做 | 必做 | 必做 | 必做 |
| `D+1` 帧表 | 513 | 257 | 33 | 65 |
| `rt_alloc_int` | 64 KiB | 64 KiB | 64 KiB | 64 KiB |
| `rt_alloc_float` | 384 KiB | 384 KiB | 384 KiB | 384 KiB |
| B1→最终 ELF/BSS 门槛 | 必做 | 必做 | 必做 | 必做 |
| release/checked 执行 | 必做 | 必做 | 必做 | 必做 |
| VM↔AOT 差分 | 同 profile | 同 profile | 同 profile | 同 profile |
| ABI 回归 | AAPCS64 | AAPCS64 | AAPCS32/ILP32 | RISC-V ILP32 |
| 确定性 | 必做 | 必做 | 必做 | 必做 |
| 调试/linemap | 必做 | 必做 | 必做 | 必做 |
| 发布资源重定位 | 必做 | 必做 | 必做 | 必做 |

W32/W64 VM 静态矩阵继续运行；32 位与 64 位结果分档案保存，不跨 W 比较产物大小或布局。

### 7.4 结构性质测细则

1. **ELF 解析**：独立读取 ELF32/ELF64 header、section header、program header 和符号表；
   不依赖 `tc-aot` 自报大小。
2. **页对齐**：每个 `PT_LOAD` 的 `p_align` 为 4096；文件偏移与虚拟地址满足
   `p_offset % p_align == p_vaddr % p_align`。
3. **section 大小**：记录 `.text`、`.rodata`、`.data`、`.bss` 的最终大小；BSS 不增加文件
   字节，但必须单独报告。
4. **flat**：逻辑字节由最终链接镜像计算；磁盘占用使用文件系统 `st_blocks`，二者分别记录，
   并同时记录文件系统类型与 block size。磁盘占用只要求同一文件系统内可重复，不作为跨宿主
   的字节门禁。
5. **归档闭包**：从 TC 对象未定义符号出发，沿运行时归档成员的导出符号求传递闭包；最终映射
   不得包含被禁止模块。依赖图必须包含 `wide`、`num`、`frontend_arena`、`rt_alloc_int`、
   `rt_alloc_float`、`sem_common`、`type`、`start`、`platform` 等支持成员，并验证 profile
   对象共享矩阵。
6. **GC 根**：最终镜像必须包含 `_start`、`tc_main`、ARM32 `.vectors`、调用图和由活跃
   代码重定位保留的 `funcaddr` 目标；未引用函数/描述符必须消失。静态 fnptr 初始化器不是
   合法根来源。
7. **ICF**：相同函数体的两个入口地址不同，`--icf=none` 不得回退。
8. **BSS 配置**：帧表符号大小与 `D+1` 一致；`rt_alloc_int` 符号大小恰为 65536，
   `rt_alloc_float` 符号大小恰为 393216；Token 容量不超过 16385；arena/input state 只出现
   在对应 read 工作负载，`format.c` 栈缓冲不得新增 BSS。
9. **模块边界与 helper/API**：禁止单一活跃 dispatch 同时引用 integer/float32/softfloat64
   实现；整数 cast、float32 算术/比较、整数 read/write 的禁止依赖必须由最终链接映射证明。
   依赖图不得有环，且符合 profile 对象共享矩阵。
10. **allocator 注入**：整数/浮点 read 的最终镜像不得有未解析或活跃的 `tc_allocator_libc`
    引用；`tc_rt_allocator_int` 与 `tc_rt_allocator_float` 分别只拉入对应 arena，私有
    `_with_allocator` API 不得回退到全局默认 allocator。
11. **汇编 section**：`_start`、`tc_main`、AEABI 包装和 semihosting 助手必须位于各自命名
    section；仅引用一个 AEABI 包装时，其他包装及其依赖不得进入最终映射。
12. **fixture 与 traceability**：每个结构用例必须绑定第 7.2.1 节 case id、固定源码和期望；
    不允许用临时生成但未登记的源文件作为门禁证据。
13. **体积门槛**：读取同 profile 的 B1 与最终 JSON，断言 `min-int`、`struct`、`call-heavy`
    的 ELF 字节不大于 B1；`min-int` 与 `io-read-int` 的 `.bss` 不大于 B1，且每个 profile 至少
    一个用例相对 B1 严格下降。checked 与 release 分别比较。
14. **失败关闭**：结构解析失败、工具缺失、符号歧义、map 文件缺失、基线缺失或产物未生成均视为
    失败，不得 SKIP。

### 7.5 既有回归重点

- **语义**：S6/S8 全部 opcode、严格/回绕整数、浮点异常优先级、cast/trunc/bitcast、指针状态、
  memmove、设备策略与 I/O 提交语义。
- **前端与 CT**：拆分 `semantics.c` 后，CT 与 VM 必须继续共享同一语义实现；静态用例期望不变。
- **私有 helper/API 与 profile 共享**：整数 cast、float32 算术/比较、整数 read/write 不得
  拉入 softfloat64、`num.o` 或浮点格式化 section；三个后端按静态类型选择 helper，归档成员
  符合 profile 对象共享矩阵。
- **双 arena 与汇编 section**：整数/浮点 read 分别只拉入必要 allocator；`start.S`、
  `aeabi_glue.S`、`semi.S` 的逐函数 section 和 GC 行为由最终映射验证。
- **宿主运行时与 sanitizer**：`runtime.unit` 使用平台 stub 覆盖运行时包装与 arena 边界，并在
  普通构建和 ASan/UBSan 构建下运行。自定义 freestanding 目标运行时不在 ASan 编译命令内，
  其覆盖由 QEMU 差分、平台套件和结构性质测承担。
- **ABI**：AAPCS64、AAPCS32/ILP32、RISC-V ILP32 双向互操作与生成式 ABI fuzz。
- **平台**：复位入口、BSS 清零、向量表、静态区、设备窗口、栈边界和 flat 执行。
- **调试**：`.loc`、源注释、DWARF、linemap、GDB 断点/单步与合成 IR 地址。
- **确定性**：重复构建、哈希种子、顺序扰动、跨根路径和 release/checked 分离。
- **发布**：三入口、私有 `tc_core`、资源相对布局、无动态依赖/未定义符号、签名 G11 证据。

## 8. 里程碑与依赖

| 里程碑 | 工作包 | 退出条件 |
| --- | --- | --- |
| M0 | WP0 | 验证本文件已冻结的范围、完整 fixture/case id、精确私有 helper/API、profile 对象共享矩阵、64 KiB/384 KiB arena、标签与命令；四 profile B0 可复现 |
| M1 | WP1 | 4 KiB 对齐生效后先保存 B1，再启用 GC；根集合、符号口径和 ICF 结构测试通过 |
| M2 | WP2 + WP3 | 类型专用 helper、运行时模块拆分、对象共享规则和 C/汇编 section 生效，归档闭包符合模块图 |
| M3 | WP4 | `D+1`、`rt_alloc_int`/`rt_alloc_float` 与输入缓冲按 profile 配置，全路径峰值和栈预算测试通过 |
| M4 | WP5 | 四 profile 差分、checked、确定性、调试、ABI、宿主 runtime/sanitizer 与负向变异通过 |
| M5 | WP6 | B1→最终体积门槛、版本、文档、计数、发布审计与 G12 记录完成 |

推荐顺序：M0 → M1 → M2 → M3 → M4 → M5。模块边界、私有 API 与 arena 容量已由本文件
冻结；M0 后 WP1 的链接脚本/驱动改动与 WP2/WP3 的模块/section 实现可按冻结边界并行
推进，但每个工作包仍需独立通过聚焦测试后再集成。

## 9. 验收命令与证据

以下命令在实现完成后执行；新增 CTest 名称以第 7 节为准。

### 9.1 聚焦验证

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build

ctest --test-dir .tmp/build --output-on-failure \
  -R '^(runtime\.unit|toolchain\.size_baseline|toolchain\.runtime_layout|conformance\.s11_artifact|determinism\.s11|adversarial\.runtime_layout)$'

ctest --test-dir .tmp/build --output-on-failure \
  -R '^(conformance\.s(7|8|9|10)_|determinism\.s(7|8|9|10)|release\.(t6_repro|s10_audit|layout))'

ctest --test-dir .tmp/build --show-only=json-v1

cmake -S . -B .tmp/build-asan -DCMAKE_C_COMPILER=clang \
  -DCMAKE_C_FLAGS="-fsanitize=address,undefined -fno-sanitize-recover=undefined -g" \
  -DCMAKE_EXE_LINKER_FLAGS="-fsanitize=address,undefined"
cmake --build .tmp/build-asan
ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 \
  ctest --test-dir .tmp/build-asan --output-on-failure -R '^runtime\.unit$'
```

### 9.2 完整门禁

```sh
ctest --test-dir .tmp/build --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
python3 tests/tools/s10_release_audit.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

上述本地发布审计不包含签名证据，不能替代 CI/发布门禁。发布验证必须执行：

```sh
python3 tests/tools/s10_release_audit.py --check \
  --require-g11-evidence="$SIGNED_G11_EVIDENCE" \
  --g11-repo="$GITHUB_REPOSITORY"
```

此外必须执行 `AGENTS.md`“收尾工作”第 6 步列出的全部静态用例表、fuzz、golden、traceability
与文档检查；聚焦命令不能替代完整清单。

### 9.3 G12 证据清单

- 四 profile × release/checked 的 B0、B1、最终体积与依赖基线 JSON，以及 B1→最终 ELF/BSS
  门槛表。
- 固定 fixture 清单、case id、stdin/stdout/trap/exit 期望与 traceability 登记结果。
- 4 KiB `PT_LOAD`、GC 根、未引用符号回收、ICF、`D+1`、`rt_alloc_int`/`rt_alloc_float`、
  私有 helper/API 矩阵与 profile 对象共享矩阵的结构报告。
- C/汇编逐函数 section 报告、运行时归档成员依赖图与关键用例的实际 link map 摘要。
- allocator 注入报告，证明目标活跃 section 无 `tc_allocator_libc`，两个 allocator 只拉入
  对应 arena；空 allocator 在宿主返回 `-1`/映射 71，在目标记录 `TC-INTERNAL` 并以 71
  退出，不产生语言 trap。
- `ctest --show-only=json-v1` 标签报告，证明新入口为 `aot`/`slow`，`runtime.unit` 为
  `unit`/`fast`。
- 宿主 `runtime.unit` 普通构建与 ASan/UBSan 结果。
- 四 profile 差分、checked、确定性、ABI、平台与调试 CTest 结果。
- 负向变异全部被杀死的结果。
- `release.s10_audit`、`release.layout`、`docs.cleanup` 与签名 G11 证据验证结果。
- G12 一页记录：`docs/gates/TC-G12门禁报告-0.0.48.md`。

## 10. 风险与控制

| 风险 | 控制措施 |
| --- | --- |
| 拆文件后仍被单一归档对象拉入全部功能 | 以归档依赖图和实际 link map 验收，禁止聚合分发对象 |
| 单一浮点/cast dispatch 拉入 softfloat64 | 冻结类型专用私有 helper/API 矩阵，并以整数 cast、float32 比较/算术闭包测试锁定 |
| `--gc-sections` 误删 `funcaddr`、向量表或描述符 | 精确 `KEEP` 根、专门保留/回收入口、四 profile 结构测试 |
| 4 KiB 对齐使 flat 逻辑字节增大 | 分别报告逻辑与磁盘占用；不为缩小 flat 改变内存映射；以 B1 为最终比较基线 |
| AArch64 两 profile 的 `D` 不同导致帧表错误 | profile 专属配置对象/编译变体，静态断言 513/257 |
| arena 缩减破坏 16 KiB Token 或 restart | `rt_alloc_int` 64 KiB，`rt_alloc_float` 固定 384 KiB；覆盖长 Token、短读、EOF、replay |
| 全局默认 allocator 重新耦合双 arena | 私有 `_with_allocator` API 强制非空注入；目标活跃 section 禁止引用 `tc_allocator_libc` |
| `num.c` 平方级 arena 增长 | `big_reserve` 几何增长/缓冲复用，并记录四 profile 全路径峰值 |
| 手工汇编共享 `.text` 导致 GC 失效 | `start.S`、`aeabi_glue.S`、`semi.S` 逐函数 section，并用最终映射验收 |
| 十进制栈缓冲被迁入 BSS | 明确 `format.c` 局部缓冲留在栈上，并增加栈预算测试 |
| 新 CTest 被误标 fast | 显式更新 `tests/CMakeLists.txt` predicate，并用 JSON 标签报告验收 |
| section 拆分破坏调试、统计或确定性 | 三后端统一命名，运行 linemap/DWARF/GDB/stats/确定性套件 |
| 语义核拆分造成 CT/VM/AOT 分叉 | 保持共享 API 与单一实现，运行全部语义单元和差分 |
| sanitizer 未覆盖自定义目标运行时 | 增加宿主 `runtime.unit` stub 测试，并明确 QEMU/结构测试的覆盖边界 |
| 宿主 LLVM/QEMU/文件系统差异 | 报告工具版本与文件系统/block size，缺失即失败；磁盘占用只做同文件系统比较 |
| 版本和计数审计仍硬编码 0.0.47/108/54 | WP6 同步版本、CTest、fast、收尾计数与发布审计 |
| 发布工作流被意外削弱 | 保留 G11 签名证据、action SHA 固定和既有对抗测试 |

## 11. 完成定义

0.0.48 完成必须同时满足：

- [ ] M0–M5 全部退出条件满足。
- [ ] 语言 `0.0.46`、契约 `1`、51 opcode、80 诊断码与公开 ABI 未变。
- [ ] 类型专用私有 helper/API 矩阵和 profile 对象共享矩阵已冻结；整数 cast、float32 算术/
      比较、整数 read/write 的禁止依赖由最终链接映射证明。
- [ ] 四 profile 的 4 KiB 对齐、GC、C/汇编 section、模块闭包、`D+1`、双 arena 与 Token
      容量结构测试通过；双 allocator 显式注入，目标活跃 section 无 `tc_allocator_libc`，
      空 allocator 的内部违例映射已验证。
- [ ] 最小非 I/O、非浮点程序不含 format/input/softfloat64；`format.c` 栈缓冲未新增 BSS。
- [ ] B1→最终 ELF/BSS 门槛满足，B0/B1/最终报告完整。
- [ ] 固定 fixture、case id、traceability 与 CTest 标签报告完整。
- [ ] 宿主 `runtime.unit` 普通构建与 ASan/UBSan 通过。
- [ ] 四 profile 差分、checked、确定性、ABI、平台、调试与发布审计通过。
- [ ] 负向变异全部被杀死，无 SKIP、无未实现项冒充完成。
- [ ] 版本、文档、测试计数、CHANGELOG、门禁索引与 G12 记录同步。
- [ ] `git status` 仅包含本版本相关文件，`build/`、`.tmp/` 与生成物未入库。
- [ ] G12 关闭后才开始 0.0.49。
