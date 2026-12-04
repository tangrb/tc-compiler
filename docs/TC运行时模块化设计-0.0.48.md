# TC 运行时模块化设计 0.0.48

本文按三层组织：§1–§8 规定 0.0.48 的实现契约与内部边界；§9 只列验证映射；§10–§11
记录实现约束、风险与后续移交。开发阶段、测试体系和 G12 验收流程见
[TC 开发计划 0.0.48](TC开发计划-0.0.48.md)。本文不改变语言标准、公开 ABI 或平台区映射。

## 0. 依据与范围

- 文档状态：已冻结；M0 基线工具与 arena 原型、M1 的 4 KiB/GC/根集合与 B1、M2 的运行时模块/类型专用 helper/逐函数 section、M3 的 `D+1`/双 arena/输入与十进制缓冲已通过；M4–M5 本地收尾完成，真实分配器统一 16 字节 header/payload 对齐并增加直接与四 profile 回归；G12 已随 [v0.0.48 Release](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) 关闭，当前状态见 [G12 记录](gates/TC-G12门禁报告-0.0.48.md)。测试基建并行与增量构建不属于运行时模块契约。
- 语言语义以 [TC 语言及编译器标准 0.0.46](TC语言及编译器标准-0.0.46.md) 为唯一权威；
  51 个 opcode、80 个诊断码、零 pass 基线、公开 ABI 与平台档案保持冻结。
- 本文规定 0.0.48 的裸机瘦身与运行时模块化实现：模块边界、profile 对象共享、section
  粒度、链接期回收、BSS/arena 配置和私有 runtime helper/API。
- 适用 profile 为 `aarch64-linux-user`、`aarch64-baremetal`、`arm32-baremetal` 与
  `riscv32-baremetal`。W32/W64 VM 静态与运行时回归继续保留。
- 运行时内部符号、归档成员和 section 名称属于私有实现契约，不构成公共 C ABI。

## 1. 目标与约束

0.0.48 解决“最小程序也拉入整个运行时”的问题，为后续标准库与 RTOS 控制 ELF/flat 体积和
BSS 占用。实现必须满足以下约束：

1. **语义不变**：不改变语法、类型、const_expr、诊断、opcode、公开 ABI、平台区基址、栈、
   设备策略或程序可观察行为。
2. **依赖最小**：最小非 I/O、非浮点程序不得因运行时依赖闭包链接 format、input、
   softfloat64 或输入 arena；整数 cast/compare 与 float32 算术/比较不得拉入 softfloat64。
3. **链接确定**：四种 profile 的 ELF `PT_LOAD` 对齐为 4 KiB；未引用 section 由链接期回收；
   `--icf=none` 保持。
4. **根集合明确**：`_start`、ARM32 向量表、`tc_main`、调用图、`funcaddr` 重定位目标、单元
   描述符和 trap 记录按引用保留。
5. **profile 正确**：帧表容量为 `D+1`；AArch64 两 profile 不共享错误帧表；arena 容量和
   输入状态按实际路径配置。
6. **私有接口封闭**：生成代码与运行时之间的私有 helper 可以按类型拆分，但调用约定、参数
   布局、trap 位置和退出语义必须与生成代码一致。
7. **失败关闭**：结构解析、符号解析、链接、资源或容量验证失败不得发布错误产物；私有内部
   违例不得伪装成语言诊断。

## 2. 非目标

- 不引入 SSA、regalloc、内联、完整优化器或任何 IR pass。
- 不删除或弃用核心 I/O opcode；I/O 标准库迁移属于 0.0.52。
- 不引入动态内存标准库、GC、引用计数、finalizer 或自动回收。
- 不改变平台内存映射、区基址、栈位置、设备策略、code base 或复位入口语义。
- 不启用 ICF，不为缩小 flat 任意打包 section 或改变复位时 BSS 清零顺序。
- 不把 ARM32 `float64` 硬件化，不提前实现 0.0.49 的浮点快速路径。
- 不在 0.0.48 拆分 `num32`/`num64`；float32 read 可以包含宽度参数化的十进制转换代码，
  但不得因此拉入 softfloat64 算术。
- 不新增公共 C 宿主库、嵌入 API、FFI 或内联汇编。

## 3. 版本与兼容性模型

| 项目 | 0.0.48 取值 | 说明 |
| --- | --- | --- |
| 工具链版本 | `0.0.48` | 本版本交付 |
| 语言版本 | `0.0.46` | 不变 |
| 契约版本 | `1` | 不变 |
| 公开 ABI | 不变 | AAPCS64、AAPCS32/ILP32、RISC-V ILP32 不变 |
| 私有 helper ABI | 按 §7 冻结 | 允许类型专用符号，不构成公共 ABI |
| 宿主 CLI 退出码 | 不变 | `OK→0`、`USAGE→2`、IO/UNAVAILABLE/OOM→70、INTERNAL→71 |
| 目标正常/trap 退出策略 | 不变 | 正常 0、语言 trap 1，以各平台既有观测方式为准 |
| 目标内部违例 | 私有 71 通道 | 记录 `TC-INTERNAL`，调用 platform exit 71；不产生 `TC_RE_*` |

派生 `_start` 数值地址和 AArch64 派生静态符号允许在冻结窗口内移动；固定锚点、reset 语义、
区基址与重叠 ASSERT 不变。所有地址变化进入 B0/B1/最终基线报告。

## 4. 里程碑与实现边界

| 里程碑 | 交付物 | 依赖 | 验收 |
| --- | --- | --- | --- |
| M0 | B0 基线、固定 fixture、384 KiB arena 原型测量 | — | 四 profile B0 可复现；原型峰值不超过冻结容量 |
| M1 | 4 KiB 对齐、`--gc-sections`、根集合、B1 基线 | M0 | 归档成员级 GC 与根集合通过；保存 B1 |
| M2 | 模块拆分、类型专用 helper、C/汇编 section 粒度 | M1 | 函数/描述符级 GC、模块闭包与 helper 隔离通过 |
| M3 | `D+1` 帧表、双 arena、输入/十进制缓冲 | M2 | BSS 符号、全路径峰值、混合读取与栈预算通过 |
| M4 | 四 profile 差分、checked、确定性、调试、ABI、对抗 | M3 | 全部既有与新增套件通过，无 SKIP |
| M5 | 版本、文档、计数、发布审计与 G12 | M4 | B1→最终体积门槛与发布门禁通过 |

M1 只承诺归档成员级回收；函数/描述符级回收必须等待 M2 的逐函数/逐单元 section 落地后
验收。M0 的 arena 原型只在 `.tmp/` 中构建，不修改产品运行时源码；若四 profile 任一原型
峰值超过 384 KiB，必须停止并修订本设计，不得进入 M1。

## 5. 模块与依赖契约

### 5.1 模块边界

| 模块 | 职责 | 主要依赖 | 禁止依赖/说明 |
| --- | --- | --- | --- |
| `start` | 复位入口、BSS 清零、调用 `tc_main` 与正常退出 | core、生成代码 | 按架构编译；AArch64 两 profile 共享 |
| `platform` | stdout/stdin/record/exit 的平台实现 | 必要的 `rt_image` 或平台汇编 | 按 profile 分离，不放入通用 io |
| `core` | trap/exit、调用深度、平台 seam 调用 | platform | 不依赖 format/input/float |
| `memory` | 帧表、区域/对象检查、load/store/memmove/指针助手、内存复制 | core | 按 profile 编译变体，容量含 `D+1` |
| `config` | `D`、帧表容量、arena 容量等私有配置常量 | 无 | 唯一事实源为 `runtime/rt_config.h`；宿主 profile 与目标编译共用，backend 不得反向成为 runtime 的依赖 |
| `io-read-int` | 整数/bool Token 读取与输入状态访问 | input、`rt_alloc_int` | 不得依赖 num/frontend_arena/rt_alloc_float/format；对象不得出现 num 未定义符号 |
| `io-read-float` | float32/float64 Token 解析与读取 | input、num、frontend_arena、`rt_alloc_int`、`rt_alloc_float` | 不得依赖 format/softfloat64 算术；浮点解析与 num 调用必须位于独立对象 |
| `io-write-int` | 整数标量写 | format 的整数 API、platform | 不得依赖 input/arena/浮点格式化 |
| `io-write-float` | float32/float64 标量写 | format 的浮点 API、platform | 不得依赖 input/arena/softfloat64 算术 |
| `scalar` | 整数算术、整数 cast/trunc/bitcast | sem_common、wide、type | 不得依赖 float32/softfloat64 |
| `sem_common` | 类型宽度、掩码、符号扩展、`TcFpParts`、NaN/Inf 常量 | type | 只放共享事实，不放浮点算法 |
| `float32` | binary32 算术、比较、转换 | sem_common | 不得依赖 softfloat64 |
| `softfloat64` | 软件 binary64 算术、比较、转换 | sem_common、wide | 不得依赖 io/format/input |
| `format` | 确定性标量格式化，私有整数/float32/float64 API | sem_common、type | 不得依赖 input/backend runtime |
| `input` | 公共 Token 读取、整数/bool 解析、replay/restart 与 `TcInput` 状态 | sem_common、type、`rt_alloc_int` | 不得依赖 num/frontend_arena/rt_alloc_float/format；不得包含浮点 Token 解析或 num 调用 |
| `num` | 精确十进制到 binary32/64 转换 | frontend_arena、`rt_alloc_float` | 不得依赖 io/format |
| `frontend_arena` | 精确十进制转换使用的通用 arena 块 | `rt_alloc_float` | 与 `rt_alloc_*` 分开命名，禁止复用 `arena.o` |
| `rt_alloc_int` | 输入 Token/replay/十进制临时缓冲，64 KiB | 无 | 只供 `TcInput` 与其读取 helper 使用 |
| `rt_alloc_float` | num/frontend_arena 的私有 arena，384 KiB | 无 | 只供浮点十进制转换使用 |
| `wide` | 128 位整数助手 | 无 | 不依赖 io/format/input |
| `type` | 共享类型谓词与布局宽度 | 无 | 不依赖 io/format/input |

### 5.2 profile 对象共享矩阵

| 对象类别 | 编译粒度 | 共享关系 |
| --- | --- | --- |
| scalar、sem_common、float32、softfloat64、format、input、num、frontend_arena、wide、type、io-read-int、io-read-float、io-write-int、io-write-float | 按架构编译 | AArch64 两 profile 共享；ARM32 与 RISC-V32 各自独立，不跨 W/ISA 共享对象 |
| start | 按架构编译 | AArch64 两 profile 共享；ARM32/RISC-V32 独立 |
| platform | 按 profile 编译 | 四 profile 各自独立 |
| memory | 按 profile 编译变体 | 四 profile 各自独立；AArch64 两 profile 的 `D` 不同，禁止共享错误帧表 |
| config | 按 profile 参数化的私有头文件 | 不产生独立归档成员；由 memory 与宿主 profile 包含同一组 `D`/容量常量 |
| `rt_alloc_int` | 按架构编译 | 四 profile 容量均为 64 KiB；AArch64 两 profile 可共享 |
| `rt_alloc_float` | 按架构编译 | 四 profile 容量均为 384 KiB；AArch64 两 profile 可共享 |

四个现有运行时归档名保持不变；profile 变体作为不同成员放入对应归档，不新增公开资源名。
`runtime_memory.c` 采用按 profile 编译变体，而不是把帧表数组放进共享 common 对象。

### 5.3 依赖与 lowering 规则

- 依赖方向必须无环：`start→core→platform`；`io→platform`；
  `io-read-int→input→rt_alloc_int`；`io-read-float→input/num→frontend_arena→rt_alloc_float`；
  `scalar/float32/softfloat64→sem_common`；任何模块不得反向依赖 start。
- 公共 `input` 对象只承担 Token、整数/bool 解析与 `TcInput` 状态，不得引用 num。
  `tc_input_read_int` 与公共 Token/整数解析必须位于无 num 未定义符号的对象；
  `tc_input_read_float32`/`tc_input_read_float64` 与浮点 Token 解析位于独立 `io-read-float`
  对象，只有该对象可以引用 num/frontend_arena/rt_alloc_float。
- §7 的 helper 矩阵规定**需要运行时辅助时的私有入口**，不要求把所有整数运算强制调用到
  运行时。现有后端对简单整数算术、比较、cast/trunc/bitcast 的直接 lowering 继续保留。
- 因此结构测试不得强制 `min-int`、`io-read-int`、`call-heavy` 包含 `scalar`；只断言它们
  不拉入 format/input/float32/softfloat64 等禁止模块。`scalar` 由 `runtime.unit` 和确实需要
  运行时辅助的用例独立验证。
- platform 对象会因正常退出的 record/exit 始终被抽取；未使用的 stdout/read 函数及其数据
  必须依靠 `-ffunction-sections -fdata-sections` 与 `--gc-sections` 删除。闭包验收以最终
  link map 和符号为准，不能只检查归档成员是否被抽取。

## 6. 构建、section 与链接契约

### 6.1 编译与归档

- 将 `-ffunction-sections -fdata-sections` 加入 `TC_AARCH64_FLAGS`、`TC_ARM32_FLAGS`、
  `TC_RISCV32_FLAGS`；这些自定义编译命令不继承全局 `CMAKE_C_FLAGS`。
- 保留 AArch64 的 `aarch64-none-elf`、`-mstrict-align`，ARM32 的
  `thumbv7em-none-eabihf`/Cortex-M7/softfp/FPv5-D16，以及 RISC-V 的
  `rv32imafdc`/ILP32/`-mno-relax`/`-msmall-data-limit=0`/`-mstrict-align`。
- 保留所有现有 `-ffp-contract=off`、禁用向量化、禁用 stack protector 与严格 C11 设置。
- 新增私有头文件必须加入 `TC_RUNTIME_DEPENDENCIES`；对象名必须唯一，`frontend_arena` 不得
  与 `rt_alloc_*` 共用 `arena.o`。

### 6.2 TC 与汇编 section

- TC 顶层函数使用 `.text.tc_main`，普通函数使用 `.text.tc_function_<id>`；保持 `.type`、
  `.size`、`globl` 和地址唯一性。
- AArch64/ARM32 `start.S` 改为 `.text._start`，RISC-V 保持现有 `.text._start`。
- `aeabi_glue.S` 的每个 `__aeabi_*` 包装使用 `.text.__aeabi_*`；`semi.S` 使用
  `.text.tc_rv32_semihost_write0`。
- 单元对象描述符使用 `.rodata.tc_unit_<id>`；静态对象表、源字符串和 trap 记录按引用关系
  独立 section。
- frame table、input state、`rt_alloc_int`、`rt_alloc_float`、trap record 使用独立 `.bss.*`
  section；静态语言区域仍位于 `.data`，固定锚点不变。
- `format.c` 的 `TcDecBig`、digits、head 与输出缓冲继续作为栈上局部数据，不得静态化。
- 调试 `.loc`、源注释、DWARF 和 linemap 继续跟随对应函数/section；`.debug_*` 不得进入
  flat 或改变非 debug 产物字节。assembly 统计解析必须识别命名 section，`code_bytes` 仍只
  统计代码 section demand。

### 6.3 链接与根集合

- AOT 链接加入 `-z max-page-size=4096`，链接脚本输出 section/段边界使用
  `ALIGN(0x1000)`；保持固定锚点、reset 语义和重叠 ASSERT 不变。
- 在 `--icf=none` 之后加入 `--gc-sections`。M1 先验证归档成员级回收并保存 B1；M2 完成逐
  函数/逐单元 section 后，再验证函数与描述符级回收。
- 精确 `KEEP` 仅用于 `_start`、ARM32 `.vectors`、`tc_main`；普通 TC 函数不全部 `KEEP`。
- `funcaddr` 目标由活跃代码重定位保留；静态 fnptr 初始化器不是 0.0.48 的根来源。未来若需要
  静态回调表，应使用后端 root 元数据或独立 section 的 `KEEP`，不得放宽 const_expr。
- 保留实例特有 linker flags，特别是 RISC-V `--no-relax`；新增参数不得覆盖或删除既有目标
  参数。flat 继续使用 `--oformat=binary`，不改变 startup 的 BSS 清零顺序。

## 7. 私有 helper/API 契约

### 7.1 符号矩阵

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

### 7.2 C 契约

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

const TcAllocator *tc_rt_allocator_int(void);
const TcAllocator *tc_rt_allocator_float(void);
_Noreturn void tc_rt_internal_error(const char *message);
```

`_with_allocator` API 使用独立状态码，避免把内部违例与 OOM 混为 `-1`：

```c
typedef enum TcRtStatus {
    TC_RT_OK = 0,
    TC_RT_INVALID_ARGUMENT = -1,
    TC_RT_OOM = -2
} TcRtStatus;

TcRtStatus tc_input_init_with_allocator(TcInput *input, const TcIoSrc *src,
                                        const TcAllocator *alloc);
TcRtStatus tc_arena_init_with_allocator(TcArena *arena,
                                        const TcAllocator *alloc);
TcRtStatus tc_decimal_to_float_with_allocator(const char *digits,
                                              size_t ndigits, int exp10,
                                              int negative, unsigned bit_width,
                                              const TcAllocator *alloc,
                                              uint64_t *out_bits,
                                              TcFloatRange *out_range);
```

映射规则：

- `TC_RT_OK`：继续执行。
- `TC_RT_INVALID_ARGUMENT`：私有契约违例。目标 helper 调用 `tc_rt_internal_error`；宿主工具
  边界映射为 `TC_IMPL_INTERNAL`（71）。
- `TC_RT_OOM`：保持既有容量失败路径。宿主工具边界映射为 `TC_IMPL_OOM`（70）；目标 read
  路径保持既有 `TC_RE_IO`/OOM 可观察行为，不新增语言诊断。
- `tc_input_init_with_allocator` 在 Token 分配失败时返回 `TC_RT_OOM`，不得返回
  `TC_RT_INVALID_ARGUMENT`。
- `runtime/semantics.h`、`tc_input_read_scalar`、`tc_format_scalar` 等宿主通用 API 保持兼容；
  目标运行时新增私有 `tc_input_read_int`/`tc_input_read_float32`/`tc_input_read_float64` 与
  `tc_format_int`/`tc_format_float32`/`tc_format_float64`。其中 `tc_input_read_int` 与公共
  Token/整数解析位于 `input`/`io-read-int` 对象，`tc_input_read_float32`/
  `tc_input_read_float64` 与浮点 Token 解析位于独立 `io-read-float` 对象；后者才允许引用
  num/frontend_arena/rt_alloc_float。通用宿主 API 不得被目标 helper 直接调用。

### 7.3 内部错误通道

`tc_rt_internal_error` 写入固定 `TC-INTERNAL <message>\n` 记录，并调用
`tc_rt_platform_exit(71)`。该路径不产生 `TC_RE_*` 语言 trap。

- 对提供退出状态观测的平台，验收同时检查记录与状态 71。
- AArch64 baremetal 的 PSCI `SYSTEM_OFF` 不保证暴露进程状态，因此以 `TC-INTERNAL` 记录作为
  权威证据；不得为验证内部错误而改变正常/trap 退出策略。
- 宿主 `runtime.unit` 断言空 allocator 返回 `TC_RT_INVALID_ARGUMENT`，分配失败返回
  `TC_RT_OOM`；目标负向变异令 allocator 访问器返回空，验证 `TC-INTERNAL` 路径。

## 8. BSS、arena 与输入缓冲

### 8.1 帧表

帧表容量定义为 `TC_RT_MAX_FRAMES = D + 1`，覆盖顶层单元与 `D` 个抽象调用帧。
`runtime_memory.c` 按 profile 编译变体，使用私有 `runtime/rt_config.h` 作为唯一配置
事实源；宿主 `runtime/profile.c` 与目标编译引用同一组 `D`/容量常量，backend 仅包含该
runtime 层头文件，不形成 runtime 对 backend 的反向依赖。

| profile | `D` | 帧表容量 | `rt_alloc_int` | `rt_alloc_float` |
| --- | ---: | ---: | ---: | ---: |
| `aarch64-linux-user` | 512 | 513 | 64 KiB | 384 KiB |
| `aarch64-baremetal` | 256 | 257 | 64 KiB | 384 KiB |
| `arm32-baremetal` | 32 | 33 | 64 KiB | 384 KiB |
| `riscv32-baremetal` | 64 | 65 | 64 KiB | 384 KiB |

### 8.2 输入 arena

Token 增长改为有界增长，`TC_INPUT_TOKEN_CAP = 16385`（16 KiB 内容加 NUL），不得因倍增
分配到 32 KiB。replay 上界为 `16384 + 256 = 16640` 字节；浮点十进制临时缓冲上界为
16384 字节；分配器元数据保留 4096 字节。

`rt_alloc_int` 只服务 `TcInput` 的 Token、replay 和十进制临时缓冲，容量为：

```text
16385 + 16640 + 16384 + 4096 = 53505 字节
```

向上取整固定为 65536 字节，并设置静态断言 `TC_RT_INT_ARENA_SIZE >= 53505`。

### 8.3 浮点转换 arena

`rt_alloc_float` 只服务 `num/frontend_arena` 的精确十进制转换，不承载 Token/replay，固定为
393216 字节（384 KiB）。M0 在 `.tmp/` 原型中对四个 profile 分别测量 16 KiB 浮点 Token、
混合读取和 restart/replay 峰值，验证该容量覆盖 `frontend/arena.c` 块大小与 `num.c` 几何增长。
任一 profile 超限必须停止并修订本设计。

`num.c` 的 `big_reserve` 采用几何增长和可行的缓冲复用，消除当前按精确容量反复分配、旧块
全部留在 arena 导致的平方级内存增长。目标浮点 read 显式传入 `tc_rt_allocator_float()`。

### 8.4 输入状态与栈缓冲

输入状态只保留一个 `TcInput`，位于公共 `input` 对象的 `.bss.tc_rt_input_state`，通过
`tc_input_init_with_allocator` 显式绑定 `tc_rt_allocator_int()`；`num/frontend_arena` 通过
`tc_arena_init_with_allocator` 显式绑定 `tc_rt_allocator_float()`。`io-read-int` 与
`io-read-float` 共享同一输入状态，混合整数/浮点读取不得丢失已消费输入状态；非 read 程序
不得包含 input state 或两种 arena。

`format.c` 的十进制大整数、digits、head 和输出缓冲继续位于栈上；不得迁入 BSS。栈预算测试
必须确认这些局部缓冲与既有 `frame_total*(D+1) <= stack_size` 检查兼容。8192 字节 trap
record 继续由 core/trap 按引用保留，不并入任何 read arena。

## 9. 验证映射

| 设计契约 | 测试入口/证据 |
| --- | --- |
| 模块边界、profile 对象共享、helper 隔离 | `toolchain.runtime_layout`、`runtime.unit` |
| 4 KiB 对齐、GC 根、未引用 section、ICF | `toolchain.runtime_layout`、`conformance.s11_artifact` |
| C/汇编逐函数 section | `conformance.s11_artifact`、`determinism.s11` |
| `D+1`、双 arena、Token/replay、混合读取 | `toolchain.runtime_layout`、`runtime.unit`、四 profile 平台套件 |
| 内部错误状态码与平台可观测性 | `runtime.unit`、`adversarial.runtime_layout` |
| 体积门槛与依赖闭包 | `toolchain.size_baseline`、link map 摘要 |
| 语义、ABI、checked、确定性、调试 | S7/S8/S9/S10 既有套件与 `determinism.s11` |

fixture 源码与侧车位于 `tests/fixtures/runtime_size/`，case id 与期望由
[TC 开发计划 0.0.48](TC开发计划-0.0.48.md) 附录 A 维护；设计文档不重复 fixture 源码。

## 10. 实现约束与风险

- 严格 C11/POSIX 2008；仅使用既有允许的编译器扩展；私有 `tc_core` 边界不变。
- 拆分不得产生第二套算术、转换、格式化或输入实现；CT、VM、AOT 继续共享同一语义核。
- 归档成员抽取、函数 section GC 与最终 link map 必须同时检查，不能以单一对象或单一符号
  判断依赖闭包。
- `num.c` 几何增长、arena 容量和分配器状态码必须一起验证，避免 OOM 被误判为内部违例。
- AArch64 两 profile 的 `D` 不同，任何共享 common 对象都不得包含帧表容量。
- 手工汇编 section 改造不得破坏 Thumb/RSIC-V 指令属性、重定位或 semihosting 对齐要求。
- 内部错误 71 是私有实现通道，不得改变宿主 CLI 映射、语言 trap 集合或正常/trap 目标策略。

## 11. 0.0.49 移交

- 0.0.48 冻结的模块边界、私有 helper ABI、section 命名和双 arena 是 0.0.49 后端效率优化的
  稳定基础；0.0.49 不得重新引入单体运行时对象。
- 0.0.49 的 struct/frame/call/float 快速路径必须保留 0.0.48 的依赖闭包、GC 根和确定性约束。
- `num32`/`num64` 拆分、静态 fnptr 根元数据、packed/sparse flat 均不在 0.0.48 实现，后续
  版本须单独冻结。
