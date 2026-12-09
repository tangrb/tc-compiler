# TC 内联汇编与运行时 Intrinsics 设计 0.0.50

本文按三层组织：§1–§10 规定 0.0.50 的实现契约与内部边界；§11 只列验证映射；§12–§13
记录实现约束、风险与后续移交。开发阶段、测试体系和 G14 验收流程见
[TC 开发计划 0.0.50](../plans/TC开发计划-0.0.50.md)。本文在 0.0.49 基础上增加 AOT 内联汇编与
私有运行时 intrinsics，不改变公开 C ABI、平台区映射或既有程序的可观察语义。

## 0. 依据与范围

- 文档状态：已冻结；0.0.50 的范围、版本、诊断、能力矩阵和退出条件自本文冻结起生效。
- 交付基线：0.0.49 工具链与后端执行效率，G0–G13 已通过。
- 语言语义的权威来源为 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md)；
  0.0.50 的语言增量已收录并冻结，M0a 只核对标准与本文一致性。
- 本文规定内联汇编的源码语法、前端检查、IR、后端发射、行表/DWARF、私有 intrinsics 与
  失败关闭契约；不规定 0.0.51 的动态内存标准库 API。
- 内联汇编适用于 `aarch64-linux-user`、`aarch64-baremetal`、`arm32-baremetal` 与
  `riscv32-baremetal` 四个 AOT profile。W32/W64 VM 保留既有静态与运行时回归，但明确拒绝
  内联汇编。
- 私有 intrinsics、寄存器名、reason code 和内部符号属于实现契约，不构成公共 C ABI。

### 0.1 规范分层与用语

| 标记 | 含义 | 违背后果 |
| --- | --- | --- |
| `CONTRACT` | 语法、能力矩阵、诊断、IR、 intrinsics、退出码、失败关闭与 G14 等必须满足的契约 | 阻塞对应里程碑或 G14 |
| `GUIDANCE` | 推荐模块划分、寄存器分配算法、发射序列和工具方案 | 不单独构成失败；替代方案必须证明满足 `CONTRACT` |
| `EVIDENCE` | fixture、报告、provenance、复现与对抗要求 | 缺失阻塞对应门禁 |

除明确标为 `GUIDANCE` 外，本文中的语法、字段、枚举、矩阵和不变式均为 `CONTRACT`。
0.0.50 不在实施阶段保留 `OPEN` 验收项；M0a 只验证已冻结决策，不改变范围、阈值或报告契约。

### 0.2 继承的冻结契约

| 继承契约 | 来源 | 0.0.50 增量边界 |
| --- | --- | --- |
| CLI、退出码、输出身份、原子发布 | 0.0.47 工具链/工程模型 | 不新增公开开关；汇编器失败沿用 70，不发布部分产物 |
| linemap、DWARF、源级断点/单步 | 0.0.47 工具链 | 扩展为一条 asm IR 对应多个源码行，不改变既有行 |
| 运行时模块、私有 helper、section、GC 根 | 0.0.48 运行时模块化 | intrinsics 复用既有模块；不得拉回已隔离的禁止依赖 |
| 帧表、双 arena、输入缓冲 | 0.0.48 运行时模块化 | 容量、对齐和依赖方向不变 |
| 后端能力、帧/调用、浮点快速路径 | 0.0.49 后端效率 | 内联汇编只增加 opaque 边界，不修改既有 lowering |
| 确定性与零 pass | 0.0.47–0.0.49 | 寄存器分配、标签和 asm 输出必须确定；不引入 IR pass |
| 公开 ABI | AAPCS64/AAPCS32/RISC-V ILP32 | 不变；私有 intrinsics 使用独立私有 ABI |

任何与本表冲突的 0.0.50 设计都必须先修订对应基线文档并重新冻结，不得隐性覆盖。

## 1. 目标与约束

0.0.50 提供受控的 AOT 系统编程逃逸口，并为后续标准库建立不暴露公共 C ABI 的运行时接口。
实现必须满足：

1. **显式 unsafe**：内联汇编只能出现在 `@unsafe`、`@fast` 函数体或 `unsafe` 块；安全代码
   与 `@safe` 函数按既有安全诊断拒绝。
2. **AOT-only**：四个 AOT profile 按目标选择器支持；VM 在 SEM 能力检查阶段明确拒绝，不
   尝试解释 raw asm。
3. **禁用 CT**：内联汇编不得出现在 `const`/`static var` 初始化器或任何 `const_expr`。
4. **语法有界**：只支持本文冻结的 raw block、operand、clobber、volatile、memory effect
   与托管标签；不追求完整 GNU/LLVM inline asm 兼容集。
5. **opaque 但可验证**：前端验证结构、目标、操作数和效果；后端与集成汇编器验证目标指令。
   无法识别的汇编器错误失败关闭，不得静默发射错误代码。
6. **确定发射**：相同源、profile、构建与优化级别产生相同 asm、ELF、flat、行表和调试信息；
   标签唯一化不得使用地址、随机数或哈希遍历顺序。
7. **编译器状态完整**：clobber、栈对齐、固定寄存器、调用深度、帧表、checked shadow 与
   返回地址不得被 raw asm 破坏；违反保留寄存器约定属于 unsafe UB。
8. **调试可定位**：raw asm 的每个源码行保留独立 span；`--debug` 为可执行行发射 `.loc` 和
   DWARF 行记录，不改变非 debug 代码字节。
9. **intrinsics 私有**：运行时 intrinsics 只由前端、IR 与运行时内部发射，没有源码级公开语法、
   公共符号或公共 C ABI；VM 与 AOT 共用同一语义核。
10. **失败关闭**：安全、目标、operand、clobber、label、效果、IR、汇编器、链接器或资源错误
    均不得发布部分 asm/obj/elf/flat 或伪装成既有语言 trap。

## 2. 非目标

- 不引入 SSA、regalloc、内联、指令调度、向量化或完整优化器。
- 不实现公开 `extern "C"`、FFI、C 宿主库、嵌入 API 或公共 runtime 符号。
- 不实现 0.0.51 的 typed `alloc/free`、GC、引用计数、finalizer 或自动回收；堆 intrinsics
  只冻结私有 ID 与 ABI，不在 0.0.50 执行。
- 不支持浮点、向量、结构体、内存约束 `m`、early-clobber、通用约束表达式或目标相关的
  复杂约束修饰符；需要时由 unsafe 代码显式拆分或使用寄存器传送。
- 不支持 asm 改变 TC 控制流、跨 asm 块跳转、读取编译器保留寄存器或破坏栈对齐后继续执行。
- 不支持 VM 内联汇编，也不为 VM 提供 asm 解释器。
- 不删除或弃用既有 `read`/`write`/`writeln` opcode；I/O 标准库迁移仍属于 0.0.52。
- 不改变平台内存映射、区基址、设备策略、复位入口、BSS 清零顺序或固定锚点。

## 3. 版本与兼容性模型

| 项目 | 0.0.50 取值 | 说明 |
| --- | --- | --- |
| 工具链版本 | `0.0.50` | 本版本交付 |
| 语言版本 | `0.0.50` | 与首次引入语言增量的工具链版本对齐；无语言变化版本不递增 |
| 契约版本 | `2` | 新增 asm 源码契约与私有 intrinsics IR 契约 |
| 源码 opcode | 52 | 在 51 个基础上新增 `asm`；既有 opcode 不删除、不改义 |
| 内部 IR opcode | 53 | 在 52 个源码 opcode 基础上增加内部 `intrinsic` |
| 语言诊断码 | 86 | 71 个 `TC_CE_*` + 15 个 `TC_RE_*`；新增 6 个 asm 专用码 |
| 运行时 trap | 15 | 不新增 `TC_RE_*` |
| 公开 C/TC ABI | 不变 | AAPCS64、AAPCS32/ILP32 softfp、RISC-V ILP32 soft-float |
| 私有 intrinsics ABI | 按 §9 冻结 | 只链接私有 `tc_core`/目标运行时，不安装不导出 |
| 宿主 CLI 退出码 | 不变 | OK→0、USAGE→2、IO/UNAVAILABLE/OOM→70、INTERNAL→71 |
| 目标正常/trap 退出策略 | 不变 | 正常 0、语言 trap 1，以各平台既有观测方式为准 |

`asm`、`aarch64`、`arm32`、`riscv32`、`reg`、`imm`、`out`、`inout`、`in`、`clobber` 都是
上下文关键字：只在 asm 的固定位置具有特殊含义，仍可作为其它标识符使用。`.volatile` 与
`.memory` 是 asm 专用后缀。既有源程序不需要修改。`intrinsic` 不是源码关键字。

语言标准 0.0.50 已完整收录本文 §5–§7 的源码语法、诊断与能力规则；产品实现必须同时满足
标准与本文，不得以设计替代标准或隐性覆盖标准。

## 4. 里程碑与实现边界

| 里程碑 | 交付物 | 依赖 | 验收 |
| --- | --- | --- | --- |
| M0a | 标准一致性、能力/诊断/寄存器矩阵、工具链探针、fixture/manifest 草案 | 标准、设计与计划冻结 | 八项冻结决策全部验证；不允许产品 lowering 变化 |
| M0b | 前端/IR/后端接口骨架、intrinsics registry、B0、CTest 骨架 | M0a | 既有程序与产物零回归；新断言可在旧实现上失败 |
| M1 | raw asm LEX/SYN/SEM、安全/目标/CT/VM 诊断 | M0b | 前端正负向矩阵与首诊顺序通过 |
| M2 | `TC_ASM`/`TC_INTRINSIC`、打印、冻结、行表 | M1 | IR 形状、确定性、dump 与行表通过 |
| M3 | 三后端 operand/clobber/label/栈对齐/汇编器验证 | M2 | 四 profile asm 汇编、链接、执行与调试通过 |
| M4 | intrinsics 迁移、VM/AOT 集成、对抗与 G14 | M3 | 完整 CTest、无 SKIP、对抗全部杀死、发布门禁通过 |

M0a 不得修改产品源码、目标运行时或既有 lowering；M0b 可新增不参与 lowering 的接口和测试
骨架，但不得改变既有产品行为。M1–M4 每阶段先保存阶段报告；出现语义、ABI、checked、调试、
确定性或既有产物回归时停止并回退该阶段改动。

## 5. 源码语法与词法契约

### 5.1 raw asm 语句与 `var` 初始化

内联汇编使用 TC 的 `then … end` 块形态，目标与效果使用助记符后缀；operand 使用
`name: reg`/`name: imm` 的 TC 风格参数，不引入字符串或花括号。

```ebnf
asm_stmt       = lhs , "=" , asm_form , NL ;
asm_form       = "asm" , "." , asm_target , { asm_effect } , { asm_clause } ,
                 "then" , NL , { raw_asm_line } , "end" ;
asm_target     = IDENT ;  /* SEM 封闭集：aarch64/arm32/riscv32 */
asm_effect     = ".volatile" | ".memory" ;
asm_clause     = output_clause | inout_clause | input_clause | clobber_clause ;
output_clause  = "out" , "(" , output_list , ")" ;
inout_clause   = "inout" , "(" , output_list , ")" ;
output_list    = output_spec , { "," , output_spec } ;
output_spec    = ( assignable | DISCARD ) , ":" , IDENT ;  /* SEM 类别仅 reg，目标不可为 _ */
input_clause   = "in" , "(" , input_list , ")" ;
input_list     = input_spec , { "," , input_spec } ;
input_spec     = value , ":" , IDENT ;  /* SEM 封闭集：reg/imm */
operand_class  = IDENT ;
clobber_clause = "clobber" , "(" , clobber_list , ")" ;
clobber_list   = IDENT , { "," , IDENT } ;
raw_asm_line   = raw_asm_content , NL ;
```

- clause 顺序固定为 `out`、`inout`、`in`、`clobber`；每类最多出现一次，参数列表非空。
  重复 clause 或乱序报告 `TC_CE_ASM_OPERAND`。
- 可赋值 LHS 是单一隐式纯输出，编号为 operand 0；此时不得出现 `out`/`inout`。LHS 为 `_`
  时没有隐式输出，可按需使用 `out`/`inout`。
- `var y: T = asm…` 使用 `y` 作为隐式纯输出；正常返回后提交并标记已初始化。asm 不得进入
  `const_expr`。
- `.volatile` 与 `.memory` 顺序固定为 `.volatile` 在前、`.memory` 在后，各最多一次。

示例：

```tc
@unsafe func tc_add_one(x: int32) -> int32 then
    var y: int32 = asm.aarch64 in(x: reg) then
        add %0, %1, #1
    end
    return y
end
```

raw asm 行不做 TC 注释、记号化或大小写转换；目标汇编器负责解释指令、注释和汇编语法。
TC 只保留字节并规范化 LF、CRLF、CR 为 LF。raw body 必须为 ASCII；NUL、非 ASCII、缺少
`end` 或 `end` 后存在非空白 Token 分别按标准 §7.2 诊断。独立 `end` 行的识别规则是去掉行首
空格/Tab 后整行恰为 `end`，因此 raw body 中不能出现这种独立行。

### 5.2 上下文关键字与词法

- `asm` 只在指令或 `var` 初始化器位置且后跟 `.` 目标选择器时作为助记符；其它位置仍按
  `IDENT` 解析。
- `reg`、`imm`、`out`、`inout`、`in`、`clobber` 只在 asm 头部固定位置具有特殊含义。
- `.volatile`/`.memory` 是 asm 专用后缀，不是独立表达式关键字。
- 0.0.50 不为 asm 引入 `STRING`、字符串字面量、引号 constraint 或 `{`/`}` 定界符。
- raw body 中的 `%` 与 `@@` 由 §5.5 的替换规则解释，不由 TC 词法层预先拆分。

### 5.3 目标选择器与能力矩阵

| selector | 匹配 profile | W | 0.0.50 能力 |
| --- | --- | ---: | --- |
| `aarch64` | `aarch64-linux-user`、`aarch64-baremetal` | 64 | 支持；GPR operand 为 `x0`–`x28` 的允许子集 |
| `arm32` | `arm32-baremetal` | 32 | 支持；GPR operand 为 `r0`–`r12` 的允许子集 |
| `riscv32` | `riscv32-baremetal` | 32 | 支持；GPR operand 为 ABI 允许寄存器的冻结子集 |
| 任意 | W32/W64 VM | 32/64 | `TC_CE_ASM_VM` |
| 不匹配或未知 | 任意 AOT profile | — | `TC_CE_ASM_TARGET` |

目标选择器必须与 `TcIR.profile` 的架构族匹配，不能用 `aarch64` selector 编译 ARM32/
RISC-V32 产物。AArch64 两 profile 共享同一 asm 前端与后端规则，平台差异只体现在链接、启动
与运行时 seam。

### 5.4 operand 与 clobber

0.0.50 只支持整数、指针和函数指针的 GPR operand，以及整数立即数。

| 形式 | 语法 | 操作数规则 |
| --- | --- | --- |
| 隐式纯输出 | 可赋值 LHS 或 `var` 初始化器 | 编号 0；正常返回后提交 |
| 纯输出 | `out(y: reg, z: reg)` | LHS 必须为 `_`；目标为可赋值变量/字段 |
| 读改写输出 | `inout(y: reg, z: reg)` | LHS 必须为 `_`；asm 前读入、正常返回后写回 |
| 寄存器输入 | `in(x: reg)` | 接受允许宽度的整数/指针/`fnptr` |
| 立即数输入 | `in(5: imm)` | 只接受整数字面量或整数 const |
| clobber | `clobber(x9, cc)` | 目标相关封闭表；不得与 operand 分配重叠 |

- AArch64 `reg` 接受 8/16/32/64 位整数、`ptr<T>`、`fnptr`；32 位视图使用对应 `wN`。
- ARM32/RISC-V32 `reg` 只接受不超过 32 位的整数、`ptr<T>`、`fnptr`；64 位值必须由源码显式
  拆分，不冻结寄存器对分配。
- `bool`、浮点、结构体、`void`、`nullptr` 不作为 `reg` operand；需要常量零时使用 `imm`。
- 立即数按目标语法渲染：AArch64/ARM32 使用 `#` 前缀，RISC-V32 不使用；十进制、无冗余
  前导零、负数使用 `-`。具体可表示范围由目标汇编器验证。
- operand 编号为：隐式 LHS 输出（若存在）→ `out`/`inout`（若存在）→ `in`。`inout` 只占用
  一个 operand，同时具有读和写语义。
- 同一输出目标不得重复出现；clobber 不得重复，不得与任何已分配 operand 寄存器重叠，不得
  声明保留寄存器。

### 5.5 placeholder 与托管标签

raw body 只支持两种编译器替换：

1. `%N`：引用按 §5.4 顺序编号的 operand，`N` 为十进制、无前导零。`%%` 表示字面量 `%`；
   其它 `%` 形式（包括 `%wN`、`%xN`、越界或非数字）报告 `TC_CE_ASM_OPERAND`。
2. `@@IDENT`：引用同一 asm 块内的托管标签。定义必须写成行首可选空白后的 `@@IDENT:`，
   同一块内唯一；引用必须在本块内解析。重复定义或未定义引用报告 `TC_CE_ASM_LABEL`。

后端把 `@@IDENT` 替换为按单元、指令、标签稳定顺序生成的唯一汇编符号。用户不得直接书写
`.L`、`L` 或其它可能与编译器冲突的标签；跨 asm 块跳转不属于语言契约。

### 5.6 `.volatile`、`.memory` 与控制流

- `.volatile`：不得删除；相对其它 volatile asm、`load.volatile`、`store.volatile` 和 I/O
  保持源序。非 volatile asm 仍可因输出未使用而被删除，但必须满足无 trap 且无可见效果。
- `.memory`：声明未知内存读写屏障。未声明 `.memory` 时，编译器假设 raw asm 不访问 TC
  内存；需要访问内存的代码必须声明，否则属于 unsafe UB。
- clobber、operand 与 `.memory` 是独立效果；`.volatile` 不隐含 `.memory`，`.memory` 不隐含
  `.volatile`。
- raw asm 必须正常落入下一条 TC 指令。块内可有托管标签和内部分支，但不得跳转到块外、
  修改 SP/FP/静态基址，或破坏目标 ABI 栈对齐后继续执行；违反属于 unsafe UB。
- raw asm 内可以出现目标调用，但必须由 raw asm 自行保存/恢复 `lr`/`ra` 并满足目标 ABI；
  此类调用不进入 TC 调用图、不检查抽象调用深度 `D`，也不得用于绕过 TC trap。违反属于
  unsafe UB。
- raw asm 不产生新的 TC trap。硬件异常、汇编器调用或平台故障按既有平台路径处理。

### 5.7 三 ISA 最小示例

AArch64：

```tc
@unsafe func tc_aarch64_add_one(x: int32) -> int32 then
    var y: int32 = asm.aarch64 in(x: reg) then
        add %0, %1, #1
    end
    return y
end
```

ARM32：

```tc
@unsafe func tc_arm32_add_one(x: int32) -> int32 then
    var y: int32 = asm.arm32 in(x: reg) then
        add %0, %1, #1
    end
    return y
end
```

RISC-V32：

```tc
@unsafe func tc_riscv32_add_one(x: int32) -> int32 then
    var y: int32 = asm.riscv32 in(x: reg) then
        add %0, %1, 1
    end
    return y
end
```

多输出与读改写：

```tc
@unsafe func tc_pair(x: int32) -> int32 then
    var y: int32 = copy int32, 0
    var z: int32 = copy int32, 0
    _ = asm.aarch64 out(y: reg, z: reg) in(x: reg) clobber(cc) then
        add %0, %2, #1
        add %1, %2, #2
    end
    return y
end

@unsafe func tc_add_five(x: int32) -> int32 then
    var y: int32 = copy int32, x
    _ = asm.arm32 inout(y: reg) in(5: imm) then
        add %0, %0, %1
    end
    return y
end
```

## 6. 前端契约

### 6.1 LEX/SYN

- LEX 在指令或 `var` 初始化器位置遇到 `asm .` 形态时进入 asm 头部扫描；头部按普通 Token
  处理，raw body 在首行 `then` 之后切换到原始行扫描，直到独立 `end` 行。
- parser 直接构造 `TcParseAsm`，保留目标 Token、`.volatile`/`.memory` 后缀、operand 的
  `reg`/`imm` 类别与名称/字段路径、clobber 标识符、每个 raw line 的起止 span 和 asm 整体 span。
- EBNF 接受 `IDENT` selector/operand 类别与 clause 序列；SEM 执行封闭集、顺序和唯一性检查，
  避免 `TC_CE_ASM_TARGET`/`TC_CE_ASM_OPERAND` 退化为通用 `TC_CE_SYNTAX`。
- raw body 不进入普通 Token 流，不参与注释、续行或关键字识别；LF/CRLF/CR 统一为 LF。
- `then` 后必须有换行；`end` 必须独占一行；缺少 `end` 报告 `TC_CE_MISSING_END`，其它结构
  错误使用 `TC_CE_SYNTAX`。主位置按标准 §13.5.1 的“首个非法 Token/字节”规则确定。

### 6.2 SEM 检查与首诊

SEM 必须缓冲同一模块内所有 asm 候选诊断，并按标准 §13.2 的模块序、源序、同位置专用码
规则选首诊。同一 asm 构造内部按以下顺序产生候选，前一项失败后不再产生依赖它的后续候选：

1. 目标选择器是否存在，以及是否匹配当前 profile；VM 能力检查先于目标匹配，分别产生
   `TC_CE_ASM_VM`/`TC_CE_ASM_TARGET`。
2. 安全上下文；复用 `TC_CE_UNSAFE_OPERATION`、`TC_CE_UNSAFE_CALL` 和
   `TC_CE_SAFE_VIOLATION`，不新增安全码。
3. CT 形态；复用 `TC_CE_CONST_FORM`，位置为初始化器中首个 asm 子表达式。
4. LHS/输出形态、clause 重复/类别顺序、数量、操作数形状、`reg`/`imm` 类别与目标寄存器
   容量；产生 `TC_CE_ASM_OPERAND`。可赋值 LHS 与 `out`/`inout` 冲突、或 `var` 初始化器含
   显式输出均属本项。
5. clobber 合法性、重复、保留寄存器与 operand 冲突；产生 `TC_CE_ASM_CLOBBER`。
6. `%N` placeholder 与 `@@IDENT` 标签；分别产生 `TC_CE_ASM_OPERAND`/
   `TC_CE_ASM_LABEL`。
7. `.volatile`/`.memory` 重复、乱序或其它效果冲突；产生 `TC_CE_ASM_EFFECT`。

operand 内部名称、可见性、字段、初始化和类型诊断仍使用既有代码，并优先于构造级 asm 诊断；
`inout` 的未初始化目标使用 `TC_CE_UNINITIALIZED`。asm 不改变既有 CFG、调用图或不可达代码
规则：`TC_ASM` 是普通非终止指令，raw body 的内部标签不进入 TC 标签命名空间。作为 `var`
初始化器时，正常返回后按 §5.2/§5.4 标记目标已初始化。

### 6.3 新增诊断码

0.0.50 新增 6 个 `TC_CE_*`，语言诊断总数由 80 增至 86；15 个 `TC_RE_*` 不变。

| 码 | 打印名 | 阶段 | 触发 | 主位置 |
| --- | --- | --- | --- | --- |
| `TC_CE_ASM_TARGET` | `AsmTarget` | SEM | selector 未知或与当前 AOT profile 不匹配 | selector Token |
| `TC_CE_ASM_OPERAND` | `AsmOperand` | SEM | LHS/输出形态、clause 重复/顺序/数量、operand 类别/类型/宽度、重复输出、寄存器容量或 `%N` 非法 | LHS/输出目标、clause 关键字、operand、`reg`/`imm` 或 raw 行中首个非法 `%` |
| `TC_CE_ASM_CLOBBER` | `AsmClobber` | SEM | clobber 未知、重复、保留或与 operand 冲突 | clobber 标识符 |
| `TC_CE_ASM_LABEL` | `AsmLabel` | SEM | 托管标签重复定义或引用未定义标签 | 第二个定义或首个未定义引用 |
| `TC_CE_ASM_VM` | `AsmVm` | SEM | VM 模式遇到内联汇编 | `asm` 助记符 |
| `TC_CE_ASM_EFFECT` | `AsmEffect` | SEM | `.volatile`/`.memory` 重复、乱序或其它效果冲突 | 冲突后缀 Token |

`TC_CE_ASM_VM` 是 0.0.50 对“VM/AOT 共享前端静态语义”的显式能力例外：执行模式是前端
能力输入，同一源在 VM 与 AOT 下可以产生不同诊断。除此之外，同一 profile 的 VM/AOT 前端
必须保持既有静态一致性。

### 6.4 诊断位置与行表

- asm 语句整体 span 从 `asm` 助记符到独立 `end` 行末；operand/clobber 诊断使用各自 Token。
- raw line span 保留原始 1 基行列；列按解码后的 ASCII 标量计，行终止符不计入下一行。
- placeholder 诊断定位到 raw line 中首个非法 `%`；标签诊断定位到 `@@` 后的标识符首字符。
- 行表必须能区分同一 `TC_ASM` 指令的不同 raw line；不得把所有行压成一条 span。

## 7. IR 契约

### 7.1 opcode 与 payload

源码 opcode 增加 `TC_ASM`，内部 IR 另增 `TC_INTRINSIC`。`TC_ASM` 的可赋值 LHS 是单一隐式
纯输出，LHS 为 `_` 时输出由 `out`/`inout` 列表指定；它不是 terminator。`TC_INTRINSIC` 的结果、
参数和效果由 registry 决定。

`TcInstr` 增加类型化 auxiliary 指针；既有字段顺序和语义不变，新增布局属于契约版本 2：

```c
typedef struct TcInstr {
    TcOpcode op;
    TcOpMode mode;
    const TcType *type;
    TcOperand dst;
    TcArg *args;
    size_t nargs;
    uint32_t *switch_targets;
    size_t ntargets;
    TcSpan span;
    const TcInstrAux *aux; /* non-NULL only for TC_ASM/TC_INTRINSIC */
} TcInstr;
```

`TcInstrAux` 对 `TC_ASM` 至少冻结以下只读内容：

| 字段 | 含义 |
| --- | --- |
| `target` | `TC_ASM_AARCH64`、`TC_ASM_ARM32`、`TC_ASM_RISCV32` |
| `flags` | `TC_ASM_VOLATILE`、`TC_ASM_MEMORY` 的固定位 |
| `text`、`text_size` | LF 规范化后的 raw body；不含头部 `then` 和独立 `end` 行 |
| `operands`、`operand_count` | 隐式/显式输出在前、输入在后的冻结 operand 列表 |
| `clobbers`、`clobber_count` | 标识符与目标相关规范化寄存器 ID |
| `labels`、`label_count` | 托管标签名、唯一符号后缀、定义/引用 raw line |
| `line_spans`、`line_count` | 每个 raw line 的独立 `TcSpan` 与文本偏移 |

`TcAsmOperand` 保存 `reg`/`imm` 类别、源操作数、隐式/显式输出、输入/读改写类别和源码
span；后端分配的物理寄存器不得写回 IR。`TC_INTRINSIC` 使用 `type`/`dst`/`args` 承载签名，
在 `aux` 中保存 `TcIntrinsicId`；不得复用 `TC_ASM` payload。

### 7.2 冻结与校验

IR 最终化必须验证：

- `TC_ASM` 的 target 与 profile 匹配，flags 只含冻结位，raw body 与 line span 数量一致；
- operand 编号连续，隐式/显式输出先于输入，`inout` 只占用一个 operand，clobber 不与
  operand 语义冲突；
- 所有 `%N` 与 `@@IDENT` 已在 SEM 解析，后端不得重新做名称解析；
- `TC_INTRINSIC` 的 ID、结果类型、参数类型和数量与 registry 精确一致；
- 未知 opcode、空 aux、悬垂指针、重复标签或越界 span 都是内部错误，退出 71。

IR 可打印、可定位、可冻结；raw body 是 opaque 字节串，不参与 CT、DI、类型推导或优化 pass。

### 7.3 文本打印

`--dump-ir` 对 `TC_ASM` 输出单行头部和编号 raw lines；头部打印目标、效果后缀、operand 类别
与clobber 标识符，raw body 按行打印且不改写指令。`TC_INTRINSIC` 打印为
`intrinsic.<registry-name>`，不打印私有 C 符号或地址。函数、operand、clobber、label 和 raw
line 顺序必须与源序一致，重复构建逐字节一致。IR 打印格式是观察接口，不是可解析输入格式。

### 7.4 linemap 扩展

`TcLineMap` 增加 asm raw line 索引：每条记录包含所属 `TcInstr`、raw line 序号、源码 span 和
文本偏移。查询接口必须支持“指令 + raw line”精确定位；既有非 asm 指令继续使用单 span。
AOT 调试发射器与 VM 调试地址合成共用该索引，不得各自重新扫描 raw body。

## 8. 后端契约

### 8.1 公共发射流程

三个后端消费同一份冻结 `TC_ASM`，按以下顺序发射：

1. 校验 profile、operand 数、`reg`/`imm` 类别、clobber 与保留寄存器；失败为内部错误 71。
2. 按隐式/显式输出在前、输入在后的顺序确定 operand 分配；被 clobber 占用的寄存器不参与分配。
3. 将 `inout`/输入 operand 读入分配寄存器；立即数按目标语法渲染。
4. 对 callee-saved clobber 发射保存序列，在 raw asm 后恢复；调用者可见 clobber 只影响
   编译器 live value 的溢出，不要求按 C ABI 保存。
5. 保证 SP 满足目标对齐，替换 `%N` 与 `@@IDENT`，原样发射 raw body。
6. 正常返回后写回纯输出/读改写输出；恢复 clobber 与编译器临时状态。
7. 按 §8.6 发射行表；汇编器失败时丢弃 staging 产物并返回 70。

物理寄存器分配是后端私有事实，不得修改 IR、优化报告或源码诊断。替代分配算法必须保持
相同输入下的确定结果，并满足 §8.2 的容量与冲突规则。

### 8.2 operand 寄存器与 clobber 矩阵

| profile | operand 分配池 | 容量 | 额外允许 clobber | callee-saved clobber 保存/恢复 | 保留寄存器 |
| --- | --- | ---: | --- | --- | --- |
| AArch64 | `x9`–`x15`；≤32 位渲染为 `w9`–`w15` | 7 | `x0`–`x8`、`x16`–`x17`、`cc`、`x19`–`x28` | `x19`–`x28` | `x18`、`x29(fp)`、`x30(lr)`、`x31(sp/zr)` |
| ARM32 | `r0`–`r3`、`r12` | 5 | `r0`–`r8`、`r10`–`r12`、`cc`、`r4`–`r8`、`r10`–`r11` | `r4`–`r8`、`r10`–`r11` | `r9(static base)`、`r13(sp)`、`r14(lr)`、`r15(pc)` |
| RISC-V32 | `t0`–`t2`、`t3`–`t6` | 7 | `a0`–`a7`、`t0`–`t6`、`s2`–`s11` | `s2`–`s11` | `ra`、`sp`、`gp`、`tp`、`s0(fp)`、`s1(ra)` |

- 分配按 operand 源序选择池中最低寄存器；clobber 集合先扣除，再分配 operand。
- SEM 使用同一确定性规则检查容量；容量不足或所有候选寄存器被 clobber 占用时报告
  `TC_CE_ASM_OPERAND`，不得留到后端随机选择。
- clobber 名称使用表中规范形式；AArch64 只接受 `xN` 和 `cc`，ARM32 只接受 `rN` 和
  `cc`，RISC-V32 只接受 ABI 名，不接受 `xN` 或 `cc`。
- `cc` 表示 AArch64 `NZCV` 或 ARM32 `APSR` 条件标志；RISC-V32 没有等价通用标志 clobber。
- raw body 直接书写保留寄存器不属于前端可解析错误，但编译器假设这些寄存器保持不变；
  违反属于 unsafe UB。后端不得为 raw body 中未声明的保留寄存器破坏提供补救。

### 8.3 保存、恢复与 live value

- callee-saved clobber 必须围绕 asm 块成对保存/恢复；若函数 prologue 已保存同一寄存器，
  可复用既有保存，但必须证明 asm 后的值仍满足函数出口要求。
- caller-saved clobber 可能破坏后端临时寄存器；所有跨 asm 存活的 TC 值必须位于栈、非
  clobber 寄存器或已在 asm 前溢出。不得假设 raw asm 只修改声明列表。
- `inout` 的旧值在 asm 前读入；隐式/纯输出在 asm 正常返回后提交。raw asm 不返回时按平台
  异常路径终止，不执行 TC 写回。
- 保存/恢复序列本身不得改变 trap span、调用深度、帧表 count 或 checked shadow。

### 8.4 栈对齐与固定状态

| profile | asm 块入口 SP 对齐 | 额外要求 |
| --- | ---: | --- |
| AArch64 | 16 字节 | 不得净修改 `sp`、`fp`、`lr`；调用须自行保存/恢复 `lr` 并满足 AAPCS64 |
| ARM32 | 8 字节 | 不得净修改 `sp`、`r9`、`lr`；调用须自行保存/恢复 `lr` 并满足 AAPCS32 |
| RISC-V32 | 16 字节 | 不得净修改 `sp`、`gp`、`tp`、`s0`、`s1`；调用须自行保存/恢复 `ra` 并满足 RISC-V ILP32 |

后端在 asm 前静态保证对齐，不为每次 asm 动态探测 SP。raw asm 必须保持 SP 和固定寄存器
不变；需要切换栈的代码不属于 0.0.50。

### 8.5 placeholder、标签与指令校验

- `%N` 替换为规范寄存器名或目标立即数；替换只做词法边界匹配，不解析指令语义。
- `@@IDENT` 替换为 `.Ltc_asm_<unit>_<instr>_<label>`；unit/instr/label 均使用稳定十进制
  ID，不使用源码路径、地址或哈希顺序。
- raw body 原样交给集成汇编器。汇编器拒绝未知指令、非法 operand、越界立即数或非法标签时，
  驱动返回 `TC_IMPL_UNAVAILABLE`（70），保留稳定工具链诊断，不发布部分产物。
- 汇编器错误不是 `TC_CE_*` 或 `TC_RE_*`；不得伪造语言诊断码。前端已覆盖的结构/目标/operand/
  clobber/label/effect 错误仍在 SEM 失败关闭。

### 8.6 行表、DWARF 与确定性

- 非 debug 构建只发射 raw body 和目标必需符号；`--debug` 为每个非空 raw line 发射 `.loc`，
  并为 asm 块起止发射 DWARF 行记录。
- 空 raw line 保留源码行号但不发射机器码行；托管标签行使用标签所在源码行。
- 行号偏移、raw line 序号和文本偏移必须由 §7.4 的统一索引提供，后端不得自行重算。
- `--debug` 不得改变非 debug 代码字节、寄存器分配、标签后缀或 section 布局。
- asm/ELF/flat 重复构建逐字节一致；跨根构建只允许既有路径归一化，不允许 raw body 或标签
  顺序变化。

## 9. 私有运行时 intrinsics

### 9.1 边界

intrinsics 是编译器与运行时之间的私有 IR 接口，不是 TC 源码语法。用户不能书写
`intrinsic` 语句、不能导入 intrinsic 名称、不能取得其地址；未知 ID 或签名不匹配是内部错误
71。私有符号不安装、不导出、不进入公开 ABI 文档，也不得被 C 宿主程序链接。

intrinsics 只允许由前端 IRgen、运行时内部 lowering 或编译器私有模块发射。M4 将既有核心
I/O 和平台出口迁移到该接口；源语言仍保留 `read`/`write`/`writeln`、`trap` 和正常终止语义。

### 9.2 0.0.50 registry

| ID | 语义签名摘要 | 效果 | 0.0.50 状态 |
| --- | --- | --- | --- |
| `TC_INTR_RT_IO_READ_INT` | `(tag) -> (status, bits)` | 输入；失败 `TC_RE_IO` | 活跃 |
| `TC_INTR_RT_IO_READ_F32` | `(tag) -> (status, bits)` | 输入；失败 `TC_RE_IO` | 活跃 |
| `TC_INTR_RT_IO_READ_F64` | `(tag) -> (status, bits)` | 输入；失败 `TC_RE_IO` | 活跃 |
| `TC_INTR_RT_IO_WRITE_INT` | `(tag, newline, bits) -> status` | 输出；all-or-nothing | 活跃 |
| `TC_INTR_RT_IO_WRITE_F32` | `(tag, newline, bits) -> status` | 输出；all-or-nothing | 活跃 |
| `TC_INTR_RT_IO_WRITE_F64` | `(tag, newline, bits) -> status` | 输出；all-or-nothing | 活跃 |
| `TC_INTR_RT_PLATFORM_EXIT` | `(code) -> noreturn` | 平台出口 | 活跃 |
| `TC_INTR_RT_PLATFORM_TRAP` | `(trap_code, line, column, file) -> noreturn` | 平台 trap | 活跃 |
| `TC_INTR_RT_HEAP_ALLOC` | `(size, align) -> (status, address)` | 堆分配 | 保留；0.0.50 禁止发射 |
| `TC_INTR_RT_HEAP_FREE` | `(address) -> status` | 堆释放 | 保留；0.0.50 禁止发射 |

registry 字段包括 ID、稳定名称、结果/参数类型、效果摘要、trap 集合、VM handler、AOT
lowering 与可用版本。字段顺序和枚举值属于契约版本 2；新增 ID 必须递增，不得复用或重排。

### 9.3 私有 ABI 与 VM/AOT 分发

活跃 intrinsics 使用私有 `tc_rt_i_*` 入口；C 签名沿用 0.0.48 私有 helper 的标量/位模式
约定，不引入公开类型或安装头文件。下列签名属于私有生成代码/运行时契约：

```c
int tc_rt_i_read_int(uint32_t tag, uint64_t *out_bits);
int tc_rt_i_read_float32(uint32_t tag, uint64_t *out_bits);
int tc_rt_i_read_float64(uint32_t tag, uint64_t *out_bits);
int tc_rt_i_write_int(uint32_t tag, uint32_t newline, uint64_t bits);
int tc_rt_i_write_float32(uint32_t tag, uint32_t newline, uint64_t bits);
int tc_rt_i_write_float64(uint32_t tag, uint32_t newline, uint64_t bits);
_Noreturn void tc_rt_i_platform_exit(uint32_t code);
_Noreturn void tc_rt_i_platform_trap(uint32_t code, uint32_t line,
                                    uint32_t column, const char *file);

/* Reserved for 0.0.51; no definition or call site is allowed in 0.0.50. */
int tc_rt_i_heap_alloc(uintptr_t size, uintptr_t align, uintptr_t *out_address);
int tc_rt_i_heap_free(uintptr_t address);
```

read/write 返回 0 表示成功，非零表示既有 I/O 失败；read 失败不得修改 `out_bits`。platform
trap 的 `code` 只接受 15 个 `TC_RE_*` 值。AArch64/ARM32/RISC-V32 分别按既有 C ABI 发射调用。

VM 对 `TC_INTRINSIC` 按 registry 分派到 `runtime/semantics.c`、`runtime/input.c`、
`runtime/format.c` 与平台 seam；AOT lowering 必须调用同一组语义实现。不得在 VM 或某一后端
复制第二套格式化、Token 解析、提交或 trap 逻辑。

intrinsics 的效果摘要进入优化与调度约束：I/O 保持源序，read 失败不提交目标，write 失败保持
all-or-nothing，platform trap/exit 不返回。0.0.50 仍是零 pass，但效果摘要必须冻结并被测试
消费。

### 9.4 堆 intrinsic 的保留边界

`TC_INTR_RT_HEAP_ALLOC`/`TC_INTR_RT_HEAP_FREE` 只冻结私有 ID 与原始 ABI，不定义 typed
对象、生命期、OOM、double-free、悬垂指针或标准库 API。0.0.50 内部若发射这两个 ID，必须
内部错误 71；不得链接占位实现或暴露给源码。0.0.51 在动态内存语义冻结后绑定 registry。

## 10. 构建、section、链接与 BSS

- 前端 asm 解析、IR、registry 和后端公共代码加入宿主编译器 `tc_core`，不得进入四个目标
  运行时归档。
- `TC_ASM` 不新增目标 section；raw body 使用调用函数当前 section。托管标签使用本地
  `.Ltc_asm_*` 符号，不进入全局符号表。
- raw body 可以引用已有目标符号；引用形成普通重定位并参与链接根集合。raw body 不得定义
  全局符号、`tc_*` 符号或 `.Ltc_*` 符号；未解析符号由链接器失败关闭。
- intrinsics 复用 0.0.48 的 io、scalar、core、platform 模块与 0.0.49 的 helper 路径；非 I/O
  程序不得因 registry 存在而拉入 format/input/arena，非浮点程序不得拉入 softfloat64。
- 保持 4 KiB 最大页、`--gc-sections`、`--icf=none`、精确 `KEEP` 根、RISC-V `--no-relax` 与
  `-msmall-data-limit=0`。raw asm 的外部符号引用按普通重定位保留。
- `.loc`、DWARF 和 linemap 只进入调试产物；`.debug_*` 不得进入 flat 或改变非 debug 字节。
- 不新增 BSS。asm 保存序列使用栈；intrinsics 不新增全局状态。帧表、双 arena 与输入状态
  容量保持 0.0.48/0.0.49 契约。

## 11. 验证映射

| 设计契约 | 测试入口/证据 |
| --- | --- |
| raw asm 语法、上下文关键字、目标与安全/CT/VM 拒绝 | `frontend.inline_asm`、`conformance.s12_inline_asm` |
| operand、clobber、placeholder、托管标签与效果 | `frontend.inline_asm`、`backend.asm_shape` |
| `TC_ASM`/`TC_INTRINSIC`、打印、冻结与行表 | `ir.asm_intrinsics`、`t1.observe` |
| 四 profile 汇编、链接、执行、ABI 与失败关闭 | `backend.asm_execution`、`conformance.s12_inline_asm` |
| 每 raw line 的 GDB、DWARF、linemap 与确定性 | `t2.debug`、`determinism.s12` |
| intrinsics registry、I/O/平台语义与 VM/AOT 一致 | `runtime.intrinsics`、S7/S8/S9/S10 既有套件 |
| 私有边界、heap 保留 ID 与无公共 ABI | `runtime.intrinsics`、`adversarial.inline_asm` |
| 依赖闭包、section、GC 根与 BSS 零回归 | `toolchain.runtime_layout`、`conformance.s11_artifact` |

fixture 目录与 case id 由 [TC 开发计划 0.0.50](../plans/TC开发计划-0.0.50.md) 附录 A 维护；设计
文档不重复 fixture 源码。

## 12. 实现约束与风险

- raw body 是 opaque 文本，编译器不能证明其任意指令效果；必须用约束、clobber、memory
  effect 和保留寄存器契约限制责任边界。
- `@pure`/`@readonly`/`@nounwind`/`@willreturn` 不会因 raw body 未见副作用而自动成立；优化器
  必须保持保守，实际承诺违反按 UB 处理。
- checked build 不为 raw asm 内部访问插入 TC 对象、边界或未初始化检查；raw asm 自行负责
  目标内存与栈安全。
- 32 位 operand 只支持 ≤32 位值；若后续需要 64 位寄存器对，必须单独冻结分配、对齐和
  ABI，不得在实现阶段隐式扩展。
- clobber 保存/恢复与函数既有 prologue 必须协调；不能重复保存导致栈预算回归，也不能省略
  必要保存破坏 callee-saved。
- 托管标签只能解决块内唯一性；外部符号引用仍可能与编译器符号冲突，必须通过命名契约和
  链接失败关闭控制。
- 行表从“一指令一 span”扩展为“一指令多 raw line”时，必须同步 VM 调试地址、AOT `.loc`、
  DWARF、linemap dump 和 GDB 断点，不得只改后端。
- intrinsics 不得形成第二套语义核；I/O 提交、Token、trap span 和平台出口必须复用既有实现。
- 堆 intrinsic 保留 ID 不得被误当成 0.0.50 已实现能力；任何内部发射都失败关闭。
- 汇编器错误、外部符号缺失、寄存器容量不足或目标不支持必须早失败，不得发布错误产物。

## 13. 0.0.51 及后续移交

- 0.0.51 在 typed 堆语义冻结后绑定 `TC_INTR_RT_HEAP_ALLOC`/`TC_INTR_RT_HEAP_FREE`，继续
  使用私有 IR registry，不公开 C ABI。
- 0.0.52 I/O 标准库通过 intrinsics 访问格式化、输入和平台能力；核心 I/O opcode 的 deprecated
  与兼容层策略不在 0.0.50 实现。
- 0.0.53 中断与平台能力可新增私有 platform intrinsics，但必须保持 registry 版本化、VM/AOT
  能力矩阵和失败关闭，不得借 intrinsics 公开宿主符号。
- 0.0.55 C 互操作必须在内联汇编、intrinsics、RTOS 与 ABI 稳定后另行冻结；0.0.50 的 raw asm
  不构成公开 FFI 或 C ABI 承诺。
