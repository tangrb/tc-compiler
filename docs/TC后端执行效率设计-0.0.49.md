# TC 后端执行效率设计 0.0.49

本文按三层组织：§1–§10 规定 0.0.49 的实现契约与内部边界；§11 只列验证映射；
§12–§13 记录实现约束、风险与后续移交。开发阶段、测试体系和 G13 验收流程见
[TC 开发计划 0.0.49](TC开发计划-0.0.49.md)。本文不改变语言标准、公开 ABI 或平台区映射。

## 0. 依据与范围

- 文档状态：冻结候选；经 0.0.49 计划评审后冻结，M0 尚未开始。
- 语言语义以 [TC 语言及编译器标准 0.0.46](TC语言及编译器标准-0.0.46.md) 为唯一权威；
  51 个 opcode、80 个诊断码、零 pass 基线、公开 ABI 与平台档案保持冻结。
- 本文规定 0.0.49 的字段访问、小结构体复制、栈帧/调用和浮点快速路径实现：共享事实、
  后端私有能力、帧分析、lowering、运行时回退、报告接口和验证要求。
- 适用 profile 为 `aarch64-linux-user`、`aarch64-baremetal`、`arm32-baremetal` 与
  `riscv32-baremetal`。W32/W64 VM 静态与运行时回归继续保留。
- 编译器内部事实、reason code、优化报告和新增私有诊断属于实现契约，不构成公共 C ABI。
- 0.0.48 的模块边界、私有 helper、section、GC 根和双 arena 是稳定基线；0.0.49 允许依赖闭包
  随 helper 消除而收缩，但不得改变 GC/根集合/链接规则或拉回已隔离的禁止模块。

### 0.1 规范分层与用语

本文使用以下分层，避免把推荐实现误当成唯一合法方案：

| 标记 | 含义 | 违背后果 |
| --- | --- | --- |
| `CONTRACT` | 语义、ABI、能力矩阵、退出码、报告接口、失败关闭与 G13 等必须满足的契约 | 阻塞对应里程碑或 G13 |
| `GUIDANCE` | 推荐模块划分、分析算法、lowering 序列、私有布局或工具方案 | 不单独构成失败；替代方案必须证明满足 `CONTRACT` |
| `OPEN` | 尚待 M0 冻结的范围、数值、schema 或测量方法 | 冻结前不得作为验收依据 |
| `EVIDENCE` | 测试、fixture、报告、 provenance 与复现要求 | 缺失阻塞对应门禁 |

除明确标为 `CONTRACT` 外，本文中的模块名、文件名、算法、私有符号和指令序列均为
`GUIDANCE`。既有私有 helper C ABI、公开 ABI、退出码、能力矩阵和最终报告 schema 属于
`CONTRACT`。M0 开放决策见 [TC 开发计划 0.0.49](TC开发计划-0.0.49.md) §1.5。

## 1. 目标与约束

0.0.49 解决“后端保守 lowering 导致字段访问、栈帧/调用和浮点算术开销偏高”的问题，为
自动化生成的可验证底层代码提供确定、可解释、可测试的高效执行路径。实现必须满足：

1. **语义不变**：不改变语法、类型、const_expr、诊断集合、opcode、公开 ABI、平台区基址、
   栈、设备策略、trap span 或程序可观察行为。标准 §10.5 列出的地址相关结果仍可按实现选择
   改变帧布局；同一对象内的指针比较与 `ptrdiff` 必须保持确定。
2. **布局不变**：`TcStructDef` 的字段 offset、struct size、紧凑布局、`@padding`、bool 归一化、
   端序和 checked `define_range` 保持冻结；`TcType` 不缓存 profile 相关布局。
3. **能力优先**：按 §5.2 的逐 profile、逐精度能力矩阵选择硬件路径；ARM32 `float64` 继续使用
   软件实现，不得因目标具备 D 寄存器而改变该版本范围。
4. **浮点精确**：保持 canonical NaN、strict trap、异常优先级、trap span 和 underflow 的
   `tininess-after-rounding` 规则；精确非规格数不触发 underflow；禁止 FMA、FTZ、DAZ。
5. **保守优化**：帧登记、callee-saved、frame/static base、outgoing 区和浮点快速路径必须由
   可证明事实驱动；任何不确定都回退既有保守实现。
6. **ABI 稳定**：AAPCS64、AAPCS32/ILP32 softfp、RISC-V ILP32 soft-float ABI 不变；
   ARM32 F32 只使用 caller-saved `s0-s15`/`d0-d7`，AArch64 M3 只使用 `v0-v7`。
7. **失败关闭**：事实冲突、布局不一致、非法 saved mask、未支持 lowering 或报告 schema
   错误必须产生稳定的内部诊断，不得静默生成错误代码。
8. **确定可测**：相同输入、profile、构建与优化级别必须产生相同汇编、优化报告和测试结论；
   release/checked 分开报告，`--debug` 不改变非 debug 代码字节。

## 2. 非目标

- 不引入 SSA、完整寄存器分配、指令调度、内联、跨函数优化、向量化或自动并行化。
- 不改变语言、opcode、80 个诊断码、公开 C/TC ABI、平台档案或运行时模块所有权/依赖方向；
  允许按 §7.2 扩展私有帧表数据契约。
- 不把 ARM32 `float64` 硬件化；不把 RISC-V32 F/D 自动并入 0.0.50。
- 不实现 RISC-V 未对齐同步异常处理器；0.0.49 使用静态/运行时对齐检查和字节回退。
- 不新增目标 helper 符号；允许按 §7.2 新增私有帧表数据契约，具体符号/布局由 M0 冻结，
  既有 helper C ABI 不变。
- 不改变 `.debug_*`、linemap、源定位或 GDB 既有能力；非叶函数保留 frame pointer 以维持
  原生 backtrace，机器叶函数可省略。
- 不新增动态内存标准库、GC、协程、线程或并发安全保证。
- 不实现本版本范围外的进一步优化；本版本只规定 M0–M4。

## 3. 版本与兼容性模型

| 项目 | 0.0.49 取值 | 说明 |
| --- | --- | --- |
| 工具链版本 | `0.0.49` | 本版本交付 |
| 语言版本 | `0.0.46` | 不变 |
| 契约版本 | `1` | 不变 |
| 公开 ABI | 不变 | AAPCS64、AAPCS32/ILP32 softfp、RISC-V ILP32 soft-float |
| 既有私有 helper C ABI | 不变 | 复用 frame、float、cast、call-depth 符号 |
| 私有生成代码/运行时数据契约 | M0 冻结 | 具体符号/布局见 §7.2 `GUIDANCE`；必须满足容量、BSS、helper C ABI 与失败关闭 `CONTRACT` |
| 宿主 CLI 退出码 | 不变 | `OK→0`、`USAGE→2`、IO/UNAVAILABLE/OOM→70、INTERNAL→71 |
| 目标正常/trap 退出策略 | 不变 | 正常 0、语言 trap 1，以各平台既有观测方式为准 |
| 新增优化报告 | 私有 CLI/JSON | 仅宿主工具接口，不进入目标运行时 |
| 新增内部 reason code | 私有诊断 | 不得映射为新的语言诊断或 `TC_RE_*` trap |

生成的 TC 函数、单元描述符和静态对象仍遵守既有 section/链接契约。优化只允许改变函数内部
指令形态、prologue/epilogue、frame registry 实现和 outgoing 布局，不得改变外部符号、重定位
根语义或固定锚点。函数大小和栈帧大小可以变化，但必须进入性能与栈预算证据。

## 4. 里程碑与实现边界

| 里程碑 | 交付物 | 依赖 | 验收 |
| --- | --- | --- | --- |
| M0 | 后端私有能力矩阵、固定 workload、B0、reason code、报告 schema | — | 四 profile B0 可复现；范围、指标和 fixture 冻结 |
| M1 | 字段宽度选择、未对齐策略、1–16 字节小结构体内联复制 | M0 | 汇编形态、紧凑布局/bool/endian/checked、重叠矩阵与差分通过 |
| M2 | 保守帧逃逸、内联帧表、saved mask、叶函数、base 省略、outgoing 预算 | M1 | 帧登记、ABI、递归、栈边界、调试与 checked 通过 |
| M3 | AArch64/ARM32 F32、RISC-V32 F/D（M0 冻结）硬件快速路径、strict fallback、FPU 状态 | M2 | 浮点边界 fuzz、trap/NaN/underflow、ABI 与平台执行通过 |
| M4 | 四 profile 集成、性能/体积、确定性、对抗与 G13 证据 | M3 | 全部套件通过，无 SKIP；性能门禁和发布审计通过 |

本设计将 RISC-V32 F/D 纳入 0.0.49 候选范围，M0 负责最终冻结。若 M0 证明 §8.3 的 FP 状态
或软浮点 ABI 契约无法满足，必须修订设计并显式后移该能力，不得默许降级或自动并入 0.0.50。
ARM32 `float64` 不在 M0 可选项内，始终保持软件实现。

M0 开放决策见 [TC 开发计划 0.0.49](TC开发计划-0.0.49.md) §1.5。冻结前，标为 `OPEN` 的
范围、数值、schema 和测量方法不得作为 M1–M4 验收依据；`GUIDANCE` 不限制满足
`CONTRACT` 的替代实现。

M0 只冻结事实和基线；可新增不参与 lowering 的接口和测试骨架，但不得改变既有产品 lowering
行为或生成指令。M1–M3 每阶段必须先保存阶段报告；任一阶段出现语义、ABI、checked、确定性或
调试回归，必须停止并回退该阶段的快速路径，不得进入下一阶段。M4 的对抗变异只能在 `.tmp/`
私有副本中进行。

## 5. 模块与依赖契约

### 5.1 模块边界

下表模块名和文件名为 `GUIDANCE`；职责分离、依赖无环、共享事实唯一性和目标运行时隔离是
`CONTRACT`。替代模块划分不得破坏这些性质，也不得把目标相关 ABI 逻辑重新引入共享事实层。

| 模块 | 职责 | 主要依赖 | 禁止依赖/说明 |
| --- | --- | --- | --- |
| `backend/common/target_caps` | 逐 profile 的后端能力事实：F32/F64 原生路径、未对齐策略、可用 FP 寄存器 | `runtime/profile.h`、目标描述 | 不修改冻结的 `TcPlatformProfile`；不生成指令 |
| `backend/common/opt_facts` | 类型宽度、字段 offset、紧凑布局、bool、端序、地址来源等规范事实 | IR、profile、target_caps | 不依赖具体后端；不缓存 profile 布局 |
| `backend/common/frame_analysis` | 帧对象逃逸、registry 需求、frame pointer 候选、checked shadow 需求 | IR、object、address、profile | 不计算 saved mask/outgoing，不依赖具体后端 ABI |
| `backend/<target>/frame_plan` | saved mask、machine leaf、base 使用、outgoing 最大调用计划 | frame_analysis、本后端 ABI planner、target_caps | 三后端独立；不得复制共享布局/逃逸事实 |
| `backend/<target>/emit*` | 字段/复制、帧/调用、F32/F64 lowering | opt_facts、frame_analysis、frame_plan、runtime ABI | 不改变共享事实；未证明场景回退 |
| `backend/common/opt_report` | 结构化 JSON、稳定 reason code、schema 校验 | 中性报告 DTO、CLI diagnostic | 不进入目标运行时，不改变语言诊断 |
| `backend tests` | 事实单测、汇编形态、差分、性能与对抗 | 上述模块、既有 conformance | 不复制第二套语义实现 |

`target_caps`、`opt_facts`、`frame_analysis` 和报告代码作为宿主编译器后端对象构建，加入
`tc_core`，不得加入任何目标运行时归档。三后端只能消费统一事实，不得各自重新解释布局、
宽度、端序、bool 或能力矩阵。

### 5.2 profile 能力与验收矩阵

| profile | W | F32 正常路径 | F64 正常路径 | 未对齐策略 | ABI |
| --- | ---: | --- | --- | --- | --- |
| `aarch64-linux-user` | 64 | AArch64 原生 | AArch64 原生 | 已知 TC 内存硬件未对齐访问；外部/不确定地址回退 | AAPCS64 |
| `aarch64-baremetal` | 64 | AArch64 原生 | AArch64 原生 | 同 Linux user；验证 `SCTLR_EL1.A=0` | AAPCS64 |
| `arm32-baremetal` | 32 | VFP `s0-s15` | 软件 helper | 1/2/4 字节原生未对齐；8 字节按端序拆分 | AAPCS32/ILP32 softfp |
| `riscv32-baremetal` | 32 | M0 冻结；纳入后 F 扩展 | M0 冻结；纳入后 D 扩展 | 对齐快路径；不对齐字节回退；不使用同步异常捕获 | RISC-V ILP32 soft-float |

能力模型是后端私有表，不向 `TcPlatformProfile` 新增字段，也不使用单一 FPU 枚举覆盖
ARM32 F64 的软件例外。未来 soft 能力目标必须按操作/精度显式扩展该表，并在各自版本 M0 冻结。

### 5.3 依赖与 lowering 规则

- 依赖方向必须无环：三后端 → `opt_facts`/`frame_analysis`/`frame_plan` → IR/profile/type；
  报告层依赖中性 DTO，具体后端不得成为共享事实的依赖。
- 所有 TC 结构体都是声明顺序紧凑布局；`@padding` 是唯一显式填充。`FIELD_COMPACT`
  表示字段处于紧凑布局且 offset 可能不满足自然对齐，不表示 IR 存在 `packed` 标志。
- 字段访问先查 `TcStructDef` 的冻结 offset/size，再选择最小合法宽度；禁止从指针类型推导
  布局，禁止把紧凑字段当自然对齐字段。
- 小结构体 `copy` 只对 1–16 字节内联；`memmove` 在 0.0.49 继续调用 `tc_rt_memmove`，不把
  显式重叠操作与纯值 `copy` 混为一条优化契约。
- 帧登记只在保守分析证明运行时无需查询该帧时省略。任何可能把帧对象地址交给运行时、外部
  调用、间接访问或不确定对象边界的行为都必须登记；checked shadow 按 §7.1 处理。
- 叶函数、saved mask、frame base、static base 和 outgoing 区必须同时检查；不得为了减少一条
  save 指令而破坏 callee-saved、sret、by-reference、结构体返回或调试约束。
- 本版本的快速路径在 O0/O2 使用同一后端 lowering；它们不是 IR pass，不改变零 pass 契约。

## 6. 访问事实与字段/复制 lowering

### 6.1 访问事实模型

`opt_facts` 为一次访问产生只读事实，至少包含：

| 事实 | 含义 |
| --- | --- |
| `width` | 字段或标量的规范宽度，只来自类型与 profile W |
| `offset` | 字段路径相对基对象的冻结 offset |
| `compact` | TC 结构体紧凑布局；offset 不提升自然对齐 |
| `bool_value` | 读取归一化、写入 `0x00/0x01` |
| `endian` | profile 的字节序；当前四 profile 均为小端 |
| `volatile` | 保留 volatile 访问顺序和设备策略 |
| `checked` | 是否需要保持 defined-byte shadow 与 `define_range` |
| `address_source` | 地址来源类别，决定能否省略运行时对象查询 |

地址来源建议使用 `DIRECT_FRAME`、`DIRECT_STATIC`、`DIRECT_FIELD`、`DERIVED_IN_OBJECT` 和
`UNKNOWN` 等类别。直接对象/字段路径可证明；`copy`、`bitcast ptr↔ptr`、`ptradd`/`ptrsub` 只有在
基对象和结果边界均可证明时才保留来源。`load` 取得的指针、调用返回的指针、未知整数的位重解释
和无法证明边界的派生指针均为 `UNKNOWN`。

分析必须保守，定义不足或事实冲突时降为 `UNKNOWN`。一种可接受的 `GUIDANCE` 是按基本块做
前向 must 传播：同一 vreg 多次定义取交集，CFG 合流取交集，循环迭代到不动点。替代分析必须
证明同等保守性，且不得修改 IR 或把来源事实写回冻结类型表。

### 6.2 字段 load/store

- 1 字节字段使用字节 load/store；2/4/8 字节字段在目标能力允许时使用对应宽度。
- AArch64 对 `DIRECT_FRAME`、`DIRECT_STATIC`、`DIRECT_FIELD` 和已证明的
  `DERIVED_IN_OBJECT` 使用原生 1/2/4/8 字节访问；8 字节访问不得拆成字节。
- ARM32 对 1/2/4 字节使用原生未对齐访问；8 字节按小端拆为两个 4 字节访问。该拆分不承诺
  标准未要求的原子性，但必须保持单条 TC 指令的检查、trap 和提交语义。
- RISC-V32 对地址对齐可证明的访问直接使用对应宽度；已知 TC 内存但对齐未知时，推荐先发射
  运行时对齐检查，对齐走原生宽度，不对齐走字节序列。替代方案必须保持同等保守性；字节回退
  自身不得再次触发未对齐异常。
- 外部指针、设备区域、volatile 不确定访问和 `UNKNOWN` 来源继续调用既有 `tc_rt_load`/
  `tc_rt_store`，不得绕过空指针、只读区、代码区、设备策略或 checked 对象查询。
- bool 读取必须把任意非零字节归一化为 `true`，写入必须归一化为 `0x00/0x01`；结构体整块
  `copy`/`memmove` 仍按字节复制，可保留非规范 bool 字节。

### 6.3 小结构体 `copy` 与 `memmove`

- `copy T, x` 是纯值复制，无 trap。1–16 字节时内联；大于 16 字节保留既有保守字节复制。
- 内联序列必须覆盖 1–16 的所有尺寸和 padding。源/目的地址相同按恒等处理；不同存储对象或
  不同字段按值复制语义处理。文档不要求为安全 TC 中不可表达的部分重叠形态增加专门机制。
- `copy` 的 checked 路径必须在写入后保持既有 `define_range`，不得把 padding 或 bool 的
  已定义状态改成另一套规则。
- `memmove T, dst, src, n` 是 unsafe、带指针状态检查和重叠语义的显式操作。0.0.49 继续调用
  `tc_rt_memmove`；不为它新增内联路径，避免把 `copy` 的编译期尺寸优化误用到运行时 `n`。
- `copy` 矩阵覆盖恒等、不同对象/字段、padding、bool 和 checked shadow；前向、后向、相同、
  部分重叠矩阵属于 `memmove`。若后续发现合法的 `copy` 重叠源形态，必须先引用标准并登记
  最小 fixture，再决定是否需要额外 lowering。

## 7. 帧、调用与私有运行时契约

### 7.1 保守帧分析

`frame_analysis` 只计算目标无关的帧需求，不计算 saved mask 或 outgoing。

| 需求 | 判定 |
| --- | --- |
| `registry_required` | 帧对象地址可能返回、存储、传给调用、交给运行时 helper、用于间接访问或边界不确定 |
| `checked_shadow_required` | checked 构建中存在需要 defined-byte 跟踪的语言帧对象 |
| `frame_pointer_candidate` | 是否存在可能破坏原生 backtrace 的调用/helper/trap 路径；最终值由后端 `frame_plan` 判定 |
| `static_base_required` | 函数存在静态对象访问 |

帧对象地址仅在编译器证明不会离开直接访问范围时才可省略 registry。指针的 `copy`、比较和
仅用于同对象且已被编译器证明的 `ptrdiff` 不单独构成逃逸；一旦交给 `tc_rt_ptrdiff`、
`tc_rt_load/store`、`memmove`、调用参数、返回值或未知存储，即按逃逸处理。

`registry_required` 与后端最终的 `frame_pointer_required` 独立：可省略 registry 的函数仍可能
因非叶调用保留 frame pointer；可省略 frame pointer 的机器叶函数仍可能因逃逸登记 registry。

### 7.2 内联帧表私有数据契约

0.0.49 必须为内联 registry 定义单一私有帧表数据契约。下列布局是推荐 `GUIDANCE`；M0 可以
冻结替代布局，但必须满足容量、BSS 预算、既有 helper C ABI、checked shadow 和失败关闭
`CONTRACT`。若采用下列方案，0.0.48 的 `tc_frames` 与 `tc_frame_count` 合并为私有
`TcRtFrameTable`，由单一私有头文件定义，并继续使用既有 `.bss.tc_frames`。

```c
typedef struct {
    uintptr_t count;
    TcRtFrame frames[TC_RT_MAX_FRAMES];
} TcRtFrameTable;

extern TcRtFrameTable __tc_frame_table;
```

`TcRtFrame` 的字段、顺序和目标宽度保持 0.0.48 契约；`TC_RT_MAX_FRAMES = D + 1`，四 profile
分别为 513、257、33、65。合并后的总 BSS 不得增加；M0 以静态断言和四 profile ELF/BSS 解析
核对填充与容量，不要求结构体 `sizeof` 与旧分离布局逐字节相同。

推荐 `GUIDANCE` 序列：

- 内联 enter：读取 count；小于容量时写入对象描述符、base/size、shadow 指针并递增 count。
- checked shadow 非空时清零对应 shadow 区。
- count 达到容量时回退既有 `tc_rt_frame_enter`，保持既有 `TC_RE_STACK_OVERFLOW` 映射和
  trap 记录；正常路径不调用 helper。
- 内联 leave：count 非零时递减。

`CONTRACT` 要求：正常登记/注销路径不调用 helper；容量溢出保持既有 stack-overflow 行为；
checked shadow 正确清除；`__tc_call_depth` 仍在所有 TC `call`/`call_indirect` 点独立检查和
更新，不得用帧表 count 替代。`FRAME_HELPER_REGISTRY` 仅用于后端未实现内联或能力不足的
显式回退；M2 验收路径不得用 helper registry 替代已冻结的内联快路径。

### 7.3 后端帧规划

推荐每个后端通过私有 `frame_plan` 计算；替代规划必须满足以下性质：

1. `saved_mask`：实际使用且需要保存的 callee-saved 寄存器集合；helper 调用按其 C ABI 保留
   callee-saved，trap 路径也必须包含在寄存器使用分析中。
2. `machine_leaf`：最终机器码不存在任何 `bl`/`call`/`blr`/`jalr` 等调用，包括 runtime helper
   和 trap 路径。只有 machine leaf 可省略 `lr/ra` 保存。
3. `frame_base`/`static_base`：无帧对象时可用 `sp` 相对寻址；无静态对象时不加载 static base。
4. `frame_pointer_required`：最终 machine code 为非叶或无法证明可省略时保留 frame pointer；
   只有 machine leaf 可省略，且不得改变 `--debug` 与非 debug 代码字节关系。
5. `outgoing_bytes`：函数内所有 TC 调用、helper 调用、sret、by-reference 副本、栈参数和对齐
   填充的最大值，在入口一次预留。

AArch64 M3 只使用 `v0-v7`，避免 `v8-v15` callee-saved；ARM32 只使用 `s0-s15`/`d0-d7`，
避免 `d8-d15`；RISC-V32（若纳入）只使用标量 F/D 寄存器，整数 saved mask 按实际使用覆盖
`s0-s11`。

报告中的 `saved_mask` 使用寄存器编号作为位号，未明确列出的位必须为 0：

| profile | 可置位 | 位映射 |
| --- | --- | --- |
| AArch64 | `x19`–`x28` | bit N 对应 `xN`，即 bit 19–28 |
| ARM32 | `r4`–`r11` | bit N 对应 `rN`，即 bit 4–11 |
| RISC-V32 | `s0`、`s1`、`s2`–`s11` | bit N 对应 `xN`，即 bit 8、9、18–27 |

`lr`/`ra` 是否保存由 `leaf` 和 prologue 结构表达，不计入 callee-saved `saved_mask`。

## 8. 浮点硬件快速路径

### 8.1 操作范围

| 操作 | AArch64 | ARM32 | RISC-V32（若 M0 纳入） |
| --- | --- | --- | --- |
| F32/F64 `add/sub/mul/div` | 原生 | F32 原生；F64 helper | 原生 |
| 比较 | 原生 | F32 原生；F64 helper | 原生 |
| `abs/neg` | 符号位整数操作 | 符号位整数操作 | 符号位整数操作 |
| `mod` | 既有 helper | 既有 helper | 既有 helper |
| float↔float cast | 原生 + NaN/溢出检查 | F32 相关原生；F64 helper | 原生 + NaN/溢出检查 |
| float↔整数 cast | OD-03 `OPEN`；冻结前 helper | OD-03 `OPEN`；冻结前 helper | OD-03 `OPEN`；冻结前 helper |

`mod` 的精确有理商语义在 0.0.49 不原生化，也不计入 `software_arithmetic_ops`；它单独计入
`helper_fallbacks` 并使用 `FP_MOD_HELPER`。`software_arithmetic_ops` 只统计“已冻结为硬件
正常路径、却降级到软件 helper”的操作数。OD-03 必须在 M0 按 opcode×类型×profile 冻结
“必须原生/允许 helper/本版不优化”矩阵；上表只给出能力方向，不是完整验收清单。未列入
“必须原生”的操作使用 helper，且不进入硬件性能 workload。

### 8.2 strict、IEEE 与 trap fallback

本节区分语义 `CONTRACT` 与推荐实现 `GUIDANCE`。`CONTRACT` 是：保留原始操作数；正确维护
平台 FP 控制/状态；strict trap 的优先级与 span 不变；正常硬件路径不得降级为软件算术；
无法证明安全时必须正确回退。

推荐 `GUIDANCE` 序列是：函数入口保存调用者可见的 FP 控制/状态，设置 roundTiesToEven、
禁止 FTZ/DAZ、禁用同步异常陷阱，并在正常出口恢复；函数体内每条硬件浮点指令：

1. 清除本次探测相关的累计标志，保留原始操作数位模式。
2. 执行原生操作；`.ieee` 下规范化 NaN 结果，strict 下检查异常标志。
3. 若无异常标志，硬件结果权威。若存在或无法排除 invalid/div-zero/overflow/underflow，
   调用既有 helper 作为 trap oracle；helper trap 时保持原 span，helper 返回时保留已证明有效
   的硬件结果。
4. helper 返回后、下一条浮点指令前重新建立本版本要求的 FP 控制状态。trap 路径不恢复，
   直接按既有目标 trap 出口终止。

替代实现可以使用不同的状态保存或 oracle 机制，但必须满足上述 `CONTRACT`，且不得改变
正常路径的硬件算术性质。

underflow 必须在结果为 tiny 且 inexact，或硬件 underflow 标志出现时进入 oracle；精确非规格数
不得 trap。异常优先级始终为 `INVALID → DIV_ZERO → OVERFLOW → UNDERFLOW`。canonical NaN、
负零、sNaN/qNaN、Inf 和 trap span 必须与 VM 及独立位模式 Oracle 一致。

### 8.3 各 ISA 的 FP 状态契约

- **AArch64**：保存/恢复 FPCR 与 FPSR 的相关控制位和累计标志；只使用 `v0-v7`；禁止
  `fmadd/fmsub` 等融合指令。`abs/neg` 使用整数符号位操作，避免静默 quiet sNaN。
- **ARM32**：保存/恢复 FPSCR 的相关控制位和标志；F32 只使用 `s0-s15`/`d0-d7`；F64 继续
  调用软件 helper，生成代码不得出现 D 寄存器 binary64 算术。
- **RISC-V32（若 M0 纳入）**：启动已验证 `mstatus.FS`；函数入口保存 `fcsr` 和 FS 状态，设置
  `frm=RNE`，正常出口恢复；float→int cast 临时使用 RTZ 后恢复；只使用标量 F/D，禁止 FMA、
  FTZ、DAZ。

### 8.4 测试观察边界

- TC 语言可见 oracle 限于 stdout、trap 码/span 以及经 `bitcast` 读出的结果位模式；FP 标志
  不是 TC 语言可观察状态。
- FPCR/FPSR/FPSCR/fcsr/`mstatus.FS` 属于平台或 C ABI 状态契约，必须由独立 C harness、
  调试器或平台探针观察；M0 冻结观察者、保存/恢复范围和期望值。
- `native_float_ops`、`software_arithmetic_ops`、`trap_fallbacks` 等报告计数用于解释 lowering，
  不得单独作为通过 oracle。G13-C 必须同时使用独立汇编、符号和依赖闭包审计。
- 验收要求“未证明场景正确回退”和“正常路径不降级为软件算术”，不要求特定 helper 调用次数。

## 9. 优化报告与内部诊断

### 9.1 CLI 与输出安全

`tc-aot` 新增私有开关 `--opt-report[=<path>]`，只输出 `tc-opt-report-v1` JSON：

- 未给路径时写 stderr，不占用程序 stdout；给路径时复用既有输出预留、身份检查、同目录私有
  staging、flush/sync 和原子替换流程。
- 报告路径与源文件、import、manifest、显式产物或 stdio 身份冲突时按既有 USAGE/IO 规则处理。
- 编译失败、外部工具失败或 schema 内部错误不得发布部分 JSON；报告文件 I/O 失败映射 70。
- `--syntax-only`、`--sem-only`、`--static-only` 拒绝该开关；`--debug` 只改变报告元数据，不改
  变非 debug 代码字节。
- 该开关可与 `--emit=asm|obj|elf|flat`、`--debug`、`--checked` 和 O0/O2 组合；报告不得改变
  目标产物或既有 stdout/stderr 观察语义。
- 未给路径时，stderr 只输出一个完整 JSON 文档，且作为成功编译的最后宿主输出；不得与诊断、
  IR、trace 或统计交错。显式路径输出独立于 stderr，仍须满足原子发布和身份检查。

### 9.2 schema 与计数语义

报告字段固定排序，函数按最终 IR 的稳定单元顺序排列，唯一性以 `symbol` 为准。所有计数均为
**静态 lowering 计数**，不是目标运行时动态执行次数。

| 字段 | 含义 |
| --- | --- |
| `schema` | 固定 `tc-opt-report-v1` |
| `toolchain_version`、`language_version`、`contract_version` | 版本身份 |
| `profile`、`optimization_level`、`checked`、`debug` | 构建身份 |
| `functions[].symbol` | `tc_main` 或 `tc_function_<id>` |
| `functions[].source_name` | 稳定源名；顶层单元使用固定标记 |
| `functions[].frame_registry` | `omitted`、`inline` 或 `helper` |
| `functions[].frame_pointer` | 是否保留 frame pointer |
| `functions[].leaf` | machine leaf |
| `functions[].saved_mask` | 目标特定十六进制掩码，位映射见 §7.3 |
| `functions[].outgoing_bytes` | 入口预留的最大 outgoing 区 |
| `functions[].native_float_ops` | F32/F64 硬件正常路径操作数 |
| `functions[].software_arithmetic_ops` | 已冻结为硬件正常路径的操作降级为软件 helper 的次数 |
| `functions[].trap_fallbacks` | strict/边界 oracle fallback 调用点次数 |
| `functions[].helper_fallbacks` | 其他 helper 回退次数，含 `mod` |
| `functions[].reasons` | 稳定枚举，按数值序排列 |

所有顶层字段和 `functions[]` 字段均为必填，`functions` 为数组。类型约束为：
`schema`、`toolchain_version`、`language_version`、`profile`、`optimization_level`、`symbol`、
`source_name`、`saved_mask` 为字符串；`contract_version` 为无符号整数；
checked/debug/frame_pointer/leaf 为布尔值；frame_registry 为枚举；outgoing_bytes 和各类计数
为无符号 64 位整数；reasons 为字符串数组。source_name 的顶层固定标记为 `<program>`，函数
唯一性以 symbol 为准。M0 必须冻结机器可读 JSON Schema、枚举数值和兼容策略；未冻结前报告
接口不属于可发布 `CONTRACT`。

未知字段、缺失必填字段、重复函数、非法枚举、错误排序、saved mask 越界或计数不一致均为
`TC_BE_OPT_REPORT_INVALID`，失败关闭。

### 9.3 reason code

reason code 分为优化决策、保守回退和内部错误三类，均不进入 80 个语言诊断码。

| 类别 | reason code | 含义 |
| --- | --- | --- |
| 决策 | `FIELD_MIN_WIDTH` | 按冻结布局选择最小合法宽度 |
| 决策 | `FIELD_COMPACT` | 按紧凑布局访问，不提升自然对齐 |
| 决策 | `FIELD_UNALIGNED_NATIVE` | 目标允许的未对齐原生访问 |
| 决策 | `FIELD_UNALIGNED_BYTES` | 不对齐字节回退 |
| 决策 | `COPY_INLINE_1_16` | 1–16 字节值语义内联复制 |
| 决策 | `FRAME_NO_ESCAPE` | 证明无逃逸，省略 registry |
| 决策 | `FRAME_INLINE_REGISTRY` | 必须登记，内联帧表 push/pop |
| 决策 | `FRAME_HELPER_REGISTRY` | 保留既有 helper 登记 |
| 决策 | `FRAME_POINTER_KEPT` | 非叶或无法证明时保留 frame pointer |
| 决策 | `LEAF_NO_LR_SAVE` | machine leaf 不保存链接寄存器 |
| 决策 | `SAVED_MASK_MINIMAL` | 按实际使用计算最小 saved mask |
| 决策 | `STATIC_BASE_OMITTED` | 无 static slot，省略 static base |
| 决策 | `OUTGOING_BUDGET` | 按最大调用计划预留 outgoing |
| 决策 | `FP_HARDWARE_F32`、`FP_HARDWARE_F64` | 对应精度硬件正常路径 |
| 决策 | `FP_STRICT_TRAP_ORACLE` | 保留操作数后调用 helper 判定 trap |
| 决策 | `FP_MOD_HELPER` | `mod` 使用既有 helper |
| 回退 | `TC_BE_OPT_FRAME_UNSAFE` | 帧分析无法证明安全，保守登记 |
| 回退 | `TC_BE_OPT_FP_UNSUPPORTED` | 当前能力无法证明硬件路径 |
| 回退 | `TC_BE_OPT_LOWERING_UNSUPPORTED` | 快速路径未实现，回退既有 lowering |
| 内部 | `TC_BE_OPT_FACT_MISMATCH` | 共享布局/宽度事实冲突 |
| 内部 | `TC_BE_OPT_LAYOUT_MISMATCH` | 后端解释与 `TcStructDef` 不一致 |
| 内部 | `TC_BE_OPT_REPORT_INVALID` | 报告字段、排序或 schema 非法 |

reason code 的数值 ID 由 M0 冻结；上表顺序是规范化类别顺序，在数值冻结前不代表数值序。
未知 code、重复 code 或数值/字符串映射漂移均失败关闭。

内部错误通过既有 `TcImplError` 通道退出 71，消息包含 reason code、profile、函数和阶段，不
使用指针地址或随机顺序，不新增 `TC-INTERNAL` 宿主输出格式。目标运行时内部违例仍沿用
0.0.48 的 `TC-INTERNAL`/71 通道。

## 10. 构建、section、链接与 BSS

- 保留严格 C11/POSIX 2008、`-ffunction-sections -fdata-sections`、禁用向量化、禁用 stack
  protector、`-ffp-contract=off` 与实例特有 linker flags。
- `target_caps`、`opt_facts`、`frame_analysis`、`opt_report` 和后端 `frame_plan` 作为宿主编译器
  对象加入 `tc_core`；不得加入四个目标运行时归档。
- 不新增目标 section 或 helper 符号。若采用 §7.2 推荐布局，`__tc_frame_table` 是唯一新增
  私有目标数据符号，位于既有 `.bss.tc_frames`；替代布局不得增加总 BSS，具体大小由 M0
  静态断言和四 profile ELF/BSS 解析核对。
- TC 函数、描述符、静态对象、trap 记录和手工汇编继续使用既有命名 section；优化不得把只读
  常量、描述符或 trap 记录搬入 `.text`。
- `.loc`、源注释、DWARF 和 linemap 继续跟随对应函数/section；`.debug_*` 不得进入 flat，
  不得改变非 debug 产物字节。
- AOT 链接继续使用 4 KiB 最大页、`--icf=none`、`--gc-sections`、精确 `KEEP` 根集合和
  RISC-V `--no-relax`/`-msmall-data-limit=0`。
- 帧登记省略不得删除运行时仍可能需要的 frame helper；依赖闭包允许收缩，但不得引入基线
  之外的禁止依赖，不得破坏 0.0.48 的依赖隔离。合法浮点 I/O 所需的 `num`/`frontend_arena`/
  `rt_alloc_float` 按既有契约允许。
- flat 继续使用 `--oformat=binary`；固定锚点、reset 语义、BSS 清零顺序和重叠 ASSERT 不变。

## 11. 验证映射

| 设计契约 | 测试入口/证据 |
| --- | --- |
| §5 能力矩阵与共享事实 | `backend.opt_facts`、`backend.frame_analysis` |
| §6 字段宽度、紧凑布局、bool/endian、未对齐 | `backend.asm_shape`、`backend.execution`、S8/S9/S10 未对齐用例 |
| §6 小 `copy` 与 `memmove` | `backend.execution` 的 `copy` 恒等/不同对象矩阵、`memmove` 重叠矩阵、checked、VM/AOT differential |
| §7 帧逃逸与 registry | `backend.frame_abi`、checked 悬垂/逃逸、混合递归、报告断言 |
| §7 saved mask/base/outgoing | C/TC ABI 正反向互操作、`D` 边界、栈预算 |
| §8 浮点硬件与 trap | `backend.float_fuzz`、`backend.execution`、VM/AOT differential |
| §8 ARM32 F32/F64 边界 | generated-code `s0-s15`/`d0-d7` 审计、runtime helper 无 D64 审计 |
| §8 RISC-V F/D（若纳入） | QEMU 实际执行、ILP32 ABI、`mstatus.FS/fcsr` 平台测试 |
| §9 报告与诊断 | `backend.report`、schema、确定性、负向测试 |
| §10 构建/链接/BSS | `conformance.s11_artifact`、`determinism.s11`、`toolchain.runtime_layout` |
| 性能与体积 | `backend.perf`、基线 manifest、原始计数日志与独立 ELF 解析 |

fixture 源码与侧车位于 `tests/fixtures/backend_efficiency/`，case id 与期望由
[TC 开发计划 0.0.49](TC开发计划-0.0.49.md) 附录 A 维护；设计文档不重复 fixture 源码。

## 12. 实现约束与风险

- 共享事实必须是唯一事实源；三后端不得各自缓存或重新计算 profile 相关布局。
- 帧逃逸分析必须保守且对象敏感；任何不确定都登记，不能把“函数含运行时查询”误判为
  “该帧被查询”。
- saved mask 和 outgoing 必须在后端寄存器/ABI 规划之后计算，不能由目标无关模块凭空产生。
- 内联帧表依赖私有数据布局；必须由单一头文件、静态断言和四 profile BSS 测试共同冻结。
- RISC-V 未对齐回退不得依赖同步异常；对齐检查、字节回退和 volatile/设备回退必须分开。
- 浮点硬件化必须处理 sNaN、qNaN、Inf、零、非规格数、overflow、underflow、div-zero、
  invalid 和 strict trap；不能只覆盖正常数值。
- `mod` 保持 helper 是本版本明确范围，不得用 `software_arithmetic_ops=0` 掩盖未覆盖操作。
- frame pointer 省略只发生在 machine leaf；非叶函数保留 FP 链，保证 GDB backtrace。
- 性能硬门禁只使用确定性动态指令数代理指标和 ELF 结构指标；该代理不等同真实周期，墙钟时间、
  RSS 和 QEMU 耗时仅作观测。
- 优化报告和 reason code 必须稳定、结构化、可断言，不得依赖自然语言或地址。

## 13. 0.0.50 及后续移交

- `target_caps`、`opt_facts`、`frame_analysis`、后端 `frame_plan`、reason code 和报告 schema
  是后续优化的稳定基础；后续版本不得复制第二套布局、能力或帧分析。
- 后续版本若引入更强寄存器分配、内联或跨函数优化，必须保留本版本的 ABI、checked、调试、
  确定性和失败关闭契约。
- 静态 fnptr 根元数据、packed/sparse flat、并发分配器和更激进的内联不属于 0.0.49，后续版本
  须单独冻结。
- 若 M4 显示某一快速路径未达到性能门槛或导致体积回退超过 3%，默认回退该路径并记录
  reason code，不得通过放宽阈值维持“已完成”的表述。
