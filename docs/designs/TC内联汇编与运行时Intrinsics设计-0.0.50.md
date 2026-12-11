# TC 内联汇编与运行时 Intrinsics 设计 0.0.50

本文按三层组织：§1–§10 规定 0.0.50 的实现契约与内部边界；§11 只列验证映射；§12–§13
记录实现约束、风险与后续移交。开发阶段、测试体系和 G14 验收流程见
[TC 开发计划 0.0.50](../plans/TC开发计划-0.0.50.md)。本文在 0.0.49 基础上增加 AOT 内联汇编与
私有运行时 intrinsics，不改变公开 C ABI、平台区映射或既有程序的可观察语义。

## 0. 依据与范围

- 文档状态：冻结候选；0.0.50 的范围、版本、诊断、能力矩阵和退出条件在一致性验证后重新冻结。
- 交付基线：0.0.49 工具链与后端执行效率，G0–G13 已通过。
- 语言语义的权威来源为 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md)；
  本文与标准同步修订，FD 与 M0a 核对标准与本文一致性。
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
0.0.50 不在实施阶段保留 `OPEN` 验收项；当前修订项关闭并重新冻结后，M0a 只验证冻结决策，
不改变范围、阈值或报告契约。

### 0.2 继承的冻结契约

| 继承契约 | 来源 | 0.0.50 增量边界 |
| --- | --- | --- |
| CLI、退出码、输出身份、原子发布 | 0.0.47 工具链/工程模型 | 不新增公开开关；汇编器失败沿用 70，不发布部分产物 |
| linemap、DWARF、源级断点/单步 | 0.0.47 工具链 | 扩展为一条 asm IR 对应多个源码行，不改变既有行 |
| 运行时模块、私有 helper、section、GC 根 | 0.0.48 运行时模块化 | intrinsics 复用既有模块；不得拉回已隔离的禁止依赖 |
| 帧表、双 arena、输入缓冲 | 0.0.48 运行时模块化 | 容量、对齐和依赖方向不变 |
| 后端能力、帧/调用、浮点快速路径 | 0.0.49 后端效率 | 内联汇编只增加 opaque 边界，不修改既有 lowering |
| 确定性与零 pass | 0.0.47–0.0.49 | 寄存器分配、标签和 asm 输出必须确定；不引入 IR pass |
| 公开 ABI | AAPCS64/AAPCS32（ARM ABI 2024Q3）/RISC-V ELF psABI v1.0 ILP32 | 不变；私有 intrinsics 只冻结 IR registry，helper 调用方式为实现细节 |

任何与本表冲突的 0.0.50 设计都必须先修订对应基线文档并重新冻结，不得隐性覆盖。

### 0.3 raw asm 信任边界

raw asm 是 AOT-only、unsafe 的目标指令块，不是完整的汇编程序。TC 编译器保留对符号、
section、调试信息、文件访问、宏/条件汇编和目标状态控制权。0.0.50 的 raw body 只允许：

- 目标指令；
- 目标汇编器行注释；
- `@@IDENT:` 托管标签及其引用。

raw body 禁止 directive、数据定义、点号符号候选定义与引用、数值局部标签、`;` 语句分隔符与
`/* ... */` 块注释，禁止其它标识符标签定义、非标签符号定义/赋值和编译器保留符号引用。所有
点号符号候选引用统一按 `TC_CE_ASM_SYMBOL` 拒绝；编译器生成的本地标签统一使用 `.Ltc_` 保留
命名空间。directive 检查覆盖物理行首以及合法托管标签或数值标签定义之后的语句前缀；数值标签
本身仍在 SEM 拒绝。placeholder、托管标签和保留前缀的 Token 边界按 §5.2/§5.5 封闭；FP/SIMD
数据寄存器在 asm 入口/出口属于保留状态，0.0.50 不提供其 clobber 类，临时使用必须由 raw asm
自行保存并恢复。该边界是 `CONTRACT`，不是实现建议；违反时按 §6.3 失败关闭。

## 1. 目标与约束

0.0.50 提供受控的 AOT 系统编程逃逸口，并为后续标准库建立不暴露公共 C ABI 的运行时接口。
实现必须满足：

1. **显式 unsafe**：内联汇编只能出现在 `@unsafe`、`@fast` 函数体或 `unsafe` 块；安全代码
   与 `@safe` 函数按既有安全诊断拒绝。
2. **AOT-only**：四个 AOT profile 按目标选择器支持；VM 在 SEM 能力检查阶段明确拒绝，不
   尝试解释 raw asm。
3. **禁用 CT**：内联汇编不得出现在 `const`/`static var` 初始化器或任何 `const_expr`。
4. **语法有界**：只支持本文冻结的 raw block、operand、clobber、volatile、memory effect 与
   `@@IDENT` 托管标签；不追求完整 GNU/LLVM inline asm 兼容集。
5. **编译器托管汇编器能力**：raw body 不得使用 directive、宏、条件汇编、文件包含、section
   切换、符号定义或调试 directive；不得引用编译器保留符号命名空间。
6. **opaque 但可验证**：前端验证结构、目标、操作数、标签和效果；后端与集成汇编器验证目标
   指令。无法识别的汇编器错误失败关闭，不得静默发射错误代码。
7. **确定发射**：相同源、profile、构建与优化级别产生相同 asm、ELF、flat、行表和调试信息；
   标签唯一化不得使用地址、随机数或哈希遍历顺序。
8. **编译器状态完整**：clobber、栈对齐、固定寄存器、调用深度、帧表、checked shadow、返回地址
   与浮点控制/状态寄存器不得被 raw asm 破坏；违反保留状态约定属于 unsafe UB。
9. **调试可定位**：raw asm 的每个源码行保留独立 span；`--debug` 为可执行行发射 `.loc` 和
   DWARF 行记录，不改变非 debug 代码字节。raw body 不得自行发射 `.loc`/`.file`/`.cfi_*`。
10. **intrinsics 私有**：运行时 intrinsics 只由前端、IR 与运行时内部发射，没有源码级公开语法、
    公共符号或公共 C ABI；raw asm 不得引用 `tc_rt_i_*` 等私有入口；VM 与 AOT 共用同一语义核。
11. **失败关闭**：安全、目标、operand、clobber、label、效果、IR、汇编器、链接器或资源错误
    均不得发布部分 asm/obj/elf/flat 或伪装成既有语言 trap。

## 2. 非目标

- 不引入 SSA、regalloc、内联、指令调度、向量化或完整优化器。
- 不实现公开 `extern "C"`、FFI、C 宿主库、嵌入 API 或公共 runtime 符号。
- 不实现 0.0.51 的 typed `alloc/free`、GC、引用计数、finalizer 或自动回收；堆 intrinsics
  只冻结私有 ID 与 IR 签名，不在 0.0.50 执行。
- 不支持浮点、向量、结构体、内存约束 `m`、early-clobber、通用约束表达式或目标相关的
  复杂约束修饰符；需要时由 unsafe 代码显式拆分或使用寄存器传送。
- 不支持任何汇编器 directive，包括 `.include`、`.incbin`、`.section`、`.globl`、`.loc`、
  `.macro`、条件汇编、数据定义和架构/ABI 切换 directive。
- 不支持非托管标识符标签或数值局部标签；只允许 `@@IDENT:` 托管标签。
- 不支持 asm 改变 TC 控制流、跨 asm 块跳转、读取编译器保留寄存器、修改浮点控制/状态寄存器
  或破坏栈对齐后继续执行。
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
| 语言诊断码 | 87 | 72 个 `TC_CE_*` + 15 个 `TC_RE_*`；新增 7 个 asm 专用码 |
| 运行时 trap | 15 | 不新增 `TC_RE_*` |
| 公开 C/TC ABI | 不变 | AAPCS64/AAPCS32（ARM ABI 2024Q3）、RISC-V ELF psABI v1.0 ILP32 soft-float |
| 私有 intrinsics registry | 按 §9 冻结 | 只链接私有 `tc_core`/目标运行时，不安装不导出 |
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
| FD | 文档/套件名/验收命令/87 码追溯、fixture/manifest 草案、三 ISA 独立探针 | 三份文档候选评审 | 冻结前静态门禁全部通过 |
| M0a | FD 复跑、正式工具链可行性、B0 与观察协议 | FD 通过，三份文档冻结 | 外部探针通过；不验证尚未实现的产品行为 |
| M0b | 前端/IR/后端接口骨架、intrinsics registry、B0、CTest 骨架 | M0a | 既有程序与产物零回归；新断言可在旧实现上失败 |
| M1 | raw asm LEX/SYN/SEM、安全/目标/CT/VM 诊断 | M0b | 前端正负向矩阵与首诊顺序通过 |
| M2 | `TC_ASM`/`TC_INTRINSIC`、打印、冻结、行表 | M1 | IR 形状、确定性、dump 与行表通过 |
| M3 | 三后端 operand/clobber/label/栈对齐/汇编器验证 | M2 | 四 profile asm 汇编、链接、执行与调试通过 |
| M4 | intrinsics 迁移、VM/AOT 集成、对抗与 G14 | M3 | 完整 CTest、无 SKIP、对抗全部杀死、发布门禁通过 |

FD 与 M0a 不得修改产品源码、目标运行时或既有 lowering；M0b 可新增不参与 lowering 的接口和
测试骨架，但不得改变既有产品行为。前端、IR、后端、调试与 intrinsics 产品行为分别由 M1–M4
实现和验证。M1–M4 每阶段先保存阶段报告；出现语义、ABI、checked、调试、确定性或既有产物回归
时停止并回退该阶段改动。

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
output_list    = [ output_spec , { "," , output_spec } ] ;
output_spec    = ( assignable | DISCARD ) , ":" , IDENT ;  /* SEM 类别仅 reg，目标不可为 _ */
input_clause   = "in" , "(" , input_list , ")" ;
input_list     = [ input_spec , { "," , input_spec } ] ;
input_spec     = value , ":" , IDENT ;  /* SEM 封闭集：reg/imm */
operand_class  = IDENT ;
clobber_clause = "clobber" , "(" , clobber_list , ")" ;
clobber_list   = [ IDENT , { "," , IDENT } ] ;
raw_asm_line   = raw_asm_content , NL ;
```

- clause 顺序固定为 `out`、`inout`、`in`、`clobber`；每类最多出现一次。空参数列表、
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

raw asm 行不做 TC 注释、记号化或大小写转换；目标汇编器负责解释目标指令和行注释。
TC 只保留字节并规范化 LF、CRLF、CR 为 LF。raw body 必须为 ASCII；NUL、非 ASCII、缺少
`end` 或 `end` 后存在非空白 Token 分别按标准 §7.2 诊断。独立 `end` 行的识别规则是去掉
行首和行尾空格/Tab 并移除可选 TC 行注释后整行恰为 `end`；出现其它 Token 时报告
`TC_CE_SYNTAX`。

raw body 只允许目标指令、目标汇编器行注释和 `@@IDENT:` 托管标签。对每个物理行，先跳过
空格/Tab，再重复跳过 `@@IDENT:` 或 `[0-9]+[ \t]*:` 标签定义及随后空格/Tab，以检查后续语句前缀；
若下一个字符为 `.`，报告 `TC_CE_SYNTAX`，位置见标准 §13.5.1。该规则覆盖 `1: .incbin`、
`1 : .incbin`、`1\t: .section`、`@@L: .section` 和多个标签后的 directive。数值标签冒号前允许
空格/Tab 仅用于继续扫描，不代表接受数值标签；数值标签定义本身仍在 SEM 按 §5.5 拒绝。`;`、
`/*`、`*/` 在 raw body 中一律报告 `TC_CE_SYNTAX`；0.0.50 不接受目标语句分隔符、块注释、数值
局部标签或其它非托管标签。非托管标签与符号赋值的 SEM 规则见 §5.5。上述扫描仍不解析目标
注释、字符串或指令操作数。

### 5.2 上下文关键字与词法

- `asm` 只在指令或 `var` 初始化器位置且后跟 `.` 目标选择器时作为助记符；其它位置仍按
  `IDENT` 解析。
- `reg`、`imm`、`out`、`inout`、`in`、`clobber` 只在 asm 头部固定位置具有特殊含义。
- `.volatile`/`.memory` 是 asm 专用后缀，不是独立表达式关键字。
- 0.0.50 不为 asm 引入 `STRING`、字符串字面量、引号 constraint 或 `{`/`}` 定界符。
- raw body 中的 `%` 与 `@@` 由 §5.5 的替换规则解释，不由 TC 词法层预先拆分。
- `%N`、`%%`、`@@IDENT`、点号符号候选、保留符号、数值标签引用以及 `;`/块注释 Token 扫描对
  raw body 全文盲目执行；注释或字符串中的相同 Token 也参与检查。数值标签引用 Token 定义为
  `[0-9]+[fFbB]`，且前后字符均不得为 ASCII 字母、数字、下划线、`#`、`$` 或 `.`；命中时
  报告 `TC_CE_ASM_LABEL`，位置见标准 §13.5.1。placeholder、托管标签和保留前缀的边界按 §5.5；
  directive 检查按 §5.1 的语句前缀规则执行，不解析目标注释、字符串或指令操作数。字面量 `%`
  必须写成 `%%`；0.0.50 不支持字面量 `@@`。

### 5.3 目标选择器与能力矩阵

| selector | 匹配 profile | W | 0.0.50 能力 |
| --- | --- | ---: | --- |
| `aarch64` | `aarch64-linux-user`、`aarch64-baremetal` | 64 | 支持；operand 分配池与 clobber 矩阵见 §8.2 |
| `arm32` | `arm32-baremetal` | 32 | 支持；operand 分配池与 clobber 矩阵见 §8.2 |
| `riscv32` | `riscv32-baremetal` | 32 | 支持；operand 分配池与 clobber 矩阵见 §8.2 |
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
| 纯输出 | `out(y: reg, z: reg)` | LHS 必须为 `_`；目标必须已确定初始化；正常返回后写回，不改变 DI |
| 读改写输出 | `inout(y: reg, z: reg)` | LHS 必须为 `_`；目标必须已确定初始化；asm 前读入、正常返回后写回 |
| 寄存器输入 | `in(x: reg)` | 接受允许宽度的整数/指针/`fnptr` |
| 立即数输入 | `in(5: imm)` | 接受整数字面量或整数 const；不占用寄存器 |
| clobber | `clobber(x9, cc)` | 目标相关封闭表；先从 operand 分配池扣除，再分配 operand |

- AArch64 `reg` 接受 8/16/32/64 位整数、`ptr<T>`、`fnptr`；32 位视图使用对应 `wN`。
- ARM32/RISC-V32 `reg` 只接受不超过 32 位的整数、`ptr<T>`、`fnptr`；64 位值必须由源码显式
  拆分，不冻结寄存器对分配。
- `bool`、浮点、结构体、`void`、`nullptr` 不作为 `reg` operand；需要常量零时使用 `imm`。
- `imm` 字面量沿用 `cast` 的源类型规则：无后缀整数按 `int64`，必须在 int64 范围；`u`/`U`
  按 `uint64`；负数字面量按 `int64`。整数 const 保留其声明类型和值。非整数 const 报告
  `TC_CE_ASM_OPERAND`；字面量超源类型范围仍优先报告 `TC_CE_LITERAL_RANGE`。
- `imm_value` 保存 64 位二进制补码位模式：无符号值和非负有符号值零扩展至 64 位，负有符号值
  符号扩展至 64 位；`imm_type` 保留源类型与符号性。后端按源类型的数学值渲染十进制立即数，
  不得把 `imm_value` 直接当无符号数值渲染。
- 立即数按目标语法渲染：AArch64/ARM32 使用 `#` 前缀，RISC-V32 不使用；十进制、无冗余
  前导零、负数使用 `-`。具体可表示范围由目标汇编器验证。
- operand 编号为：隐式 LHS 输出（若存在）→ `out`/`inout`（若存在）→ `in`。`inout` 只占用
  一个 operand，同时具有读和写语义；`imm` 不占用寄存器。
- 所有输入按 operand 编号从左到右读取；所有输出在 raw asm 正常返回后按 operand 编号从左到右
  提交。raw asm 不返回时不提交任何输出。纯输出寄存器在进入 raw asm 前按目标宽度确定性清零；
  `inout` 寄存器使用对应输入值。raw asm 未写纯输出寄存器时提交该零值。
- 输出目标按解析后的存储对象路径检查：不得重复，且任一目标不得是另一目标的前缀。整体结构体
  与其字段同时作为输出、或同一字段经不同路径重复出现，均报告 `TC_CE_ASM_OPERAND`。
- 合法 clobber 集合等于 operand 分配池与 §8.2 额外允许集合的并集。clobber 不得重复、不得声明
  保留寄存器；分配时先扣除 clobber，再按 operand 编号取最低可用寄存器。容量必须满足
  `required_reg_operands <= |operand_pool - clobbers|`；没有 `reg` operand 时，即使全池被 clobber
  也不构成容量错误。若实现仍产生 clobber 与 operand 重叠，属于内部错误 71，而不是用户诊断。

### 5.5 placeholder 与托管标签

raw body 只支持两种编译器替换：

1. `%N`：引用按 §5.4 顺序编号的 operand，`N` 为 `0` 或 `[1-9][0-9]*`，且 `N` 后不得紧跟
   ASCII 字母、数字或下划线。`%%` 消耗两个字符并表示字面量 `%`；越界、前导零、`%N` 后紧跟
   标识符字符，以及其它 `%` 形式报告 `TC_CE_ASM_OPERAND`，位置见标准 §13.5.1。`%%%0` 解析为
   `%%` 后接 `%0`。
2. `@@IDENT`：引用同一 asm 块内的托管标签。语句前缀允许零个或多个 `@@IDENT:` 定义，定义中
   `IDENT` 与 `:` 之间不得有空白；引用必须在本块内解析。重复定义、未定义引用、语句前缀
   `@@IDENT [ \t]* :` 的非精确形式，以及任何 malformed `@@` 均报告 `TC_CE_ASM_LABEL`。

本节的 `IDENT` 采用标准 §15.2 的 ASCII 标识符形状，`[ \t]` 只表示空格/Tab。`@@IDENT` 的
`IDENT` 后不得紧跟 ASCII 字母、数字、下划线、`.`、`$`、`#` 或 `@`。所有 asm 诊断位置以标准
§13.5.1 为准。合法托管标签可与其后的一条目标指令共存，但不得后接 directive。非托管标签
定义、数值标签和符号赋值按以下封闭规则处理：

- 跳过合法托管标签后，语句前缀匹配 `IDENT [ \t]* :` 时报告 `TC_CE_ASM_LABEL`；该规则覆盖
  `foo:`、`foo :` 和 `foo\t:`。
- 语句前缀匹配 `[0-9]+[ \t]*:` 时报告 `TC_CE_ASM_LABEL`；数值标签引用按 §5.2 的盲扫描规则
  拒绝。冒号前空格/Tab 不改变数值标签的拒绝结果。
- 语句前缀中的点号符号候选标签定义按 §5.1 的 directive 规则报告 `TC_CE_SYNTAX`。raw body 中
  所有点号符号候选引用统一报告 `TC_CE_ASM_SYMBOL`。
- 跳过合法托管标签后，语句前缀匹配 `IDENT [ \t]* =` 时报告 `TC_CE_ASM_SYMBOL`。其它无法由
  上述词法规则识别的符号定义不承诺 SEM 诊断；若汇编后对象审计发现 `RawAsmDefs` 非空，按
  §8.5 失败关闭。

后端把 `@@IDENT` 替换为按单元、指令、标签稳定顺序生成的唯一汇编符号。编译器生成的本地标签
统一使用 `.Ltc_` 保留命名空间；raw asm 保留命名空间闭集为 `tc_`、`__tc_`、`.Ltc_`，`tc_rt_*`、
`tc_rt_i_*`、`tc_function_*` 是 `tc_` 的子集示例，不构成额外开放集合。点号符号候选匹配
`\.[A-Za-z0-9_.$]*`，即由 `.` 后跟零个或多个 ASCII 字母、数字、下划线、`.` 或 `$` 组成；其
前一字符不得为 ASCII 字母、数字、下划线、`.` 或 `$`。因此 `.5` 与孤立 `.` 均属于被拒绝的候选；
raw asm 中的浮点字面量必须写为带前导零的形式（例如 `0.5`），不得写为 `.5`。保留前缀从符号
候选边界开始匹配。点号符号候选与保留前缀扫描对 raw body 全文盲目执行，注释、字符串、relocation
操作数和 `@@IDENT` 中的 `IDENT` 也参与检查。同一位置同时命中多种 asm 专用码时，优先级固定为
`TC_CE_ASM_LABEL` → `TC_CE_ASM_SYMBOL` → `TC_CE_ASM_OPERAND`。跨 asm 块跳转不属于语言契约。

### 5.6 `.volatile`、`.memory` 与控制流

- `.volatile`：不得删除；相对其它 volatile asm、`load.volatile`、`store.volatile` 和 I/O
  保持源序。0.0.50 保持零 pass，不删除任何 `TC_ASM`；未来优化器只有证明无 trap、无输出且无内存/
  平台效果时，才可删除非 volatile asm。
- `.memory`：声明未知内存读写屏障。未声明 `.memory` 时，编译器假设 raw asm 不访问 TC
  内存；需要访问内存的代码必须声明，否则属于 unsafe UB。
- clobber、operand 与 `.memory` 是独立效果；`.volatile` 不隐含 `.memory`，`.memory` 不隐含
  `.volatile`。
- raw asm 必须正常落入下一条 TC 指令。块内可有 `@@IDENT` 托管标签和内部分支，但不得跳转到
  块外、净修改 SP/FP/静态基址/浮点控制与状态寄存器，或破坏目标 ABI 栈对齐后继续执行。临时
  使用浮点控制/状态寄存器必须由 raw asm 自行保存并在返回前恢复；FP/SIMD 数据寄存器在入口/
  出口必须保持原值，临时使用（包括内部分支调用造成的破坏）也必须自行保存并恢复。违反属于
  unsafe UB。
- raw asm 内可以出现目标调用，但必须由 raw asm 自行保存/恢复返回地址寄存器 `lr`/`ra` 并满足
  目标 ABI。调用期间所有 output/inout operand 寄存器必须由 raw asm 自行保存并恢复；input
  operand 若在调用后仍需使用，也由 raw asm 自行保存并恢复。clobber 列表描述 asm 块入口/出口
  的寄存器差异，不用于声明与 operand 重叠的块内临时破坏。此类调用不进入 TC 调用图、不检查抽象
  调用深度 `D`，也不得用于绕过 TC trap。返回值寄存器 `x0`/`x1`、`r0`/`r1`、`a0`/`a1` 按 §8.2 的
  clobber 矩阵处理，不得与返回地址寄存器混淆。违反属于 unsafe UB。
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
- EBNF 接受 `IDENT` selector/operand 类别与 clause 序列，并允许空参数列表进入 SEM；SEM
  执行封闭集、顺序、数量、唯一性和输出重叠检查，避免 `TC_CE_ASM_TARGET`/
  `TC_CE_ASM_OPERAND` 退化为通用 `TC_CE_SYNTAX`。
- raw body 不进入普通 Token 流，不参与 TC 注释、续行或关键字识别；LF/CRLF/CR 统一为 LF。
- raw body 的 directive 按 §5.1 扫描物理行首以及合法托管标签或数值标签定义后的语句前缀，
  数值标签定义包括冒号前空格/Tab 变体；命中时报告 `TC_CE_SYNTAX`，位置见标准 §13.5.1。`;`、
  `/*`、`*/` 同样报告 `TC_CE_SYNTAX`。非托管标签定义、数值标签定义/引用留待 SEM 报告
  `TC_CE_ASM_LABEL`；点号符号候选、保留命名空间引用与语句前缀符号赋值留待 SEM 报告
  `TC_CE_ASM_SYMBOL`。其它符号定义由 §8.5 对象审计兜底。
- `then` 后必须有换行；`end` 行去掉行首和行尾空格/Tab 后必须恰为 `end`，其后允许 TC 行注释。
  `end` 后出现其它 Token 报告 `TC_CE_SYNTAX`；缺少 `end` 报告 `TC_CE_MISSING_END`。主位置按
  标准 §13.5.1 的“首个非法 Token/字节”规则确定。

### 6.2 SEM 检查与首诊

SEM 必须缓冲同一模块内所有 asm 候选诊断，并按标准 §13.2 的模块序、源序、同位置专用码
规则选首诊。同一 asm 构造内部按以下顺序产生候选，前一项失败后不再生成依赖它的后续候选：

1. VM 能力与目标选择器；VM 模式先报告 `TC_CE_ASM_VM`，AOT 模式再检查 selector 并报告
   `TC_CE_ASM_TARGET`。
2. 安全上下文；函数体或 `#program` 顶层中的 asm 复用 `TC_CE_UNSAFE_OPERATION` 和
   `TC_CE_SAFE_VIOLATION`，不新增安全码。模块级 `const`/`static var` 初始化器跳过本项。
3. CT 形态；复用 `TC_CE_CONST_FORM`，位置见标准 §13.5.1。
4. operand 内部名称、可见性、字段、DI、字面量和类型；继续使用既有诊断码。
5. clobber 未知、重复或保留寄存器；产生 `TC_CE_ASM_CLOBBER`。容量检查使用本项验证后的
   clobber 集合。
6. LHS/输出形态、空 clause、clause 重复/乱序、重复或前缀重叠输出、`reg`/`imm` 类别与目标
   寄存器容量；产生 `TC_CE_ASM_OPERAND`。可赋值 LHS 与 `out`/`inout` 冲突、或 `var` 初始化器
   含显式输出均属本项。clobber 与 operand 分配重叠属于后端内部错误 71。
7. `%N` placeholder、托管标签、非托管标签、数值标签定义/引用、点号符号候选、保留符号引用和
   语句前缀符号赋值；分别产生 `TC_CE_ASM_OPERAND`、`TC_CE_ASM_LABEL` 或 `TC_CE_ASM_SYMBOL`。同一位置
   优先级固定为 `TC_CE_ASM_LABEL` → `TC_CE_ASM_SYMBOL` → `TC_CE_ASM_OPERAND`。其它符号
   定义由 §8.5 对象审计兜底。
8. `.volatile`/`.memory` 重复或乱序；产生 `TC_CE_ASM_EFFECT`。

第 1–3 项的 VM/目标、安全与 CT 形态诊断均以 `asm` 助记符为主位置，按上述顺序选择同位置
首诊；其它诊断保留各自 Token 位置。不同 asm 构造仍按标准 §13.2 的文件、行、列排序。`out` 与
`inout` 目标的未初始化检查使用 `TC_CE_UNINITIALIZED`；`out` 不改变 DI，只有 `var` 初始化器中的
asm 在正常返回后标记目标已初始化。asm 不改变既有 CFG、调用图或不可达代码规则：`TC_ASM` 是
普通非终止指令，raw body 的内部标签不进入 TC 标签命名空间。

在 raw body 词法/结构检查通过后，组合情形的首诊固定为：VM + safe/`@safe` asm 报告
`TC_CE_ASM_VM`；AOT + unknown target + safe/CT asm 先报告 `TC_CE_ASM_TARGET`；target 合法且
处于函数体或 `#program` 顶层的 safe/CT 上下文时先报告安全诊断，再报告 `TC_CE_CONST_FORM`；
模块级 `const`/`static var` 初始化器直接报告 `TC_CE_CONST_FORM`。

### 6.3 新增诊断码

0.0.50 新增 7 个 `TC_CE_*`，语言诊断总数由 80 增至 87；15 个 `TC_RE_*` 不变。

| 码 | 打印名 | 阶段 | 触发 | 主位置 |
| --- | --- | --- | --- | --- |
| `TC_CE_ASM_TARGET` | `AsmTarget` | SEM | selector 未知或与当前 AOT profile 不匹配 | `asm` 助记符 |
| `TC_CE_ASM_OPERAND` | `AsmOperand` | SEM | LHS/输出形态、空 clause、clause 重复/顺序、operand 类别/类型/宽度、重复或前缀重叠输出、寄存器容量或 `%N` 非法 | LHS/输出目标、clause 关键字、operand、`reg`/`imm`、raw 行中首个非法 `%`、第二个重叠输出目标；容量定位 `asm` 助记符 |
| `TC_CE_ASM_CLOBBER` | `AsmClobber` | SEM | clobber 未知、重复或保留寄存器 | clobber 标识符 |
| `TC_CE_ASM_LABEL` | `AsmLabel` | SEM | 托管标签重复定义或引用未定义标签、malformed `@@`、数值局部标签定义/引用，或非托管标识符标签定义 | 第二个定义、首个未定义引用、malformed `@@` 的首个 `@`、数值标签定义/引用的首个数字，或非法标签标识符 |
| `TC_CE_ASM_SYMBOL` | `AsmSymbol` | SEM | raw asm 引用点号符号候选（包括 `.L*` 与 section symbol）或编译器保留命名空间，或语句前缀符号赋值 | raw 行中点号符号候选或保留前缀的首字符，或符号赋值 LHS |
| `TC_CE_ASM_VM` | `AsmVm` | SEM | VM 模式遇到内联汇编 | `asm` 助记符 |
| `TC_CE_ASM_EFFECT` | `AsmEffect` | SEM | `.volatile`/`.memory` 重复或乱序 | 冲突后缀 Token |

`TC_CE_ASM_VM` 是 0.0.50 对“VM/AOT 共享前端静态语义”的显式能力例外：执行模式是前端
能力输入，同一源在 VM 与 AOT 下可以产生不同诊断。除此之外，同一 profile 的 VM/AOT 前端
必须保持既有静态一致性。

### 6.4 诊断位置与行表

- asm 语句整体 span 从 `asm` 助记符到独立 `end` 行末；operand/clobber 诊断使用各自 Token。
- raw line span 保留原始 1 基行列；列按解码后的 ASCII 标量计，行终止符不计入下一行。
- 全部诊断主位置以标准 §13.5.1 为唯一权威；本节不重复设置位置索引。
- 行表必须能区分同一 `TC_ASM` 指令的不同 raw line；不得把所有行压成一条 span。

## 7. IR 契约

### 7.1 opcode 与 payload

源码 opcode 增加 `TC_ASM`，内部 IR 另增 `TC_INTRINSIC`。二者依次追加在现有 `TcOpcode` 末尾、
`TC_OPCODE_COUNT` 之前，既有 opcode 数值不变。`TC_ASM` 不是 terminator；`TC_INTRINSIC` 的
terminator 属性由 registry 的 `noreturn` 字段决定，不能只按 opcode 判定。

`TcInstr` 增加类型化 auxiliary 指针；既有字段顺序和语义不变，新增布局属于契约版本 2：

```c
typedef enum TcAsmTarget {
    TC_ASM_AARCH64 = 0,
    TC_ASM_ARM32 = 1,
    TC_ASM_RISCV32 = 2
} TcAsmTarget;

typedef enum TcAsmFlags {
    TC_ASM_VOLATILE = 1u << 0,
    TC_ASM_MEMORY   = 1u << 1
} TcAsmFlags;

typedef enum TcAsmOperandClass {
    TC_ASM_OPERAND_REG = 0,
    TC_ASM_OPERAND_IMM = 1
} TcAsmOperandClass;

typedef enum TcAsmOperandDirection {
    TC_ASM_OPERAND_OUTPUT = 0,
    TC_ASM_OPERAND_INOUT  = 1,
    TC_ASM_OPERAND_INPUT  = 2
} TcAsmOperandDirection;

typedef enum TcIntrinsicId {
    TC_INTR_RT_IO_READ_INT = 0,
    TC_INTR_RT_IO_READ_F32 = 1,
    TC_INTR_RT_IO_READ_F64 = 2,
    TC_INTR_RT_IO_WRITE_INT = 3,
    TC_INTR_RT_IO_WRITE_F32 = 4,
    TC_INTR_RT_IO_WRITE_F64 = 5,
    TC_INTR_RT_PLATFORM_EXIT = 6,
    TC_INTR_RT_PLATFORM_TRAP = 7,
    TC_INTR_RT_HEAP_ALLOC = 8,
    TC_INTR_RT_HEAP_FREE = 9,
    TC_INTRINSIC_ID_COUNT = 10
} TcIntrinsicId;

#define TC_ASM_NO_OBJECT UINT32_MAX

typedef struct TcAsmOperand {
    TcAsmOperandClass cls;
    TcAsmOperandDirection dir;
    TcOperand src;             /* input/inout source; TC_OP_DISCARD for pure output */
    const TcType *type;        /* reg operand value type; NULL for imm */
    const TcType *imm_type;    /* source type; non-NULL only for imm */
    uint64_t imm_value;        /* canonical 64-bit two's-complement bit pattern */
    uint32_t object_id;        /* output/inout object; TC_ASM_NO_OBJECT otherwise */
    TcSpan span;
} TcAsmOperand;

typedef struct TcAsmClobber {
    const char *name;
    uint32_t reg_id;           /* xN/rN/architectural register number; cc=UINT32_MAX */
    TcSpan span;
} TcAsmClobber;

typedef struct TcAsmLabel {
    const char *name;
    uint32_t symbol_suffix;    /* stable decimal suffix */
    uint32_t def_line;         /* raw line index; UINT32_MAX if undefined */
    uint32_t first_ref_line;   /* raw line index; UINT32_MAX if unused */
} TcAsmLabel;

typedef struct TcAsmLineSpan {
    TcSpan span;
    size_t text_offset;        /* byte offset into LF-normalized text */
} TcAsmLineSpan;

typedef enum TcInstrAuxKind {
    TC_INSTR_AUX_ASM = 0,
    TC_INSTR_AUX_INTRINSIC = 1
} TcInstrAuxKind;

typedef struct TcInstrAux {
    TcInstrAuxKind kind;
    union {
        struct {
            TcAsmTarget target;
            uint32_t flags;
            const char *text;
            size_t text_size;
            TcAsmOperand *operands;
            size_t operand_count;
            uint32_t *output_objects;
            size_t output_object_count;
            TcAsmClobber *clobbers;
            size_t clobber_count;
            TcAsmLabel *labels;
            size_t label_count;
            TcAsmLineSpan *line_spans;
            size_t line_count;
        } asm_body;
        struct {
            TcIntrinsicId id;
        } intrinsic;
    } u;
} TcInstrAux;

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

`TcInstrAux`、`TcAsmOperand`、`TcAsmClobber`、`TcAsmLabel`、`TcAsmLineSpan` 及其字符串/数组
均由 IR arena 分配，IR 最终化后只读，随 IR 单元整体释放，不单独 free。`text` 在空 body 时也
必须非空；`count > 0` 时对应数组指针必须非空。`output_objects` 与输出/读改写 operand 同序，
长度等于输出/读改写 operand 数。`reg` operand 的 `type` 非空、`imm_type` 为空；`imm` operand 的
`type` 为空、`imm_type` 非空，`src` 保存原始常量 operand，`imm_value` 保存 64 位二进制补码位
模式：无符号值和非负有符号值零扩展，负有符号值符号扩展；后端必须结合 `imm_type` 按源类型的
数学值渲染立即数。`object_id` 仅对输出/读改写非 `TC_ASM_NO_OBJECT`。后端分配的物理寄存器不得
写回 IR。

所有新增 aux、operand、clobber、label 和 line-span 对象必须使用 `tc_arena_alloc0` 做确定性
零初始化；union 的非活动成员清零。未使用字段使用规范值：指针为 `NULL`，纯输出 operand 的
`src` 为 `TC_OP_DISCARD` 且 union 值为 0，`object_id` 为 `TC_ASM_NO_OBJECT`，
`def_line`/`first_ref_line` 为 `UINT32_MAX`，未使用的 `imm_value` 为 0，`cc` 的 `reg_id` 为
`UINT32_MAX`。IR dump、冻结和确定性比较只比较语义字段，不得对 C struct padding 做字节级比较。

`TC_ASM` 始终没有 `dst` 结果：`TcInstr.type` 为 `void`，`TcInstr.dst` 为 `TC_OP_DISCARD`，
`tc_instr_has_result()` 为假，`tc_instr_is_terminator()` 为假。隐式 LHS 是编号 0 的纯输出
operand，与显式 `out`/`inout` 一起通过 `object_id` 和 `output_objects` 表达；后端在 raw asm
正常返回后按 operand 顺序写回。`var` 初始化的 DI 提交由 SEM/运行时写回完成，不依赖
`TcInstr.dst`。

`TC_INTRINSIC` 使用 `type`/`dst`/`args` 承载签名，在 `aux->u.intrinsic.id` 保存 ID。`type`
是 registry 的 IR 结果类型：read 为 `uint64`，write 为 `void`，platform exit/trap 为 `void`，
heap alloc 为 `usize`，heap free 为 `void`。`noreturn` 是 registry 的 terminator 属性，不是
`TcType`。有结果 intrinsic 的 `dst` 可为 VREG/FIELD/DISCARD；`void` intrinsic 的 `dst` 必须为
`TC_OP_DISCARD`。`tc_opcode_has_result()` 只适用于静态 opcode；`TC_INTRINSIC` 必须使用按
registry 查询的 `tc_instr_has_result(instr)`，SEM、CFG、IR 冻结和后端不得绕过该判定。
terminator 判定统一使用 `tc_instr_is_terminator(instr)`。lowering 内部的 helper status 只用于
错误映射，不成为 IR 结果。

### 7.2 冻结与校验

IR 最终化必须验证：

- `aux->kind` 与 opcode 匹配，`TC_ASM` 的 target 与 profile 匹配，flags 只含冻结位，raw body
  与 line span 数量一致；`TC_ASM` 的 `type` 必须为 `void`、`dst` 必须为 `TC_OP_DISCARD`，
  `tc_instr_has_result()` 与 `tc_instr_is_terminator()` 均为假；
- raw body 不含 directive、非托管标识符标签、数值局部标签定义/引用（包括冒号前空格/Tab 变体）、
  点号符号候选引用、`;`、块注释、malformed `@@`、非法 `%N`/`%%` 边界、语句前缀符号赋值或
  编译器保留符号引用；
- operand 编号连续，隐式/显式输出先于输入，`inout` 只占用一个 operand；纯输出 operand 的
  `src.kind` 必须为 `TC_OP_DISCARD` 且 union 值为 0；`reg` 的 `type` 非空且 `imm_type` 为空，
  `imm` 的 `type` 为空、`imm_type` 非空，源类型完整，`imm_value` 与 `imm_type` 满足 §5.4 的
  64 位二进制补码规范化规则；
- `output_objects` 与输出/读改写 operand 的 `object_id` 逐项一致；输出对象 ID 无重复；沿
  `TcObject.parent` 祖先链检查无前缀重叠；`out`/`inout` 目标的 DI 状态已在 SEM 验证；
- clobber 名称、重复、保留寄存器和容量已在 SEM 验证；IR 冻结不要求 clobber 与分配池交集
  为空。后端完成分配后必须验证 `clobber ∩ allocated_operand_registers = ∅`，否则属于内部
  错误 71；
- 所有 `%N` 与 `@@IDENT` 已在 SEM 解析，后端不得重新做名称解析；
- `TC_INTRINSIC` 的 ID 在 0.0.50 可用集合内；`type` 与 registry 结果类型精确一致，`args` 的
  数量、顺序和类型与参数签名精确一致，`dst` 形状与 `tc_instr_has_result()` 一致；
  platform exit/trap 的 `type` 为 `void`、`dst` 为 `TC_OP_DISCARD`，且
  `tc_instr_is_terminator()` 为真；
- registry 的类型描述符必须解析为当前类型表中已 intern 的 `TcType`；`ptr<uint8>` 使用
  `tc_type_ptr()`/`tc_type_ptr_find()` 解析，`usize` 使用 `TC_TY_USIZE` 单例，不得引入
  `char`、`uintptr` 或其它非 TC 类型；
- 未知 opcode、空 aux、错误 aux kind、悬垂指针、重复标签或越界 span 都是内部错误，退出 71。

IR 可打印、可定位、可冻结；raw body 是 opaque 字节串，不参与 CT、DI、类型推导或优化 pass。

### 7.3 文本打印

`--dump-ir` 对 `TC_ASM` 输出单行头部和编号 raw lines；头部打印目标、效果后缀、operand 类别
与clobber 标识符，raw body 按行打印且不改写指令。`TC_INTRINSIC` 打印为
`intrinsic.<registry-name>`，不打印私有 C 符号或地址。函数、operand、clobber、label 和 raw
line 顺序必须与源序一致，重复构建逐字节一致。IR 打印格式是观察接口，不是可解析输入格式。

### 7.4 linemap 扩展

`TcLineMap` 增加 asm raw line 索引：每条记录包含所属 `TcInstr`、raw line 序号、源码 span 和
文本偏移。查询接口必须支持“指令 + raw line”精确定位；既有非 asm 指令继续使用单 span。
AOT 调试发射器使用该索引，不得重新扫描 raw body。VM 在 SEM 阶段拒绝 `TC_ASM`，不执行 asm，
也不合成 asm 调试地址。

## 8. 后端契约

### 8.1 公共发射流程

三个后端消费同一份冻结 `TC_ASM`，按以下顺序发射：

1. 校验 profile、operand 数、`reg`/`imm` 类别、clobber、保留状态、directive/标签/点号符号候选/
   保留符号扫描结果；失败为内部错误 71。
2. 按隐式/显式输出在前、输入在后的顺序确定 operand 分配；合法 clobber 集合为分配池与额外
   允许集合的并集，先扣除 clobber，再分配 operand。
3. 将所有 `inout`/输入 operand 按编号从左到右读入分配寄存器；纯输出寄存器按目标宽度确定性
   清零；立即数按目标语法渲染。
4. 对 callee-saved clobber 发射保存序列，在 raw asm 后恢复；调用者可见 clobber 只影响
   编译器 live value 的溢出，不要求按 C ABI 保存。
5. 保证 SP 满足目标对齐，替换 `%N` 与 `@@IDENT`，原样发射 raw body；不得由后端补入
   directive 或非托管标签。
6. 正常返回后先恢复 frame/static base 和计算输出地址所需的编译器状态，再按 operand 编号从
   左到右写回纯输出/读改写输出，最后恢复剩余 clobber。若实现选择先写回后恢复 clobber，必须
   证明所有输出地址均不依赖任何被 clobber 的寄存器。raw asm 负责自行恢复临时使用的浮点控制/
   状态寄存器与 FP/SIMD 数据寄存器，后端不为其增加自动保存/恢复。raw asm 不返回时不写回。
7. 按 §8.6 发射行表；汇编器失败时丢弃 staging 产物并返回 70。

物理寄存器分配是后端私有事实，不得修改 IR、优化报告或源码诊断。替代分配算法必须保持
相同输入下的确定结果，并满足 §8.2 的容量与冲突规则。

### 8.2 operand 寄存器与 clobber 矩阵

| profile | ABI | SP 对齐 | operand 分配池 | 容量 | 额外允许 clobber | callee-saved 保存/恢复 | frame / static base | 禁止 clobber 的寄存器 |
| --- | --- | ---: | --- | ---: | --- | --- | --- | --- |
| AArch64 | AAPCS64（ARM ABI 2024Q3） | 16 | `x9`–`x15`；≤32 位渲染为 `w9`–`w15` | 7 | `x0`–`x8`、`x16`–`x17`、`cc`、`x19`–`x28` | `x19`–`x28` | `x19` / `x20` | `x18`、`x29(fp)`、`x30(lr)`、`x31(sp/zr)` |
| ARM32 | AAPCS32/ILP32 softfp（ARM ABI 2024Q3） | 8 | `r0`–`r3`、`r12` | 5 | `r0`–`r8`、`r10`–`r12`、`cc` | `r4`–`r8`、`r10`–`r11` | `r9` / `r10` | `r9`、`r13(sp)`、`r14(lr)`、`r15(pc)` |
| RISC-V32 | RISC-V ELF psABI v1.0 ILP32 soft-float | 16 | `t0`–`t2`、`t3`–`t6` | 7 | `a0`–`a7`、`t0`–`t6`、`s2`–`s11` | `s2`–`s11` | `s0` / `s1` | `ra`、`sp`、`gp`、`tp`、`s0(fp)`、`s1(static base)` |

- 合法 clobber 集合为 operand 分配池与额外允许集合的并集；分配按 operand 源序选择池中最低
  寄存器，clobber 集合先扣除，再分配 operand。后端分配后验证 `clobber ∩ allocated_operand_registers
  = ∅`，否则属于内部错误 71。clobber 列表描述 asm 块入口/出口的寄存器差异，不用于声明与
  operand 重叠的块内临时破坏。
- SEM 使用同一确定性规则检查容量：`required_reg_operands <= |operand_pool - clobbers|`。
  容量不足时报告 `TC_CE_ASM_OPERAND`，不得留到后端随机选择；没有 `reg` operand 时，即使全池被
  clobber 也不构成容量错误。
- clobber 名称使用表中规范形式；AArch64 只接受 `xN` 和 `cc`，ARM32 只接受 `rN` 和
  `cc`，RISC-V32 只接受 ABI 名，不接受 `xN` 或 `cc`。
- 返回值寄存器 `x0`/`x1`、`r0`/`r1`、`a0`/`a1` 按本表额外允许 clobber 集合处理；返回地址
  寄存器 AArch64 `x30`/`lr`、ARM32 `r14`/`lr`、RISC-V32 `ra` 属于禁止 clobber 的保留寄存器。
- `cc` 表示 AArch64 `NZCV` 或 ARM32 `APSR` 条件标志；RISC-V32 没有等价通用标志 clobber。
- FP/SIMD 数据寄存器（AArch64 `v`/`q`、ARM32 `s`/`d`、RISC-V32 `f`）在 asm 入口/出口属于
  保留状态，不属于 operand 分配池或 clobber 集合；临时使用必须由 raw asm 自行保存并恢复。
  违反为 unsafe UB，后端不为其增加自动保存/恢复。
- raw body 直接书写保留寄存器不属于前端可解析错误，但编译器假设这些寄存器保持不变；
  违反属于 unsafe UB。后端不得为 raw body 中未声明的保留寄存器破坏提供补救。
- AArch64 `x19`/`x20`、ARM32 `r10` 作为 frame/static base 时可由后端保存恢复；ARM32 `r9` 与
  RISC-V32 `s0`/`s1` 禁止声明为 clobber。该差异与既有 lowering 一致，不因 clobber 声明而改变。

### 8.3 保存、恢复与 live value

- callee-saved clobber 必须围绕 asm 块成对保存/恢复；若函数 prologue 已保存同一寄存器，
  可复用既有保存，但必须证明 asm 后的值仍满足函数出口要求。
- caller-saved clobber 可能破坏后端临时寄存器；所有跨 asm 存活的 TC 值必须位于栈、非
  clobber 寄存器或已在 asm 前溢出。不得假设 raw asm 只修改声明列表。
- 所有输入按 operand 编号从左到右读入；所有输出在 asm 正常返回后按 operand 编号从左到右
  提交。写回前必须恢复 frame/static base 和计算输出地址所需的编译器状态；先写回后恢复
  clobber 仅在输出地址不依赖任何被 clobber 寄存器时允许。raw asm 不返回时按平台异常路径
  终止，不执行 TC 写回。
- raw asm 内目标调用期间，所有 output/inout operand 寄存器必须由 raw asm 自行保存并恢复；
  input operand 若在调用后仍需使用，也由 raw asm 自行保存并恢复。仅满足目标 ABI 不足，后端
  不自动保存 operand 寄存器。
- raw asm 不得净修改 AArch64 `FPCR/FPSR`、ARM32 `FPSCR` 或 RISC-V32 `fcsr`；需要临时使用时
  必须自行保存并在返回前恢复。0.0.50 不提供系统寄存器 clobber 类。
- 保存/恢复序列本身不得改变 trap span、调用深度、帧表 count、checked shadow 或浮点状态。

### 8.4 栈对齐与固定状态

规范性 ABI、asm 块入口 SP 对齐、frame/static base 和禁止 clobber 的寄存器统一见 §8.2，本节
不重复维护矩阵。后端在 asm 前静态保证对齐，不为每次 asm 动态探测 SP。raw asm 在入口/出口必须
保持 SP、固定寄存器和浮点控制/状态寄存器的值不变；固定寄存器包括返回地址寄存器 `lr`/`ra`，
返回值寄存器按 §8.2 的 clobber 矩阵处理。临时使用浮点控制/状态寄存器时必须自行保存并恢复。
FP/SIMD 数据寄存器在入口/出口必须保持原值，临时使用也必须自行保存并恢复。需要切换栈或修改
系统状态的代码不属于 0.0.50，应使用后续平台 intrinsic 或独立的系统编程接口。

### 8.5 placeholder、标签与指令校验

- `%N` 替换为规范寄存器名或目标立即数；替换只做词法边界匹配，不解析指令语义。
- `@@IDENT` 替换为 `.Ltc_asm_<unit>_<instr>_<label>`；unit/instr/label 均使用稳定十进制
  ID，不使用源码路径、地址或哈希顺序。
- 前端已拒绝所有 directive、非托管标识符标签、数值局部标签定义/引用、点号符号候选引用、
  malformed `@@`、非法 placeholder 边界、语句前缀符号赋值和编译器保留符号引用；后端不得补入
  同类构造。
- raw body 原样交给集成汇编器。汇编器拒绝未知指令、非法 operand、越界立即数或非法标签时，
  驱动返回 `TC_IMPL_UNAVAILABLE`（70），保留稳定工具链诊断，不发布部分产物。
- raw asm 的外部符号引用必须属于平台档案的 `asm_external_symbols` 有序名称集合。四个正式
  profile 在 0.0.50 中默认该集合为空。测试Descriptor 是 fixture manifest 子用例记录中的可选
  `asm_external_symbols` 名称数组；`name` 匹配 `[A-Za-z_][A-Za-z0-9_.$]*`，因此不得以 `.`
  或 `$` 开头，也不得命中保留前缀。section symbol 与 mapping symbol 名称不得进入 `A`。0.0.50
  不提供 `weak` 标记或未定义 weak 引用路径。例如非保留符号 `asm_test_root` 可用于测试。数组
  顺序即平台档案顺序；名称不得重复，重复项属于非法 descriptor。测试 harness 通过私有测试接口
  注入该描述符，它不是公开 CLI、源码语法或 C ABI，正式 profile 不得被源码或公开入口修改。未解析
  符号由链接器失败关闭。
- 汇编后、链接前执行按来源区分的对象符号审计。令 `U_asm` 为 raw asm 引入的未定义符号，
  `U_compiler` 为编译器生成代码引入的未定义符号，`D_compiler` 为编译器输出定义集，
  `D_runtime` 为链接前可确定的运行时归档符号表与链接脚本定义集合，`A` 为 `asm_external_symbols`，
  则必须满足：
  `U_asm ⊆ A`、`RawAsmDefs = ∅`、`RawSectionRefs = ∅`、
  `U_compiler ⊆ D_compiler ∪ D_runtime`、`RawReservedRefs = ∅`。该链接前检查使用链接前可见的
  定义集合；最终符号解析、归档成员选择和未解析符号仍由链接器失败关闭。`RawAsmDefs` 只统计 raw asm
  来源定义的符号，不包括后端生成的 `.Ltc_asm_*` 托管标签；`RawSectionRefs` 统计 raw asm 来源
  对 `STT_SECTION`、section 名称或点号符号候选的引用，包括无 relocation 的解析形态；
  `RawReservedRefs` 只统计 raw asm 来源的保留命名空间引用，不包括编译器生成代码对运行时 helper
  的引用。`U_asm` 必须来自 raw asm 重定位来源或等效词法扫描，不得从对象级未定义符号集合反推。
  raw asm 不得借用编译器运行时符号绕过 `A`。
- 对象审计必须按以下实体分类处理：

  | 实体类别 | 示例 | 审计处理 |
  | --- | --- | --- |
  | raw 显式定义 | `foo:`、`foo=1`、global/weak/common 定义 | 禁止；计入 `RawAsmDefs` |
  | 后端托管标签 | `.Ltc_asm_*` | 允许；按精确来源映射排除 |
  | 编译器本地标签 | `.Ltc_return_*`、`.Ltc_source_file_*` | 仅编译器来源允许；raw 引用按保留命名空间拒绝 |
  | section symbol / `STT_SECTION` | `.text`、`.rodata`、`.data`、`.bss` | raw 引用禁止；计入 `RawSectionRefs`，包括无 relocation 的解析形态 |
  | 汇编器本地标签 | `.L0`、`.Lpcrel_hi*` | 汇编器产物；不计 `RawAsmDefs`，但重定位来源必须可判定 |
  | LOCAL mapping symbol | 汇编器生成的 `$d`、`$t`、`$x`、RISC-V `$xrv...` | 仅汇编器来源的 LOCAL 实体排除符号策略审计 |
  | raw 同名 GLOBAL UND | raw 引用产生的 `$d` 等 | 必须进入 `U_asm`，不得按名称排除 |
  | relaxation relocation | `R_RISCV_RELAX` 等 | 参与来源归属；不构成符号引用；无法归属返回 71 |
  | literal pool 数据 | `ldr =imm` 生成的数据 | 合法伪指令产物；不视为 raw 显式数据定义，但纳入 layout、确定性和来源映射 |

- 私有测试可通过非源码路径构造非法内部 `A` 状态（例如含 `$d`）验证失败关闭；该状态不得进入
  合法 descriptor，也不得放宽名称 schema。
- 为执行来源审计，后端必须保留 raw body 在目标 section 中的发射范围或等价来源映射，使对象
  符号定义和重定位能够归属到 raw asm、编译器或汇编器产物；不得仅依赖对象级未定义符号集合
  反推来源。每个重定位必须具有可判定的来源，符号定义按其对象偏移与 raw body 发射范围的
  关系归属。`STT_SECTION`、LOCAL mapping symbol 与同名 GLOBAL UND 等实体必须按绑定、类型、
  section、relocation 符号索引和来源映射分类，不得按名称粗略排除。无法归属、映射不完整或
  编译器符号不变式被破坏时，按 `TC_IMPL_INTERNAL`（71）失败关闭。合法目标伪指令生成的
  literal pool、LOCAL mapping symbol、汇编器本地标签和 relaxation relocation 不视为 raw 显式
  数据定义或 `RawAsmDefs`，但必须纳入来源映射、section/layout 和确定性验证。
- 源码中的 `.weak`/`.comm` 属于 directive，由前端按 §5.1 报告 `TC_CE_SYNTAX`。私有测试通过
  非源码路径注入的 raw weak/common 定义由对象审计按 `TC_IMPL_UNAVAILABLE`（70）拒绝；来源
  映射失败按 `TC_IMPL_INTERNAL`（71）失败关闭。0.0.50 不保留未定义 weak 引用。本地重定位符号
  不进入全局未定义符号集合。对象符号审计只覆盖符号定义、引用和保留命名空间策略，不承担
  directive 检测；`RawAsmDefs = ∅` 不得被解释为 raw body 未使用 directive，directive 必须由
  前端封闭词法规则拒绝。
- 汇编器错误不是 `TC_CE_*` 或 `TC_RE_*`；不得伪造语言诊断码。前端已覆盖的结构/目标/operand/
  clobber/label/symbol/effect 错误仍在 SEM 失败关闭。

### 8.6 行表、DWARF 与确定性

- 非 debug 构建只发射 raw body 和目标必需符号；`--debug` 为产生目标地址的 raw line（指令行、
  托管标签行）发射 `.loc` 与 DWARF 行记录，并为 asm 块起止发射行记录。raw body 禁止
  `.loc`/`.file`/`.cfi_*`，编译器独占 asm 行表与来源信息。
- 每个 raw line 均保留源码 span；空行和纯注释行不要求独立机器码行记录，托管标签行使用标签所在
  源码行。
- 行号偏移、raw line 序号和文本偏移必须由 §7.4 的统一索引提供，后端不得自行重算。
- `--debug` 不得改变非 debug 代码字节、寄存器分配、标签后缀或 section 布局。
- asm/ELF/flat 重复构建逐字节一致；跨根构建只允许既有路径归一化，不允许 raw body 或标签
  顺序变化。

## 9. 私有运行时 intrinsics

### 9.1 边界

intrinsics 是编译器与运行时之间的私有 IR 接口，不是 TC 源码语法。用户不能书写
`intrinsic` 语句、不能导入 intrinsic 名称、不能取得其地址；未知 ID 或签名不匹配是内部错误
71。私有符号不安装、不导出、不进入公开 ABI 文档，也不得被 C 宿主程序链接。raw asm 不得
引用 `tc_rt_i_*` 或其它编译器保留符号命名空间；该限制同时适用于指令操作数和注释中的 Token。

intrinsics 只允许由前端 IRgen、运行时内部 lowering 或编译器私有模块发射。M4 将既有核心
I/O 和平台出口迁移到该接口；源语言仍保留 `read`/`write`/`writeln`、`trap` 和正常终止语义。
私有运行时 helper 的函数签名、符号名和寄存器传参方式属于实现细节，不构成契约 2 的公共或
私有 ABI；VM handler 与 AOT lowering 只须保持 registry 的 IR 语义和可观察行为一致。

### 9.2 0.0.50 registry

| 值 | ID | IR 语义签名 | terminator | 效果 | 0.0.50 状态 |
| ---: | --- | --- | --- | --- | --- |
| 0 | `TC_INTR_RT_IO_READ_INT` | `(tag: uint32) -> uint64` | 否 | 输入；失败 trap `TC_RE_IO` | 活跃 |
| 1 | `TC_INTR_RT_IO_READ_F32` | `(tag: uint32) -> uint64` | 否 | 输入；失败 trap `TC_RE_IO` | 活跃 |
| 2 | `TC_INTR_RT_IO_READ_F64` | `(tag: uint32) -> uint64` | 否 | 输入；失败 trap `TC_RE_IO` | 活跃 |
| 3 | `TC_INTR_RT_IO_WRITE_INT` | `(tag: uint32, newline: uint32, bits: uint64) -> void` | 否 | 输出；all-or-nothing；失败 trap `TC_RE_IO` | 活跃 |
| 4 | `TC_INTR_RT_IO_WRITE_F32` | `(tag: uint32, newline: uint32, bits: uint64) -> void` | 否 | 输出；all-or-nothing；失败 trap `TC_RE_IO` | 活跃 |
| 5 | `TC_INTR_RT_IO_WRITE_F64` | `(tag: uint32, newline: uint32, bits: uint64) -> void` | 否 | 输出；all-or-nothing；失败 trap `TC_RE_IO` | 活跃 |
| 6 | `TC_INTR_RT_PLATFORM_EXIT` | `(code: uint32) -> void` | 是 | 平台正常出口 | 活跃 |
| 7 | `TC_INTR_RT_PLATFORM_TRAP` | `(code: uint32, line: uint32, column: uint32, file: ptr<uint8>) -> void` | 是 | 平台 trap | 活跃 |
| 8 | `TC_INTR_RT_HEAP_ALLOC` | `(size: usize, align: usize) -> usize` | 否 | 堆分配；失败语义由 0.0.51 冻结 | 保留；0.0.50 禁止发射 |
| 9 | `TC_INTR_RT_HEAP_FREE` | `(address: usize) -> void` | 否 | 堆释放；失败语义由 0.0.51 冻结 | 保留；0.0.50 禁止发射 |

registry 字段包括 ID、稳定名称、结果/参数类型描述符、效果摘要、trap 集合、`noreturn`、VM
handler、AOT lowering 与可用版本。类型描述符只引用 TC 核心类型；`ptr<uint8>` 由
`TC_TY_PTR` 与 `TC_TY_U8` 描述，地址/大小/对齐使用 `TC_TY_USIZE`。`noreturn` 是 terminator
属性，不是结果类型。表格顺序即枚举数值顺序，属于契约版本 2；新增 ID 必须递增，不得复用或
重排。`tc_opcode_is_terminator(TC_INTRINSIC)` 只表示 opcode 本身不是固定 terminator；CFG 和
IR 冻结必须使用 `tc_instr_is_terminator(instr)`，对 platform exit/trap 返回真。

### 9.3 VM/AOT 分发与实现边界

活跃 intrinsics 复用既有私有运行时模块和目标调用约定。具体 helper 函数签名、符号名、status
返回值和寄存器传参方式属于实现细节，不构成契约 2 的公共或私有 ABI；不得安装、导出，或被
源码与 raw asm 引用。

read/write 必须保持既有 I/O 语义：read 失败不提交 `TC_INTRINSIC` 的 `dst`，write 失败保持
all-or-nothing。位模式使用类型宽度的低位位模式并零扩展至 `uint64`；有符号负数使用低宽度
二进制补码，bool 只能为 0/1，F32 只使用低 32 位且高 32 位为零。VM 与 AOT 不得使用不同的
扩展规则。helper 状态必须分类映射：I/O 失败映射为 `TC_RE_IO`，实际 OOM 保持实现级资源错误
（70），非法 ID/签名/参数/分发为 `INTERNAL`（71）；该状态不成为 IR 结果。

`tag` 使用 `TcTypeTag`：整数 read/write 只接受 `bool`、`int8/uint8`、`int16/uint16`、
`int32/uint32`、`int64/uint64`、`isize/usize`；F32 intrinsic 只接受 `TC_TY_F32`，F64 intrinsic
只接受 `TC_TY_F64`。`newline` 只接受 0 或 1。非法 tag、非法 newline 值或非法参数类型属于内部
错误 71。

`TC_INTR_RT_PLATFORM_EXIT` 的 `code` 是平台正常退出状态；0.0.50 只接受 0，其它值为内部错误
71，trap 必须使用 `TC_INTR_RT_PLATFORM_TRAP`。platform trap 的 `code` 只接受 15 个 `TC_RE_*` 值。`file` 是
`ptr<uint8>`，指向 IR arena 拥有的 NUL 结尾显示路径字节串；AOT lowering 必须把该字节串
放入生命周期覆盖整个程序的目标静态存储，VM 则在当前 IR 生命期内使用。helper 接收的是
同一地址位，不引入 `char` 或字符串类型。

VM 对 `TC_INTRINSIC` 按 registry 分派到 `runtime/semantics.c`、`runtime/input.c`、
`runtime/format.c` 与平台 seam；AOT lowering 必须复用同一组语义实现。不得在 VM 或某一后端
复制第二套格式化、Token 解析、提交或 trap 逻辑。

intrinsics 的效果摘要进入优化与调度约束：I/O 保持源序，read 失败不提交目标，write 失败保持
all-or-nothing，platform trap/exit 不返回。0.0.50 仍是零 pass，但效果摘要必须冻结并被测试
消费。

### 9.4 堆 intrinsic 的保留边界

`TC_INTR_RT_HEAP_ALLOC`/`TC_INTR_RT_HEAP_FREE` 只冻结私有 ID、IR 签名与保留边界，不定义
typed 对象、生命期、OOM、double-free、悬垂指针、标准库 API 或 helper ABI。IR 签名使用
`usize` 表达大小、对齐和原始地址，alloc 为单结果，free 为 `void`。0.0.51 必须把实现层
status 映射为明确 trap 或单结果，不得引入多结果 IR。0.0.50 内部若发射这两个 ID，必须内部
错误 71；不得链接占位实现或暴露给源码。0.0.51 在动态内存语义冻结后绑定 registry。

## 10. 构建、section、链接与 BSS

- 前端 asm 解析、IR、registry 和后端公共代码加入宿主编译器 `tc_core`，不得进入四个目标
  运行时归档。
- `TC_ASM` 不新增目标 section；raw body 使用调用函数当前 section。托管标签使用本地
  `.Ltc_asm_*` 符号，不进入全局符号表。raw body 禁止 section 切换、显式数据定义和 BSS directive。
  合法目标伪指令生成的 literal pool 属于汇编器产物，不视为 raw 显式数据定义，但必须纳入
  section/layout、确定性和来源映射测试。
- raw body 只能引用平台档案 `asm_external_symbols` 中的外部符号；四个正式 profile 在 0.0.50
  中默认该集合为空，测试Descriptor 按 §8.5 的 manifest 名称数组显式扩展。名称不得以 `.` 或 `$`
  开头或命中保留命名空间，0.0.50 不提供 weak 标记。引用形成普通重定位并参与链接根集合。raw
  body 不得定义任何非托管符号，也不得引用点号符号候选、section symbol、mapping symbol 或
  编译器保留命名空间；未解析符号由链接器失败关闭，对象符号审计按 §8.5 在链接前执行。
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
| directive/非托管标签/数值标签/点号符号候选/malformed `@@`/placeholder 边界/符号策略拒绝、空 clause、`end` 恢复与首诊组合 | `frontend.inline_asm`、`adversarial.inline_asm` |
| operand、clobber、placeholder、托管标签、输出重叠、纯输出清零、内部调用 operand 保存、`imm` 补码规范化与效果 | `frontend.inline_asm`、`backend.inline_asm_shape`、`backend.asm_execution` |
| `TC_ASM`/`TC_INTRINSIC` aux C 布局、arena 所有权、确定性零初始化、纯输出 `src` 规范值、padding 比较边界、无结果/单结果/void/terminator、打印、冻结与行表 | `ir.asm_intrinsics`、`t1.observe` |
| 四 profile 汇编、链接、执行、ABI、FP/SIMD 保留状态、写回前状态恢复、外部符号允许集合、`STT_SECTION` 与同名实体分类、literal pool 与失败关闭 | `backend.asm_execution`、`conformance.s12_inline_asm` |
| 每 raw line 的 span、可执行行 GDB/DWARF、linemap 与确定性 | `t2.debug`、`determinism.s12` |
| intrinsics registry、I/O/平台语义与 VM/AOT 一致 | `runtime.intrinsics`、S7/S8/S9/S10 既有套件 |
| 私有边界、heap 保留 ID 与无公共 ABI | `runtime.intrinsics`、`adversarial.inline_asm` |
| 依赖闭包、section、GC 根与 BSS 零回归 | `toolchain.runtime_layout`、`conformance.s11_artifact` |

fixture 目录与 case id 由 [TC 开发计划 0.0.50](../plans/TC开发计划-0.0.50.md) 附录 A 维护；设计
文档不重复 fixture 源码。

## 12. 实现约束与风险

- raw body 是 opaque 指令文本，编译器不能证明其任意指令效果；directive、非托管标签、点号符号
  候选、文件包含和保留符号已被语法边界排除，placeholder、托管标签和保留前缀按 §5.5 的封闭 Token 规则
  扫描。剩余效果通过 clobber、memory effect 和保留状态契约限制；FP/SIMD 数据寄存器在入口/
  出口保持原值，临时使用必须自行保存并恢复。
- `@pure`/`@readonly`/`@nounwind`/`@willreturn` 不会因 raw body 未见副作用而自动成立；优化器
  必须保持保守，实际承诺违反按 UB 处理。
- checked build 不为 raw asm 内部访问插入 TC 对象、边界或未初始化检查；raw asm 自行负责
  目标内存与栈安全。
- 32 位 operand 只支持 ≤32 位值；若后续需要 64 位寄存器对，必须单独冻结分配、对齐和
  ABI，不得在实现阶段隐式扩展。
- clobber 保存/恢复与函数既有 prologue 必须协调；不能重复保存导致栈预算回归，也不能省略
  必要保存破坏 callee-saved。浮点控制/状态寄存器在入口/出口必须保持原值；FP/SIMD 数据寄存器
  在入口/出口必须保持原值，临时使用必须自行保存并恢复。
- 输出目标必须按存储对象路径拒绝重复和前缀重叠；不能仅比较 Token 文本，否则整体结构体与
  字段输出会产生未定义提交顺序。写回前必须恢复 frame/static base 和输出地址所需的编译器
  状态，不能因 clobber 恢复顺序产生错误地址。
- `imm` 必须在 IR 中保留 64 位二进制补码规范化值和源类型，不能到后端重新解释字面量，否则
  W32/W64 与三目标的负数、无符号上界和渲染可能分叉。
- 0.0.50 只使用 `@@IDENT` 托管标签，允许同一语句前缀出现多个托管标签；malformed `@@`、
  数值局部标签定义/引用和全部点号符号候选引用按 §5.2/§5.5 的封闭词法规则拒绝，数值标签冒号前
  空格/Tab 变体必须使用同一规则，避免目标汇编器的跨块数值标签作用域破坏块边界。编译器生成的
  本地标签统一使用 `.Ltc_` 保留命名空间。外部符号引用必须限制在平台允许集合，点号符号候选、
  section symbol、mapping symbol 与保留命名空间通过前端扫描和对象符号审计双重失败关闭；对象
  符号审计不替代 directive 的前端词法检测。
- 测试Descriptor 只通过 fixture manifest 的 `asm_external_symbols` 名称数组和私有测试接口
  生效；正式 profile 必须保持默认空集，不能因测试描述符泄漏而扩大允许符号或公开 helper ABI。
  名称不得以 `.` 或 `$` 开头，0.0.50 不提供 weak 标记。
- raw asm 调用必须遵循平台档案冻结的 AAPCS64/AAPCS32（ARM ABI 2024Q3）/RISC-V ELF psABI v1.0
  ILP32 契约；不得把“目标 ABI”留作未定义的实现细节。
- 行表从“一指令一 span”扩展为“一指令多 raw line”时，必须同步 AOT `.loc`、DWARF、linemap dump
  和 GDB 断点，不得只改后端。VM 拒绝 `TC_ASM`，不参与 asm 调试地址合成。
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
