# TC 语言及编译器标准

> **版本**：0.0.54
> **契约版本**：3
> **文档状态**：已冻结（工具链 0.0.54）。
> **目标字长**：32 位与 64 位均为正式平台字长（`W ∈ {32, 64}`）。
> **规范性引用**：IEEE 754-2019（二进制浮点）、AAPCS64/AAPCS32（ARM ABI 2024Q3，含 2021Q1 Rule C.4 澄清）、RISC-V ELF psABI v1.0。
> **诊断集**：**95** 码 = 80 个 `TC_CE_*` + 15 个 `TC_RE_*`（完整表见 §13.3）。
> **作者**：唐荣兵（[yanhuang8923@qq.com](mailto:yanhuang8923@qq.com)）

本文是 TC 0.0.54 的完整标准，定义语言语义、编译器的确定性实现要求与验证。语言规则优先于编译器实现要求；编译器不得增加、放宽或改写静态接受集与可观察行为。文中 `§N` 是章节号。

本文定义点号模块路径 `import a.b`、最小核心枚举类型、源码条件编译、AOT-only 内联汇编、私有运行时 intrinsics 及其余全部当前语言语义；本文各章均自包含，不依赖其它版本标准补足规则。条件编译在 LEX/SYN 闭包内选择源码，不改变运行时语义；其规则见 §2.8。内联汇编是由编译器托管的目标指令块，不是完整汇编程序；其 directive、符号、section、调试信息和文件访问边界见 §7。

---

## 目录

- [0. 设计原则与约定](#0-设计原则与约定)
- [1. 概述与抽象机](#1-概述与抽象机)
- [2. 词法](#2-词法)
- [3. 类型系统](#3-类型系统)
- [4. 程序结构、模块与声明](#4-程序结构模块与声明)
- [5. 存储对象、作用域与确定初始化](#5-存储对象作用域与确定初始化)
- [6. 指令集](#6-指令集)
- [7. 内联汇编](#7-内联汇编)
- [8. 控制流核心](#8-控制流核心)
- [9. 函数](#9-函数)
- [10. 安全模型](#10-安全模型)
- [11. 优化契约](#11-优化契约)
- [12. 标准 I/O 与运行时](#12-标准-io-与运行时)
- [13. 诊断](#13-诊断)
- [14. 平台档案与实现验证](#14-平台档案与实现验证)
- [15. 形式化语法（EBNF）](#15-形式化语法ebnf)

---

## 0. 设计原则与约定

### 0.1 设计原则

TC 是带类型的三地址码/伪汇编：一行一条指令，声明与指令分离，控制流只由 `label`/`br`/`br_if`/`switch`/`return`/`trap` 表达；确定性首个诊断，优化保持可观察行为。核心保持小、正交、可 lowering；默认优化为 as-if，安全代码不可达 UB，`@fast` 是显式 opt-in。

### 0.2 组成

| 层 | 内容 | 规则 |
|---|---|---|
| **核心指令** | `lhs = op`、类型、存储对象、内存、调用、标签/分支、trap、AOT 内联汇编 | 一行一指令（asm 为 §7 的多行 raw block 例外）；asm 只允许目标指令、行注释和冻结标签形式，语义在本标准 §6–§10 定义 |
| **声明** | `var`、`const`、`struct`、`enum`、`func`、`import`、`label`、`#program`/`#lib` | 建立名字/布局/签名；不是指令 |
| **条件编译** | `#if`/`#else-if`/`#else`/`#end` 与 `cond_expr` | 在 LEX/SYN 闭包内选择源码；不是声明、指令或运行时分支 |
| **运行时库** | 库级格式化 I/O、字符串、数组/切片、分配、容器、错误处理 | 非核心；由标准库/宿主提供；不得改变核心语义 |

### 0.3 规范约定

- **必须 / 禁止 / 仅可 / 不得**：一致性要求；**应当 / 建议**：实现或风格建议；**可以**：实现自由，但不得改变可观察行为。
- **规范效力**：本文的语言规则与编译器实现要求均为规范性要求，且本文自包含。任何其它材料不得增加、放宽、替代或优先于本文；冲突时以本文为准。
- **专题单一规范源**：指令形态以 §6.2 为准；对象、指针状态与访问规则以 §3.12 为准；枚举以 §3.7.1 为准；条件编译以 §2.8 为准；模块解析与命名空间以 §4.5 为准；诊断位置以 §13.5.1 为准。其它章节的重复说明仅作摘要，不得另行规定不同规则。
- **阶段**：LEX/SYN 闭包 → IMPORT（导入解析，SEM 子阶段）→ SEM（静态语义）→ CT（常量求值）→ RT（运行时）。条件选择是 LEX/SYN 闭包的内部步骤，发生在模块发现之前；注解参数中的 `const` 路径可按 §9.6 在 SEM 内预先求值并缓存，CT 类求值失败仍按普通 CT 报告，不改变普通 CT 顺序。LEX/SYN 闭包按 §4.11.1 逐模块融合执行，不表示所有模块先全局 LEX 再全局 SYN。
- **首个诊断**：按 §13.2 的阶段顺序优先、模块遍历顺序次之、再源序与同位置排序；报告后停止。运行时按执行顺序取首个 trap。
- **已定义程序**：不存在 UB 的程序。安全代码不得产生 UB；unsafe 代码可以产生 UB。
- **字长 `W`**：平台档案的字长，取值 32 或 64。`usize` 是 W 位无符号字长类型，`isize` 是 W 位有符号字长类型；`ptr<T>`/`fnptr` 宽度为 W，`sizeof` 返回 W 位 `usize`。`isize`/`usize` 是独立类型，不与任何固定宽度类型等价，也不是 `int32`/`int64`/`uint32`/`uint64` 的别名。
- **目标相关静态结果**：由 W、执行模式、checked 状态和调用方条件集合 `X` 决定的类型宽度、`sizeof`、布局、`bitcast`/`trunc` 的等宽/窄化合法性、字面量范围、条件选择与相关诊断。不同档案、模式、checked 状态或 `X` 可以有不同的静态结果与首诊；相同输入内必须确定（§2.8/§14.2.2）。

## 1. 概述与抽象机

### 1.1 语言定位

TC 是**带类型的三地址码（TAC）/ 伪汇编**，面向教学、AI 生成与人类阅读。执行模型是逐条执行：每条指令至多一个 op，操作数只能是值，禁止表达式嵌套。

TC 不是通用高级语言：字符串、数组/切片、泛型、闭包、异常、GC、并发、FFI 和库级格式化不在核心；§12 的标量 `read`/`write`/`writeln` 及其确定性编码属于核心，字符串/数组/库级格式化属于运行时库，其余不在本标准范围。raw asm 是 unsafe、AOT-only 的系统编程逃逸口，不进入安全代码或 VM 执行路径；点号模块路径、枚举和条件编译不改变这一执行模型。

### 1.2 抽象机状态

抽象机包含：

| 状态 | 说明 |
|---|---|
| **PC** | 当前函数/程序中的指令位置 |
| **调用栈** | 每个活动调用一个帧；帧含参数、局部变量、返回地址/返回值存储 |
| **存储对象（storage object）** | 命名的值存储；标量/枚举/指针/`fnptr`/结构体；由 `var`、参数、`static var`、`#program` 顶层 `var` 建立；宿主分配对象另见 §3.12 |
| **内存** | 一个字节寻址的地址空间；地址宽度为 `usize`（W=32/64）；分为帧区、静态区、设备区、代码区、宿主（堆）区 |
| **标准输入/输出** | `read`/`write`/`writeln` 的字节流 |

- 安全核心不暴露寄存器、栈指针、标志位；这些是实现细节。unsafe AOT 内联汇编按 §7 显式接触目标寄存器，但仍受保留寄存器、clobber、栈对齐、浮点状态与控制流契约约束。
- 指令按 PC 顺序执行，除非 `br`/`br_if`/`switch`/`call`/`call_indirect`/`return`/`trap` 改变控制流。raw asm 必须正常落入下一条 TC 指令；块内目标分支不改变 TC CFG。
- 每次 `call` 创建新帧；非 `void` 调用正常返回时把结果写入调用点的 LHS，`void` 调用不写回结果；`return` 销毁当前帧。
- 抽象机维护调用深度 `depth`，程序开始时为 0；环境定义上限 `D`（≥1）。直接 `call` 在建帧前检查：`depth == D` → `TC_RE_STACK_OVERFLOW`；`call_indirect` 的空指针与深度检查顺序以 §9.5 为准。任一调用通过检查后 `depth++`；`return` 递减。
- `D` 是环境定义；同一实现的所有优化级别使用同一 `D`；实现必须保证 `D` 个抽象帧可执行（物理栈不足属实现错误）。尾调用优化不得改变抽象深度计数或相应 trap。
- raw asm 内目标调用不属于 TC `call`/`call_indirect`，不进入 TC 调用图，也不检查 `D`；其保存/恢复、ABI 与保留寄存器契约以 §7.5 为准，违反为 UB（§10.4）。
- 发生 trap 时，当前指令不提交目标对象；程序立即终止；不执行清理代码。

### 1.3 可观察行为

可观察行为包括：

1. 是否通过静态检查，以及**首个规范诊断及其错误码**（静态结果可随档案字长 W、执行模式、checked 状态和调用方条件集合 `X` 不同，§2.8/§14.2.2）；
2. 正常运行时的标准输出字节、标准输入消耗/读取位置、正常终止，或首个运行时 trap 的错误码（`@fast_math` 的浮点因果例外见 §11.3）；
3. 经 `bitcast` 指针或函数指针→整数观察到的地址值（仅 unsafe），以及跨对象/悬垂指针比较、null 与非 null 的序比较、跨对象或含 null 与非 null 的 `ptrdiff`、不能按 §3.12 确定原对象关系的悬垂指针 `ptrdiff` 等地址相关结果（safe 或 unsafe）；它们**环境定义，且不保证跨优化级别稳定**；
4. 终止/非终止：程序在无 trap、无进一步 I/O 时是否终止；默认模式必须保持该选择（`@fast` 承诺违反的 UB，或仅由 §11.3 许可变换引起的浮点相关控制流/终止除外）。

依赖地址相关结果（§11.5）的控制流、输出、trap 或终止不属于跨优化确定。

`read` 的输入消耗/读取位置是可观察效果；即使 LHS 为 `_` 或结果未使用，也不得删除或重排会改变读取位置或后续读取结果的 `read`。

**不是可观察行为**：帧内布局、寄存器分配、指令选择、栈帧大小、宿主→目标的翻译方式、优化前后的中间表示。实现可以改变这些，只要保持上述可观察行为（§1.5）。

raw asm 的目标指令效果除 §7 的编译器契约外由目标平台定义，属于 unsafe 逃逸口；符号、section、调试信息、文件访问和汇编器 directive 不由 raw asm 控制，安全代码不得依赖其跨目标或跨优化确定性。

### 1.4 行为分类（穷尽）

| 类别 | 内容 |
|---|---|
| **规范确定** | 同一档案、执行模式、checked 状态与调用方条件集合 `X` 内，除下列类别外的全部行为：trap 条件、值结果、I/O 字节、终止/非终止、诊断码/顺序（跨档案/模式/checked/`X` 差异见 §2.8/§14.2.2） |
| **环境定义** | 字长 W（§14.1）、地址空间布局与基址、装载地址、端序、设备内存内容、经 `bitcast` 指针或函数指针→整数观察到的地址值、跨对象/悬垂指针比较、null 与非 null 的序比较、跨对象或含 null 与非 null 的 `ptrdiff`、不能按 §3.12 确定原对象关系的悬垂指针 `ptrdiff`、抽象调用深度上限 `D`、source root/include root 目录与绑定、进程退出状态；完整清单见 §14.1 |
| **实现定义** | 帧内布局、栈帧大小、寄存器分配、指令选择、优化级别；同一实现的不同运行可以不同，但不得改变规范确定行为 |
| **目标定义（环境定义子类，仅 unsafe asm）** | raw asm 指令在 §7 约束之外的目标效果；不进入安全代码的规范确定保证 |
| **UB（穷尽）** | 见 §10.4 的穷尽列表 |

`@fast_math` 的浮点因果例外见 §11.3；其它行为仍按默认规则。

**安全代码不可达 UB**（§10.1）。对 `const` 取址是静态拒绝（`TC_CE_ADDR_OF_CONST`），不是 UB。

本标准**不承诺**编译期检出悬垂/越界；检出不改变合法程序集合，也不改变 UB 语义。

### 1.5 as-if 与优化基线

实现可以改变内部表示与指令序列，但必须保持 §1.3 的可观察行为与 §11.8 的不变量。默认模式下不得因结果未使用而删除可能 trap 的指令，不得把 strict 运算静默改成 wrap，不得做浮点重关联/FMA/FTZ/DAZ；`@fast`/`@fast_math` 的放宽见 §11。

### 1.6 源文件与模块

- 一个 `.tc` 文件 = 一个编译单元 = 一个模块。
- source root/package 模型规定：非根模块在某个 source root 下的相对路径决定该 root 产生的候选规范包路径，例如 `src/a/b.tc` 在 `<source-root>` 为 `src` 时产生候选包路径 `a.b`。根内相对路径的所有组件和去掉 `.tc` 后的最终文件名都必须是合法标识符，否则该 root 不产生候选包路径。
- 模块实例身份由完成 root 绑定后的 canonical 父目录身份与最终目录项身份共同确定；包路径是模块在当前编译中的规范名字，不是模块实例身份。source root 的 symlink 在 root 绑定阶段 canonical 化；硬链接的不同目录项仍是不同模块实例。
- 源文件必须是有效 UTF-8；文件开头不得出现 UTF-8 BOM（U+FEFF）；U+0000 非法；注释外仅 ASCII。BOM 之后的 U+FEFF 按所在区域处理：普通 Token 区域为非 ASCII 非法字符，注释内为普通 Unicode 标量。
- `#program`/`#lib` 模式声明与层序规则见 §4.1/§4.2。

### 1.7 编译阶段

编译器采用以下 13 个实现步骤。步骤编号是工作分解，不是诊断优先级；诊断优先级由 §13.2 决定。阶段称谓统一为 **LEX、SYN、IMPORT、SEM、CT、RT**（`LEX/SYN` 仅作为合并标签）；`IMPORT` 在码表中归入 SEM 子阶段，但在管线与报告顺序中作为独立阶段。

| 步骤 | 核心任务 | 诊断类阶段 |
| ---- | -------- | ---------- |
| 1 | 读取源文件并做 UTF-8 解码；文件打开失败属于实现/API 层 | LEX |
| 2 | LEX/SYN：UTF-8/字符集、条件 directive 扫描与源码选择、注释、续行、记号化、字面量 Token 自身上限；条件结构和表达式诊断属 SYN | LEX/SYN |
| 3 | SYN：按本文 EBNF 建立声明/指令结构；结构类语法诊断 | SYN |
| 4 | 模块发现与 LEX/SYN 闭包：递归定位 `import` 目标，固定 `module_order` | LEX/SYN |
| 5 | IMPORT：解析导入、校验目标模式、收集全部可达模块的函数签名 | IMPORT |
| 6 | SEM 名称：名字解析、绑定、可见性、成员命名空间、标签解析 | SEM |
| 7 | SEM 类型与指令：类型检查、转换、字面量、安全性、注解放置 | SEM |
| 8 | SEM 布局：结构体布局、`sizeof`、静态存储布局 | SEM |
| 9 | SEM CFG：控制流图构建、可达性、确定初始化固定点 | SEM |
| 10 | SEM 返回与调用：返回路径、调用形参/结果类型、函数末尾检查 | SEM |
| 11 | SEM 调用图：调用图与效果摘要，仅用于分析与优化，不作为静态拒绝 | SEM |
| 12 | CT：`const`/`static var` 初始化器与枚举显式值的按需求值 | CT |
| 13 | 代码生成：生成 VM 指令流或 AOT 目标汇编/机器码；AOT 内联汇编在此阶段由集成汇编器校验 | — |

步骤 1–4 是前端（读取、LEX/SYN、模块发现）的内部工作；条件选择在步骤 2 内完成，并在步骤 4 的模块发现之前确定每个模块的有效 `import` 列表。条件 directive 的词法边界识别可在 LEX 完成，配对、顺序、表达式语法与深度诊断属 SYN。步骤 5 是 IMPORT 类；步骤 6–11 是 SEM 类；步骤 12 是 CT 类。步骤 11 的调用图分析不得产生本文之外的递归拒绝或可达性诊断。

注解参数中的 `const` 路径可按 §9.6 在 SEM 内预先求值并缓存；CT 类求值失败仍按普通 CT 报告，该例外不改变普通 `const`/`static var`/枚举显式值的 CT 启动顺序。

### 1.8 处理顺序与诊断缓冲

编译器的确定性处理顺序如下：

1. **LEX/SYN 闭包**：从根模块开始，按条件选择后的 `import` 源序深度优先发现模块；每个模块执行条件选择与 LEX→SYN，成功后加入 `module_order` 并标记已访问。LEX/SYN 错误立即报告并停止；导入目标缺失、循环、重复等记录到 IMPORT 缓冲，不阻止继续发现其它模块。具体算法见 §4.11.1。
2. **IMPORT 阶段**：全部可达模块 LEX/SYN 成功后，按 `module_order` 与模块内源序解析导入、校验模式、检查名称冲突并收集签名。记录的错误在此阶段统一报告。IMPORT 码在码表中标为 SEM 子阶段，但报告时机早于 SEM。
3. **SEM 阶段**：对全部可达模块执行步骤 6–11。所有 SEM 诊断必须缓冲；最终按 `module_order`、模块内源位置与 §13.2 的同位置排序选择首个诊断。不得按步骤 6→7→8→9→10→11 的实现顺序抢先报告。
4. **CT 阶段**：按 §4.11.4 与 §4.10 对 `const`/`static var` 初始化器与枚举显式值按需求值。只有全部 SEM 诊断无触发后才进入；CT 的首个失败按求值过程中遇到的第一个失败报告，位置为目标声明或枚举器。
5. **代码生成**：只有 LEX/SYN、IMPORT、SEM、CT 全部成功后执行。

模块的静态布局、签名注册与依赖分析需要“依赖先于使用者”的顺序；该顺序由导入 DAG 的逆向拓扑序确定，同层并列时按 `module_order` 打破平局。诊断顺序仍使用 `module_order`，不使用依赖拓扑序。两者不得混用。

### 1.9 编译器实现约束

- 不得增加本文未定义的静态拒绝、警告或错误码；不得放宽语法或静态接受集；不得以实现资源限制替代语言诊断。
- 不得因优化级别、同一档案内的代码生成后端、内部哈希顺序或线程数改变首个诊断及其错误码；不同档案、执行模式、checked 状态或调用方条件集合 `X` 允许有不同的目标相关静态结果（§2.8/§14.2.2）。
- VM 与 AOT 共享同一套前端静态语义；同一条件环境下代码生成可以不同，但不得改变本文规定的静态结果或可观察行为。条件编译的 `TC_VM`/`TC_AOT` 可以使不同执行模式选择不同源码，因此跨模式不要求相同静态结果，只要求各自模式内确定。内联汇编是另一显式例外：selector 合法时，VM 在 SEM 能力检查阶段报告 `TC_CE_ASM_VM`，AOT 按 §7 继续；selector 本身未知或不匹配时仍先报告 `TC_CE_ASM_TARGET`。
- 编译器必须覆盖本文定义的全部核心能力；不得为核心指令引入隐藏的运行时语义。私有运行时 intrinsics 是编译器/运行时内部接口，不是源码指令，不改变核心语义；raw asm 不得引用其私有符号。
- 同一源程序、同一模块搜索路径、同一平台档案、同一执行模式、同一 checked 状态与同一调用方条件集合 `X` 下，首个诊断及其错误码必须一致；成功编译后的运行时可观察行为必须符合 §1.3 与 §11.8。

---

## 2. 词法

### 2.1 字符集

- 普通 Token 区域只允许 ASCII：字母、数字、空白（空格/Tab/LF/CR）、`_`、`+ - # = : , ( ) < > . @ \ /`。
- `%` 在普通 Token 区域出现即 `TC_CE_SYNTAX`；raw asm body 中的 `%` 按 §7.4 扫描，合法形式仅为 `%N`/`%%`，其它形式报告 `TC_CE_ASM_OPERAND`。
- `"`、`{`、`}` 不属于普通 Token 字符集；普通 Token 区域出现即 `TC_CE_SYNTAX`。raw body 内
  这些字符按目标汇编器解释。本标准不引入字符串字面量。
- `#` 在普通 Token 区域仅作为 `#program`/`#lib` 或 §2.8 条件 directive 的首字符；未构成已定义记号的 `#` → `TC_CE_SYNTAX`。已知条件 directive 出现在非法位置或非法形态时按 §2.8/§13.3 报告 `TC_CE_COND_DIRECTIVE`。
- `/` 在普通 Token 区域只允许作为 `///` 注释的起始；`;` 以及注释起始之外的 `/`、`//` 均 → `TC_CE_SYNTAX`。
- raw asm body 允许可打印 ASCII（`0x20`–`0x7E`）与 Tab；LF/CRLF/CR 为行终止符。body 内不执行 TC 注释、关键字或 `#` 规则；`/` 与 `;` 仍按 §7.2 的 asm 词法边界检查，目标汇编器只解释未被编译器拒绝的内容。
- 注释内允许任意已解码 Unicode 标量值（U+0000 除外）。
- 非法 UTF-8、文件开头 BOM、U+0000、普通 Token 区域非 ASCII、raw body 非 ASCII/NUL、未列出 ASCII → `TC_CE_SYNTAX`（LEX）。

### 2.2 注释与续行

```text
/// 行注释：从 /// 到行尾；普通 Token 区域内可出现在任意位置
```

- **唯一注释形态**：只有 `///` 开始行注释，无块注释；`/`、`//`、`;` 不开始注释，出现在注释外 → `TC_CE_SYNTAX`。
- 注释内容不产生 Token。
- **续行**：逻辑行以 `\` 结尾时，下一物理行属于同一逻辑行；`\` 后不得有注释。续行用于长指令/长类型。词法光拼接规则为：删除行末 `\` 及其后的 LF、CRLF 或 CR，不插入空白 Token；下一物理行的前导空格/Tab 按原样保留。因此相邻字符可能拼接成同一 Token，作者应在 Token 边界处使用空格/Tab。
- `\` 只能出现在逻辑行末；其它位置的 `\`、`\` 后跟空白再换行、以及文件末尾的孤立续行，→ `TC_CE_SYNTAX`。
- 注释中的 `\` 只是注释内容，不产生续行；续行只作用于代码行尾。
- 空白行、仅注释行合法；不产生指令。
- 条件 directive 行是独立逻辑行；行首可有空格/Tab，行尾可有空格/Tab 和 `///` 注释。directive 行不得使用续行，也不得与其它 Token 共用同一逻辑行。
- raw asm body 内的 `///`、`//` 不构成 TC 注释，原样交给目标汇编器；`;` 不构成 TC 注释，且按 §7.2 一律拒绝。TC 注释只出现在 asm header 和 body 外的普通 Token 区域。raw block 的结束行必须是去掉行首尾空格/Tab 后恰为 `end` 的独立行；`end /// comment` 不是结束行。

### 2.3 标识符与关键字

标识符与 `DISCARD` 的文法见 §15.2。

- 区分大小写；ASCII only。
- `_` 单独出现是词法记号 `DISCARD`（丢弃目标），不是 `IDENT`；`_x`、`x_`、`_1`、`__` 是合法标识符。
- 只接受 `IDENT` 的位置（声明名、字段名、参数名、标签名、结构体/函数名、导入名、命名实参）出现 `DISCARD` → `TC_CE_SYNTAX`（SYN）。
- 关键字/助记符不可作标识符。asm 上下文关键字与条件上下文关键字例外：它们只在 §7 或 §2.8 的固定位置具有特殊含义，其它位置仍按 `IDENT` 解析。关键字集合按类别：

| 类别 | 词 |
|---|---|
| 模式 | `#program` `#lib` |
| 条件编译 | `#if` `#else-if` `#else` `#end`；`defined` 只在 `cond_expr` 的固定位置具有特殊含义 |
| 声明 | `var` `const` `struct` `enum` `func` `import` `public` `private` `readonly` `static` `label` `then` `end` |
| 安全 | `unsafe` |
| 类型 | `void` `bool` `int8` `uint8` `int16` `uint16` `int32` `uint32` `int64` `uint64` `isize` `usize` `float32` `float64` `ptr` `fnptr` |
| 字面量 | `true` `false` `nullptr` `inf` `nan` |
| 命名空间 | `Self` |
| 指令 | `add` `sub` `mul` `div` `mod` `neg` `abs` `and` `or` `xor` `not` `shl` `shr` `eq` `ne` `lt` `le` `gt` `ge` `cast` `trunc` `bitcast` `copy` `load` `store` `memmove` `addr` `ptradd` `ptrsub` `ptrdiff` `ptreq` `ptrne` `ptrlt` `ptrle` `ptrgt` `ptrge` `funcaddr` `funceq` `funcne` `call` `call_indirect` `make` `sizeof` `br` `br_if` `switch` `return` `trap` `read` `write` `writeln` |
| asm 上下文 | `asm` `aarch64` `arm32` `riscv32` `reg` `imm` `out` `inout` `in` `clobber`（只在 §7 的固定位置具有特殊含义） |
| asm 后缀 | `.volatile` `.memory`（只用于 `asm.<target>`，顺序固定） |
| 指令后缀 | `.wrap` `.ieee` `.volatile` `.nsw` `.nuw`（作为助记符的一部分，不是独立关键字） |
| 注解 | `@unsafe` `@safe` `@fast` `@fast_math` `@pure` `@readonly` `@nounwind` `@willreturn` `@no_overflow` `@no_alias` `@nonnull` `@align` `@range` `@padding` `@inline` `@noinline` |

- 注解词法产出单一 `ANNOTATION` Token（`@` + 注解名）；`(`、`)` 与注解参数是独立 Token。`@` 后未紧跟 `IDENT`、`unsafe` 或 `readonly` → `TC_CE_SYNTAX`（LEX）。

一条普通指令至多带一个上表列出的指令后缀；后缀顺序不另设语义。重复后缀或未在 §6.2/§6.3/§11.2.1 定义的组合后缀（例如 `add.wrap.ieee`、`add.nsw.nuw`、`load.volatile.volatile`）→ `TC_CE_SYNTAX`。§7 的 asm `.volatile`/`.memory` 是两个独立效果后缀，不受本款限制。

> `Self` 保留大写以区分变量 `self`；`Self.x` 表示本模块成员。单层导入成员写作 `m.x`，点号导入成员写作 `a.b.x`。

### 2.4 字面量

**整数**：文法见 §15.2。

Token 的进制、后缀、符号、前导零与下划线形态以 §15.2 为准；本节只规定整数字面量的语义、定型阶段与诊断。

- 无后缀整数不带符号性约束：在 `cast` 中按 §6.6.3 取 `int64` 源类型；在其它期望整数类型上下文中按期望类型定型。`u`/`U` = 无符号约束。
- 在普通期望整数类型 `T` 的上下文中：
  - 无后缀非负值在 `T` 中可表示时合法；无后缀负值只允许有符号整数 `T`；`u`/`U` 只允许无符号 `T`。
  - 负值用于无符号 `T`、`u`/`U` 用于有符号 `T` → `TC_CE_LITERAL_TYPE`；超出 `T` 范围 → `TC_CE_LITERAL_RANGE`。
  - `cast`/`bitcast` 的源类型按 §6.6.3，不受本款普通上下文的符号性限制。
- 枚举显式值是特殊整数上下文：整数字面量按枚举底层类型检查类别与符号性（负值仅用于有符号底层类型，`u`/`U` 仅用于无符号底层类型），但不在 SEM 检查数值范围；CT 求值成功后再按 §3.7.1 检查底层类型范围。
- 词法值范围 `0 ≤ N ≤ 2^64−1`；超出 → `TC_CE_LITERAL_LEX_RANGE`（LEX）。
- 进制只改变书写，不改变数学值；`0b1000_0000` 是 128，不能直接进 `int8` 上下文。
- `isize`/`usize` 的期望类型范围按档案字长 W：32 位档案为 4 字节，64 位档案为 8 字节；字面量词法上限仍为 `2^64−1`。超出期望类型范围 → `TC_CE_LITERAL_RANGE`（SEM）。
- `switch` 的选择器没有显式类型参数。处于选择器位置的整数字面量按转换操作数的源类型规则定型：无后缀为 `int64`，`u`/`U` 为 `uint64`，并须在对应源类型范围内；浮点、`bool`、`nullptr` 等非整数字面量 → `TC_CE_LITERAL_TYPE`。定型后按 §6.2.8 验证选择器类别。

**浮点**：文法见 §15.2。

- 无后缀 `float64`；`f`/`F` → `float32`。
- 精确十进制值直接按 roundTiesToEven 舍入到目标格式；不得经另一浮点类型中转。
- 非零有限值舍入为零/有限值舍入为无穷 → `TC_CE_LITERAL_LEX_RANGE`（LEX）。
- 负零：显式 `-` 且数学值为零 → 负零。
- `inf`/`nan` 是关键字字面量，源类型由期望类型决定；`-inf` 合法；`-nan` 语法拒绝。
- `nan` 是 canonical quiet NaN。
- 浮点字面量只能用于能确定源浮点类型的上下文（浮点类型参数、`cast`/`bitcast`、声明类型、`write` 的 T）；用于整数/`bool`/指针上下文 → `TC_CE_LITERAL_TYPE`。

**布尔/空指针**：`true`、`false`、`nullptr`。`nullptr` 的所指类型由期望类型决定；`bitcast` 不接受 `nullptr`。`true`/`false` 只用于 `bool`；`nullptr` 只用于 `ptr<T>`/`fnptr<…>`；否则 `TC_CE_LITERAL_TYPE`。

### 2.5 行、空白、缩进

- **一条指令/声明一行**；逻辑行由 LF、CRLF 或 CR 结束。唯一例外是 §7 的 asm raw block：头部一行，body 为多行，独立 `end` 行结束。
- Token 间可用空格/Tab；行首缩进**仅是风格**，不参与语法。
- 块由 `then … end` 定义（`func`/`struct`/`enum`/`unsafe`/`asm`）；条件组由 `#if … then` 与 `#end` 定义，见 §2.8。`end`/`#end` 与块头**逻辑对齐**，但缩进错误不产生诊断。
- 空行/注释行不产生 Token；raw asm body 内的空行保留为 raw line，不产生 TC Token。

### 2.6 注解与属性

注解文法见 §15.3。

- 函数/参数/字段上的注解在 §9/§11/§3.7 定义。
- `@padding(N)`：`N` 是非负十进制字面量（无 `u`、无进制、无负号）；语法层按 `INT` 接受较宽形式，具体约束在 SEM 检查；带后缀/进制/负号 → `TC_CE_CONST_FORM`（SEM）。
- 字段位置的 `ANNOTATION(INT)` 在语法层接受，SEM 才要求注解名为 `@padding`。
- 注解诊断分层：
  - `@padding(N)` 的参数形式错误 → `TC_CE_CONST_FORM`；
  - `@align`/`@range` 的字面量错误 → `TC_CE_LITERAL_TYPE`/`TC_CE_LITERAL_RANGE`；
  - `@align`/`@range` 的 `const` 路径按 §9.6 处理：数值约束失败归 `TC_CE_ANNOTATION`，CT 类求值失败按普通 CT 诊断报告；
  - 未知注解、位置非法、冲突或其它参数非法 → `TC_CE_ANNOTATION`（SEM）。

### 2.7 编译器实现要求

#### 2.7.1 字节解码与记号化

源文件必须是有效 UTF-8；文件开头不得有 UTF-8 BOM（U+FEFF）；U+0000 非法。普通 Token 区域只允许 §2.1 的字符集，raw asm body 按该节例外处理。

以下情形统一报告 `TC_CE_SYNTAX`：非法 UTF-8、文件开头 BOM、U+0000、普通 Token 区域非 ASCII、raw body 非 ASCII/NUL、普通 Token 区域未列出的 ASCII 字符、普通 Token 区域的 `%`、未构成模式或条件 directive 记号的 `#`、非续行位置的 `\`，以及普通 Token 区域不成 `///` 的 `/`、`//` 与 `;`。

注释内允许任意已解码 Unicode 标量值（U+0000 除外）；不做 Unicode 规范化、大小写折叠或全角/半角转换。

记号化采用最长匹配，顺序固定：

1. `///` 在普通 Token 区域任意位置起始行注释，直到行尾；注释识别先于记号化，`//` 与单个 `/` 不是注释。raw asm body 按 §7 原样扫描。
2. `#program`、`#lib` 作为模式记号；`#if`、`#else-if`、`#else`、`#end` 作为条件 directive 记号，其扫描顺序与 raw asm 例外见 §2.8；`@name` 作为单一 `ANNOTATION` 记号，不单独产出 `@`；`@` 后未紧跟 `IDENT`、`unsafe` 或 `readonly` 时报告 `TC_CE_SYNTAX`。
3. 标识符与关键字按最长匹配；关键字和助记符不可作标识符，asm 上下文关键字按 §2.3 处理。
4. 指令助记符的后缀 `.wrap`、`.ieee`、`.volatile`、`.nsw`、`.nuw` 属于助记符的一部分，不拆成独立关键字。
5. 数字记号按 §15.2 的整数/浮点 Token 产生式最长匹配；进制前缀、`u`/`U`、`f`/`F` 后缀参与匹配。语义检查按 §2.4。
6. 符号与字面量的结合关系以 §15.2 为准；`-nan` 不是合法字面量，按 `TC_CE_SYNTAX` 拒绝。
7. 单独的 `_` 是 `DISCARD`；`_x`、`x_`、`_1`、`__` 是合法标识符。只接受 `IDENT` 的位置出现 `DISCARD` 时报告 `TC_CE_SYNTAX`。
8. 只有位于 `op_form`/`asm_form` 的起始位置，且同一逻辑行以 `then` 结束的 `asm` + `.` + 目标选择器
   才构成 asm 头部并切换到 raw line 扫描；操作数位置或普通点号路径中的 `asm.<name>` 仍按限定名/字段路径
   记号化。raw line 扫描持续到去掉行首和行尾空格/Tab 后整行恰为 `end` 的行。`end` 后出现其它 Token
   报告 `TC_CE_SYNTAX`。
   raw body 不进入普通 Token 流；
   directive 按 §7.2 扫描物理行首和合法标签后的语句前缀，`;`/块注释 Token 一律报告 `TC_CE_SYNTAX`。

#### 2.7.2 逻辑行与缩进

- 一条指令或声明一行；逻辑行由 LF、CRLF 或 CR 结束。Token 之间可用空格或 Tab。
- 行首缩进仅是风格，不参与语法，不产生 `INDENT`/`DEDENT` 记号，也不产生缩进诊断。
- 块由 `then … end` 界定（`func`/`struct`/`enum`/`unsafe`/`asm`）；条件组由 `#if … then` 与 `#end` 界定。`end`/`#end` 与块头在逻辑上对齐，但缩进错误不产生诊断。
- 空行、纯注释行和续行不改变块结构。
- asm raw block 按 §7 扫描：头部逻辑行以 `then` 结束，body 的每个物理行保留为 raw line，独立 `end` 行结束 block；body 内不执行续行或 TC 注释规则。

#### 2.7.3 字面量阶段分工

LEX 只做 Token 自身的整数上限与浮点源类型舍入检查，超出报告 `TC_CE_LITERAL_LEX_RANGE`；SEM 才结合期望类型检查类别、后缀、符号性与目标范围，报告 `TC_CE_LITERAL_TYPE`/`TC_CE_LITERAL_RANGE`。两种码不得混用。

#### 2.7.4 词法与块结构诊断位置

词法与块结构诊断位置见 §13.5.1。`TC_CE_MISSING_END` 属 SYN；其位置规则与 `func`/`struct`/`enum`/`unsafe`/`asm` 块开启关键字的扫描/配对相关，列在 §13.5.1，不改变其 SYN 阶段归属。

词法阶段不得报告 `TC_CE_LITERAL_TYPE`、`TC_CE_LITERAL_RANGE`、`TC_CE_TYPE_MISMATCH` 或其他 SEM 码。词法阶段失败的记号不得进入语法或语义分析。

### 2.8 条件编译

#### 2.8.1 目的与处理阶段

- 条件编译在 LEX/SYN 闭包内、模块发现之前选择源码。它不是运行时分支，不产生源码 opcode、内部 IR opcode、公共 ABI 或运行时符号。
- 选择只作用于 Token 流：选中分支按原有语法解析，未选中分支不进入 SYN/SEM/CT。模块层序、名称解析、类型检查、DI 和 CFG 均以选择后的声明/语句序列为准。
- 选择不得改写源文件字节。所有 Token、诊断、行表、DWARF 和 source-file 表仍使用原文件身份与原始物理行列；被删除分支只表现为 Token 流中的空档。
- 同一轮编译使用同一个条件环境 `E`；根模块与全部可达模块不得各自定义条件环境。

#### 2.8.2 条件环境

条件环境 `E` 是一个标识符集合：名称在 `E` 中表示真，不在 `E` 中表示假。`E = B ∪ X`，其中：

- `B` 是当前档案、执行模式与 checked 状态决定的内建条件名称集合；
- `X` 是随编译请求显式提供的调用方条件名称集合。`X` 无序、重复项幂等；调用方不得提供以 `TC_` 开头的名称，违反属工程/用法错误，不产生语言诊断。

内建条件名称封闭如下，未列为真的内建名称均为假：

| 名称 | 为真的条件 |
|---|---|
| `TC_W32` / `TC_W64` | 档案字长 `W = 32` / `W = 64`；二者恰有一个为真 |
| `TC_STATIC` / `TC_VM` / `TC_AOT` | 当前仅执行前端静态检查 / 生成参考 VM 代码 / 生成 AOT 产物；三者恰有一个为真 |
| `TC_AARCH64` / `TC_ARM32` / `TC_RISCV32` | AOT 目标分别为对应架构；`TC_STATIC` 与 `TC_VM` 模式三者均为假 |
| `TC_LINUX_USER` / `TC_BAREMETAL` | AOT 目标分别为 Linux user / bare-metal；`TC_STATIC` 与 `TC_VM` 模式二者均为假 |
| `TC_CHECKED` / `TC_UNCHECKED` | 当前构建启用 / 未启用 checked 检测；二者恰有一个为真 |

条件环境不得读取宿主环境变量、时间、随机数、当前目录、未绑定的路径或优化级别。相同源文件、相同已绑定根集合、相同档案、模式、checked 状态和相同 `X` 必须选择相同的 Token 流。

#### 2.8.3 条件表达式

`cond_expr` 是独立的布尔表达式文法，不复用 `const_expr`，也不允许 TC 指令形态：

```ebnf
cond_expr    = cond_or ;
cond_or      = cond_and , { "or" , cond_and } ;
cond_and     = cond_unary , { "and" , cond_unary } ;
cond_unary   = "not" , cond_unary | cond_atom ;
cond_atom    = "true" | "false" | IDENT
             | "defined" , "(" , IDENT , ")" | "(" , cond_expr , ")" ;
```

- `defined` 是条件上下文关键字；其它位置仍按普通 `IDENT` 处理。
- `true`/`false` 是布尔字面量；裸 `IDENT` 表示该名称是否属于 `E`。
- `defined(NAME)` 表示 `NAME` 是否属于 `E`，其中 `NAME` 可以未在 `X` 中提供；该形式不产生未知名称诊断。
- 优先级从高到低为：括号、`not`、`and`、`or`。`and`/`or` 按真值表严格求值；所有操作数无副作用，因此短路与否无可观察差异。
- 每个条件表达式最多 64 层括号/一元嵌套；超限报告 `TC_CE_COND_DEPTH`。
- 条件表达式不得包含整数、浮点、字符串、比较、算术、调用、`sizeof`、源码 `const`、导入成员或任何其它 Token 形态；非法形态报告 `TC_CE_COND_EXPRESSION`。

所有 directive 头中的 `cond_expr` 都必须通过语法分析；位于未选中外层分支或已被前一分支跳过的 `#else-if` 条件不进行名称解析和求值。只有实际要求真值的条件才解析裸名称：名称不在 `E` 中则报告 `TC_CE_COND_UNKNOWN_NAME`。

#### 2.8.4 directive 与分支选择

条件组的形式为：

```tc
#if cond_expr then
    ...
#else-if cond_expr then
    ...
#else
    ...
#end
```

- `#if` 必须开始条件组；`#else-if` 只能出现在同一层的 `#if` 或 `#else-if` 之后；`#else` 至多一次且必须位于全部 `#else-if` 之后；`#end` 关闭同一层条件组。
- `#if`/`#else-if` 必须恰好以一个 `then` 结束条件表达式；缺少 `then` 报告 `TC_CE_COND_EXPRESSION`。`then` 后出现额外 Token（包括第二个 `then`），或 `#else`/`#end` 后出现 `then` 或其它 Token 时，报告 `TC_CE_COND_DIRECTIVE`；空格/Tab 与 `///` 注释除外。
- 分支体可以为空。没有 `#else` 且所有条件为假时，该条件组不产生 Token。
- 对处于有效源码区域的条件组，按源序求值 `#if`；为假时依次求值 `#else-if`，首个为真的分支被选中；全部为假时选择 `#else`。选中分支后，后续条件不再求值。
- 未选中外层分支中的嵌套条件组仍检查 directive 配对、顺序和表达式语法，但不解析名称、不求值，也不产生其分支体的普通 Token 化、SYN 或 SEM 诊断；全文件编码与字符集检查仍按 §2.8.5 执行。
- 条件组最多嵌套 64 层；第 65 层开启 `#if` 报告 `TC_CE_COND_DEPTH`。

#### 2.8.5 位置与 raw asm 边界

- `#program`/`#lib` 必须是首个非空、非注释物理行，且不得位于条件组内。
- 条件组只能出现在模块项列表或函数/程序语句列表中允许完整项或完整语句的位置，包括 `unsafe` 块内的语句列表；不得切开声明、类型、字段、枚举器、指令、函数头、asm 头或 asm body。
- 条件 directive 只在逻辑行首首个非空白 Token 处识别。注释中的 `#if` 等文本不是 directive。
- raw asm body 是 opaque 区域，不执行 TC 条件 directive 规则。有效源码区域按 §2.7.1/§7 识别 raw body；未选中分支仅为确定 raw body 边界而识别词法合法的 asm 头，不产生该 asm 的词法、结构或语义诊断，body 内所有物理行均不参与条件 directive 扫描。
- directive 物理行末的 `\` 不执行续行，报告 `TC_CE_COND_DIRECTIVE`；不得把下一物理行并入 directive 头。
- 源文件解码、文件开头 BOM、U+0000 和普通 Token 区域字符集检查覆盖全部物理字节，包括未选中分支；其它普通 Token 错误仅在选中分支报告。

#### 2.8.6 模块发现与确定性

- 只有选中分支中的 `import` 进入模块发现与 IMPORT 阶段；未选中分支的导入目标不存在、循环、重复或名称冲突均不得诊断。
- 模块层序检查作用于选择后的模块项序列。条件组本身不占模块层，也不引入名字作用域。
- 同一模块实例在同一编译中只按同一 `E` 选择一次；不同导入者复用同一模块实例时不得产生不同 Token 流。
- 条件选择必须先于 AOT driver、`tc --test` 或其它调用入口的 import 预扫描；这些入口必须使用与前端相同的 `E` 和选择结果，否则属实现错误。

#### 2.8.7 诊断与边界

条件编译新增以下封闭诊断：

| 码 | 阶段 | 触发 |
|---|---|---|
| `TC_CE_COND_DIRECTIVE` | SYN | 已知 directive 的位置、顺序、重复、缺失 `#end`、续行或行尾形态非法 |
| `TC_CE_COND_DEPTH` | SYN | 条件组或条件表达式嵌套超过 64 层 |
| `TC_CE_COND_EXPRESSION` | SYN | `cond_expr` 文法非法、出现禁止 Token 或缺少 `then` |
| `TC_CE_COND_UNKNOWN_NAME` | SYN | 已求值条件中的裸名称不属于 `E` |

条件编译不提供宏、`#define`、`#undef`、`#include`、文本替换、选择性导入、源码泛型或基于宿主状态的条件。违反这些边界不产生新的语言模式。

---

## 3. 类型系统

### 3.1 类型分类

| 类别 | 类型 | 说明 |
|---|---|---|
| 整数 | `int8`…`uint64`、`isize`、`usize` | 固定宽度整数与字长整数；`isize`/`usize` 按档案字长 W（32/64）；`isize` 补码，`usize` 无符号 |
| 浮点 | `float32`、`float64` | IEEE 754 binary32/binary64 |
| 布尔 | `bool` | 1 字节；`false`=0x00，`true`=0x01；load 规范化 |
| 指针 | `ptr<T>` | 字节地址；宽度 `usize` = W；`T` 是非 `void` 值类型 |
| 函数指针 | `fnptr<ret, params…>` | 函数入口地址；宽度 `usize` = W |
| 结构体 | `S` | 具名值类型；字段 `readonly`/`var` |
| 枚举 | `E` | 具名标量类型；枚举器是具名常量，所有底层整数位模式均为有效表示；宽度和 ABI 复用底层整数 |
| 无值 | `void` | 仅返回类型 |

**值类型**：所有标量、枚举、`ptr<T>`、`fnptr<…>`、结构体。`void` 不是值类型。核心没有数组/字符串/联合/泛型/闭包/引用/GC 类型。

### 3.2 整数

| 类型 | 位宽 | 范围 |
|---|---|---|
| `int8`/`uint8` | 8 | −2^7…2^7−1 / 0…2^8−1 |
| `int16`/`uint16` | 16 | −2^15…2^15−1 / 0…2^16−1 |
| `int32`/`uint32` | 32 | −2^31…2^31−1 / 0…2^32−1 |
| `int64`/`uint64` | 64 | −2^63…2^63−1 / 0…2^64−1 |
| `isize`/`usize` | 目标字长 W | −2^(W−1)…2^(W−1)−1 / 0…2^W−1 |

- `isize` 为 W 位补码，`usize` 为 W 位无符号；位宽不同/符号不同的值禁止隐式转换；必须 `cast`/`trunc`/`bitcast`。
- `isize`/`usize` 的位宽为 W（32 或 64），不是固定宽度类型；`int32`/`int64` 等始终固定。
- 运算模式、溢出、移位、`div`/`mod` 与除零规则见 §6.3。

### 3.3 浮点

- `float32`/`float64` 对应 IEEE 754 binary32/binary64；固定 roundTiesToEven；`abs`/`neg` 只操作符号位。
- 浮点不参与位运算；位模式经等宽 `bitcast`。
- 异常模式（strict/`.ieee`）、异常优先级、精度规则与 `mod` 语义见 §6.3；`@fast_math` 见 §11.3。

### 3.4 布尔

- `bool` 占 1 字节；抽象值只有 `false`/`true`。存储字节可以是 0x00/0x01，也可以经 `memmove`/指针别名等 unsafe 路径写入任意字节。
- **任何 bool 读取都必须规范化**：字节 0 → `false`，非 0 → `true`；包括 `load bool`、结构体字段读取、结构体 `load`/`copy` 后的 bool 字段、`read bool`。
- 任何 bool 值写存储都写 0x00/0x01：包括 `store bool`、bool 字段赋值、`copy` 的 bool 值、`make` 的 bool 字段。结构体整块 `copy`/`memmove` 按字节复制，可保留非规范字节；其后的 bool 读取按上条规范化。
- `bitcast` 禁止 `bool`；`cast` 允许 bool↔整数/浮点（0/非0）。
- 逻辑 `and/or/xor/not` 严格求值，**不短路**；短路用 `br_if`/`br` 显式分支。

### 3.5 指针

```text
ptr<T>   T 是非 void 值类型；宽度 = usize = W；地址单位 = 字节
```

- `nullptr` 位模式 0；**地址 0 保留**，`addr`/`funcaddr` 结果非 0。
- 不同 `T` 的指针禁止隐式转换；`bitcast ptr<T>, ptr<U>` 是等宽重标记（safe）；`cast` 不做指针转换。
- `ptr<T>` 与整数：`bitcast` 等宽，**unsafe**；指针与浮点：禁止 `bitcast`。
- 解引用、指针算术、比较、`addr` 与无效指针状态的规则见 §6.7/§6.8/§3.12。
- **自引用例外**：在定义 `S` 的字段类型中，任意有限层 `ptr` 嵌套（最终元素为 `S`）以及 `fnptr<…>` 签名中的 `S` 允许 `S` 尚未完成；其它位置仍要求 `T` 是完整值类型（§3.7）。

### 3.6 函数指针

```text
fnptr<ret, p1, p2, …>   ret 可为 void；参数必须是值类型；宽度 = usize = W
```

- 签名逐项等价；参数名不参与。
- `nullptr` 兼容；`bitcast` 类别规则见 §3.11；`funcaddr`/`call_indirect` 语义见 §9.5。
- 函数指针的安全上下文与前置条件规则以 §9.5/§9.6 为准。

### 3.7 结构体

```text
struct S then
    readonly x: int32
    var y: float64 @padding(4)
end
```

- 具名、名义类型；字段按声明顺序；字段名在同一结构体内唯一 → `TC_CE_DUPLICATE_FIELD`。
- 至少 1 个字段；空结构体 → `TC_CE_EMPTY_STRUCT`。
- 字段修饰符：`readonly`（构造后其结构体值子树在安全代码中不可字段赋值）或 `var`（外层可写且路径无 `readonly` 时可字段赋值）。
- **自引用**：字段类型可以是任意有限层 `ptr` 嵌套（最终元素为 `S`），以及 `fnptr<…>` 签名中的 `S`（`fnptr` 宽度为 `usize` = W，签名不内联 `S`），因为指针/函数指针宽度固定；只有结构体值字段直接/间接出现 `S` 才会造成无限布局 → `TC_CE_STRUCT_SELF_VALUE`。
- **前向引用**：字段类型不得引用尚未定义完毕的其它结构体（即使是 `ptr<其它>`）→ `TC_CE_UNDEFINED_NAME`；`S` 自身的指针/`fnptr` 签名自引用是例外。
- 布局：字节单位，字段紧排；`@padding(N)` 在该字段后插入 N 个 0x00 字节；无隐式对齐/尾部填充。
- `sizeof S` 返回字节数 = Σ(字段大小 + padding)；布局在 `struct` 声明处确定，求和在 W 位 `usize` 中溢出 → `TC_CE_LAYOUT_OVERFLOW`（SEM）。
- 结构体是值类型：整块赋值/传参/返回复制全部字段与 padding；指针字段复制地址（所指对象共享）。
- 整块赋值可以替换整个值，包括其中的 `readonly` 字段；字段赋值按路径规则（§6.14）：目标路径上任一 `readonly` 字段都阻止赋值。深度只读作用于结构体值子树，不延伸到 `ptr` 字段所指对象。
- 不支持结构体比较、算术、`cast`/`bitcast`、I/O；按字段操作。
- 字段访问 `x.f`，可嵌套；`x.f` 是值（operand）。
- 构造：`x = make S, v1, v2`；字段顺序、必填与命名规则见 §6.2.7。
- 结构体字段全部对外可见（透明记录）；不提供字段可见性/不透明类型。
- 不支持泛型结构体；类型参数不在核心（§1.1）。

### 3.7.1 枚举

```text
enum Color : uint8 then
    Red = 0
    Green = 1
    Blue = 2
end
```

- 枚举是具名、名义标量类型；类型名与结构体、`const`、`static var`、函数共用模块成员命名空间。
- 底层类型必须是固定宽度整数 `int8`/`uint8`/`int16`/`uint16`/`int32`/`uint32`/`int64`/`uint64`；`bool`、浮点、指针、`fnptr`、结构体、`void`、`isize`/`usize` 均非法 → `TC_CE_ENUM_UNDERLYING_TYPE`。
- 至少一个枚举器；空枚举 → `TC_CE_EMPTY_ENUM`。枚举器名在枚举内唯一 → `TC_CE_DUPLICATE_ENUMERATOR`。
- 枚举值在枚举内唯一；重复值 → `TC_CE_ENUM_VALUE_RANGE`。首个枚举器未写值时取 0，后续枚举器未写值时取前一枚举器值加 1。
- 显式值使用整数 `const_expr`，规则分层如下：
  - 整数字面量按 §2.4 的枚举显式值特殊规则检查类别与符号性，数值范围推迟到 CT；
  - 非字面量表达式的结果类型必须严格等于底层类型，否则 → `TC_CE_TYPE_MISMATCH`；
  - 同一枚举中此前已求值枚举器的限定路径是例外：在该上下文中按其底层整数值处理，不把枚举类型本身当作表达式结果类型；
  - CT 求值过程中的溢出、除零、`cast` 失败等按 §3.10 报告相应 `TC_CE_CONST_*`；
  - 求值成功的数学值超出底层类型范围、与已有枚举值重复，以及自动递增溢出，→ `TC_CE_ENUM_VALUE_RANGE`（CT）。
- 枚举显式值按枚举器源序在 CT 求值：
  - 可使用 §3.10 允许的导入模块 `public const` 引用；
  - 本模块 `const`/`static var` 位于后续值层，尚未源序可见，不能在此引用，`Self.K` → `TC_CE_UNDEFINED_NAME`；
  - 枚举器之间的引用只能指向同一枚举中此前已求值的枚举器，自引用或前向引用 → `TC_CE_UNDEFINED_NAME`；
  - 跨模块枚举器引用沿导入 DAG 单向求值，不形成环。
- 枚举器限定访问：本模块为 `E.V`，导入模块为 `m.E.V` 或 `a.b.E.V`；裸枚举器名 → `TC_CE_UNDEFINED_NAME`。枚举器不进入模块成员命名空间。
- `public enum` 同时公开类型和全部枚举器；`private enum` 的类型和枚举器都只能在本模块访问。公开签名或公开字段使用私有枚举 → `TC_CE_PRIVATE_TYPE`；其它私有访问 → `TC_CE_PRIVATE_ACCESS`。
- 枚举宽度、`sizeof`、布局和 ABI 分类完全复用底层整数。`ptr<E>` 的宽度仍为 `usize`。
- 枚举的表示就是底层整数的位模式；所有底层位模式都是有效枚举值，枚举器只是其中具名常量。unsafe `load`/`store`/`memmove` 可以产生未对应枚举器的位模式；比较、`switch` 和 `cast` 按该底层值处理，不因此产生 UB 或 trap。
- 枚举支持 `copy`、`eq`/`ne`、`lt`/`le`/`gt`/`ge`、`switch` 和 `sizeof`；比较按底层整数值进行。`switch` 接受枚举，并按底层整数值复用整数 `switch` 的映射：`0 ≤ v < d` 进入 `Lv`，其它值进入最后的默认标签 `Ld`；不按枚举器声明序号映射。`switch` 仍要求默认标签，不要求穷尽。
- 允许 `cast` 枚举 → 底层整数；禁止整数 → 枚举、算术、位运算、`trunc`、`bitcast` 和核心 `read`/`write`/`writeln`。非法类别 → `TC_CE_TYPE_MISMATCH`。
- 枚举器是编译期常量，可用于 `const`/`static var` 初始化器和跨模块 CT；不得作为赋值或 `read` 目标，否则报告 `TC_CE_CONST_ASSIGNMENT`；枚举器不可取址，否则报告 `TC_CE_ADDR_OF_CONST`。
- 实现可以在冻结 IR 前将枚举降低为底层整数，但不得改变 SEM 阶段的名义类型、可见性、诊断或 CT 结果。

### 3.8 void

- 仅作函数返回类型/`fnptr` 返回类型；不是值类型。
- 不得作参数、`var`、`const`、指针所指、`fnptr` 参数、转换目标、运算类型；可作 `fnptr` 返回。
- `ptr<void>` 非法；`fnptr<void>` = 零参零返回；`fnptr<void, T>` = 一参 T、返回 void。

### 3.9 类型等价

- 标量：按关键字。`isize`/`usize` 是独立的字长类型：宽度/范围由档案字长 W 决定，但不与任何固定宽度类型等价；与固定宽度类型之间必须显式 `cast`/`trunc`/`bitcast`。
- `isize`/`usize` 的宽度随 W 改变，但类型身份不随 W 改变：32 位档案中 `isize` 与 `int32` 同宽但不同型，64 位档案中与 `int64` 同宽但不同型；`usize` 同理对应 `uint32`/`uint64`。
- 结构体：名义等价；不同结构体即使字段相同也不同型。
- 枚举：名义等价；不同枚举即使底层类型和值相同也不同型；枚举与底层整数不同型。
- `ptr<T>`：`T` 等价才等价。
- `fnptr<ret, ps…>`：返回与参数逐项等价；参数名无关。
- 无子类型/隐式加宽/隐式窄化/隐式符号转换。
- 结构体/指针/`fnptr` 的赋值、传参、返回必须严格同型。

### 3.10 常量表达式

`const`/`static var` 初始化器与枚举显式值使用 `const_expr`（可含 `sizeof`）；`@padding(N)` 的 `N` 按 §2.6 单独约束：

- 字面量（整数/浮点/bool/`nullptr`）；
- 枚举器路径 `E.V`、`m.E.V` 或 `a.b.E.V`；
- 此前定义的 `const` 引用；`Self.K`（本模块 `const`，含 `private`）/ `m.K`/`a.b.K`（导入的 `const` 必须是 `public`；跨模块求值见 §4.10）；
- `const` 结构体字段读取 `<const>.<field>`（逐层；每层中间结果是 const 结构体值）；
- 纯运算：`add/sub/mul/div/mod/neg/abs/and/or/xor/not/shl/shr/eq/ne/lt/le/gt/ge`；
- `cast`/`trunc`/`bitcast`；
- `make S, …`（每个字段值必须是本节的 const 值形式：字面量、const 值路径（含 const 结构体字段读取）、枚举器路径或
  `nullptr`；字段位置不得写成 op_form 或嵌套 `make`，否则按 §15.4 的 value
  语法在 SYN 阶段报 `TC_CE_SYNTAX`）；
- `sizeof T`。

- **正向允许集**：未列入上述列表的 op 一律违规 → `TC_CE_CONST_FORM`，包括：
  - 控制与效果：`trap`/`br`/`br_if`/`switch`/`return`/`read`/`write`/`writeln`/`asm`；
  - 复制与内存：`copy`/`store`/`memmove`/`load.volatile`/`store.volatile`；
  - 指针与函数：`ptradd`/`ptrsub`/`ptrdiff`/`ptreq`/`ptrne`/`ptrlt`/`ptrle`/`ptrgt`/`ptrge`/`funcaddr`/`funceq`/`funcne`。

“字段全为 const”是值形式的限定，不是字段语法扩展；`make` 的字段位置仍按
§15.4 的 `named_arg = IDENT ":" value` / `value` 形式解析。常量求值按档案字长 W 执行；`sizeof`、`cast`/`bitcast`/`trunc`、布局与相关 `TC_CE_CONST_*`/`TC_CE_LAYOUT_OVERFLOW` 结果可随 W 不同，但在同一档案、模式、checked 状态、`X` 与选中 Token 流内确定。

- `const_expr` 的 op_form 不得带 `.wrap`/`.ieee`/`.nsw`/`.nuw`/`.volatile`；纯运算只接受上述基础助记符（不带模式后缀）。带后缀 → `TC_CE_CONST_FORM`（SEM）。

**禁止**：`var`/参数、`addr`、`load`、`call`、`funcaddr`、`read`、`write`、`unsafe` 操作。`const` 中的 `bitcast` 仅限数值↔数值（safe）；指针/`fnptr` 的位重解释在常量求值中不可用。

形态错误（未列入正向允许集、带非法后缀、指针/`fnptr` 位重解释）在 SEM 报 `TC_CE_CONST_FORM`；下列求值失败在 CT 报 `TC_CE_CONST_*`：

- strict 整数/浮点溢出、strict `shl` 溢出 → `TC_CE_CONST_OVERFLOW`；
- 整数除零、strict 浮点除零（含 `mod` 零除数）→ `TC_CE_CONST_DIV_ZERO`；
- 负移位计数 → `TC_CE_CONST_SHIFT`；
- strict 浮点无效操作/NaN 作为运算输入 → `TC_CE_CONST_FLOAT_INVALID`；裸 `nan` 字面量作为常量值合法，不构成运算输入；
- strict 浮点下溢 → `TC_CE_CONST_FLOAT_UNDERFLOW`；
- `cast` 溢出 → `TC_CE_CONST_CAST`。

常量表达式先做名称/类型检查，再做求值。

### 3.11 转换框架

| 形式 | 作用 | 规则 |
|---|---|---|
| `cast T, x` | 数值/bool 转换；枚举→底层整数 | 范围检查；失败 trap `TC_RE_CAST_OVERFLOW`；浮点按 §6.6；枚举按 §3.7.1 |
| `trunc T, x` | 整数窄化 | 仅整数，目标位宽 < 源；保留低位；不检查；目标/源位宽按 W（`isize`/`usize` 为 W）；目标位宽 ≥ 源 → `TC_CE_TRUNC_WIDTH` |
| `bitcast T, x` | 等宽位重解释 | 类别矩阵见下；等宽按 W（`ptr`/`fnptr` 宽度为 W）；类别禁止 → `TC_CE_TYPE_MISMATCH`；类别允许但位宽不等 → `TC_CE_BITCAST_WIDTH` |

**`bitcast` 类别矩阵**（行 = 源，列 = 目标；允许项仍须等宽）：

| 源 \ 目标 | 整数 | 浮点 | `bool` | `ptr<U>` | `fnptr<sig2>` | 结构体 | 枚举 |
|---|---|---|---|---|---|---|---|
| 整数 | safe | safe | 禁止 | unsafe | unsafe | 禁止 | 禁止 |
| 浮点 | safe | safe | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 |
| `bool` | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 |
| `ptr<T>` | unsafe | 禁止 | 禁止 | safe | 禁止 | 禁止 | 禁止 |
| `fnptr<sig1>` | unsafe | 禁止 | 禁止 | 禁止 | safe（仅同签名） | 禁止 | 禁止 |
| 结构体 | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 |
| 枚举 | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 | 禁止 |

- `nullptr` 禁止作为 `bitcast` 源或目标。
- 矩阵覆盖所有值类型类别；`void` 不是值类型（§3.8），作为转换目标 → `TC_CE_VOID`；函数、标签、模块不是类型，出现在类型位置按名称解析的既有诊断处理。
- 判定顺序：先查类别矩阵（禁止 → `TC_CE_TYPE_MISMATCH`），再查位宽（允许类别但不等宽 → `TC_CE_BITCAST_WIDTH`）。
- `ptr` 与 `fnptr` 宽度均为 `usize` = W，故 `ptr↔ptr` 恒等宽、`fnptr↔fnptr` 恒等宽；后者仍只允许同签名。
- 32 位档案中 `ptr`/`fnptr` 只能与 32 位整数等宽 `bitcast`；64 位档案只能与 64 位整数等宽。`bitcast isize, int32` 仅 32 位合法，`bitcast isize, int64` 仅 64 位合法。
- `trunc` 的源/目标位宽包含 W：例如 `trunc isize, int64` 在 32 位合法、在 64 位报 `TC_CE_TRUNC_WIDTH`；`trunc int32, isize` 在 64 位合法、在 32 位报 `TC_CE_TRUNC_WIDTH`。
- 指针重标记只用 `bitcast`；`cast` 不作用于指针（→ `TC_CE_TYPE_MISMATCH`）。
- `nullptr` 不需要转换：期望类型为 `ptr<T>`/`fnptr<…>` 时直接使用。
- 字面量在转换操作数位置的源类型见 §6.6.3。

### 3.12 对象、存储期与指针状态

**对象**是带类型和生命期的存储区域：

- 每个 `var`/参数/程序变量/`static var` 是一个对象；
- 结构体值是对象，其每个字段是对应的子对象；
- 宿主分配库创建的块是 `n` 个 `T` 元素组成的对象，每个元素是对应子对象（`n>=1`；§12.4）；
- 代码区/设备区不是语言对象，访问按 §6.7 的 trap/UB 规则处理；宿主对象位于宿主（堆）区，属于地址空间内的语言对象。

**生命期**：帧内对象从调用进入到返回；程序变量/`static var` 从程序开始到结束；宿主对象由运行时库创建/释放。生命期结束后，指向该对象的指针为**悬垂指针**。

**指针状态**：

| 状态 | 允许 | 禁止 |
|---|---|---|
| **null** | `copy`、比较、`ptrdiff`（按地址 0） | `load`/`store`/`ptradd`/`ptrsub`/`memmove`/`call_indirect`（trap） |
| **live** | 读/写、算术、比较、`memmove` | 超出对象边界 |
| **one-past** | 比较、`ptrdiff`、`ptradd` n=0、`ptrsub` n=0（保持 one-past）或回到对象内 | `load`/`store`、`ptradd` 非零、`memmove` |
| **dangling** | `copy`、返回、存入存储对象/字段、`bitcast ptr↔ptr`、比较、`ptrdiff` | 解引用、`ptradd`/`ptrsub`、`memmove` |

- **悬垂指针是地址值，不是立即 UB**：只有解引用、指针算术、`memmove` 或对原对象的访问才产生 UB；`copy`/返回/比较/`ptrdiff`/`bitcast ptr↔ptr` 定义。
- 地址、指针、`usize`/`isize` 的宽度均为 W；`ptrdiff` 返回 W 位 `isize`；`memmove` 的 `n` 为 W 位 `usize`。
- **对象边界与类型匹配**：
  - `load/store T` 访问的 `[p, p+sizeof T)` 必须完全位于一个 live 对象/子对象内，且该对象/子对象的类型必须严格为 `T`；
  - `memmove T` 的 dst/src 必须分别指向类型为 `T` 的 live 对象/子对象中的至少 `n` 个连续元素；
  - `ptradd`/`ptrsub` 的 `T` 必须与指针关联的对象/子对象类型匹配；
  - `bitcast ptr<T>, ptr<U>` 只安全地重标记地址；经类型不匹配的指针执行 `load`/`store`/`memmove`/`ptradd`/`ptrsub` 属于 UB；
  - `ptrdiff` 是 safe 地址差运算，不要求类型匹配；`T` 来自指令的显式类型参数，`p` 可为 `ptr<T>` 或 `nullptr`，`q` 可为任意 `ptr<U>` 或 `nullptr`，仍按同一对象、悬垂和跨对象规则确定结果；
  - 空指针仍按状态表先触发 trap 或保持定义行为，不做对象类型匹配；
  - checked build 对类型不匹配的 `load`/`store`/`memmove`/`ptradd`/`ptrsub` 报告 `TC_RE_ADDR_UNAVAILABLE`。
- **区外地址**：地址不在 §14.2 区表任何范围内，且不是任何区末尾的合法 one-past 边界时，称为区外地址。
  - 空指针仍先按 null 处理；
  - 非空区外地址用于 `load`/`store`/`memmove`/`ptradd`/`ptrsub`，或成为 `ptradd`/`ptrsub` 的结果时，报告 `TC_RE_ADDR_UNAVAILABLE`；
  - `ptrdiff` 与指针比较不访问内存，仍按地址值规则确定结果。
- `ptradd`/`ptrsub T`：
  - 以 `sizeof T` 为步长；`n` 是 W 位 `usize`；`n × sizeof T` 按数学值计算；
  - 结果必须在同一对象的 `[start, one-past]` 内；否则 UB；
  - `ptradd` 的输入为 one-past 时只允许 `n=0`；
  - `ptrsub` 可从 one-past 回到对象内，`ptrsub` 的 `n=0` 也允许并保持 one-past；
  - 输入为 dangling 时任何算术都 UB。
- **字段子对象**：字段各自是独立子对象；不能通过一个字段的指针 `ptradd` 进入相邻字段。
- `memmove T, dst, src, n`：
  - dst/src 必须分别指向类型为 `T` 的 live 对象/子对象中至少 `n` 个连续元素；
  - 重叠按临时缓冲；越界/悬垂/类型不匹配/未初始化读取 UB；
  - `n` 是 W 位 `usize`，`n × sizeof T` 按数学值计算；
  - `n=0` 不绕过指针状态检查：null → `TC_RE_NULL_POINTER`；one-past → 按状态表禁止 `memmove`；dangling → UB；只有 live 对象的指针可作为零长度 no-op。
- `ptrdiff T, p, q`：
  - `p` 必须为 `ptr<T>` 或 `nullptr`，`q` 必须为任意 `ptr<U>` 或 `nullptr`；`T` 来自指令的显式类型参数，不约束 `q` 的元素类型；
  - 同一 live 对象（含 one-past）内为精确字节差；
  - 两个悬垂指针若能确定来自同一原对象，则为原对象内的精确字节差，否则为环境定义；
  - 跨对象、或一个为 null 而另一个非 null，均为环境定义；两个 null 的结果为 0；
  - 结果不可由 W 位 `isize` 表示 → `TC_RE_PTRDIFF_OVERFLOW`。
- `ptreq/ptrne/ptrlt/le/gt/ge`：比较地址值；dangling 可比较；跨对象序，以及 null 与非 null 的序比较，均为环境定义。`ptreq`/`ptrne` 涉及 null 的相等性由地址 0 保留规则确定。
- `addr T, target`：产生指向 live 对象/子对象的指针（宽度 W）；生命期结束后变为 dangling；`const` 与枚举器不可取址。
- **未初始化存储**：`addr` 可取址；经 `load` 读取未初始化存储是 UB（unsafe 代码）；安全代码不可 `load`。
- **空结构体禁止**（至少 1 个字段），因此不存在零大小对象。
- **宿主对象**：宿主分配对象必须由至少 1 个 `T` 元素组成（`n>=1`）；`n=0` 不创建核心对象，由运行时库报错或返回库级错误。宿主对象位于宿主（堆）区，与核心对象遵循同一套边界/生命期规则；分配/释放 API 不在核心（§12.4）。

### 3.13 编译器实现要求

#### 3.13.1 类型身份与名义类型

编译器必须在 LEX/SYN、IMPORT、SEM、CT 与执行器之间保持一致的类型身份。类型等价、指针元素类型、函数指针签名、结构体标识与枚举名义身份以 §3.9 为准；内部种类标签或其它投影不得改变绑定、值、期望类型、可见性、诊断或 CT 结果。

W 相关的 `sizeof`、布局与地址属性由平台档案计算，不参与类型身份。枚举可以在 IR 冻结前降低为底层整数，但 SEM 与 CT 必须保留其名义枚举事实。类型对象如何存储、intern、共享和冻结属于实现契约，不得改变上述语义。

#### 3.13.2 类型验证

类型等价与转换规则见 §3.9/§3.11；编译器只增加以下验证顺序：

- 模式不适用于该类型/运算报告 `TC_CE_MODE`；`ptr<T>` 进入算术/位运算报告 `TC_CE_TYPE_MISMATCH`。
- 在 `const`/`static var` 初始化器与枚举显式值中，除数为常量 0 → `TC_CE_CONST_DIV_ZERO`（CT）。普通指令中除数为 0 → `TC_RE_DIV_ZERO`（RT），即使操作数是字面量 0，也不做静态折叠。
- `.nsw`/`.nuw` 的静态接受与诊断按 §6.15.1；它们不改变默认语义，只是优化承诺，精确定义见 §11.2.1。
- 常量求值始终按 §3.10 的 strict 规则执行；默认及 `.ieee` 运行时运算与 CT 使用同一精度、舍入与异常规则，不得依赖宿主浮点环境。`@fast_math` 只放宽 §11.3 规定的非 `.ieee` 浮点计算指令。

#### 3.13.3 指针、结构体与转换

- `addr` 的目标形式与 `const` 限制见 §5.5；参数地址只读，写穿报告 `TC_RE_WRITE_PROTECTED`。
- 空指针分类固定：`load`/`store`/`memmove`/`ptradd`/`ptrsub` 使用 `TC_RE_NULL_POINTER`；`call_indirect` 使用 `TC_RE_NULL_FUNCTION_POINTER`。不得混用。
- 指针访问、类型匹配与 UB 以 §3.12 为准；checked build 覆盖范围以 §14.3 为准；空指针、只读参数对象、区外地址、代码区与设备拒绝等定义好的 trap 在所有构建中必须执行。
- 不同函数的入口地址必须互不相同；实现必须禁用 ICF 或等价合并。
- 结构体布局、padding 与 `TC_CE_LAYOUT_OVERFLOW` 规则以 §3.7 为准；编译器在 SEM 阶段完成布局计算。
- 字段类型引用尚未定义完毕的其它结构体：在 SEM 名称阶段报告 `TC_CE_UNDEFINED_NAME`，位置见 §13.5.1；不按 `TC_CE_LAYOUT_OVERFLOW` 的 `struct` 声明位置处理。

转换验证顺序、类别矩阵、位宽与字面量源类型分别以 §3.11/§6.6.3 为准；普通字面量规则以 §2.4 为准。

---

## 4. 程序结构、模块与声明

### 4.1 文件、模块、模式

- 一个 `.tc` 文件 = 一个模块。非根模块按 §1.6 从 source root 得到候选规范包路径；根模块不参与包路径分配，文件名可以不是合法标识符。单组件 `import m` 的目标恒为 `m.tc`。
- 本轮编译的 source root 与 include root 是调用方提供并已完成绑定的有序目录序列。工程配置、命令行参数和测试 runner 如何产生这些序列不属于语言语义；编译器必须只消费绑定后的序列，并按 §4.5 确定性解析。调用方未提供显式根时使用的默认根集合属环境定义，但同样必须在 root 绑定阶段完成解析与身份固定。
- 同一模块实例在一轮编译中至多拥有一个规范包路径：多个 source root 产生相同候选路径时视为同一路径；产生不同候选路径，或同一模块实例以不同包路径可达，属工程/用法错误，不产生语言诊断。没有任何候选包路径的模块不能作为点号 import 目标，但可以按单组件 import 的搜索规则到达。
- 首条非空、非注释物理行必须是 `#program` 或 `#lib`；恰好一个；未声明模式、重复模式、模式后出现另一模式 → `TC_CE_SYNTAX`（SYN）。模式声明不得位于条件组内。
- `#program` 是入口模块；`#lib` 是库模块，不直接执行。
- 一个程序由一个 `#program` 及其可达 `#lib` 导入组成。根模块必须是 `#program`；以 `#lib` 作为根无法形成程序，按实现/API 错误处理，不产生语言诊断。

### 4.2 模块层序

**`#lib` 顶层成员必须按层出现**：

| 层 | 内容 | 要求 |
|---|---|---|
| 1 | `#lib` | 恰好一个 |
| 2 | `import` | 连续；必须在类型/值之前 |
| 3 | `struct` / `enum` | 类型定义；同层顺序不限 |
| 4 | `const` / `static var` | 模块常量/静态存储；初始化器必须是 const 表达式 |
| 5 | `func` | 函数定义；顺序不限 |

**`#program` 顶层**：

| 层 | 内容 | 要求 |
|---|---|---|
| 1 | `#program` | 恰好一个 |
| 2 | `import` | 连续 |
| 3 | `struct` / `enum` | 类型定义；同层顺序不限 |
| 4 | 指令/声明体 | `var`/`const` 声明、`label` 声明、指令与 `unsafe` 块；`var` 是程序变量；无 `func`/`static`/可见性/`Self` |

- 跨层交错 → `TC_CE_MODULE_LAYER`（SYN）。
- 模块层序按 §2.8 选择后的项序列检查；条件 directive 本身不占层，未选中分支的项不参与层序。
- `#lib` 成员缺 `public`/`private` → `TC_CE_MISSING_VISIBILITY`。
- `#program` 使用 `func`/`static`/`public`/`private`/`Self`，或 `#lib` 使用顶层 `var`/`label`/指令/`unsafe` 块 → `TC_CE_PROGRAM_MODE_MISUSE`。

### 4.3 `#program` 语义

- 顶层 `var`/`const` 是**程序体声明**：`var` 建立程序变量，`const` 是编译期常量；可见性从声明处到程序末尾（源序）。
- 指令按源序执行；遇到 `end of file` 正常终止。
- 顶层可以出现 `label`/`br`/`br_if`/`switch`；`#program` 是一个控制流域。
- 顶层 `var` 在声明执行后初始化；DI 规则同函数体（§5.4）。
- 每次运行重新初始化程序变量与所有可达库的 `static var`（后者由 const 初始化，见 §4.7）。

### 4.4 `#lib` 语义

- `static var` 在程序准备阶段用 const 初始化；初始化失败是编译期错误（因为只允许 const），不存在运行时静态初始化失败。
- 函数可以调用后定义的函数；递归允许（§9.4）。
- `#lib` 不自动执行任何代码；需要初始化的库可以提供 `public func init()`，由 `#program` 显式调用。

### 4.5 导入与模块解析

```tc
import m
import a.b
import std.mem
```

- 导入路径由一个或多个 `IDENT` 组件组成。单组件 `import m` 的搜索顺序为：导入文件所在目录 → include 根目录（按给定顺序）→ 首个匹配的 `m.tc`。
- 单组件 `import std` 是保留根特例：只搜索工具链私有标准库 source root。私有根本身缺失、不可读或版本不符属工具链能力/实现错误；私有根有效但其中不存在 `std.tc` 时报告 `TC_CE_IMPORT_NOT_FOUND`，不得回退到用户 source root、include root 或当前目录。
- 点号 `import a.b` 只从 source roots 解析：`a.b` 映射为 `<source-root>/a/b.tc`，`std.mem` 映射为工具链私有标准库 source root 下的 `std/mem.tc`。
- 点号 import 不使用导入文件所在目录或 include roots。
- `std.*` 的私有根本身缺失、不可读或版本不符属工具链能力/实现错误；私有根有效但目标模块缺失时报告 `TC_CE_IMPORT_NOT_FOUND`。
- source roots 按调用方给定的顺序排列；首个匹配胜出。同一包路径在多个 source roots 出现时，后续根不参与该包路径解析。
- source 与 include 根合计最多 32 个；按调用输入解析后、canonical 化前计数，重复根按独立逻辑根计数。工具链私有标准库 source root 若参与本轮解析，作为一个逻辑 source root 计数，不因 `std` 与 `std.*` 的多次使用重复增加。超限属工程/用法错误，不产生语言诊断。
- 不存在的 source root 是合法空候选根；已存在但最终不是目录的 source root 属工程/用法错误。点号解析按 source root 顺序检查候选：候选初始不存在时继续后续 root；候选一旦被实际观察或打开，之后发生缺失、身份变化、目录替换或非法候选必须失败关闭，不得改选后续 root。第一个通过观察和身份校验的候选胜出。
- 调用输入中的相对根路径只在 root 绑定阶段相对调用者 cwd 解析；绑定后模块解析只使用已绑定的 fd/canonical 路径，不再依赖 cwd。
- 路径中的中间组件必须是目录；不得出现空组件、`.`、`..` 或非标识符组件。
- 路径组件总数固定为 256；超限属实现资源错误，不产生语言诊断。
- source root 与 include root 的实际目录与绑定属环境定义，实现必须文档化；规范包身份与解析规则以本节为准。解析是确定的：首个匹配胜出，不产生 `AMBIGUOUS`。
- 找不到目标文件 → `TC_CE_IMPORT_NOT_FOUND`。
- 目标文件必须是 `#lib`；导入 `#program` → `TC_CE_IMPORT_NOT_LIB`。
- 目标在当前递归栈上 → `TC_CE_CIRCULAR_IMPORT`（循环优先于重复）；同一导入者的导入列表重复引用同一解析目标 → `TC_CE_DUPLICATE_IMPORT`（位置为后一个 `import`）；不同导入者共享同一已解析目标 → 正常复用，不诊断。
  “循环优先于重复”只描述同一条 `import` 边上的目标分类顺序（先在递归栈上判循环，
  再判导入者重复引用），不是跨 `import` 边的全局首诊优先级；跨边首诊仍按 §13.2 的
  `module_order`/模块内源序。
- 模块实例身份按 §1.6 的 canonical 父目录身份与最终目录项身份确定，不以导入路径或包路径唯一确定；同名但不同模块实例的 `m.tc` 各自独立。每个 `import` 绑定到其规则解析到的模块实例；`m.x`/`a.b.x` 只访问该绑定实例。不同导入者可以绑定不同实例，但同一模块实例的规范包路径必须唯一。
- 同一模块实例只有一份模块静态存储（§4.7）。
- 导入路径占用**模块命名空间**。路径首组件不得与本文件模块成员或局部值名冲突 → `TC_CE_IMPORT_NAME_CONFLICT`；共享首组件的多个导入合法，例如 `import a.b` 与 `import a.c`。
- 导入前缀按最长已绑定导入路径解析。`import a.b` 与 `import a.b.c` 可以共存：`a.b.c.f` 绑定后者，`a.b.f` 绑定前者；模块路径可以同时作为包前缀。
- 访问导入成员必须限定：`m.f`、`m.K`、`m.S`、`a.b.f`、`a.b.K`、`a.b.S`；且成员必须是 `public`。模块前缀本身不是值。
- `std` 是工具链保留的 import 顶层包命名空间。`std.*` 只能从私有只读标准库 source root 解析；用户 source root、include root、当前目录和用户文件不得覆盖或伪造该命名空间。
- 该保留规则不改变普通标识符的词法资格；本地值或成员可以命名为 `std`，但同模块存在 `std` 或 `std.*` 导入时，导入首组件仍按 `TC_CE_IMPORT_NAME_CONFLICT` 规则检查。
- 不支持别名/选择性导入/通配导入/重导出；传递依赖不会自动可见；`public` 签名使用导入类型时，客户端必须同样导入该模块。

### 4.6 可见性

| 修饰符 | 本模块 `Self.x` | 导入 `m.x` / `a.b.x` |
|---|---|---|
| `public` | 可访问 | 可访问 |
| `private` | 可访问 | `TC_CE_PRIVATE_ACCESS` |

- 可见性只由修饰符决定；与名字字符无关。
- `public static var` 可读可写（`m.x`/`a.b.x`）；`public const` 只读；`public func` 可调用；`private` 成员只能 `Self.x`。`public enum` 的枚举器随类型一起公开。
- `private` **类型** 出现在 `public` 签名、`public struct` 字段、`public const`/`public static var` 的声明类型或初始化器中 → `TC_CE_PRIVATE_TYPE`（SEM）。
- 导入的 `private` 类型出现在 `public` 位置同样报 `TC_CE_PRIVATE_TYPE`；其它位置使用导入的 `private` 成员/类型报 `TC_CE_PRIVATE_ACCESS`。
- `public` 初始化器引用 `private const` 是允许的（值内联，不泄露名字）；引用 `private` 类型/成员按上述规则检查。

### 4.7 模块常量与静态存储

```tc
public const K: int32 = 42
public static var counter: int32 = 0
```

- `const`：编译期常量；无运行时存储、无地址；使用处内联。
- `static var`：模块静态存储；初始化器必须是 `const_expr`；在程序准备阶段一次性写入；**同一模块实例的所有导入者**共享同一个存储对象，同名但不同模块实例各自独立；可写。已解析模块实例的跨分支复用不会创建第二份静态存储。模块实例身份见 §4.5。
- `static var` 不参与运行时初始化顺序问题：初始化器是常量，不需要执行代码。
- `static var` 的 `addr` 在程序生命期内有效。
- 模块 `const`/`static var` 的初始化器**按源序**求值；只可引用更早的 `const` 或枚举器。前向引用/自引用 → `TC_CE_UNDEFINED_NAME`。跨模块求值顺序见 §4.10。

### 4.8 函数命名空间与 `Self`

- 函数名属于模块命名空间，不是程序全局；不同模块可以同名。
- 本模块函数在函数体内必须写 `Self.f`；导入函数写 `m.f` 或 `a.b.f`；裸函数名在函数体**值位置** → `TC_CE_FUNCTION_SCOPE_ACCESS`。
- 局部 `var`/`const`/参数名可以与本模块函数名/模块成员同名；因为模块成员必须限定访问，不产生歧义。
- 模块级 `struct`/`enum`/`const`/`static var`/`func` **共用同一模块成员命名空间**，之间不得重名 → `TC_CE_DUPLICATE_MEMBER`；局部值名不属于该命名空间（§5.1）。
- `Self` 只在 `#lib` 中合法；`#program` 使用 → `TC_CE_PROGRAM_MODE_MISUSE`。

### 4.9 入口与终止

- `#program` 的第一个运行时语句（含 `var` 初始化器）即入口；无特殊 `main`。
- 执行到程序体末尾正常终止；进程退出状态为环境定义。
- `trap` 指令、运行时 trap、`#program` 顶层 `trap` 均终止程序；不执行清理。
- 无 `exit` 指令；需要非零退出码时用 `trap` 或宿主约定。

### 4.10 跨模块常量求值（CT）

- `const`/`static var` 初始化器与枚举显式值在编译期求值；同一初始化器或枚举显式值在一个模块或钻石依赖中只求值一次，成功与失败都只产生一次结果。
- 求值一个初始化器或枚举显式值时，遇到 `Self.K`/`m.K`/`a.b.K` 或枚举器路径先求值目标声明；初始化器内的常量引用按源文法从左到右依次求值，`make` 的命名字段按书写顺序。
- CT 以 `module_order`/模块内源序为启动顺序，对每个初始化器和枚举显式值按源文法递归求值依赖；同一初始化器或枚举显式值只求值一次，成功与失败都缓存。
- 注解参数按 §9.6 在 SEM 内预先求值的常量使用同一缓存；CT 类求值失败不在 SEM 报告，普通 CT 不重复求值，也不改变其启动顺序。
- 首个失败是上述求值序列中的第一个失败；失败归属于目标声明或枚举器，引用处不产生级联诊断；注解参数的 CT 类求值失败仍归属目标声明或枚举器。报告后停止，不再求值其它常量。
- 未被任何依赖触达的独立错误按启动顺序（`module_order`、模块内源序）处理。
- 常量依赖无环：同模块只能引用更早的 `const` 或枚举器，跨模块只能沿导入 DAG 单向引用。

### 4.11 编译器实现要求

#### 4.11.1 模块发现与 LEX/SYN 闭包

1. 从根模块开始，对当前模块执行条件选择与 LEX→SYN；成功后加入 `module_order` 并标记已访问。条件选择使用本轮编译统一的条件环境，并先于本步后续的 `import` 遍历。
2. 按该模块 `import` 的源序逐条处理：
   - 目标文件不存在记录 `TC_CE_IMPORT_NOT_FOUND`；
   - 目标在当前递归栈上记录 `TC_CE_CIRCULAR_IMPORT`（循环优先于重复；该优先仅针对同一条边，跨边首诊按 §13.2）；
   - 当前导入者已引用同一解析目标记录 `TC_CE_DUPLICATE_IMPORT`；
   - 目标已解析且不在当前栈上正常复用，不重复 LEX/SYN 解析，不重复加入 `module_order`；
   - 新目标递归执行本算法。
3. 目标存在但模式为 `#program`：仍执行 LEX→SYN；不继续发现该目标的 `import`；在 IMPORT 阶段记录 `TC_CE_IMPORT_NOT_LIB`。
4. 任何 LEX/SYN 错误立即报告并停止。第 2 步记录的导入错误延迟到 IMPORT 阶段，不阻止继续发现其它导入。
5. 每个成功发现的模块只做一次条件选择与 LEX/SYN 解析。`module_order` 记录模块实例（§1.6 的 canonical 父目录身份与最终目录项身份）；同名但不同模块实例分别记录。所有可达模块 LEX/SYN 成功后，`module_order` 固定；后续阶段不得因依赖拓扑或哈希遍历改变它。

#### 4.11.2 IMPORT 阶段

1. 按 `module_order` 与模块内 `import` 源序定位每个导入路径的目标文件；搜索顺序、保留根与失败语义以 §4.5 为准。
2. 目标必须是 `#lib`；导入 `#program` 报告 `TC_CE_IMPORT_NOT_LIB`。
3. 同一导入者重复引用同一解析目标报告 `TC_CE_DUPLICATE_IMPORT`；不同导入者共享同一目标属于正常复用。
4. 目标在当前递归栈上报告 `TC_CE_CIRCULAR_IMPORT`；循环优先于重复，该优先仅
   适用于同一条 `import` 边的分类，跨边首诊仍按 §13.2。
5. 导入路径首组件占用模块命名空间；首组件与本模块的模块成员名或局部名冲突报告 `TC_CE_IMPORT_NAME_CONFLICT`。共享首组件的多个导入合法。检查与 `import` 的文本位置无关。每个 `import` 的成员访问绑定到该导入者解析到的模块实例；签名、静态存储和成员表以模块实例身份为键，不以导入路径为键。
6. 导入成功后，按依赖 DAG 的逆向拓扑序收集全部可达模块实例的函数签名、结构体定义与模块成员；同层并列时按 `module_order` 打破平局。签名收集不得依赖函数表遍历顺序。
7. IMPORT 阶段不报告名称解析、类型或 CFG 诊断；这些属于 SEM。

#### 4.11.3 可见性、成员与声明验证

- 导入方访问 `private` 成员报告 `TC_CE_PRIVATE_ACCESS`，不得改报 `TC_CE_UNDEFINED_NAME`/`TC_CE_UNDEFINED_FUNCTION`。
- `private` 类型出现在公开位置报告 `TC_CE_PRIVATE_TYPE`；模块成员重名报告 `TC_CE_DUPLICATE_MEMBER`。
- 函数体中的裸名解析顺序见 §5.6；函数体内裸名在值位置命中本模块值成员报告 `TC_CE_FUNCTION_SCOPE_ACCESS`；命中本模块 struct 名报告 `TC_CE_TYPE_MISMATCH`。
- `Self` 与导入功能限制以 §4.5/§4.8 为准。
- `var` 缺 `=` 或初始化器报告 `TC_CE_VAR_MISSING_INIT`（SYN）；初始化器必须是一个 op，不能是裸值。结构体声明、函数声明、导入声明与块结构必须符合本文 EBNF；不符合的形态使用 `TC_CE_SYNTAX` 或对应的专用 SYN 码，不得为产生后续语义诊断而放宽语法。

#### 4.11.4 跨模块常量求值（CT）实现

跨模块 CT 按需求值：每个 `const`/`static var` 初始化器和枚举显式值有未求值/求值中/成功/失败状态；遇到 `Self.K`/`m.K`/`a.b.K` 或枚举器路径时先递归求值目标；成功使用缓存值，失败归属目标声明或枚举器，引用处不产生级联诊断。注解参数的 CT 类求值失败仍归属目标声明或枚举器。首个引用失败后停止，后续引用不再求值。

CT 以 `module_order`/模块内源序为启动顺序，对 `const`/`static var` 初始化器与枚举显式值按需求值；初始化器内的常量引用按源文法从左到右递归求值，`make` 的命名字段按书写顺序；该顺序只决定 CT 的依赖求值与诊断，不改变 §3.10 的名称/类型检查阶段，是 §13.2 模块顺序在 CT 子阶段的例外。

同一初始化器或枚举显式值在模块内或菱形依赖中只求值一次；成功与失败都缓存。常量依赖无环：同模块只能引用更早的 `const` 或枚举器，跨模块只能沿导入 DAG 单向引用。

注解参数在 SEM 内按 §9.6 预先求值的常量使用同一缓存；CT 类求值失败不在 SEM 报告，普通 CT 不重复求值，也不改变普通 CT 的启动顺序。

CT 失败按 §3.10 映射为 `TC_CE_CONST_*`；枚举值重复、自动递增溢出或越界映射为 `TC_CE_ENUM_VALUE_RANGE`；`const` 中的指针/`fnptr` 位重解释报告 `TC_CE_CONST_FORM`。

结构体布局与 `sizeof` 在 SEM 阶段计算并缓存；普通指令中的 `sizeof` 不参与 CT；`TC_CE_LAYOUT_OVERFLOW` 在 SEM 报告。`static var` 初始化失败是编译期错误；`#lib` 不自动执行代码，需要运行时初始化的库提供显式 `public func init()`，由 `#program` 调用。

---

## 5. 存储对象、作用域与确定初始化

### 5.1 存储对象的种类

| 存储对象 | 建立方式 | 存储期 | 可写 | 参与 DI |
|---|---|---|---|---|
| 参数 | `func` 形参 | 调用帧 | 否（只读） | 入口即已初始化 |
| 局部 `var` | 函数体 `var` | 调用帧 | 是 | 是 |
| 程序 `var` | `#program` 顶层 `var` | 程序 | 是 | 是 |
| `static var` | `#lib` 成员 | 程序 | 是 | 入口即已初始化 |

`const` 建立编译期值名，但不建立存储对象，不参与 DI。

存储对象是抽象的命名存储，不是实现层的存储编号或数组索引；其编号、顺序、帧内偏移及 VM/AOT 中的具体表示均不可观察，不得作为地址或指针值。

- **没有块级作用域**：`var`/`const` 是函数/程序作用域；`unsafe`/`asm` 块也不引入新作用域。
- 名字从声明处可见到函数/程序末尾（源序）；对 `var`/`const`，声明处指其初始化器结束之后，初始化器内引用该名字 → `TC_CE_UNDEFINED_NAME`；不得在声明前使用。
- 同一函数/程序内不得重名（`var`/`const`/参数共享值名字空间；标签不在其中）→ `TC_CE_DUPLICATE_NAME`。
- 标签有独立的标签命名空间：同一函数/程序内标签名与值名可以相同；值位置解析值，分支位置解析标签。
- 局部名可以与模块成员同名；模块成员必须 `Self.`/`m.` 限定。
- **局部**值名与类型名分属不同命名空间：局部 `var`/`const`/参数可以与结构体或枚举名相同（类型位置解析类型，值位置解析值）。模块级 `struct`/`enum`/`const`/`static var`/`func` 仍共用模块成员命名空间（§4.8），不得重名。

### 5.2 `var` 与 `const`

```tc
var x: int32 = add int32, a, b
const K: int32 = 42
```

- **`var` 必须带初始化器**；缺 `=` 或初始化器 → `TC_CE_VAR_MISSING_INIT`。
- `var` 的初始化器必须是一个 op（`copy T, …`、计算、`call`、`read`、`make` 等）或具有单一
  隐式输出的 asm（§7）；`const` 初始化器是 `const_expr`，允许字面量，但不得包含 asm。asm
  正常返回后初始化目标，raw asm 不返回时不提交。
- `var` 执行后存储对象初始化为该值；再次执行同一 `var`（循环/跳转）会重新初始化。
- `var` 的初始化器不在该声明的名字作用域内；初始化器内自引用 → `TC_CE_UNDEFINED_NAME`（§5.1）。
- `const` 必须带 `const_expr`；编译期求值；无存储、无地址；不得作为赋值目标。
- `const` 的可见性从初始化器之后到作用域末尾；前向引用/自引用 → `TC_CE_UNDEFINED_NAME`。

### 5.3 参数

- 按值传递；只读；在函数入口已初始化。
- 参数不得赋值、不得作为 `read` 目标 → `TC_CE_PARAMETER_ASSIGNMENT`。
- `addr` 参数合法，得到只读参数对象地址；经该地址 `store` → `TC_RE_WRITE_PROTECTED`。
- 指针/结构体参数按值复制；结构体的指针字段复制地址（所指对象共享）。

### 5.4 确定初始化（DI）

- 每个 `var` 存储对象在函数/程序入口处于**未初始化**。
- `var x: T = …` 成功执行后，`x` 在该路径上变为已初始化。
- 读取 `x`、把 `x` 作为赋值目标、把 `x` 作为 `read` 目标，均要求在该程序点**所有可达路径**上已初始化；否则 `TC_CE_UNINITIALIZED`。
- **`var` 声明自身的初始化器除外**：`var x: T = …` 的初始化器在 `x` 进入作用域前求值，不要求 `x` 先前已初始化；`var x: T = read T` 读取成功后 `x` 才变为已初始化。已有变量的 `x = read T` 仍要求 `x` 已初始化。
- asm 的 `out`/`inout` 目标按普通赋值目标处理，执行前必须已确定初始化；`out` 不改变 DI。只有 `var x: T = asm…` 在 raw asm 正常返回后使 `x` 变为已初始化。
- 分支汇合取合取：所有前驱都已初始化才算已初始化。
- 循环：循环体回边按前驱处理；`var` 在循环体内重新执行会重新初始化同一存储对象。
- `param`/`static var` 入口即已初始化。
- `const` 不参与。
- 不可达代码不参与 DI（§13.4）。

### 5.5 地址与 `const`

- `addr T, x` 只接受 `var`/参数/`static var`/字段路径；`const`、`Self.K`/`m.K`/`a.b.K` 与枚举器 `E.V`/`m.E.V`/`a.b.E.V` 无地址 → `TC_CE_ADDR_OF_CONST`。
- `addr` 结果：`var` → 可写帧/静态地址；参数 → 只读参数地址；`static var` → 静态地址。
- 对 `var` 取址不改变其可写性；对参数取址写穿是运行时 `TC_RE_WRITE_PROTECTED`。
- 局部 `var`/参数地址在函数返回后悬垂；`static var`/程序 `var` 的地址在程序生命期内有效。悬垂指针的 `copy`/返回/存入/比较/`ptrdiff`/`bitcast ptr↔ptr` 定义；解引用、指针算术、`memmove` 是 UB（§3.12）。

### 5.6 名字解析

本节只适用于值位置；类型位置按 §3.9/§6.13 解析，不适用 `TC_CE_FUNCTION_SCOPE_ACCESS`。

函数/程序体内裸标识符按以下顺序解析：

1. 当前函数/程序的 `var`/`const`/参数（从声明处可见）；
2. 若未命中，检查是否为本模块**值成员**（函数/`const`/`static var`）：是 → `TC_CE_FUNCTION_SCOPE_ACCESS`（必须 `Self.`）；若为本模块 struct 或 enum 名 → `TC_CE_TYPE_MISMATCH`（类型不能作值）；
3. 否则 → `TC_CE_UNDEFINED_NAME`。

作为赋值目标时同样按本节解析：裸本模块函数名 → `TC_CE_FUNCTION_SCOPE_ACCESS`；裸本模块 struct 或 enum 名 → `TC_CE_TYPE_MISMATCH`；`Self.f`/`m.f`/`a.b.f` 已解析为函数 → `TC_CE_TYPE_MISMATCH`；未解析 → `TC_CE_UNDEFINED_NAME`。

点号路径按以下顺序解析：

1. `Self.` 只解析本模块成员；首成员为 `const`/`static var` 时，后续组件按结构体字段路径继续；首成员为函数或类型时，值位置报告 `TC_CE_TYPE_MISMATCH`，不继续把后续组件解释为枚举器；
2. 否则取匹配已绑定 import 路径的最长前缀；命中后，剩余路径在该导入模块的成员命名空间中解析；首成员为 `const`/`static var` 时后续组件按结构体字段解析，首成员为枚举类型且恰余一个枚举器名时解析为枚举器，首成员为函数或其它类型时报告 `TC_CE_TYPE_MISMATCH`；
3. 若无导入前缀，首标识符先按当前函数/程序的 `var`/`const`/参数解析；命中后，其余组件为结构体字段路径；
4. 若无本地值，首标识符若为本模块枚举名且恰好余一个枚举器名，则解析为枚举器常量；若枚举器不存在 → `TC_CE_UNDEFINED_NAME`；
5. 其余情况按裸标识符规则处理首组件：本模块值成员 → `TC_CE_FUNCTION_SCOPE_ACCESS`，本模块结构体/枚举名 → `TC_CE_TYPE_MISMATCH`，未解析 → `TC_CE_UNDEFINED_NAME`。

因此 `E.V` 在本地存在名为 `E` 的结构体值时是字段访问；只有本地无该值且 `E` 为枚举类型时才解释为枚举器。`m.E.V`/`a.b.E.V` 先按最长导入前缀绑定模块，再解析枚举器。赋值目标使用同一顺序；类型位置不适用枚举器路径，`E.V` 不构成类型。

### 5.7 编译器实现要求

#### 5.7.1 确定初始化数据流

编译器必须为顶层程序体和每个函数建立封闭 CFG（§8.7.1），并在可达子图上求最大固定点：

```text
IN[program entry] = ∅
IN[function entry] = 当前函数的全部参数
IN[n] = ∩ EDGE_OUT[p → n]        /// p 为 n 的全部可达前驱
EDGE_OUT[p → n] = OUT[p]         /// 无块作用域，不做作用域退出裁剪
OUT[var x = rhs] = IN[n] ∪ {x}
OUT[x = rhs] = IN[n]             /// x 必须 ∈ IN[n]；结果覆盖同一存储对象，不改变成员关系
OUT[const ...] = IN[n]           /// 无运行时效果的身份节点
OUT[其他指令] = IN[n]
```

- `U[n]` 是当前函数/程序内全部运行时绑定的全集：当前函数形参（若为函数）以及函数/程序内所有 `var` 存储对象，不论相应 `var` 是否已经执行；不包含 `const`、其它函数的绑定或模块 `static var`（后者入口即已初始化，不进入 `U`）。
- 对非入口可达节点，以 `U[n]` 初始化 `IN[n]` 与 `OUT[n]`，再按上表单调向下迭代，直至稳定；两个入口边界值保持不变。工作队列、节点遍历与回边发现顺序不得改变最终结果。
- 最大固定点等价于路径语义：绑定属于 `IN[n]`，当且仅当从当前控制流域唯一入口到 `n` 的每一条有限可达路径都已初始化该绑定。
- 没有任何可达前驱的非入口节点不定义 `IN`；它们已由可达性排除，不参与固定点。
- `br_if` 的常量条件不裁剪任何边；两条后继都参与可达性与 DI。不得实现静态条件折叠或三态判定。
- `switch` 的所有目标标签（含默认标签）都是可达后继；不得因常量选择器删除边。
- CFG 构建、调用原子节点与缺失返回判定以 §8.7.1/§8.7.3 为准。

#### 5.7.2 初始化诊断分层

| 层次 | 违规形态 | 错误码 | 性质 |
| ---- | -------- | ------ | ---- |
| 语法层 | `var` 声明缺少 `= <rhs>` | `TC_CE_VAR_MISSING_INIT` | 纯形态；与控制流无关 |
| 名称层 | 标识符未声明、尚未源序可见或已越出函数/程序作用域 | `TC_CE_UNDEFINED_NAME` | 名称解析 |
| 数据流层 | 声明存在，但在可达使用点不满足确定初始化 | `TC_CE_UNINITIALIZED` | CFG 固定点 |

`TC_CE_VAR_MISSING_INIT` 不得降级为通用语法错误；`TC_CE_UNINITIALIZED` 不得替代名称解析错误。不定义针对单一控制流语句的初始化错误码。

#### 5.7.3 赋值目标检查顺序

名字解析见 §5.6。赋值目标验证按以下顺序：

1. 解析基址与目标种类：简单变量、`Self.x`/`m.x`、字段路径。
2. 目标可写性、字段存在性与路径规则以 §6.14 为准。
3. 右侧结果类型与整块赋值例外以 §6.14 为准。
4. DI 检查以 §5.4 为准；`var` 声明自身的初始化器不要求目标先前已初始化。

---

## 6. 指令集

### 6.1 统一指令形态

指令形态的文法见 §15.4；`arg` 可为 type/value/label/function/struct/named_arg。

规则：

1. **`=` 是每条指令的一部分**；`lhs` 为可赋值目标（存储对象/字段/`Self.x`/`m.x`/`a.b.x`）或 `_`（无结果/仅效果/控制）。
2. **一条指令一个 op**；操作数是值，不得嵌套 op/call。
3. 类型是**参数列表中的一种**，由 opcode 表决定它出现在哪个位置；有的 op 无类型（`br`/`return`/`trap`），有的首项是函数名/标签/结构体名/类型（由 opcode 表定义）。语法层不强制“类型永远第一”，但 §6.2 的表中类型参数写作第一个参数。
4. `copy T, x` 是复制指令；赋值/初始化必须写 `copy` 或其它 op。
5. `var` 初始化器的合法形态以 §5.2 为准；`var` 是声明，不是指令。
6. 不允许 `x = add T, y, mul T, a, b` 这类嵌套；先落到临时变量。
7. `_` 是独立的丢弃记号 `DISCARD`，不能作为读取操作数，也不能作变量/参数/字段/标签/结构体/函数等声明名；在只接受 `IDENT` 的位置出现 → `TC_CE_SYNTAX`（SYN）。
8. `call` 的实参可以按位置或按名字写；名字必须匹配形参且保持声明顺序（§9.4）。
9. `make` 的字段可以按位置或按名字写；名字必须匹配字段且保持声明顺序（§3.7、§6.2.7）。
10. `switch`/`br` 的目标是同一函数/程序内的标签。
11. asm 是 §7 的多行 raw block 例外：头部可出现在指令、`var` 初始化器或为诊断而按 `const_expr`
    语法解析的上下文中，body 不是 TC 操作数或嵌套 op；具有单一隐式输出的 asm 可作为 `var`
    初始化器。asm 在 `const_expr` 中仅由 SEM 按 `TC_CE_CONST_FORM` 拒绝，不作为可求值形式。

### 6.2 opcode 表（规范性）

> 下表是除 §7 内联汇编外的指令集**单一事实源**。`d` 表示 LHS；`T` 是类型参数；`_` 表示效果/控制。安全列：`safe` 可在 safe 代码中；`unsafe` 必须处于 `@unsafe` 或 `unsafe` 块；`cond` 表示取决于被调函数。

#### 6.2.1 算术

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `add` | `d = add T, a, b` | 有符号/无符号整数、浮点 | T | pure | 有符号溢出；浮点 strict 异常 | safe |
| `add.wrap` | `d = add.wrap T, a, b` | 有符号整数 | T | pure | 无 | safe |
| `add.ieee` | `d = add.ieee T, a, b` | 浮点 | T | pure | 无（返回 inf/NaN） | safe |
| `sub` / `sub.wrap` / `sub.ieee` | 同上 | 同上 | T | pure | 同上 | safe |
| `mul` / `mul.wrap` / `mul.ieee` | 同上 | 同上 | T | pure | 同上 | safe |
| `div` | `d = div T, a, b` | 整数/浮点 | T | pure | 除零；整数 `INT_MIN/−1`；浮点 strict 异常 | safe |
| `div.ieee` | `d = div.ieee T, a, b` | 浮点 | T | pure | 无 | safe |
| `mod` | `d = mod T, a, b` | 整数/浮点 | T | pure | 除零；浮点 strict 异常 | safe |
| `mod.ieee` | `d = mod.ieee T, a, b` | 浮点 | T | pure | 无 | safe |
| `neg` | `d = neg T, a` | 整数/浮点 | T | pure | 有符号 `INT_MIN`；无符号按 `0−a mod 2^n` | safe |
| `neg.wrap` | `d = neg.wrap T, a` | 有符号整数 | T | pure | 无 | safe |
| `abs` | `d = abs T, a` | 整数/浮点 | T | pure | 有符号 `INT_MIN` | safe |
| `shl` | `d = shl T, a, k` | 整数 | T | pure | 负计数；结果不可表示（非零 `a` 的 `k>=n` 必溢出） | safe |
| `shl.wrap` | `d = shl.wrap T, a, k` | 整数 | T | pure | 负计数 | safe |
| `shr` | `d = shr T, a, k` | 整数 | T | pure | 负计数 | safe |

> `.nsw`/`.nuw` 是 `@fast` 内的优化承诺后缀（§11.2），不改变默认语义；精确谓词见 §11.2.1，不在本节表单列。

#### 6.2.2 位运算与逻辑

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `and` / `or` / `xor` | `d = and T, a, b` | 整数、`bool` | T | pure | 无 | safe |
| `not` | `d = not T, a` | 整数、`bool` | T | pure | 无 | safe |

- `T=bool` 时是逻辑运算；`T=整数` 时按位。
- 严格求值，**不短路**；短路用 `br_if`/`br` 显式分支。

#### 6.2.3 比较

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `eq` / `ne` / `lt` / `le` / `gt` / `ge` | `d = eq T, a, b` | 整数/浮点/枚举；`eq`/`ne` 也接受 `bool` | `bool` | pure | 无 | safe |

- 浮点 NaN 语义：`eq/lt/le/gt/ge` 对 NaN 返回 false，`ne` 返回 true。
- 整数按数学值；无符号按非负值；`bool` 只支持 `eq`/`ne`；枚举比较规则见 §3.7.1。
- 指针/`fnptr` 不使用本组；用 §6.2.5/§6.2.6。

#### 6.2.4 转换

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `cast` | `d = cast T, x` | 数值/bool；枚举→底层整数 | T | pure | 范围不可表示 → `TC_RE_CAST_OVERFLOW` | safe |
| `trunc` | `d = trunc T, x` | 整数→更窄整数 | T | pure | 无 | safe |
| `bitcast` | `d = bitcast T, x` | 等宽数值/指针/`fnptr` | T | pure | 无 | 见 §3.11：ptr↔int、fnptr↔int 为 unsafe |

#### 6.2.5 内存与指针

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `load` | `d = load T, p` | `T` 值类型 | T | read | 空指针；区外/代码区或设备策略不允许该访问 → `TC_RE_ADDR_UNAVAILABLE`；越界/悬垂/未初始化 UB | unsafe |
| `load.volatile` | `d = load.volatile T, p` | 同上 | T | read/volatile | 同上 | unsafe |
| `store` | `_ = store T, p, v` | `T` 值类型 | — | write | 空指针 → `TC_RE_NULL_POINTER`；只读参数对象 → `TC_RE_WRITE_PROTECTED`；区外/代码区或设备策略不允许该访问 → `TC_RE_ADDR_UNAVAILABLE`；越界/悬垂 UB | unsafe |
| `store.volatile` | `_ = store.volatile T, p, v` | 同上 | — | write/volatile | 同上 | unsafe |
| `memmove` | `_ = memmove T, dst, src, n` | `T` 值类型；`n: usize`（W 位） | — | read+write | 空指针 → `TC_RE_NULL_POINTER`；`dst` 为只读参数对象 → `TC_RE_WRITE_PROTECTED`；区外/代码区或设备策略不允许该访问 → `TC_RE_ADDR_UNAVAILABLE`；越界/悬垂/未初始化读取 UB | unsafe |
| `addr` | `d = addr T, target` | 目标类型 `T` | `ptr<T>` | pure | 无 | safe |
| `ptradd` | `d = ptradd T, p, n` | `ptr<T>`, `usize`（W 位） | `ptr<T>` | pure | 空指针 → `TC_RE_NULL_POINTER`；区外输入或结果/代码区 → `TC_RE_ADDR_UNAVAILABLE`；设备区仅在设备策略拒绝或结果越出设备窗口时以 `TC_RE_ADDR_UNAVAILABLE` trap；越界/悬垂 UB | unsafe |
| `ptrsub` | `d = ptrsub T, p, n` | `ptr<T>`, `usize`（W 位） | `ptr<T>` | pure | 空指针 → `TC_RE_NULL_POINTER`；区外输入或结果/代码区 → `TC_RE_ADDR_UNAVAILABLE`；设备区仅在设备策略拒绝或结果越出设备窗口时以 `TC_RE_ADDR_UNAVAILABLE` trap；越界/悬垂 UB | unsafe |
| `ptrdiff` | `d = ptrdiff T, p, q` | `p: ptr<T>|nullptr`, `q: ptr<U>|nullptr`（`U` 任意值类型） | `isize`（W 位，字节差） | pure | 结果不可表示 → `TC_RE_PTRDIFF_OVERFLOW` | safe |
| `ptreq` / `ptrne` | `d = ptreq T, p, q` | `ptr<T>`/`nullptr` | `bool` | pure | 无 | safe |
| `ptrlt` / `ptrle` / `ptrgt` / `ptrge` | 同上 | `ptr<T>`/`nullptr` | `bool` | pure | 无 | safe |
| `sizeof` | `d = sizeof T` | 类型 | `usize`（W 位，字节） | pure | 无 | safe |

- `addr` 的目标形式、指针状态、访问边界、类型匹配与 UB 以 §3.12/§3.13.3 为准；`load/store` 支持的值类型见 §3.1。
- `memmove` 的元素、重叠与 `n=0` 规则以 §3.12 为准；`n` 是元素数。
- 各指针运算的结果宽度与 `sizeof` 规则见 §3.12/§14.2.1。
- 设备区策略按 §6.7/§14.1 的当前实例决定访问是否允许；表中的“设备策略不允许”指该访问形式不被当前策略允许。
- `ptradd`/`ptrsub` 是纯指针算术，不读取/写入设备内容：
  - 代码区始终以 `TC_RE_ADDR_UNAVAILABLE` trap；
  - 设备区仅在设备策略拒绝或结果越出设备窗口时以同一错误码 trap；
  - 其它策略且结果仍在设备窗口内时允许算术，结果指针的后续访问仍按设备策略检查。

#### 6.2.6 函数

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `funcaddr` | `d = funcaddr f` | 函数名 | `fnptr<sig>` | pure | 无 | safe |
| `call` | `d = call f, args` 或 `_ = call f, args` | 直接函数 | 返回类型 | call | 被调函数内的 trap；抽象深度 `D` 达到上限 → `TC_RE_STACK_OVERFLOW` | safe；若 `f` 是 `@unsafe`/`@fast` 则 unsafe |
| `call_indirect` | `d = call_indirect fp, args` | `fnptr<sig>` | 返回类型 | call | 空指针与深度检查顺序见 §9.5；签名不符/伪造 UB | unsafe |
| `funceq` / `funcne` | `d = funceq T, f1, f2` | `fnptr<…>`/`nullptr` | `bool` | pure | 无 | safe |

- 调用实参、`funcaddr` 目标与函数指针语义以 §9.4/§9.5 为准；函数指针宽度与类型等价以 §3.6/§3.9 为准。

#### 6.2.7 结构体与复制

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `make` | `d = make S, v1, v2, …` | 结构体 `S` | `S` | pure | 无 | safe |
| `copy` | `d = copy T, x` | 任意值类型 | T | pure | 无 | safe |

- `make`：字段按声明顺序，全部必填，类型严格；也可用 `field: value` 命名形式，名字必须匹配字段且保持声明顺序。
- `make` 诊断分层：
  - 缺字段 → `TC_CE_MISSING_FIELD`；顺序不符 → `TC_CE_FIELD_ORDER`；
  - 重复字段 → `TC_CE_DUPLICATE_FIELD`；未知字段 → `TC_CE_UNKNOWN_FIELD`；
  - 位置字段与命名字段不得混用（混用 → `TC_CE_FIELD_ORDER`）；多余位置字段 → `TC_CE_OPERAND_COUNT`；
  - 检查顺序固定为：重复 → 未知 → 缺失 → 数量/多余 → 顺序 → 类型。
- `@padding` 字节为 0。
- `copy`：标量/枚举/指针/`fnptr` 复制值；结构体整块复制（含 padding）；字段指针复制地址。
- 赋值/初始化必须写 `copy` 或其它 op。

#### 6.2.8 控制

| op | 语法 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|
| `br` | `_ = br L` | — | control | 无 | safe |
| `br_if` | `_ = br_if c, L` | — | control | 无 | safe |
| `switch` | `_ = switch x, L0, …, Ld` | — | control | 无 | safe |
| `return` | `_ = return [x]` | — | control | 无 | safe |
| `trap` | `_ = trap` | — | control | `TC_RE_TRAP` | safe |

- `switch`：`x` 必须为整数或枚举（否则 `TC_CE_SWITCH_TYPE`）。
- 标签为 `L0, …, Ld`，`0→L0, 1→L1, …, d−1→Ld−1`；其它（含负数、`x ≥ d`）→ `Ld`（最后一个标签，必须有）。枚举映射规则见 §3.7.1。
- 零标签违反 opcode 形状 → `TC_CE_OPERAND_COUNT`，不是 `TC_CE_SWITCH_TYPE`。
- `return`：`void` 函数无操作数；非 `void` 必须有操作数，类型严格等于返回类型。
- `trap`：立即以 `TC_RE_TRAP` 终止。
- 标签是声明 `label L:`，不是指令；同一函数/程序的标签命名空间内唯一。

#### 6.2.9 标准 I/O

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `read` | `d = read T` | `T` 内置标量（不含枚举） | T | input | 非法输入/范围/EOF/读失败 → `TC_RE_IO` | safe |
| `write` | `_ = write T, x` | `T` 内置标量（不含枚举） | — | output | 写失败 → `TC_RE_IO` | safe |
| `writeln` | `_ = writeln T, x` | `T` 内置标量（不含枚举） | — | output | 写失败 → `TC_RE_IO` | safe |

- `read`/`write`/`writeln` 的语义、静态接受规则与格式以 §12.1–§12.6 为准。

### 6.3 算术语义

**模式矩阵**：

| 运算 | 有符号整数 | 无符号整数 | 浮点 |
| `add/sub/mul` | strict 或 `.wrap` | 固定模 2^n（无模式） | strict 或 `.ieee` |
| `neg` | strict 或 `.wrap` | 固定模 2^n（无模式） | 纯符号位（无模式） |
| `div/mod` | 无模式 | 无模式 | strict 或 `.ieee` |
| `abs` | 无模式 | 无模式（恒等） | 纯符号位（无模式） |
| `shl` | strict 或 `.wrap` | strict 或 `.wrap` | 非法 |
| `shr` | 无模式 | 无模式 | 非法 |

- `isize`/`usize` 的位宽为 W；`INT_MIN`/`INT_MAX`、溢出、移位与 `div`/`mod` 按 W 计算；`int64`/`uint64` 始终 64 位，在 32 位档案中也按 64 位语义执行（实现可用运行时辅助）。
- 模式不适用于该类型/运算 → `TC_CE_MODE`。
- `shl`/`shr` 的被移位数 `a` 与计数 `k` 必须同为 `T`；不同位宽先 `cast`。计数按 `T` 的数学值；负数 → `TC_RE_NEGATIVE_SHIFT`。
- `shl` 的数学结果是 `a × 2^k`（`a` 按其有符号/无符号数学值解释）；strict 时若结果不能在 `T` 中表示 → `TC_RE_INTEGER_OVERFLOW`；`.wrap` 取低 n 位。
- 有符号 strict 溢出 → `TC_RE_INTEGER_OVERFLOW`；`div(INT_MIN,−1)`/`abs(INT_MIN)`/`neg(INT_MIN)` 同。
- 无符号 `add/sub/mul/neg` 固定回绕；`shl` 默认 strict，`.wrap` 截断。
- 整数 `div` 向零；`mod` 余数随被除数；除零 → `TC_RE_DIV_ZERO`。
- 整数 `mod(INT_MIN, −1) = 0`，不 trap；`div(INT_MIN, −1)` 仍按上款 trap。`@no_overflow` 不覆盖 `mod` 的除零检查。
- `shr` 在 `k<n` 时：signed 为算术右移（补符号），unsigned 为逻辑右移（补 0）。
- `k>=n`：非零 `a` 的 strict `shl` 溢出（`a=0` 时结果为 0）；`shl.wrap` 返回 0；`shr` 返回 0。`shr` 的这个 0 是 TC 的特殊大计数规则，不做符号扩展。
- 浮点 strict：上溢 → `TC_RE_FLOAT_OVERFLOW`、下溢 → `TC_RE_FLOAT_UNDERFLOW`、除零 → `TC_RE_DIV_ZERO`、无效操作 → `TC_RE_FLOAT_INVALID`；优先级 `INVALID → DIV_ZERO → OVERFLOW → UNDERFLOW`。
- 浮点 `.ieee`：返回 ±inf/NaN；NaN canonical quiet NaN；不 trap。
- 浮点 `mod`：商向零截断的余数；`b=0` 的 strict 规则见 §6.3.3。
- 浮点 `abs`/`neg`：只改符号位；NaN/Inf 不 trap。
- 浮点比较：NaN 为 unordered；不 trap。

#### 6.3.1 浮点异常分类（摘要）

| 运算 | 无效操作 | 除零 | 其它 |
| `add` | NaN 输入；异号 inf 相加 | — | IEEE 加法 |
| `sub` | NaN 输入；同号 inf 相减 | — | IEEE 减法 |
| `mul` | NaN 输入；0×inf | — | IEEE 乘法 |
| `div` | NaN 输入；0/0；inf/inf | 有限非零/±0 | IEEE 除法 |
| `mod` | NaN；被除数 inf；0 mod 0 | 有限非零 mod 0 | 精确余数 |

#### 6.3.2 浮点精度

- 在默认及 `.ieee` 模式下，每条指令按 `T` 执行并立即舍入；禁止扩展精度/FMA/FTZ/DAZ。CT 始终按 §3.10 的 strict 规则执行；`@fast_math` 区域内不带 `.ieee` 的运行时浮点运算按 §11.3。`mod` 的内部商是精确有理商，不是单独的舍入运算；只有最终余数按 `T` 舍入。
- 下溢按 tininess-after-rounding；精确非规格化不触发。
- 有限结果舍入为 inf = 上溢。

#### 6.3.3 浮点 `mod`

- `a` 或 `b` 为 NaN：strict `TC_RE_FLOAT_INVALID`；`.ieee` canonical NaN。
- `a=inf`：strict `TC_RE_FLOAT_INVALID`；`.ieee` canonical NaN。
- `a=0` 且 `b=0`：strict `TC_RE_FLOAT_INVALID`；`.ieee` canonical NaN。
- 有限非零 `a`、`b=0`：strict `TC_RE_DIV_ZERO`；`.ieee` canonical NaN。
- 有限 `a`、`b=±inf`：结果按位等于 `a`。
- 其余有限 `a`、`b≠0`：令 `q=trunc(a/b)`，其中 `a/b` 是**精确有理商**（不是 `div` 指令的 T 舍入结果）；`r=a−q*b` 按精确算术计算，最终按 `T` 舍入。`r` 符号随 `a`；`r=0` 时保留 `a` 的符号。

### 6.4 位运算与逻辑

- 整数：按位；补码解释。
- `bool`：逻辑；严格求值，不短路。
- 无溢出；无模式。
- 浮点/指针不参与。

### 6.5 比较

- 整数按数学值；无符号非负；`bool` 的 `eq`/`ne` 按真值。
- 浮点按 IEEE 普通比较谓词；NaN unordered；不触发 strict trap。
- `eq/ne/lt/le/gt/ge` 的结果是 `bool`；`T` 必须是整数/浮点/枚举；`eq/ne` 也接受 `bool`。枚举比较规则见 §3.7.1。
- 指针/`fnptr` 用专用 op（§6.2.5/§6.2.6）。

### 6.6 转换与字面量

#### 6.6.1 `cast`

- 整数→整数：范围检查；不可表示 → `TC_RE_CAST_OVERFLOW`。`isize`/`usize` 的目标范围按 W；`int64`/`uint64` 始终 64 位。
- 整数→浮点：按 roundTiesToEven；允许精度损失；不产生 inf（现有整数范围）。
- 浮点→整数：向零截断；NaN/inf/越界 → `TC_RE_CAST_OVERFLOW`；目标为 `isize`/`usize` 时范围按 W。
- `float64→float32`：roundTiesToEven；有限值→inf → `TC_RE_CAST_OVERFLOW`；下溢到 0/非规格化合法；NaN 按异类型规则规范化。
- `float32→float64`：有限值无损；NaN 按异类型规则规范化。
- `bool↔数值`：false=0，true=1；数值 0→false，非 0（含 NaN）→true。
- 同类型 `cast` 恒等（保留全部位模式，含 NaN payload）。
- **异类型**浮点→浮点 NaN：canonical quiet NaN，不保留 payload。同类型需要保留位模式时，使用同类型 `cast` 或等宽 `bitcast`；不要用 `bitcast` 完成 `float32↔float64` 的跨类型转换（违反等宽要求 → `TC_CE_BITCAST_WIDTH`）。

#### 6.6.2 `bitcast`

- 源/目标等宽；不改位；位模式按抽象位串，不依赖宿主端序。
- 类别矩阵、允许性（safe/unsafe）与判定顺序见 §3.11。

#### 6.6.3 字面量操作数的源类型

| 上下文 | 字面量 | 源类型 |
|---|---|---|
| `cast` | 无后缀整数 | `int64`；必须在 int64 范围 |
| `cast` | `u` 整数 | `uint64` |
| `cast` | 浮点 | `f`/`F` → float32；否则 float64 |
| `cast` | `inf`/`-inf`/`nan` | 目标必须是浮点类型；源类型 = 目标类型 |
| `trunc` | 无后缀整数 | `int64`；必须在 int64 范围 |
| `trunc` | `u` 整数 | `uint64` |
| `trunc` | 浮点/`inf`/`nan`/`nullptr` | 非法（`trunc` 仅整数） |
| `switch` | 无后缀整数 / `u` 整数 | `int64` / `uint64`；按 §2.4 的 `switch` 特殊规则检查范围 |
| `switch` | 浮点/`inf`/`nan`/`bool`/`nullptr` | 非法（`TC_CE_LITERAL_TYPE`） |
| `bitcast` | 整数 | 源位宽 = 目标位宽；浮点目标使用对应 `int32`/`int64` 或 `uint32`/`uint64`，固定整数目标使用对应 `intN`/`uintN`，`isize`/`usize`/`ptr`/`fnptr` 目标使用 `isize`/`usize`；无后缀 = signed，`u`/`U` = unsigned |
| `bitcast` | 浮点 | `f`/`F` → float32；否则 float64 |
| `bitcast` | `inf`/`-inf`/`nan` | 目标 32 位→float32；64 位→float64 |
| `bitcast` | `nullptr` | 非法 |

- 普通指令/`copy`/`make`/`call`/`return`/`write` 的字面量以 §2.4 的期望类型规则检查。
- `bitcast` 的整数源类型是上下文例外：不受 §2.4 普通期望类型的符号性宽松规则影响。
  - 目标为 `float32`/`float64` 时，无后缀源类型为 `int32`/`int64`，`u`/`U` 源类型为 `uint32`/`uint64`；
  - 目标为固定 `intN`/`uintN` 时，无后缀源类型为 `intN`，`u`/`U` 源类型为 `uintN`；
  - 目标为 `isize`/`usize`/`ptr`/`fnptr` 时，无后缀源类型为 `isize`，`u`/`U` 源类型为 `usize`。
- 32 位档案中只能与 32 位整数等宽，64 位只能与 64 位整数等宽。
- `trunc` 的源类型按上表；目标位宽必须小于源位宽；`isize`/`usize` 的源/目标宽度为 W。
- 普通字面量的符号性、范围与诊断以 §2.4 为准；本节只规定转换操作数位置的源类型例外。

### 6.7 内存语义

- 地址空间字节寻址；地址宽度 `usize` = W；端序环境定义。对象、生命期、指针状态与 one-past 规则见 §3.12。
- `load T, p` 从 `p` 起读 `sizeof T` 字节；`store` 写。
- `bool` 的读取规范化、写入编码与结构体复制规则以 §3.4 为准。
- 未对齐访问合法。
- `load.volatile`/`store.volatile`：不得合并/删除/重排相对其它 volatile 访问；用于设备内存。
- 空指针、区拒绝、写保护、越界/悬垂/one-past、类型匹配、未初始化读取与 `memmove` 规则以 §3.12/§6.2.5 为准；`ptrdiff` 不做类型匹配检查。

### 6.8 指针语义

- 指针运算、比较、`bitcast`、地址相关结果与 UB 的完整规则以 §3.12/§10.4/§11.5 为准；opcode 形状见 §6.2.5。
- `ptr` 不参与通用算术/位运算/标量 I/O。

### 6.9 调用语义

调用的完整语义以 §9.4 为准；调用检查顺序见 §9.8.2，调用帧与调用图约束见 §9.8.3。

### 6.10 控制语义

- 标签、分支、`switch`、`return` 与 `trap` 的语义以 §6.2.8/§8/§9.3 为准；枚举 `switch` 映射见 §3.7.1。

### 6.11 标准 I/O 语义

`read T`/`write T, x`/`writeln T, x` 的完整语义以 §12.1–§12.3 为准；静态接受规则见 §12.6。

### 6.12 `copy` 指令

- `copy T, x`：`x` 的类型必须严格等于 `T`；同型值复制，不 trap；结构体整块（含 padding），指针/`fnptr` 复制地址。
- 赋值/初始化必须写 `copy` 或其它 op；字面量/标识符/字段读取/`nullptr` 不能裸用作赋值/初始化操作数（§6.14）。

### 6.13 `sizeof` 与常量

- `sizeof T`：字节数；`usize`；编译期常量；可用于 `const_expr` 和指令。
- 结构体布局、padding 与溢出规则以 §3.7 为准；`sizeof` 的字节表如下。
- `sizeof void` → `TC_CE_VOID`；`sizeof` 的类型参数按类型命名空间解析，不适用 §5.6 的值名解析。解析到合法类型 → 正常；解析到已知函数/标签/模块/值名而非类型 → `TC_CE_TYPE_MISMATCH`；完全未解析 → `TC_CE_UNDEFINED_NAME`。

| 类型 | `sizeof`（字节） |
|---|---|
| `bool` / `int8` / `uint8` | 1 |
| `int16` / `uint16` | 2 |
| `int32` / `uint32` / `float32` | 4 |
| `int64` / `uint64` / `float64` | 8 |
| `isize` / `usize` / `ptr<T>` / `fnptr<…>` | 目标字长：4 或 8 |
| `E` | 底层整数类型的大小 |
| `S` | Σ(字段 + `@padding`) |

- 表中“目标字长”即 W：32 位档案为 4，64 位档案为 8。`sizeof S` 的求和按 W 位 `usize`；溢出 → `TC_CE_LAYOUT_OVERFLOW`（SEM）。

### 6.14 赋值目标与字段赋值

`lhs` 可以是简单变量、`Self.x`/`m.x`/`a.b.x` 模块静态对象，或字段路径 `x.f`/`x.f.g`。赋值/计算结果写入该目标。

**简单变量**：

| 目标 | 规则 |
|---|---|
| 已有 `var` / `static var` / 程序 `var` | 允许；类型严格等于目标声明类型；目标必须已确定初始化（`var` 声明初始化器的例外见 §5.4） |
| `const` / `Self.K` / `m.K` / `a.b.K` / `E.V` / `m.E.V` / `a.b.E.V` | `TC_CE_CONST_ASSIGNMENT` |
| 参数 | `TC_CE_PARAMETER_ASSIGNMENT` |
| 函数名 | 裸本模块函数名 → `TC_CE_FUNCTION_SCOPE_ACCESS`；`Self.f`/`m.f`/`a.b.f` 已解析函数 → `TC_CE_TYPE_MISMATCH`；未解析 → `TC_CE_UNDEFINED_NAME` |
| `_` | 丢弃结果；仍做类型检查 |

**字段目标** `x.f`：

- 基址 `x` 必须是结构体类型的可写变量（`var`/`static var`/程序 `var`，包括 `Self.x`/`m.x`/`a.b.x` 模块静态对象）；基址是参数 → `TC_CE_PARAMETER_ASSIGNMENT`；基址是 `const` → `TC_CE_CONST_ASSIGNMENT`。
- 字段必须存在（`TC_CE_UNKNOWN_FIELD`）；中间层必须是结构体（`TC_CE_TYPE_MISMATCH`）。
- 路径规则：从基址开始沿目标路径自左向右检查每个字段；任一字段为 `readonly` → `TC_CE_IMMUTABLE_FIELD`（诊断为路径上首个 `readonly` 字段）；全部为 `var` → 允许。
- 深度只读只作用于结构体值子树；`ptr` 字段所指对象不受该字段 `readonly` 修饰影响，经指针写入按 unsafe 规则。
- `readonly` 是**安全代码的赋值规则**；`addr` 取得的字段指针在 unsafe 代码中经 `store` 可以写穿。这是显式 unsafe 行为，不属于安全代码。
- 右侧结果类型必须严格等于**字段**类型（不是整个结构体类型）。
- 整块赋值 `x = make S, …`/`x = copy S, y` 可以替换整个值（路径规则的唯一例外），包括其中 `readonly` 字段；字段赋值仍禁止。
- 字段赋值不改变外层对象的“已初始化”状态；外层对象本身必须已初始化。
- `addr T, x.f` 取字段地址；字段类型必须等于 `T`。

**`read` 作为右侧**：`x = read T` / `x.f = read T` 合法；目标按上表检查。`var x: T = read T` 属 `var` 初始化，按 §5.4 的例外处理。

**结果丢弃**：任何有结果的指令都可以用 `_` 丢弃结果（包括非 `void` 的 `call` 与 `read`）；仍做完整类型检查。

### 6.15 编译器实现要求

#### 6.15.1 操作数形状与验证顺序

编译器必须在 SYN 阶段拒绝嵌套 op/call、裸值赋值/初始化与处于只接受 `IDENT` 位置的 `_`。随后按 opcode 表验证操作数数量与形状，再验证类型：

| 操作数种类 | 合法形式 | 验证 |
| ---------- | -------- | ---- |
| 值操作数 | 标识符、`Self.x`、`m.x`、`a.b.x`、枚举器路径、字段路径、字面量、`nullptr` | 名称解析、可见性、类型、字面量期望类型 |
| 类型参数 | 标量、枚举、`ptr<T>`、`fnptr<…>`、结构体名 | 完整类型解析；`void` 只在允许位置 |
| 标签 | 标识符 | 同一函数/程序的标签命名空间；前向/后向均可 |
| 函数 | `Self.f`/`m.f`/`a.b.f` | 函数签名；可见性；`@unsafe`/`@fast` 调用约束 |
| 结构体 / 枚举 | 类型名 | 已定义、可见；结构体字段完整；枚举底层类型和枚举器有效 |
| 命名实参 | `name: value` | 名字匹配、唯一、顺序、全部必填 |

- 未知助记符、未知后缀或语法上不符合 EBNF 的形态在 SYN 阶段报告 `TC_CE_SYNTAX`；`TC_CE_OPERAND_COUNT` 只用于“opcode 已识别、但操作数数量/形状不符合该 opcode 表”的情形。
- `(base, suffix)` 组合按以下顺序归类：
  - 组合在 §6.2/§6.3/§11.2.1 的定义或表中出现，操作数类型族正确但后缀/模式不适用（如 `add.wrap` 用于无符号、`add.ieee` 用于整数）→ `TC_CE_MODE`；
  - 操作数本身不是该指令允许的值类型（如指针进入算术）→ `TC_CE_TYPE_MISMATCH`；
  - 组合从未定义（如 `div.wrap`、`load.wrap`、`br.wrap`）→ `TC_CE_SYNTAX`；
  - 未知 base 或未知 suffix 同样 → `TC_CE_SYNTAX`。
- 一条普通指令重复或组合多个指令后缀也按未定义组合报告 `TC_CE_SYNTAX`。
- `.nsw`/`.nuw` 是已定义后缀，只允许在 `@fast` 函数内的 `add`/`sub`/`mul`/`shl` 上：类型/符号与后缀不匹配 → `TC_CE_MODE`；合法 base 但不在 `@fast` 内 → `TC_CE_ANNOTATION`；其它 base → `TC_CE_SYNTAX`。承诺语义见 §11.2.1。
- 操作数数量/形状不符合 opcode 表报告 `TC_CE_OPERAND_COUNT`。
- 命名实参诊断：
  - `call` 的未知、重复、缺失或乱序命名实参分别报告 `TC_CE_UNKNOWN_ARGUMENT`、`TC_CE_DUPLICATE_ARGUMENT`、`TC_CE_MISSING_ARGUMENT`、`TC_CE_ARGUMENT_ORDER`；
  - `call_indirect` 使用命名实参统一报告 `TC_CE_UNKNOWN_ARGUMENT`；
  - `make` 的命名字段统一使用 §6.2.7 的 `TC_CE_*_FIELD` 系列。
- `call`/`funcaddr` 的函数操作数必须是 `Self.f`/`m.f`/`a.b.f`；裸 `f` 或其它形状 → `TC_CE_OPERAND_COUNT`。形态正确但目标未解析 → `TC_CE_UNDEFINED_FUNCTION`。`TC_CE_FUNCTION_SCOPE_ACCESS` 只用于值位置，不用于函数操作数位置。
- 无结果指令（`br`/`br_if`/`switch`/`return`/`trap`/`store`/`memmove`/`write`/`writeln`）的
  LHS 必须是 `_`；否则 `TC_CE_OPERAND_COUNT`。返回类型为 `void` 的 `call`/`call_indirect` 同样必须使用 `_`，否则报告 `TC_CE_OPERAND_COUNT`；非 `void` 调用允许丢弃结果。asm 可以有单一隐式输出，不受本款限制。
- asm 的构造内检查顺序与同位置首诊规则见 §13.2 第 11 项；容量检查使用已验证的 clobber 集合。
- 所有类型参数与操作数类型必须严格一致；不做隐式转换。字面量以期望类型检查；`nullptr` 以期望的 `ptr<T>`/`fnptr<…>` 定型。

#### 6.15.2 指令级验证

- 算术/位运算：操作数类型必须等于指令类型参数 `T`；`ptr<T>` 进入算术/位运算报告 `TC_CE_TYPE_MISMATCH`。模式不适用报告 `TC_CE_MODE`；`.wrap`/`.ieee` 只允许在 §6.3 模式矩阵允许的位置。常量除零与普通指令除零的区别以 §3.13.2 为准；`.nsw`/`.nuw` 按 §6.15.1 验证。
- 比较/逻辑：类型、NaN 语义与 `and`/`or` 严格求值按 §6.4/§6.5；编译器不得把 `and`/`or` 改写为条件分支而不保持严格求值语义。`br_if`/`switch` 的操作数类型验证见本节控制指令部分。
- 转换/`sizeof`：`cast`/`trunc`/`bitcast` 的静态验证、运行时行为与字面量诊断见 §3.11/§6.6.3；`sizeof T` 的属性、布局求和与诊断按 §6.13；编译器在 SEM 阶段按已确定的布局返回编译期常量。
- 内存/指针：操作数形状按 §6.2.5；`ptrdiff` 验证 `p: ptr<T>|nullptr` 与任意 `q: ptr<U>|nullptr`，不要求二者元素类型相同；访问、类型匹配、空指针分类与 UB 检出边界以 §3.12/§3.13.3 为准。`load.volatile`/`store.volatile` 不得合并、删除或重排相对其它 volatile 访问。
- 函数/结构体/枚举：直接调用、返回值与安全诊断以 §9.4/§9.8.2 为准；`make`/`copy` 以 §3.7/§6.2.7 为准；枚举验证与 lowering 以 §3.7.1 为准。
- 内联汇编：按 §7 验证目标、VM 能力、安全、CT、operand 内部诊断、LHS/输出形态、空 clause、
  输出重叠、`reg`/`imm`、clobber、placeholder、托管/非托管标签、点号符号候选、保留符号、效果与
  raw line span。
  asm 不是 terminator，不改变 TC CFG、调用图或不可达代码规则；`out`/`inout` 不改变 DI，作为
  `var` 初始化器时按 §5.2/§5.4 参与 DI。
- 控制指令：标签、条件、`switch`、`return` 与缺失返回的验证以 §6.2.8/§8.7.3/§9.3 为准；枚举 `switch` 映射见 §3.7.1。

---

## 7. 内联汇编

| op | 语法 | 类型 | 结果 | 效果 | trap | 安全 |
|---|---|---|---|---|---|---|
| `asm` | `lhs = asm.<target>[.volatile][.memory] [clauses] then raw end` | 目标相关 operand | LHS 或 `out`/`inout` | opaque；后缀与 clause 按本节 | 不产生新的 TC trap | unsafe；AOT-only |

`asm` 是编译器托管的 AOT-only、unsafe 目标指令块，不是完整汇编程序；语义上不得作为 `const_expr`
的求值形式。EBNF 保留 `asm_form` 在 `const_expr` 中的语法位置，仅用于在 SEM 报告 `TC_CE_CONST_FORM`。
本标准源码 opcode 共 52 个，内部 IR opcode 共 53 个（52 个源码 opcode 加私有 `intrinsic`）；
私有运行时 intrinsics 不是源码 opcode。

### 7.1 形式与能力

- asm 可作为指令或具有单一隐式输出的 `var` 初始化器。可赋值 LHS 是编号 0 的隐式纯输出，类别恒为
  `reg`，宽度由 LHS 类型确定，只接受 §7.3 允许的整数/`ptr<T>`/`fnptr` 类型；此时不得出现
  `out`/`inout`。LHS 为 `_` 时没有隐式输出。隐式 LHS 与显式输出目标同样遵守 §5.6/§6.14 的名称、
  可见性、可赋值性和 §5.4 的 DI 规则；现有目标必须已确定初始化，只有 `var x: T = asm…` 的初始化器
  例外。`var` 初始化器中的 asm 正常返回后提交并标记初始化，不返回时不提交。
- 源码层的结果或输出统一由 asm operand 表达；隐式 LHS 与显式 `out`/`inout` 在正常返回后按 operand
  顺序写回。asm 不是 terminator，不改变 TC CFG。
- selector 与 profile 的对应关系见 §14.2；先验证 selector 的已知性与 profile 匹配，未知或不匹配 →
  `TC_CE_ASM_TARGET`；selector 合法但执行模式为 VM 时 → `TC_CE_ASM_VM`。
- raw body 词法/结构检查通过后，构造级检查顺序与同位置首诊规则以 §13.2 第 11 项为准；safe/`@safe`/CT
  分别复用 `TC_CE_UNSAFE_OPERATION`/`TC_CE_SAFE_VIOLATION`/`TC_CE_CONST_FORM`。

### 7.2 raw block

- 头部最后一个非注释 Token 必须是 `then`；body 可为空。去掉行首尾空格/Tab 后恰为 `end` 的独立行结束
  block；行尾注释使该行成为 raw line，而不是结束行。其它 Token → `TC_CE_SYNTAX`，缺 `end` →
  `TC_CE_MISSING_END`。
- body 仅允许可打印 ASCII 与 Tab，LF/CRLF/CR 规范化为 LF；不执行 TC 注释、续行、关键字或大小写
  规则。NUL、非 ASCII 和非法字符 → `TC_CE_SYNTAX`。
- raw body 只允许目标指令、目标汇编器行注释和 `@@IDENT:` 托管标签。本标准不接受十进制数值局部
  标签或其它非托管标签。对每个物理行，先跳过空格/Tab，再重复跳过 `@@IDENT:` 或 `[0-9]+[ \t]*:`
  标签定义及随后空格/Tab，以检查后续语句前缀；若下一个字符为 `.`，报告 `TC_CE_SYNTAX`，位置见
  §13.5.1。该规则覆盖 `1: .incbin`、`1 : .incbin`、`1\t: .section`、`@@L: .section` 和多个标签后的
  directive。数值标签冒号前允许空格/Tab 仅用于继续扫描，不代表接受数值标签；数值标签定义本身仍在
   SEM 按 §7.4 拒绝。`;`、`/*`、`*/` 在 raw body 中一律报告 `TC_CE_SYNTAX`；本标准不接受目标
  语句分隔符和块注释。
- `%N`、`%%`、`@@IDENT`、点号符号候选、保留符号、数值标签引用以及 `;`/块注释 Token 扫描对 raw
  body 全文盲目执行，不解析目标注释、字符串或指令边界。placeholder、托管标签、点号符号候选和
  保留符号的 Token 边界按 §7.4；数值标签引用 Token 定义为 `[0-9]+[fFbB]`，且其前后字符均不得为 ASCII
  字母、数字、下划线、`#`、`$` 或 `.`；命中时报告 `TC_CE_ASM_LABEL`，位置见 §13.5.1。directive
  检查按上款语句前缀规则执行。普通 Token 区域仍禁止 `"`、`{`、`}`。
- 除 `@@IDENT:` 或数值标签定义外，其它标签定义之后的语句前缀不执行 directive 续扫。`$foo: .incbin "x"`、
  `"foo": .incbin "x"`、`foo@: .incbin "x"`、`foo$: .incbin "x"` 中的 `.incbin` 按点号符号候选在
  SEM 报告 `TC_CE_ASM_SYMBOL`；`foo: .incbin "x"` 同时产生非托管标签与点号符号候选，按源序先报告
  位于 `foo` 的 `TC_CE_ASM_LABEL`。若同行还存在 `;`、块注释或非 ASCII 等 LEX/SYN 错误，则按 §13.2
  阶段优先报告 LEX/SYN 诊断。

### 7.3 operand、clobber 与效果

- clause 顺序固定为 `out`、`inout`、`in`、`clobber`，每类最多一次；空列表、重复或乱序 →
  `TC_CE_ASM_OPERAND`。
- `out`/`inout` 目标必须是已确定初始化的可赋值变量/字段，不得为 `_`；`out` 不改变 DI。目标验证先按
  §5.6/§6.14 解析并检查可赋值性：参数目标 → `TC_CE_PARAMETER_ASSIGNMENT`，`const`/枚举器目标 →
  `TC_CE_CONST_ASSIGNMENT`，`readonly` 字段路径 → `TC_CE_IMMUTABLE_FIELD`，未解析目标 →
  `TC_CE_UNDEFINED_NAME`，未确定初始化目标 → `TC_CE_UNINITIALIZED`；其余纯 asm 形态错误才报告
  `TC_CE_ASM_OPERAND`。所有输入按 operand 编号从左到右读取，所有输出在正常返回后按同一顺序提交；
  不返回时不提交。纯输出寄存器在进入 raw asm 前按目标宽度确定性清零；`inout` 寄存器使用对应输入值。raw asm 未写纯输出寄存器时，
  提交值为该零值，不产生未初始化寄存器读取。
- 输出目标按存储对象路径检查，不得重复或前缀重叠；违者 → `TC_CE_ASM_OPERAND`。
- `reg` 接受整数、`ptr<T>`、`fnptr`；AArch64 接受 8/16/32/64 位，ARM32/RISC-V32 只接受不超过
  32 位。`bool`、浮点、结构体、`void`、`nullptr` 不得作为 `reg`。
- `imm` 只接受整数字面量或整数 `const`，不占寄存器。无后缀字面量按 `int64`，`u`/`U` 按 `uint64`；
  整数 `const` 保留其类型和值。后端必须按源类型的数学值渲染十进制立即数，立即数范围由汇编器验证。
- operand 编号为隐式输出 → `out`/`inout` → `in`；`inout` 只占一个 operand。合法 clobber 集合为
  分配池与额外集合的并集，先扣除 clobber 再按编号取最低寄存器；矩阵见 §14.2.4。AArch64 clobber
  只接受规范名称 `xN` 与 `cc`，32 位 operand 的 `wN` 视图不是独立 clobber 名。`cc` 的目标集合、声明后
  的效果以及未声明时的保留义务见 §14.2.4。容量必须满足
  `required_reg_operands <= |operand_pool - clobbers|`；没有 `reg` operand 时，即使分配池全部被
  clobber 也不构成容量错误。
- `.volatile`/`.memory` 顺序固定，各最多一次；重复或乱序 → `TC_CE_ASM_EFFECT`。`.volatile` 保持
  源序且不得删除；`.memory` 是未知内存读写屏障，二者互不隐含。本标准零 pass 不删除任何 asm。

### 7.4 placeholder、标签与符号

- `%` 按从左到右扫描：`%%` 消耗两个字符并表示字面量 `%`；`%N` 引用 operand，其中 `N` 为
  `0` 或 `[1-9][0-9]*`，且 `N` 后不得紧跟 ASCII 字母、数字或下划线。越界、前导零、`%N` 后
  紧跟标识符字符，以及其它 `%` 形式均报告 `TC_CE_ASM_OPERAND`，位置见 §13.5.1。`%%%0` 因此
  解析为 `%%` 后接 `%0`。
- 本节的 `IDENT` 采用 §15.2 的 ASCII 标识符形状，`[ \t]` 只表示空格/Tab。`@@IDENT` 的
  `IDENT` 后不得紧跟 ASCII 字母、数字、下划线、`.`、`$`、`#` 或 `@`。语句前缀允许零个或多个
  `@@IDENT:` 托管标签定义，定义中 `IDENT` 与 `:` 之间不得有空白；语句前缀匹配
  `@@IDENT [ \t]* :` 但不是精确 `@@IDENT:` 时也报告 `TC_CE_ASM_LABEL`。托管标签引用只在
  本块内解析。重复定义、未定义引用或任何不匹配上述 Token 规则的 `@@` 形式均报告
  `TC_CE_ASM_LABEL`，位置见 §13.5.1。托管标签可与其后的一条目标指令共存，但不得后接
  directive；托管标签不进入 TC 标签命名空间。
- 非托管标签定义：跳过合法托管标签后，语句前缀匹配 `IDENT [ \t]* :` 时报告
  `TC_CE_ASM_LABEL`。数值标签定义：语句前缀匹配 `[0-9]+[ \t]*:` 时报告 `TC_CE_ASM_LABEL`；
  数值标签引用按 §7.2 的盲扫描规则拒绝。语句前缀中的点号符号候选标签定义按 §7.2 →
  `TC_CE_SYNTAX`。上述诊断位置见 §13.5.1。
- 符号赋值：跳过合法托管标签后，语句前缀匹配 `IDENT [ \t]* =` 时报告 `TC_CE_ASM_SYMBOL`，
  位置见 §13.5.1。其它无法由上述词法规则识别的符号定义不承诺 SEM 诊断；若汇编后对象
  审计发现 `RawAsmDefs` 非空，按 §7.5 失败关闭。
- raw body 禁止所有点号符号候选引用，包括 `.L*`、`.text`、`.rodata`、`.data`、`.bss`、
  `.ARM.attributes`、`.riscv.attributes`、编译器实际 section 名和孤立当前位置符号 `.`；命中时报告
  `TC_CE_ASM_SYMBOL`，位置见 §13.5.1。点号符号候选匹配 `\.[A-Za-z0-9_.$]*`，即由 `.` 后跟零个
  或多个 ASCII 字母、数字、下划线、`.` 或 `$` 组成；其前一字符不得为 ASCII 字母、数字、下划线、
  `.` 或 `$`。因此 `.5` 与孤立 `.` 均属于被拒绝的候选；raw asm 中的浮点字面量必须写为带前导零的
  形式（例如 `0.5`），不得写为 `.5`。编译器生成的本地标签统一使用 `.Ltc_` 保留命名空间；raw asm
  保留命名空间闭集为 `tc_`、`__tc_`、`.Ltc_`，`tc_rt_*`、`tc_rt_i_*`、`tc_function_*` 是 `tc_`
  的子集示例，不构成额外开放集合。保留前缀只在符号候选起点匹配；符号候选起点为 raw body 起点，或
  前一字符不属于 ASCII 字母、数字、`_`、`.`、`$` 的位置。`@@IDENT` 中的 `IDENT` 单独视为一个符号
  候选。因此 `tc_foo`、`__tc_foo`、`@@tc_foo`、`foo@tc_bar`、`#tc_foo` 命中；`my_tc_x`、
  `foo.tc_bar`、`foo$tc_bar` 不命中。点号符号候选与保留前缀扫描对 raw body 全文盲目执行，注释、
  字符串、relocation 操作数和 `@@IDENT` 中的 `IDENT` 也参与检查。块内分支不改变 TC CFG，不得跳到块外。
- 同一位置同时命中多种 asm 专用码时，优先级固定为 `TC_CE_ASM_LABEL` → `TC_CE_ASM_SYMBOL` →
  `TC_CE_ASM_OPERAND`；主位置不同仍按 §13.2 的源序/列序选择首诊。

### 7.5 状态、符号与调试

- raw asm 必须正常落入下一条 TC 指令，不得净修改 SP、返回地址寄存器、浮点控制/状态寄存器（AArch64
  `FPCR/FPSR`、ARM32 `FPSCR`、RISC-V32 `fcsr`）或破坏 §14.2.4 的栈对齐。frame/static base 按 §14.2.4
  处理：若被列为合法 clobber，后端必须按 callee-saved 规则保存/恢复，raw asm 不得依赖其在块内保持不变，
  且输出写回前必须恢复；未列为合法 clobber 的保留寄存器不得净修改。返回地址寄存器为 AArch64 `x30`/`lr`、
  ARM32 `r14`/`lr`、RISC-V32 `ra`；返回值寄存器 `x0`/`x1`、`r0`/`r1`、
  `a0`/`a1` 按 §14.2.4 的 clobber 矩阵处理。临时使用浮点控制/状态寄存器时，raw asm 必须自行保存并在
  返回前恢复；后端不为其增加自动保存/恢复。FP/SIMD 数据寄存器（AArch64 `v`/`q`、ARM32 `s`/`d`、
  RISC-V32 `f`）在 asm 入口/出口必须保持原值；临时使用（包括 raw asm 内目标调用造成的破坏）必须由
  raw asm 自行保存并恢复。它们不属于本标准的 clobber 集合，后端不为其增加自动保存/恢复。raw asm
  内调用必须自行保存/恢复返回地址寄存器以及所有 output/inout operand 寄存器，并满足目标 ABI；
  input operand 若在调用后仍需使用，也由 raw asm 自行保存并恢复。clobber 列表描述 asm 块入口/出口
  的寄存器差异，不用于声明与 operand 重叠的块内临时破坏。此类调用不进入 TC 调用图，也不检查 `D`；
  违反为 UB。
- 输出写回前必须已恢复 frame/static base 和计算输出地址所需的编译器状态；若实现选择先写回再
  恢复 clobber，必须证明所有输出地址均不依赖任何被 clobber 的寄存器。
- raw asm 不产生新的 `TC_RE_*`；checked build 不在 raw body 内插入 TC 检查。
- raw body 只能引用平台档案 `asm_external_symbols` 中的外部符号，不得定义非托管符号、点号符号
  候选或保留符号。四个正式 profile 默认该集合为空。平台档案可由实现定义的私有输入
  显式扩展该有序集合；扩展项 `name` 匹配 `[A-Za-z_][A-Za-z0-9_.$]*`，因此不得以 `.` 或 `$` 开头。
  每个名称作为完整符号，从首字符开始应用 §7.4 的保留前缀规则：`my_tc_x`、`foo.tc_bar` 不命中，
  `tc_foo`、`__tc_foo` 必须拒绝。section symbol 与 mapping symbol 名称不得进入 `A`。本标准不提供
  `weak` 标记或未定义 weak 引用路径。数组顺序即平台档案中的有序集合顺序；名称不得重复，重复项
  使该输入非法。该输入不是源码语法或 C ABI，正式 profile 不得被源码或公开入口修改。未解析符号由
  链接器失败关闭。
- 汇编后、链接前必须按来源验证：raw asm 不得引入符号定义、section/点号符号引用或保留命名空间引用；
  raw asm 引入的未定义符号必须是 `asm_external_symbols` 的子集；编译器生成代码的未定义符号必须由
  编译器输出或链接前可确定的运行时定义满足。汇编器生成的 LOCAL mapping symbol 可以豁免；raw asm
  引入的同名 GLOBAL UND 符号不得豁免。最终符号解析、归档成员选择和未解析符号仍由链接器失败关闭。
- 实体无法按绑定、类型、section、relocation 与来源区分，或内部状态不能满足上述不变式时，必须失败关闭，
  不得进入合法平台档案。raw asm 不得借用编译器运行时符号绕过 `asm_external_symbols`。源码中的
  `.weak`/`.comm` 按 §7.2 报告 `TC_CE_SYNTAX`；非源码注入的 raw weak/common 定义以 `UNAVAILABLE`（70）
  拒绝，来源映射失败以 `INTERNAL`（71）失败关闭。本标准不保留未定义 weak 引用。具体对象分类、
  literal pool/relaxation 处理和来源映射机制属于实现契约，不得放宽上述不变式。
- 编译器独占 asm 行表和来源信息；raw body 不得发射 `.loc`/`.file`/`.cfi_*`。每个 raw line 均保留
  独立源码 span；`--debug` 为产生目标地址的 raw line（指令行、托管标签行）发射 `.loc` 与 DWARF
  行记录。空行和纯注释行保留 span，但不要求独立机器码行记录。`--debug` 不得改变非 debug 代码
  字节、operand 分配、标签后缀或 section 布局；重复构建必须逐字节确定。

### 7.6 诊断与实现

完整 asm 诊断集与位置见 §13.3/§13.5.1。前端保留 raw body、operand、clobber、标签和逐行 span，并
完成本节静态检查；后端确定分配寄存器、保存/恢复 clobber、保证栈对齐、唯一化标签并发射逐行调试
信息。汇编器错误按 `UNAVAILABLE`（70）失败关闭，内部 IR 错误按 `INTERNAL`（71）处理，均不得发布
部分产物。

## 8. 控制流核心

### 8.1 唯一控制流形式

TC 的函数内/程序内显式控制流只有以下形式；调用与自然落入分别按 §9.4 与 §8.7.1 处理：

```text
label L:              /// 标签声明
_ = br L              /// 无条件分支
_ = br_if c, L        /// 条件分支
_ = switch x, L0, …   /// 多路分支（最后一个是默认）
_ = return x           /// 有返回值
_ = return             /// void
_ = trap              /// 立即 trap
```

- 标签在函数/程序内建立独立的标签命名空间（与值名分离）；可前向/后向；不跨函数/程序。
- raw asm 的 `@@IDENT` 是块内托管标签，不属于本节 TC 标签命名空间，也不形成 TC CFG 边。
- `return` 只作为核心指令助记符存在，写作 `_ = return x` / `_ = return`；语义见 §9.3。

### 8.2 标签与无条件分支

```tc
label L:
_ = br L
```

- `label L:` 是声明，不产生运行时动作；重名 → `TC_CE_DUPLICATE_LABEL`。
- 标签名与值名分属不同命名空间：`label L:` 与 `var L` 可以共存。
- `_ = br L` 跳到同函数/程序的 `L`；不存在 → `TC_CE_LABEL_NOT_FOUND`；允许跳过 `var` 声明，读取未初始化变量 → `TC_CE_UNINITIALIZED`。

### 8.3 条件分支模式

```tc
_ = br_if c, L_true
_ = br L_false
label L_true:
/// true 分支
_ = br L_end
label L_false:
/// false 分支
label L_end:
```

- `br_if c, L`：`c` 是 `bool`；true 跳转，false 落到下一条；false 分支用 `br` 和标签显式写出。
- `c` 不是 `bool` → `TC_CE_CONDITION_TYPE`；条件必须是值操作数（标识符、`Self.x`/`m.x`/`a.b.x`、字段路径或 `bool` 字面量），不得嵌套 op；`call`/`load`/`read`/计算必须先落临时变量。

### 8.4 循环模式

```tc
label L_cond:
/// 计算条件 → c
_ = br_if c, L_body
_ = br L_end
label L_body:
/// 循环体
_ = br L_cond
label L_end:
```

- 循环可能零次执行；没有静态条件折叠；`MISSING_RETURN` 按普通控制流处理（`br_if` 的 false 分支始终存在）。
- 条件必须是显式计算出的 `bool` 值；嵌套循环用不同标签。

### 8.5 多路分支

```tc
_ = switch x, L0, L1, L2
label L0:
/// x == 0
_ = br L_end
label L1:
/// x == 1
_ = br L_end
label L2:
/// 默认
label L_end:
```

- `x` 必须是整数或枚举（否则 `TC_CE_SWITCH_TYPE`）；`0→L0, 1→L1, …, n−1→Ln−1`；其它（含负数）→最后一个标签 `Ld`。枚举按底层整数值映射，不按枚举器序号映射。
- 最后一个标签是默认分支，必须有。

### 8.6 函数返回

```tc
_ = return x
_ = return
```

- `return` 只在函数体内；`return` 前必须有 `_ =`；返回值形式、类型与 `MISSING_RETURN` 规则见 §9.3。

### 8.7 编译器实现要求

#### 8.7.1 CFG 构建

编译器必须为 `#program` 顶层与每个函数分别建立封闭 CFG：

1. 程序入口是 `#program` 的第一个运行时语句；函数入口是函数体的第一个运行时语句。
   `var` 初始化器和指令（含 asm）都是运行时语句；开头的 `const`、`label` 与空 `unsafe` 块不构成入口。
   每个函数入口都是独立分析根，不因函数未被调用而把函数体判为不可达。函数体为空或只含
   `const`/`label`/空 `unsafe` 块时没有入口节点；缺失返回规则见 §8.7.3。
2. 普通指令连接源序后继；`var`/`const`/`label` 建立相应节点。`var` 初始化器是运行时节点；`const` 是无运行时效果的身份节点；`label` 是基本块入口。`unsafe` 块不改变控制流，其中的语句按源序接入同一 CFG。
3. `br L` 只连接目标标签；`br_if c, L` 连接目标标签与源序后继两条边；`switch x, L0, …, Ld` 连接全部标签（含默认标签）。不得因常量条件或常量选择器裁剪任何边。
4. `return` 只连接当前函数的正常返回终止节点；`trap` 只连接终止节点；两者都没有函数内后继。
5. `call`/`call_indirect` 在调用者 CFG 中是单个原子节点，不展开被调函数 CFG；被调函数发生 trap 时程序终止，不形成返回调用者的 CFG 边。
6. 程序顶层自然落到文件末尾是正常终止；函数末尾节点表示未经 `return` 到达 `end`。
7. 顶层与各函数 CFG 是完整、封闭、彼此独立的分析单元；不得拼接、内联或共享节点、边、可达性、已初始化集合或固定点状态。

#### 8.7.2 可达性

- 从程序入口/函数入口沿 CFG 边遍历，所得节点集合是该域的唯一可达集合。
- 不把不可达代码当错误；编译器不得报告不可达语句诊断；本文不定义不可达语句专用码。
- 不可达代码仍必须通过词法、语法、名称、类型、安全与构造检查；但不参与 DI、函数末尾可达性传播或其他运行时数据流。
- `br_if` 的常量条件仍保留两条边；不得因静态条件把分支体或循环体判为不可达。没有静态条件折叠。
- 只含 `const`/`label` 的节点仍是源级节点；空 suite 与空 `unsafe` 块没有运行时语句节点，不产生可达性或 DI 影响。

#### 8.7.3 函数末尾与缺失返回

- 非 `void` 函数：从入口可达的函数末尾节点报告 `TC_CE_MISSING_RETURN`；所有可达路径必须被 `return`、`trap` 或无出口 `br` 阻止。
- 函数体为空或只含 `const`/`label`/空 `unsafe` 块时没有入口节点；非 `void` 此类函数体直接报 `TC_CE_MISSING_RETURN`；`void` 此类函数体合法（隐式返回）；空 `#program` 或只含 `const`/`label`/空 `unsafe` 块的 `#program` 正常终止。
- `void` 函数可以自然落到 `end`，视为隐式返回。
- `#program` 可以自然落到文件末尾，视为正常终止。
- 无出口循环、永久 `br` 循环与 `trap` 路径不产生缺少返回错误；`br_if` 的 false 边仍存在，因此常量真条件不能证明函数必返回。
- 多个函数都缺少返回时，按 `module_order` 与函数定义源序选择最早者；位置见 §13.5.1。

## 9. 函数

### 9.1 定义

```tc
public @fast @no_overflow @readonly func sum(p: ptr<int32>, n: usize) int32 then
    ...
end
```

- 仅 `#lib` 允许 `func`；`#program` 定义函数 → `TC_CE_PROGRAM_MODE_MISUSE`。
- 语法：`[public|private] {annotation} func name (params) ret then body end`。
- `ret` 是值类型或 `void`；`void` 函数无返回值。
- 函数名在模块内唯一；不得与模块成员重名。
- 函数体是语句序列；`end` 结束；`end` 后不得有同函数代码。

### 9.2 形参

- 形式：`name: type`；可带注解。
- 类型：标量/枚举/`ptr<T>`/`fnptr<…>`/结构体；`void` 非法。
- 按值传递；只读；入口已初始化。
- 形参名在签名内唯一 → `TC_CE_DUPLICATE_PARAMETER`。
- 形参名不得被函数体内的 `var`/`const` 重名 → `TC_CE_DUPLICATE_NAME`。
- 不支持默认参数/可变参数/`out`/`ref`。

### 9.3 返回

- `return` 只在函数体内；`#program` 顶层 → `TC_CE_RETURN_OUTSIDE_FUNCTION`。
- 非 `void` 函数的到达 `end` 路径按 §8.7.3 报告 `TC_CE_MISSING_RETURN`；空函数体规则同样见 §8.7.3。
- `_ = return x` 的操作数类型必须严格等于返回类型；不等于 → `TC_CE_RETURN_TYPE`。`void` 只能用 `_ = return`，非 `void` 必须带值；不符 → `TC_CE_RETURN_FORM`。
- 返回只写作 `_ = return …`。
- `void` 函数可以自然落到 `end`（隐式返回）。
- 返回结构体按值复制；指针返回复制地址。

### 9.4 调用

- 直接：`d = call Self.f, args` / `d = call m.f, args` / `d = call a.b.f, args`；`void` 必须用 `_`，否则 → `TC_CE_OPERAND_COUNT`。
- 间接：`d = call_indirect fp, args`；`fp` 是 `fnptr<sig>`；unsafe。
- 实参从左到右读取；类型严格匹配。
- 直接 `call` 可按位置或按 `name: value` 写；名字必须匹配形参、保持声明顺序、全部必填、不得重复/未知。
- 命名实参错误分别报告 `TC_CE_ARGUMENT_ORDER` / `TC_CE_UNKNOWN_ARGUMENT` / `TC_CE_DUPLICATE_ARGUMENT` / `TC_CE_MISSING_ARGUMENT`；位置实参数量不符 → `TC_CE_ARGUMENT_COUNT`。
- `call_indirect` 只按位置；命名 → `TC_CE_UNKNOWN_ARGUMENT`。
- 递归允许；直接 `call` 前按抽象调用深度 `D` 检查，达到 `D` → `TC_RE_STACK_OVERFLOW`；`call_indirect` 按 §9.5 先判空再检查深度；尾调用优化不得改变深度计数与相应 trap。
- 调用 `@unsafe`/`@fast`/`@fast_math` 函数需要 unsafe 上下文；否则 `TC_CE_UNSAFE_CALL` / `TC_CE_FAST_CALL`。
- 调用点 LHS 必须匹配返回类型；`void` 只能用 `_`。

### 9.5 函数指针

- `d = funcaddr f`；`f` 是 `Self.f`/`m.f`/`a.b.f`；结果 `fnptr<sig>`。
- `fnptr` 可作参数/返回值/结构体字段；`nullptr` 兼容。
- `call_indirect` 只接受 `fnptr`；不接受整数/`ptr`。调用时先检查 `fp == nullptr`，为空报告 `TC_RE_NULL_FUNCTION_POINTER`；`fp` 非空时再检查 `depth == D`，达到上限报告 `TC_RE_STACK_OVERFLOW`；通过检查后才建帧并将 `depth++`。
- 伪造/签名不符 → UB。
- `ptr` ↔ `fnptr` 禁止；`fnptr` ↔ 整数 `bitcast` 是 unsafe。
- `fnptr` 入口地址的数值表示属于环境定义；unsafe `bitcast fnptr→int` 的结果按 §11.5 处理。
- 函数指针不携带 `@unsafe`；所有间接调用都在 unsafe 上下文。
- 函数指针不携带参数前置条件（`@nonnull`/`@align`/`@range`）；间接调用必须满足实际被调函数的前置条件，类型系统不提供检查；违反即 UB。
- `funceq`/`funcne` 比较入口地址；`T` 为签名，不同签名静态拒绝；`nullptr` 规则见 §6.2.6。

### 9.6 注解与效果

| 注解 | 位置 | 含义 |
|---|---|---|
| `@unsafe` | 函数 | 安全上下文与调用规则见 §10.1/§10.3 |
| `@safe` | 函数 | 安全断言与互斥规则见 §10.1/§10.3 |
| `@fast` | 函数 | 优化契约与调用规则见 §10.6/§11.2 |
| `@fast_math` | `@fast` 函数 | 浮点因果例外见 §11.3；调用者需要 unsafe 上下文 |
| `@pure` | `@fast` 函数 | 精确契约见 §11.2.1；违反 UB |
| `@readonly` | `@fast` 函数 | 精确契约见 §11.2.1；违反 UB |
| `@nounwind` | `@fast` 函数 | 精确契约见 §11.2.1；违反 UB |
| `@willreturn` | `@fast` 函数 | 精确契约见 §11.2.1；违反 UB |
| `@no_overflow` | `@fast` 函数 | 精确契约见 §11.2.1；违反 UB |
| `@nonnull` | `@fast` 指针形参 | 精确契约见 §11.2.1；违反 UB |
| `@no_alias` | `@fast` 指针形参 | 精确契约见 §11.2.1；违反 UB |
| `@align(N)` | `@fast` 指针形参 | 精确契约见 §11.2.1；违反 UB |
| `@range(lo,hi)` | `@fast` 整数形参 | 精确契约见 §11.2.1；违反 UB |
| `@inline`/`@noinline` | 任意函数 | 优化提示；不改变语义 |

- 未标注函数 = safe-checked：不得含 unsafe 指令/调用，除非在 `unsafe` 块中。
- `@safe` 是可选的显式断言；未标注函数已经按 safe 检查。
- `@fast` 函数可以包含 unsafe 指令/调用；不需要 `unsafe` 块。
- `@unsafe`/`@safe`/`@fast` 三者互斥；`@fast_math` 必须与 `@fast` 同用；`@inline`/`@noinline` 互斥。
- `@no_overflow`/`@pure`/`@readonly`/`@nounwind`/`@willreturn` 只在 `@fast` 函数上合法；`@nonnull`/`@no_alias`/`@align` 只在 `@fast` 指针形参上合法；`@range` 只在 `@fast` 整数形参上合法；否则 `TC_CE_ANNOTATION`。
- `@align(N)` 的 `N` 以 `usize` 为期望类型；`@range(lo,hi)` 的 `lo`/`hi` 以形参类型为期望类型（`isize`/`usize` 为 W，固定宽度类型保持其宽度）。
- 注解参数诊断分层：
  - 字面量类别/符号性不符 → `TC_CE_LITERAL_TYPE`；字面量数值超出期望类型范围 → `TC_CE_LITERAL_RANGE`；
  - 只有 `cast`/`trunc`/`bitcast` 操作数位置才适用 §6.6.3 的源类型例外；
  - 常量路径的类型不符及其它注解参数违规 → `TC_CE_ANNOTATION`。
- `@align(N)` 的 `N` 必须是正的 2 的幂；`@range(lo,hi)` 必须 `lo <= hi`；否则 `TC_CE_ANNOTATION`。
- `@range` 的 `lo`/`hi` 必须是同型整数常量；整数字面量按 §2.4 与形参类型定型，无后缀非负值可用于有符号/无符号形参。字面量无法定型为形参类型 → `TC_CE_LITERAL_TYPE`；不同型、非整数常量或其它注解参数违规 → `TC_CE_ANNOTATION`。
- `@align(N)` 与 `@range(lo,hi)` 的 `const` 路径参数在 SEM 内按 §3.10/§4.10 按需求值并缓存；名称和类型检查仍按本节执行。求值成功但 `N` 不是正的 2 的幂或 `lo > hi` 时，报告 `TC_CE_ANNOTATION`，主位置为对应参数 Token。求值失败不在 SEM 改报为注解错误：`TC_CE_CONST_*` 或 `TC_CE_ENUM_VALUE_RANGE` 仍按普通 CT 规则报告，主位置归属目标声明或枚举器。名称、类型、可见性、布局或常量形态诊断也仍按原条款报告。普通 CT 使用同一缓存，不重复求值，也不改变普通 CT 的启动顺序。
- `@nonnull`/`@align`/`@range` 的调用方前置条件与 `fnptr` 规则以 §9.5 为准。
- 注解顺序不限；重复/冲突 → `TC_CE_ANNOTATION`。

### 9.7 不支持的函数形态

- 函数重载、默认参数、可变参数、闭包、嵌套函数、匿名函数、方法、泛型函数。
- 裸函数值；函数只能经 `fnptr` + `funcaddr`/`call_indirect`。
- 异常/`try`/`catch`；错误是 trap。
- 尾调用保证；协程/生成器。

### 9.8 编译器实现要求

#### 9.8.1 签名收集

编译器在分析任何函数体之前收集全部函数签名，因此函数可以调用后定义的函数；递归允许。函数名与模块成员共用命名空间，重复报告 `TC_CE_DUPLICATE_MEMBER`。函数定义、签名语法与不支持形态以 §9.1/§9.7 为准。

#### 9.8.2 调用检查顺序

调用检查顺序固定为：目标存在性/可见性 → 调用安全（`TC_CE_UNSAFE_CALL`/`TC_CE_FAST_CALL`/`TC_CE_SAFE_VIOLATION`）→ 调用点 LHS 与返回类型形态 → 实参重复/未知/缺失/数量/顺序/类型 → 接收变量类型。前一检查失败时不再检查后续实参。

实参从左到右读取；字面量以形参类型为期望类型检查。直接/间接调用的形态、命名规则与诊断见 §9.4/§9.5。

#### 9.8.3 调用帧与调用图

调用帧至少包含：被调函数标识、返回地址或继续点、按形参绑定的实参值、函数局部 `var` 变量、控制流状态、非 `void` 返回值位置。VM 与 AOT 的物理布局可以不同，可观察语义必须一致。

调用图是分析工具，不是静态拒绝规则：编译器可以为全部直接与间接调用建立调用图，用于优化、效果摘要与递归分析；允许递归，不得因调用图存在环而拒绝程序。调用图边不是 CFG 边，不参与 DI、可达性、缺少返回或控制流传播。

#### 9.8.4 函数地址与注解

`funcaddr` 的目标是 `Self.f`/`m.f`/`a.b.f`，跨模块 `private` 报告 `TC_CE_PRIVATE_ACCESS`；函数地址不是编译期常量，不得进入 `const_expr`。不同函数入口地址必须互不相同；实现必须禁用 ICF 或等价合并。

注解的静态合法性按 §9.6 检查（互斥、位置、参数范围等）；承诺内容违反是 UB，不是静态错误，编译器不得为承诺内容额外发明静态拒绝。`@inline`/`@noinline` 是优化提示，不产生 UB，不改变可观察行为。

---

## 10. 安全模型

### 10.1 安全代码与不安全代码

- **安全代码**：未标注函数/`@safe` 函数的函数体、`#program` 顶层（不含 `unsafe` 块），且不含 unsafe 指令/调用。
- **不安全上下文**：`@unsafe` 函数体、`@fast` 函数体、`unsafe` 块。
- 安全代码不得含 unsafe 指令/调用。
- 非 `@safe` 的安全代码报告 `TC_CE_UNSAFE_OPERATION`/`TC_CE_UNSAFE_CALL`；`@safe` 函数体内一律报告 `TC_CE_SAFE_VIOLATION`。
- `TC_CE_UNSAFE_OPERATION`/`TC_CE_UNSAFE_CALL`/`TC_CE_FAST_CALL` 只用于非 `@safe` 的安全代码。
- 安全代码不可达 UB；UB 只在 unsafe 上下文（或 `@fast` 承诺违反）中产生。

### 10.2 unsafe 指令/调用（穷尽）

| 类别 | 内容 |
|---|---|
| 内存访问 | `load`、`store`、`load.volatile`、`store.volatile`、`memmove` |
| 指针算术 | `ptradd`、`ptrsub` |
| 间接调用 | `call_indirect` |
| 内联汇编 | `asm`（仅 AOT；按 §7） |
| 地址/位串重解释 | `bitcast` 指针↔整数、`fnptr`↔整数 |
| 不安全调用 | 直接 `call` 到 `@unsafe`/`@fast`/`@fast_math` 函数（在 unsafe 上下文外） |

以下**不是** unsafe：

- 地址与函数：`addr`、`ptrdiff`、`ptreq/ne/lt/le/gt/ge`、`funcaddr`、`funceq/funcne`；
- 位重解释：数值 `bitcast`、`ptr↔ptr` `bitcast`、同签名 `fnptr↔fnptr` `bitcast`；
- 值与运算：`cast`、`trunc`、全部算术/位/比较/逻辑、`make`、`copy`、`sizeof`；
- I/O 与终止：`read`/`write`/`writeln`、`trap`。

### 10.3 `unsafe` 块与 `@unsafe` 函数

- `unsafe then … end`：词法许可；不改变类型/运行时；可嵌套（冗余）。
- `@unsafe func`：整个函数体是 unsafe 上下文；调用者需要 unsafe 上下文或 `unsafe` 块。
- `@safe func`：断言不含 unsafe；函数体内不得出现任何 `unsafe` 块（含空块），也不得含 unsafe 指令/调用；违反 → `TC_CE_SAFE_VIOLATION`（优先于 `UNSAFE_*`/`FAST_CALL`）。
- 未标注函数：按 safe 检查；可以在内部使用 `unsafe` 块。

### 10.4 UB（穷尽）

1. §3.12 规定的悬垂、越界、类型不匹配访问或指针运算，以及经指针/`memmove` 读取未初始化存储。
2. 伪造或签名不符的 `fnptr` 调用。
3. `@fast` 承诺被违反（`@no_overflow`/`@no_alias`/`@pure`/`@readonly`/`@nounwind`/`@willreturn`/`@nonnull`/`@align`/`@range`/`.nsw`/`.nuw`）。
4. raw asm 违反 §7.3/§7.5 的 unsafe 契约，包括：
   - 未声明 `.memory` 却访问 TC 内存；
   - 净修改保留寄存器、栈对齐或浮点控制/状态寄存器；
   - 净修改 FP/SIMD 数据寄存器；
   - 跳转到块外；
   - raw asm 内调用未自行保存/恢复返回地址寄存器或 output/inout operand 寄存器；
   - 未满足目标 ABI；
   - 以未声明 clobber 的方式破坏编译器状态。

前端可静态检出的形态错误（包括 directive、非托管标签、点号符号候选、输出重叠和保留符号引用）不是 UB，而是 §13.3 的诊断。

**未违反适用的 `@fast` 承诺时不是 UB**：

- 空指针解引用、有符号 strict 整数溢出或 strict `shl` 溢出、除零、cast 溢出、`ptrdiff` 溢出（`TC_RE_PTRDIFF_OVERFLOW`）和 `trap` 都是定义好的 trap；
- 无符号整数回绕是定义好的回绕；
- 可达代码中未初始化变量的直接读取是静态错误。

同一事件同时构成 `@fast` 承诺违反时，以 §11.2 的 UB 规则为准。经指针读取未初始化存储是 UB（§3.12）。`@fast_math` 之外的浮点重关联是实现错误；数据竞争不存在（无并发）。

### 10.5 写保护与 `const`

- `const`、参数、`static var` 与程序 `var` 的地址与可写性规则以 §5.3–§5.5 为准；`const` 无地址，参数只读，`static var` 和程序 `var` 可写。
- 不存在运行时“常量区”；`const` 已内联。

### 10.6 `@fast` 的安全含义

- `@fast` 的安全上下文、调用限制与承诺违反规则以 §9.6/§10.1/§11.2 为准；它不改变类型/ABI，只改变优化假设。

### 10.7 安全总结

安全上下文、unsafe 指令/调用与 UB 许可由 §10.1–§10.6 定义；`@safe` 禁止任何 `unsafe` 块，包括空块。

### 10.8 编译器实现要求

- 编译器在 SEM 阶段按 §10.1–§10.6 判定安全上下文并选择 `TC_CE_UNSAFE_OPERATION`/`TC_CE_UNSAFE_CALL`/`TC_CE_FAST_CALL`/`TC_CE_SAFE_VIOLATION`。
- 不得以警告或运行时 trap 代替静态拒绝；安全诊断属于 SEM，与类型/名称诊断一起按 `module_order` 与源序选择首诊。
- asm 的安全、目标、VM、CT、operand、输出重叠、clobber、标签、点号符号候选、保留符号与效果检查属于 SEM；
  directive 与 raw block 结构错误属于 LEX/SYN；VM 能力例外按 §7/§13.2。
- 编译器不承诺编译期检出悬垂/越界；检出不改变合法程序集合，也不改变 UB 语义。checked build 可选，见 §14。
- 写保护、区拒绝与 `@fast`/`@fast_math` 规则分别以 §10.5/§6.7/§11.2–§11.3 为准。

---

## 11. 优化契约

### 11.1 默认：as-if，保持确定/安全

- 优化可以改变指令选择/寄存器分配/帧布局，但不得改变 §11.8 列出的事项。
- 不得删除可能 trap 的指令（除非能证明不 trap）；不得把 strict 改成 wrap；不得默认做浮点重关联/FMA/FTZ/DAZ。
- 默认优化（O0/O2）只做语义保持变换；不引入 UB；不得把非终止变为终止或反之（例外见 §11.8）。

### 11.2 `@fast`：显式 UB 优化契约

`@fast` 函数是唯一的承诺注解/优化假设区域；调用安全以 §10.6 为准，静态位置以 §9.6 为准，精确契约见 §11.2.1。

- `.nsw`/`.nuw` 的静态接受与诊断按 §6.15.1；承诺语义见 §11.2.1。
- 承诺是“优化器可以假设”的契约；不检查，违反即 UB。
#### 11.2.1 承诺的精确定义

- `@pure`：函数体无**显式内存效果**。
  - 普通局部变量和参数的值读写（`var`、`copy`、算术、`make`、`call` 参数等）不构成内存效果；
  - `load`/`store`/`memmove`、全局/静态/程序/宿主/设备/volatile 访问构成内存效果；
  - 不得使用 `addr`；不执行 I/O；不调用非 `@pure`；
  - 结果只依赖各值参数的**值**（标量、`fnptr`、结构体按值；指针本身的值）、编译期常量和确定的函数身份，不依赖其他运行时状态；
  - 结构体字段读取属于按值读取；指针所指内容不可读；
  - 经 `fnptr` 间接调用时，被调函数也必须满足 `@pure` 的动态契约。违反 UB。
- `@readonly`：函数体无**显式内存写入**；普通局部变量的写入不构成内存写入。
  - 可读取普通内存（通过局部变量/参数、指针参数、全局/静态区）；
  - 不得 `store`/`memmove`/写全局/静态/程序/宿主/设备/volatile；
  - 不得 I/O，不得 `load.volatile`/设备访问；
  - 只能调用 `@pure`/`@readonly`；
  - 经 `addr` 取得指针后的 `load` 算读取、`store` 算写入。违反 UB。
- `@nonnull`：调用时指针形参对应实参的值不得为 `nullptr`；不做运行时检查，违反即 UB。
- `@align(N)`：调用时指针形参对应实参的地址必须是 `N` 的整数倍；`N` 的静态合法性见 §9.6；不做运行时检查，违反即 UB。
- `@no_alias`：在调用期间，对标注指针参数可达对象的内存访问，必须通过该参数或其合法派生指针完成。
  - 通过其它参数、全局/静态/设备/宿主对象取得的非派生指针访问同一对象，属于违反；
  - 合法派生沿 `copy`、`bitcast ptr↔ptr`、`ptradd/ptrsub`，以及经派生指针 `load` 取得的嵌套指针传递；
  - 仅创建、复制、比较、`bitcast`、`ptradd/ptrsub` 派生指针不构成违反。违反 UB。
- `@nounwind`：函数体及其动态调用范围内不发生任何 trap，包括 `trap`、算术/转换/内存 trap、`call_indirect` 空指针和 `TC_RE_STACK_OVERFLOW`。违反 UB。
- `@range(lo,hi)`：调用时实参的数学值在 `[lo,hi]` 内；`lo/hi` 必须是与形参同类型的常量；不做运行时检查。违反 UB。
- `.nsw`/`.nuw` 是指令级承诺：
  - `.nsw` 只用于有符号整数 `add`/`sub`/`mul`/`shl`，承诺数学结果可表示为 `T`（`shl` 的数学结果为 `a × 2^k`）；
  - `.nuw` 只用于无符号整数 `add`/`sub`/`mul`/`shl`，承诺数学结果在 `0..2^n−1` 内（减法下溢、`shl` 超出位宽均属违反）；
  - 负移位计数不属于这两个承诺，仍按 §6.3 报告 `TC_RE_NEGATIVE_SHIFT`；
  - 类型/符号与后缀不匹配报告 `TC_CE_MODE`；静态接受规则见 §6.15.1；
  - 与 `@no_overflow` 同时出现时两者都生效，任一违反即 UB；没有优先级。
- `@no_overflow`：函数内直接出现的 strict 有符号 `add/sub/mul/neg/abs`、`div` 溢出与全部 strict `shl` 不溢出；不覆盖除零、负移位计数、内存、转换或浮点 trap。违反 UB。
- `@willreturn`：函数在有限步内返回，或执行一个已定义的终止 trap；不得无限执行。`@willreturn` 不承诺无 trap（仍需 `@nounwind`），也不承诺有限时间内的具体步数。违反 UB。
- `@fast_math`：不是承诺，而是浮点语义放宽的许可，见 §11.3。
- `@inline`/`@noinline`：优化提示，不产生 UB。

### 11.3 `@fast_math`：显式浮点重关联

- 只允许与 `@fast` 同用。
- 许可只作用于该函数词法体内的运行时浮点计算指令，且不带 `.ieee`。
- 本节的浮点计算指令指 `add`/`sub`/`mul`/`div`/`mod`/`neg`/`abs`、浮点比较和数值 `cast`；`read`/`write`/`writeln`、`copy`/`load`/`store`/`memmove`、`bitcast`、`make`、`sizeof` 不属于放宽对象。
- `const_expr`/CT 始终按 §3.10 的 strict 规则求值；函数内带 `.ieee` 的浮点计算指令也始终按 §6.3 的严格舍入、NaN/Inf 与异常规则执行，不获得本小节的任何变换许可。
- 对上述非 `.ieee` 浮点计算指令，允许重关联、FMA、FTZ/DAZ，并允许按有限值模型优化，即假定相关操作数和结果不是 NaN 或 Inf，据此删除 NaN/Inf 检查、分支或有限值路径选择。实际出现 NaN/Inf 本身不产生 UB；允许产生仅由该假定导致的差异。
- 允许差异限于：
  - 由被放宽浮点计算传递依赖得到的值（浮点或非浮点）；
  - 任何由该值或计算决定的 trap（包括 `TC_RE_FLOAT_*`、浮点 `TC_RE_DIV_ZERO`、浮点来源的 `TC_RE_CAST_OVERFLOW`，以及由该值控制的不同 `trap` 路径）的错误码/存在性/顺序；
  - 内存/I/O 结果，以及由这些值决定的控制流/终止。
- 与浮点无关的非浮点值、trap 条件、I/O 和内存结果仍按默认规则。
- 许可随函数的词法归属，不随内联转移：非 `@fast_math` 函数被内联到 `@fast_math` 函数时不获得许可，`@fast_math` 函数被内联到其它函数时仍保留其自身许可。经 `fnptr` 间接调用 `@fast_math` 函数时，被调函数保留其语义，调用者自身的浮点运算不因此获得许可。
- 调用者必须处于 unsafe 上下文；这是显式 opt-in，不属于默认确定性保证。
- 默认模式禁止这些变换；`.ieee` 只改变异常处理，不是 fast-math，在 `@fast_math` 函数内也不例外。

### 11.4 优化级别

| 级别 | 语义 |
|---|---|
| O0 | 不做优化；保持源序/trap 顺序；地址仍环境定义 |
| O2 | as-if + 语义保持优化；不使用 UB 假设 |
| `@fast` | 在 `@fast` 函数内使用承诺/UB 优化；其它区域仍 O2 |
| `@fast_math` | 仅 §11.3 的浮点因果例外：允许浮点重关联；由被放宽浮点计算传递依赖得到的值/trap/内存/I/O/控制流可与默认模式不同 |

- 优化级别是实现/工具链选择，不是语言语义；同一程序在 O0/O2 下的已定义行为必须相同（使用同一 `D` 与同一抽象深度/trap 规则），但 §11.3 的 `@fast_math` 浮点因果例外、`@fast` 承诺违反产生的 UB，以及 §11.5 的地址相关结果除外。
- 同一 live 对象内的指针比较与 `ptrdiff` 仍须确定；按 §3.12 可确定同一原对象的悬垂指针 `ptrdiff` 也须确定。`bitcast ptr→int`/`bitcast fnptr→int` 不属于该保证。
- `@fast`/`@fast_math` 是源级 opt-in；不是全局 `-O3` 开关。

### 11.5 地址可观察性

**地址相关结果**包括（依赖它们的控制流、输出、trap 或终止不在跨优化保证内）：

- `bitcast ptr→int` 或 `bitcast fnptr→int` 的结果（unsafe；W 位）；
- 跨对象或悬垂指针的 `ptreq`/`ptrne`/`ptrlt`/`ptrle`/`ptrgt`/`ptrge` 结果，以及 null 与非 null 的 `ptrlt`/`ptrle`/`ptrgt`/`ptrge` 结果；
- 跨对象或含 null 与非 null 的 `ptrdiff` 结果，以及不能按 §3.12 确定原对象关系的悬垂指针 `ptrdiff` 结果。

- 地址相关结果**环境定义，且不保证跨优化级别稳定**；依赖它们的值或输出不属于“跨优化确定”。
- 同一 live 对象（含 one-past）内的指针比较与 `ptrdiff` 是确定的；按 §3.12 可确定同一原对象的悬垂指针 `ptrdiff` 也是确定的；`nullptr` 的相等比较和 `nullptr` 与 `nullptr` 的 `ptrdiff` 是确定的；`ptrdiff` 结果不可由 `isize` 表示时 trap（`TC_RE_PTRDIFF_OVERFLOW`）。
- `bitcast ptr→int`/`bitcast fnptr→int` 仅 unsafe；只允许 W 位整数；打印地址的程序不属于“跨优化确定”的程序；优化可以改变帧布局/静态布局。

### 11.6 浮点

默认与 `.ieee` 的舍入/异常规则见 §6.3；`@fast_math` 的放宽见 §11.3。常量求值始终按 §3.10 的 strict 规则执行；默认及 `.ieee` 运行时运算与 CT 使用同一精度、舍入与异常规则，且不得用宿主扩展精度。`@fast_math` 仅放宽 §11.3 规定的非 `.ieee` 浮点计算指令。

### 11.7 别名与效果

- 默认保守：不得跨 `store`/`call`/volatile 访问重排可能观察内存的 `load`。
- asm 是 opaque 效果边界：带 `.volatile` 的 asm 不得删除或相对其它 volatile asm、volatile
  内存访问和 I/O 重排；带 `.memory` 的 asm 是未知内存读写屏障；clobber 按 §7 参与寄存器与
  效果分析。本标准保持零 pass，不删除任何 asm；未来优化器只有在证明无 trap、无输出且无内存/
  平台效果时，才可删除非 volatile asm。
- raw asm 内目标调用不进入 TC 调用图，不获得 `@pure`/`@readonly`/`@nounwind` 等 TC 函数
  效果摘要；编译器不得仅因 raw body 未见 `call` 而假设其无调用或副作用。
- `@pure`/`@readonly`/`@nounwind`/`@willreturn` 函数中的 asm 不自动获得这些承诺；编译器
  不得仅因 raw body 未见副作用而假设承诺成立。asm 的内存访问纳入 `@no_alias` 判断；实际
  效果违反承诺即 UB。
- `@no_alias` 允许优化器假设不存在经非派生指针的访问；`@pure`/`@readonly` 允许在无潜在别名写的情况下移动读取/调用；删除一个结果未使用的调用还需 `@nounwind`，并且要么函数带 `@willreturn`，要么优化器能证明该调用终止。`@nounwind` 本身不构成终止证明。
- `@nounwind` 允许删除已证明不可能 trap 的边。

### 11.8 优化不得改变什么

- 静态诊断/首个错误码；
- 已执行路径上的 trap 错误码/存在性/顺序（默认模式；仅 §11.3 许可变换引起的浮点因果例外；不包含依赖 §11.5 地址相关结果的部分）；
- 标准输入消耗/读取位置（默认模式；仅 §11.3 许可变换引起的浮点因果例外；不包含依赖 §11.5 地址相关结果的部分）；
- 标准输出字节/顺序（默认模式；仅 §11.3 许可变换引起的浮点因果例外；不包含依赖 §11.5 地址相关结果的部分）；
- 已定义程序的值结果（仅 §11.3 许可变换引起的浮点因果例外；不包含 §11.5 地址相关结果）；
- 终止/非终止行为（默认模式；`@fast` 承诺违反的 UB，或仅由 §11.3 许可变换引起的浮点因果例外除外；不包含依赖 §11.5 地址相关结果的部分）；
- 安全代码的“无 UB”性质（优化不得把安全代码变成 UB）。

### 11.9 编译器实现要求

默认模式约束见 §11.1；`@fast` 承诺处理见 §11.2；`@fast_math` 的许可边界见 §11.3。`.nsw`/`.nuw` 的静态接受与诊断按 §6.15.1，承诺语义按 §11.2.1。编译器/后端必须验证：

- 优化前后静态诊断与首个错误码一致；优化不得把非法程序变成合法程序，也不得把合法程序变成非法程序。
- 默认模式下 trap 的错误码/存在性/顺序、标准输出字节/顺序、标准输入消耗/读取位置、已定义程序的值结果与终止行为不变。
- CT 始终按 §3.10 的 strict 规则执行；默认及 `.ieee` 运行时运算与 CT 使用同一精度/舍入/异常规则，且不得依赖宿主 `fenv`、扩展精度、FMA、FTZ/DAZ；`@fast_math` 仅按 §11.3 放宽非 `.ieee` 浮点计算指令。
- 地址相关结果只在 §11.5 允许的范围内变化；不得把环境定义结果当作跨优化常量。
- 优化不得在安全代码中引入 UB；不得把安全代码的越界/悬垂检查省略成未定义行为。

---

## 12. 标准 I/O 与运行时

### 12.1 核心 I/O

- 只有 `read T`、`write T, x`、`writeln T, x`；`T` 是内置标量，枚举不属于核心 I/O 类型。`writeln` 在 `write` 的输出后追加 LF。
- 无格式说明符、字符串、字段整块 I/O、文件/参数/环境 API。
- `write`/`writeln` 按条缓冲：整条字节全部成功后才追加到标准输出；失败时报告 `TC_RE_IO`，该条贡献 0 字节。此前其它 I/O 指令已提交的字节保留，不回滚。
- `read` 失败不修改目标（因为 `read` 以 LHS 为目标，失败时 LHS 不提交）；输入消耗规则见 §12.3。
- `read` 的输入可观察性与优化约束以 §1.3/§11.8 为准。
- trap 终止不撤销此前已提交的 I/O 字节；若 trap 来自 `write`/`writeln` 的 `TC_RE_IO`，该条尚未提交的缓冲字节丢弃。

### 12.2 输出格式（确定性）

| 类型 | 格式 |
|---|---|
| 有符号整数 | 十进制，可带 `-`；`0` 输出 `0`；无前导零 |
| 无符号整数 | 十进制；无前导零 |
| `bool` | `true` / `false` |
| `float32`/`float64` | `%g` 风格，6 位有效数字；小写 `e`；`inf`/`-inf`/`nan`；负零 `-0` |

- `%g` 规则分四步：
  1. 以 binary32/64 的精确数学值为输入，先按 6 位有效数字 roundTiesToEven 舍入；
  2. 以舍入后的绝对值确定十进制指数 `e = floor(log10(|value|))`，零的 `e` 取 0；
  3. `e < −4` 或 `e >= 6` 用科学计数法，否则用定点；
  4. 科学计数法在小数点前保留一位数字，小数点后仅保留非末尾零；定点仅删除小数点后的末尾零，并删除空小数点。不得删除定点整数部分的末尾零。
- 科学计数法使用小写 `e`、显式符号和至少两位十进制指数，例如 `e+00`、`e-05`；负零保留符号并输出 `-0`；NaN 不带符号（即使位模式符号位为 1）。
- 十进制输出以源 binary32/64 的精确数学值为输入，按 roundTiesToEven 舍入；不得经宿主低精度类型。
- `isize`/`usize` 的十进制范围按 W；`int64`/`uint64` 始终 64 位。格式本身不随 W 改变。
- 输出不受 locale 影响。

### 12.3 输入格式

- 跳过前导 ASCII 空白（`0x09–0x0D`、`0x20`）；读一个完整 Token；非法/范围/EOF → `TC_RE_IO`。
- 整数：可选 `-`（仅 signed）+ 十进制数字；无 `+`/进制前缀/分隔符/前导零限制（输入允许前导零）。
- `bool`：`true`/`false`（小写）。
- 浮点：十进制整数/小数/指数；`inf`/`-inf`/`nan`；不接受 `f` 后缀/`-nan`/`+`；小数点两侧要有数字；`nan` 产生 canonical quiet NaN（正号）。输入不接受 `+`（包括指数正号）是刻意的输入约束；源码字面量的 `1e+5` 合法，不适用于输入 Token。
- 浮点输入先解析精确十进制值，再按 roundTiesToEven 到目标格式；非零→0/有限→inf 是 `TC_RE_IO`。
- `read isize`/`read usize` 的范围按 W；超出 W 位范围 → `TC_RE_IO`。
- 浮点输入保留负零：`-0`、`-0.0`、`-0e0` 产生负零；正零输入产生正零。
- 输入 Token 必须完整匹配；`12abc` 非法。
- Token 由 ASCII 空白或 EOF 界定，界定分隔符不属于 Token。成功读取或 Token 验证失败时，Token 字节已消耗，界定分隔符不消耗；下一次 `read` 再跳过该分隔符。
- `read` 失败时，已跳过的前导空白和已读入的字节保持消耗；EOF 前没有 Token 时不消耗额外字节；底层 I/O 错误时，语言可见消耗不得包含错误点之后尚未成功读入的字节。

### 12.4 运行时库（非核心）

- 库级格式化输出、字符串、数组/切片、分配、容器、错误处理属于运行时库；它们可以调用核心指令，但不得改变核心语义。
- 运行时库的 API 不在本标准中定义；本标准只保证核心 I/O 的确定性；宿主对象遵循 §3.12 的对象/边界/生命期规则。
- 使用裸 `ptr<T>` 的手动堆分配不承诺指针 provenance。对象释放后若地址尚未复用，checked build 可检测悬垂/已释放访问；若地址已被新对象复用，旧指针与新指针在地址层不可区分，访问按当前对象处理。库的 `free` 只能校验并释放当前地址 occupant，不能识别地址复用前的旧指针代际。
- 非核心运行时库可以规定自己的终止 trap；此类 trap 使用 `TC_RE_TRAP`，其触发条件由相应库规范定义，不属于本文核心语义。源码位置按 §13.5.1 定位到库调用点。
- 需要文本标签或库级格式化时，由库提供；核心不引入字符串字面量。

### 12.5 无文件/参数/环境

- 核心无文件 I/O、命令行参数、环境变量、时间、随机数。
- 这些由宿主/运行时库提供；不属于“确定计算”的核心保证。

### 12.6 编译器实现要求

- `read T` 的 `T` 必须是内置标量；`void` 报告 `TC_CE_VOID`，`ptr`/`fnptr`/结构体/枚举报告 `TC_CE_TYPE_MISMATCH`；不得接受非内置标量。
- `read` 的 LHS 必须是可写 `var`/`static var`/程序 `var`、字段路径或 `_`；`_` 表示读取后丢弃，失败不提交目标且不参与 DI。
- `read` 目标诊断：
  - `const`/`Self.K`/`m.K`/`a.b.K`/`E.V`/`m.E.V`/`a.b.E.V` → `TC_CE_CONST_ASSIGNMENT`；
  - 参数 → `TC_CE_PARAMETER_ASSIGNMENT`；
  - 未解析 → `TC_CE_UNDEFINED_NAME`。
- `var x: T = read T` 是初始化；`x = read T` 要求 `x` 已确定初始化；字段目标要求基址已初始化。
- `write T, x` 的 `x` 类型必须严格等于 `T`；`T` 必须是内置标量；`void` 报告 `TC_CE_VOID`，枚举报告 `TC_CE_TYPE_MISMATCH`。字面量以 `T` 为期望类型检查。`writeln` 与 `write` 使用相同的 `T` 规则；`writeln` 的 LF 与提交规则见 §12.1。
- 编译器不得把 I/O 重排到可能改变可观察字节顺序或输入读取位置的位置；约束以 §1.3/§11.8/§12.1 为准。

### 12.7 私有运行时 intrinsics

- 编译器与运行时可以使用私有 intrinsics 分发 I/O、平台出口与 trap；它们不是源码指令，没有源码级名称、
  公共符号或公共 C ABI。raw asm 不得引用 `tc_rt_i_*` 或其它编译器保留符号命名空间。
- 私有 intrinsics 必须复用 §12.1–§12.6 的核心语义：read 失败不提交目标，write/writeln 全有或全无，
  Token、格式、trap 位置与平台出口不得分叉。
- 私有 registry 的 ID、IR 签名、结果编码、条目组织、内部分发与 helper 调用约定属于实现契约，
  不构成源码语言语义。动态内存的具体 typed API 属于运行时库，不因私有 ID 存在而成为核心源码能力；
  宿主对象与库 trap 的语义见 §3.12/§12.4。
- intrinsics 不得增加 `TC_CE_*` 或 `TC_RE_*`；内部 ID、签名、参数或分发错误属于实现级内部错误。

---

## 13. 诊断

### 13.1 诊断模型

- 静态阶段：LEX/SYN 闭包 → IMPORT → SEM → CT。LEX/SYN 闭包按 §4.11.1 逐模块融合执行：某模块 LEX+SYN 通过后才递归导入，首个 LEX/SYN 错误立即报告；不要求所有模块先全局 LEX 再全局 SYN。IMPORT、SEM、CT 之间前序阶段有诊断即停止（CT 内部见 §4.10）。
- 运行时：遇到首个 trap 即终止；trap 有确定的错误码。
- **fail-fast**：静态只报告首个规范诊断，运行只报告首个 trap。
- **无编译警告**：本标准不定义警告；所有规范诊断都是错误。

### 13.2 首个诊断顺序

一个程序同时存在多个错误时，唯一首个诊断按以下顺序确定：

1. **阶段优先**：LEX/SYN 闭包内部按 §4.11.1 的逐模块发现顺序，首个 LEX/SYN 错误立即报告；闭包成功后进入 IMPORT，再进入 SEM、CT。IMPORT/SEM/CT 之间前一阶段有诊断即停止，不进入后一阶段；全部静态阶段通过后才进入 RT，运行时报告首个 trap。
2. **模块遍历顺序**：每个阶段内，从根模块开始，按 `import` 源序深度优先遍历，首次访问为准；CT 的依赖求值例外见 §4.10。`module_order` 在 LEX/SYN 闭包完成后固定，后续阶段不得改变。
3. **同模块源序**：行号升序；同行列号升序。
4. **同位置全局排序**：无第 5 款本地顺序时，静态诊断按 §13.3 诊断表的“同位置优先级”列升序选取；同一优先级内 `TC_CE_SYNTAX` 最后，其余按诊断码 ASCII 字典序选取。`TC_CE_LITERAL_TYPE` 与 `TC_CE_LITERAL_RANGE` 已分别列为优先级 3 与 4。
5. **条款内顺序优先**：各章或本章明确定义的本地顺序（浮点异常优先级、负移位计数先行、空指针分类先行、`call` 安全先于实参、asm 构造内顺序等）优先于第 4 款的全局排序。
6. **布局诊断归属 SEM**：结构体布局在 `struct` 声明处计算；`TC_CE_LAYOUT_OVERFLOW` 按 SEM 的模块遍历/源序参与首诊排序，不进入 CT。
7. **遍历无关**：函数表、哈希表、CFG、调用图、导入表、字段表的内部遍历顺序不得改变首个诊断。
8. **编译输入身份**：首诊顺序在同一档案、执行模式、checked 状态与调用方条件集合 `X` 内固定；不同档案、模式、checked 状态或 `X` 的候选集与首诊可以不同（§2.8/§14.2.2）。
9. **操作数内部优先**：
   - 同一位置同时存在操作数内部诊断（名称/可见性/字面量类别/范围/类型）与构造级诊断（条件/返回/分支/参数/字段/模式/安全）时，先报操作数内部诊断；
   - 例外是 `call` 的调用安全（§9.8.2）先于实参检查；
   - 字面量在 `br_if` 条件、`return` 操作数、`call`/`make` 实参/字段位置先按期望类型检查；
   - `switch` 的整数字面量按 §2.4 定型，非整数字面量报 `TC_CE_LITERAL_TYPE`；
   - 失败报 `TC_CE_LITERAL_TYPE`/`TC_CE_LITERAL_RANGE`，不报 `TC_CE_CONDITION_TYPE`/`TC_CE_SWITCH_TYPE`/`TC_CE_RETURN_TYPE`/`TC_CE_TYPE_MISMATCH`；
   - 同一字面量同时类别/符号性与范围不符时，`TC_CE_LITERAL_TYPE` 优先。
   本项只在候选诊断的主位置（文件、行、列）相同时适用；主位置不同时仍按第 3 项的列号升序。
   固定形态错误（如 `TC_CE_OPERAND_COUNT`、`TC_CE_RETURN_FORM`）的主位置以 §13.5.1 为准；
   若其列早于字面量操作数，仍可先报；本项第二句的“字面量先检查”只适用于构造形态本身已合法、
   仅操作数内部类型有误的情形。
10. **call/make 参数顺序**：重复 → 未知 → 缺失 → 数量/多余 → 顺序 → 类型；位置/命名不得混用（`call` → `TC_CE_ARGUMENT_ORDER`，`make` → `TC_CE_FIELD_ORDER`）；`make` 多余位置字段 → `TC_CE_OPERAND_COUNT`。
11. **asm 构造内顺序**：目标 selector 合法性/匹配 → VM 能力 → 安全上下文 → CT 形态 → operand 内部名称/可见性/字段/
   DI/字面量/类型 → clobber → LHS/输出形态、空 clause、输出重叠与容量 → placeholder/标签/
   符号 → 效果。模块级 `const`/`static var` 初始化器与枚举显式值在目标/VM 检查后跳过安全上下文检查，
   直接检查 CT 形态；函数体和 `#program` 顶层中的 asm 在目标/VM 检查后检查安全上下文，CT 形态不适用。
   目标/VM、安全与 CT 形态诊断均以 `asm` 助记符为
    主位置，按上述顺序选择同位置首诊；前项失败时不再生成依赖它的后续候选。placeholder/标签/符号
    阶段同一位置的优先级为 `TC_CE_ASM_LABEL` → `TC_CE_ASM_SYMBOL` → `TC_CE_ASM_OPERAND`。
    其它 asm 诊断保留各自 Token 位置，容量定位 `asm` 助记符且使用已验证的 clobber 集合。不同 asm
    构造仍按第 1–10 项的模块序与源序选择首诊。
12. **条件编译构造内顺序**：同一条件组/directive 位置存在多个候选时，按
    `TC_CE_COND_DIRECTIVE` → `TC_CE_COND_DEPTH` → `TC_CE_COND_EXPRESSION` →
    `TC_CE_COND_UNKNOWN_NAME` 选择首诊；不同位置仍按第 3 项源序。未求值条件不产生
    `TC_CE_COND_UNKNOWN_NAME`；未选中分支不产生普通 Token 化/SYN/SEM 诊断，但全文件编码与
    字符集检查、条件 directive 配对/顺序和 `cond_expr` 语法诊断仍按 §2.8 产生。

**VM/AOT 能力例外**：内联汇编在 selector 合法时，VM 模式报告 `TC_CE_ASM_VM`，AOT 模式按 §7 继续；selector 未知或不匹配仍按第 11 项先报告 `TC_CE_ASM_TARGET`。
执行模式是前端能力输入，也是条件环境的一部分；`TC_VM`/`TC_AOT` 可选择不同源码。除此之外，同一 profile、同一模式、同一 checked 状态与同一 `X` 的前端静态结果必须一致。

**IMPORT 码的阶段例外**：`TC_CE_IMPORT_NOT_FOUND`、`TC_CE_IMPORT_NOT_LIB`、`TC_CE_DUPLICATE_IMPORT`、`TC_CE_CIRCULAR_IMPORT`、`TC_CE_IMPORT_NAME_CONFLICT` 在码表中归入 SEM 子阶段，但必须在 IMPORT 阶段报告。

任何实现都不得把这些 IMPORT 码推迟到步骤 6–11 再报告。

### 13.3 诊断码（完整集）

> 本表是完整集合（80 个 `TC_CE_*` + 15 个 `TC_RE_*`）；正文未列出的**语言诊断码**不存在。`TC_ERR_OUT_OF_MEMORY` 是实现级错误（§13.5.3），不属于本表。阶段列取值：LEX、SYN、LEX/SYN、SEM、CT；`LEX/SYN` 表示该码可在词法或语法阶段报告；运行时错误无阶段列。
> “同位置优先级”列用于 §13.2 的静态首诊排序；运行时错误不参与该排序。
> 打印名是实现约定（见 §13.5），错误码才是规范标识；不同实现的打印文本可以本地化，但错误码、阶段与触发条件必须一致。
> **字长相关条件**：以下诊断的触发条件按档案字长 W 实例化，码本身不变：
> `TC_CE_BITCAST_WIDTH`、`TC_CE_TRUNC_WIDTH`、`TC_CE_LITERAL_RANGE`、`TC_CE_LAYOUT_OVERFLOW`、
> `TC_CE_CONST_CAST`、`TC_CE_CONST_OVERFLOW`、`TC_CE_ANNOTATION`、`TC_RE_CAST_OVERFLOW`、
> `TC_RE_PTRDIFF_OVERFLOW`、`TC_RE_IO`、`TC_RE_INTEGER_OVERFLOW`、`TC_RE_ADDR_UNAVAILABLE`。
> `TC_RE_STACK_OVERFLOW` 由档案的 `D`/栈大小决定。

#### 词法/语法

| 码 | 打印名 | 阶段 | 同位置优先级 | 触发 |
|---|---|---|---:|---|
| `TC_CE_SYNTAX` | `SyntaxError` | LEX/SYN | 9 | 非法 UTF-8/文件开头 BOM/U+0000/普通 Token 区域非 ASCII/未列出字符；Token 序列不符合语法；未知 opcode/后缀；未定义的 `(base, suffix)` 组合；普通 Token 区域注释外的 `/`、`//` 或 `;`；普通 Token 区域的 `"`、`{`、`}`；asm body 非 ASCII/NUL、语句前缀 directive、`;`/块注释或 `end` 后多余 Token；`DISCARD` 出现在只接受 `IDENT` 的位置 |
| `TC_CE_COND_DIRECTIVE` | `ConditionalDirective` | SYN | 1 | 条件 directive 位置、顺序、重复、缺失 `#end`、续行或行尾形态非法 |
| `TC_CE_COND_DEPTH` | `ConditionalDepth` | SYN | 1 | 条件组或条件表达式嵌套超过 64 层 |
| `TC_CE_COND_EXPRESSION` | `ConditionalExpression` | SYN | 2 | `cond_expr` 文法非法、出现禁止 Token 或缺少 `then` |
| `TC_CE_COND_UNKNOWN_NAME` | `ConditionalUnknownName` | SYN | 2 | 已求值条件中的裸名称不属于条件环境 |
| `TC_CE_MISSING_END` | `MissingEnd` | SYN | 1 | `func`/`struct`/`enum`/`unsafe`/`asm` 缺 `end` |
| `TC_CE_MODULE_LAYER` | `ModuleLayerError` | SYN | 1 | 模块层序交错 |
| `TC_CE_MISSING_VISIBILITY` | `MissingVisibility` | SYN | 1 | `#lib` 成员缺 `public`/`private` |
| `TC_CE_PROGRAM_MODE_MISUSE` | `ProgramModeMisuse` | SYN | 1 | `#program` 使用 `func`/`static`/`public`/`private`/`Self`，或 `#lib` 使用顶层 `var`/`label`/指令/`unsafe` 块 |
| `TC_CE_VAR_MISSING_INIT` | `VarMissingInitializer` | SYN | 1 | `var`（含 `static var`）缺 `=` 或初始化器 |
| `TC_CE_LITERAL_LEX_RANGE` | `LiteralLexRange` | LEX | 4 | 整数字面量 > 2^64−1；非零有限浮点字面量舍入为 0；有限浮点字面量舍入为 ±inf |

#### 名称/模块

| 码 | 打印名 | 阶段 | 同位置优先级 | 触发 |
|---|---|---|---:|---|
| `TC_CE_UNDEFINED_NAME` | `UndefinedName` | SEM | 2 | 名字未解析到变量/`const`/成员/类型名（含 `var` 初始化器自引用、`sizeof` 类型参数、字段类型前向引用） |
| `TC_CE_DUPLICATE_NAME` | `DuplicateName` | SEM | 7 | 同一函数/程序的值名字空间内 `var`/`const`/参数重名 |
| `TC_CE_DUPLICATE_MEMBER` | `DuplicateMember` | SEM | 7 | 模块成员重名 |
| `TC_CE_DUPLICATE_PARAMETER` | `DuplicateParameter` | SEM | 7 | 形参重名 |
| `TC_CE_FUNCTION_SCOPE_ACCESS` | `FunctionScopeAccess` | SEM | 2 | 值位置裸名引用本模块值成员（函数/`const`/`static var`） |
| `TC_CE_UNDEFINED_FUNCTION` | `UndefinedFunction` | SEM | 2 | 函数名未解析 |
| `TC_CE_PRIVATE_ACCESS` | `PrivateAccess` | SEM | 2 | 访问 `private` 成员 |
| `TC_CE_PRIVATE_TYPE` | `PrivateType` | SEM | 2 | `private` 类型出现在 `public` 签名、`public struct` 字段、`public const`/`public static var` 声明类型或初始化器 |
| `TC_CE_IMPORT_NOT_FOUND` | `ImportNotFound` | SEM | 9 | 找不到导入路径对应的目标文件 |
| `TC_CE_IMPORT_NOT_LIB` | `ImportNotLib` | SEM | 9 | 导入目标不是 `#lib` |
| `TC_CE_DUPLICATE_IMPORT` | `DuplicateImport` | SEM | 9 | 重复导入 |
| `TC_CE_CIRCULAR_IMPORT` | `CircularImport` | SEM | 9 | 自导入/循环导入 |
| `TC_CE_IMPORT_NAME_CONFLICT` | `ImportNameConflict` | SEM | 9 | 导入名与本地名冲突 |
| `TC_CE_DUPLICATE_LABEL` | `DuplicateLabel` | SEM | 7 | 同函数/程序的标签命名空间内重名 |
| `TC_CE_LABEL_NOT_FOUND` | `LabelNotFound` | SEM | 7 | `br`/`switch` 目标不存在 |

> `TC_CE_IMPORT_*` 在阶段列标为 `SEM`，表示其在本文码表中的子阶段归属；实际报告阶段是 IMPORT（§13.1/§13.2），不得推迟到 SEM。

#### 类型/声明/控制

| 码 | 打印名 | 阶段 | 同位置优先级 | 触发 |
|---|---|---|---:|---|
| `TC_CE_TYPE_MISMATCH` | `TypeMismatch` | SEM | 5 | 赋值/传参/返回/操作数类型或目标形态不符，含 `bitcast`/`cast` 的类别禁止组合 |
| `TC_CE_LITERAL_TYPE` | `LiteralType` | SEM | 3 | 字面量类别/后缀/符号性与期望不符 |
| `TC_CE_LITERAL_RANGE` | `LiteralRange` | SEM | 4 | 字面量值在源类型或期望类型中不可表示 |
| `TC_CE_MODE` | `ModeError` | SEM | 6 | 已知 `(base, suffix)` 组合、类型族正确但符号/模式不适用（类型族本身非法 → `TYPE_MISMATCH`） |
| `TC_CE_ANNOTATION` | `AnnotationError` | SEM | 7 | 未知注解/位置非法/重复或冲突/承诺不在 `@fast`；§9.6 规定的 `@align`/`@range` 参数违规（含 `const` 路径数值约束失败，不含按普通 CT 报告的求值失败）；已由 `TC_CE_LITERAL_TYPE`/`TC_CE_LITERAL_RANGE` 覆盖的字面量错误除外；`@padding(N)` 的 SEM 形式错误归 `TC_CE_CONST_FORM` |
| `TC_CE_OPERAND_COUNT` | `OperandCountError` | SEM | 1 | opcode 的操作数数量/形状不符；无结果指令或 `void` `call`/`call_indirect` 的 LHS 不是 `_`；`make` 多余位置字段 |
| `TC_CE_CONDITION_TYPE` | `ConditionType` | SEM | 7 | `br_if` 条件不是 `bool` |
| `TC_CE_RETURN_TYPE` | `ReturnType` | SEM | 7 | `return` 类型不符 |
| `TC_CE_RETURN_FORM` | `ReturnForm` | SEM | 1 | `void`/非 `void` 的 `return` 形态不符 |
| `TC_CE_RETURN_OUTSIDE_FUNCTION` | `ReturnOutsideFunction` | SEM | 7 | 函数外 `return` |
| `TC_CE_MISSING_RETURN` | `MissingReturn` | SEM | 7 | 非 `void` 函数有路径到 `end`，或非 `void` 函数体为空/只含 `const`/`label`/空 `unsafe` 块 |
| `TC_CE_ARGUMENT_COUNT` | `ArgumentCount` | SEM | 1 | `call`/`call_indirect` 位置实参数量不符 |
| `TC_CE_ARGUMENT_ORDER` | `ArgumentOrder` | SEM | 7 | `call` 命名实参顺序不符；`call` 位置与命名实参混用 |
| `TC_CE_UNKNOWN_ARGUMENT` | `UnknownArgument` | SEM | 7 | `call`/`call_indirect` 命名实参未知（含 `call_indirect` 使用命名实参） |
| `TC_CE_DUPLICATE_ARGUMENT` | `DuplicateArgument` | SEM | 7 | `call` 命名实参重复 |
| `TC_CE_MISSING_ARGUMENT` | `MissingArgument` | SEM | 7 | `call` 命名实参缺失 |
| `TC_CE_UNKNOWN_FIELD` | `UnknownField` | SEM | 7 | `make`/字段访问未知字段 |
| `TC_CE_MISSING_FIELD` | `MissingField` | SEM | 7 | `make` 缺字段 |
| `TC_CE_DUPLICATE_FIELD` | `DuplicateField` | SEM | 7 | `make` 重复字段，或结构体字段重名 |
| `TC_CE_STRUCT_SELF_VALUE` | `StructSelfValue` | SEM | 5 | 结构体值位置直接/间接自引用（无限布局；`fnptr` 签名除外） |
| `TC_CE_EMPTY_STRUCT` | `EmptyStruct` | SEM | 7 | 结构体没有字段 |
| `TC_CE_EMPTY_ENUM` | `EmptyEnum` | SEM | 7 | 枚举没有枚举器 |
| `TC_CE_DUPLICATE_ENUMERATOR` | `DuplicateEnumerator` | SEM | 7 | 同一枚举内枚举器名重复 |
| `TC_CE_ENUM_UNDERLYING_TYPE` | `EnumUnderlyingType` | SEM | 5 | 枚举底层类型不是允许的固定宽度整数 |
| `TC_CE_ENUM_VALUE_RANGE` | `EnumValueRange` | CT | 7 | 枚举值重复、自动递增溢出或超出底层整数类型范围 |
| `TC_CE_LAYOUT_OVERFLOW` | `LayoutOverflow` | SEM | 5 | 结构体布局求和溢出 `usize` |
| `TC_CE_FIELD_ORDER` | `FieldOrder` | SEM | 7 | `make` 字段顺序不符；位置与命名字段混用 |
| `TC_CE_IMMUTABLE_FIELD` | `ImmutableField` | SEM | 7 | 对 `readonly` 字段赋值，或字段赋值路径经过 `readonly` 字段 |
| `TC_CE_CONST_ASSIGNMENT` | `ConstAssignment` | SEM | 7 | 对 `const`/`Self.K`/`m.K`/`a.b.K`/`E.V`/`m.E.V`/`a.b.E.V` 赋值或作为 `read` 目标 |
| `TC_CE_PARAMETER_ASSIGNMENT` | `ParameterAssignment` | SEM | 7 | 对参数赋值/`read` 目标 |
| `TC_CE_UNINITIALIZED` | `Uninitialized` | SEM | 7 | 可达代码中的读取/赋值/`read` 目标未确定初始化 |
| `TC_CE_ADDR_OF_CONST` | `AddrOfConst` | SEM | 7 | 对 `const`/`Self.K`/`m.K`/`a.b.K` 或枚举器 `E.V`/`m.E.V`/`a.b.E.V` 取址 |
| `TC_CE_BITCAST_WIDTH` | `BitcastWidth` | SEM | 5 | `bitcast` 类别允许但位宽不等 |
| `TC_CE_TRUNC_WIDTH` | `TruncWidth` | SEM | 5 | `trunc` 目标位宽 ≥ 源 |
| `TC_CE_SWITCH_TYPE` | `SwitchType` | SEM | 7 | `switch` 值不是整数或枚举 |
| `TC_CE_VOID` | `VoidType` | SEM | 5 | `void` 作值类型/参数/`var`/结构体字段/`fnptr` 参数/`ptr` 所指/转换目标/`sizeof`/`read`/`write` 的 T |

#### 安全/常量

| 码 | 打印名 | 阶段 | 同位置优先级 | 触发 |
|---|---|---|---:|---|
| `TC_CE_UNSAFE_OPERATION` | `UnsafeOperation` | SEM | 8 | unsafe 指令不在 unsafe 上下文 |
| `TC_CE_UNSAFE_CALL` | `UnsafeCall` | SEM | 8 | 调 `@unsafe` 不在 unsafe 上下文 |
| `TC_CE_FAST_CALL` | `FastCall` | SEM | 8 | 调 `@fast`/`@fast_math` 不在 unsafe 上下文 |
| `TC_CE_SAFE_VIOLATION` | `SafeViolation` | SEM | 8 | `@safe` 函数含 unsafe 指令/调用或任何 `unsafe` 块（含空块；优先于 `UNSAFE_*`/`FAST_CALL`） |
| `TC_CE_CONST_FORM` | `ConstForm` | SEM | 7 | `const`/`static var` 初始化器或枚举显式值含非法形态（`var`/`call`/`addr`/`load`/`asm` 等），或 op 带非法后缀，或 `@padding(N)` 的 `N` 在语法上为 `INT` 但违反 §2.6 的 SEM 约束 |
| `TC_CE_CONST_OVERFLOW` | `ConstOverflow` | CT | 7 | `const_expr`（含枚举显式值）strict 整数/浮点溢出或 strict `shl` 溢出 |
| `TC_CE_CONST_DIV_ZERO` | `ConstDivZero` | CT | 7 | `const`/`static var` 初始化器或枚举显式值的整数除零、strict 浮点除零（含 `mod` 零除数） |
| `TC_CE_CONST_SHIFT` | `ConstShift` | CT | 7 | `const_expr`（含枚举显式值）`shl`/`shr` 计数为负 |
| `TC_CE_CONST_FLOAT_INVALID` | `ConstFloatInvalid` | CT | 7 | `const_expr`（含枚举显式值）strict 浮点无效操作/NaN 输入 |
| `TC_CE_CONST_FLOAT_UNDERFLOW` | `ConstFloatUnderflow` | CT | 7 | `const_expr`（含枚举显式值）strict 浮点下溢 |
| `TC_CE_CONST_CAST` | `ConstCast` | CT | 7 | `const_expr`（含枚举显式值）`cast` 溢出 |

#### 内联汇编

| 码 | 打印名 | 阶段 | 同位置优先级 | 触发 |
|---|---|---|---:|---|
| `TC_CE_ASM_TARGET` | `AsmTarget` | SEM | 9 | asm selector 未知或与当前 AOT profile 不匹配 |
| `TC_CE_ASM_OPERAND` | `AsmOperand` | SEM | 9 | 纯 asm LHS/输出形态、空 clause、clause 重复/顺序、operand 类别/类型/宽度、重复或前缀重叠输出、寄存器容量或 `%N` 非法；参数/`const`/`readonly`/未解析/未初始化输出目标分别使用 §7.3 规定的对应诊断 |
| `TC_CE_ASM_CLOBBER` | `AsmClobber` | SEM | 9 | clobber 未知、重复或保留寄存器 |
| `TC_CE_ASM_LABEL` | `AsmLabel` | SEM | 9 | 托管标签重复定义或引用未定义标签、malformed `@@`、数值局部标签定义/引用，或非托管标识符标签定义 |
| `TC_CE_ASM_SYMBOL` | `AsmSymbol` | SEM | 9 | raw asm 引用点号符号候选（包括 `.L*` 与 section symbol）或编译器保留命名空间，或语句前缀符号赋值 |
| `TC_CE_ASM_VM` | `AsmVm` | SEM | 9 | selector 合法的内联汇编在 VM 模式触发 |
| `TC_CE_ASM_EFFECT` | `AsmEffect` | SEM | 9 | `.volatile`/`.memory` 重复或乱序 |

#### 运行时

| 码 | 打印名 | 触发 |
|---|---|---|
| `TC_RE_INTEGER_OVERFLOW` | `IntegerOverflow` | 有符号 strict 溢出；`div(INT_MIN,−1)`/`abs`/`neg`；任意整数 strict `shl` 溢出 |
| `TC_RE_DIV_ZERO` | `DivisionByZero` | 整数除零或取模零；strict 浮点除零 |
| `TC_RE_NEGATIVE_SHIFT` | `NegativeShift` | 移位计数为负 |
| `TC_RE_FLOAT_OVERFLOW` | `FloatOverflow` | strict 浮点上溢 |
| `TC_RE_FLOAT_UNDERFLOW` | `FloatUnderflow` | strict 浮点下溢 |
| `TC_RE_FLOAT_INVALID` | `FloatInvalidOperation` | strict 浮点无效操作/NaN 输入 |
| `TC_RE_CAST_OVERFLOW` | `CastOverflow` | `cast` 结果不可表示 |
| `TC_RE_NULL_POINTER` | `NullPointer` | `load`/`store`/`memmove`/`ptradd`/`ptrsub` 空指针 |
| `TC_RE_PTRDIFF_OVERFLOW` | `PtrdiffOverflow` | `ptrdiff` 结果不可由 `isize` 表示 |
| `TC_RE_WRITE_PROTECTED` | `WriteProtected` | 只读参数对象写穿 |
| `TC_RE_ADDR_UNAVAILABLE` | `AddrUnavailable` | 区外地址（§3.12）/代码区/设备拒绝；checked build 按 §14.3 检出的悬垂、越界、one-past 访问、类型不匹配或未初始化存储读取/已释放访问 |
| `TC_RE_STACK_OVERFLOW` | `StackOverflow` | 抽象调用深度达到环境定义上限 `D` |
| `TC_RE_NULL_FUNCTION_POINTER` | `NullFunctionPointer` | `call_indirect` 空指针 |
| `TC_RE_IO` | `IOError` | `read`/`write`/`writeln` 失败 |
| `TC_RE_TRAP` | `Trap` | `trap` 指令；标准库或宿主运行时按本标准规定触发的终止 trap |

### 13.4 不可达代码

- 本标准**不把不可达代码当错误**。
- 不可达代码的检查要求以 §8.7.2 为准；不参与 DI。
- `MISSING_RETURN` 按 §8.7.3 的可达路径判定，不可达路径忽略。
- 没有静态条件折叠；`br_if` 的常量条件在控制流中仍视为可达，两条边均参与类型/DI 检查。
- §2.8 的条件编译是在 LEX/SYN 闭包内选择源码，不属于本节的运行时静态条件折叠；选择后只有保留分支参与 CFG/DI 检查。

### 13.5 编译器实现要求

#### 13.5.1 诊断位置

本节是全部诊断位置的唯一权威；其它章节只能引用本节，不得设置不同位置。主位置使用 1 基行号与 1 基列号；列号按解码后的 Unicode 标量值计数，ASCII 空格计一个标量，行终止符不属于下一行的列。

非法 UTF-8 的行列按首个非法字节之前的最长有效前缀计算；首个非法字节占据下一列，并以 0 基字节偏移作为附加位置，主错误码仍为 `TC_CE_SYNTAX`。诊断跨度默认覆盖触发构造的首个 Token 到该构造结束。

跨文件诊断分三类：

1. 关于导入方使用或 `import` 语句本身的诊断，主位置在导入方；关联位置可指向被导入模块的声明。
2. 关于被导入模块自身代码（LEX/SYN/SEM/CT，如 `MISSING_RETURN`、`LAYOUT_OVERFLOW`、`DUPLICATE_MEMBER`）的诊断，主位置在该被导入模块内；导入方没有对应位置。
3. 关联位置不得改变主位置所属文件。

诊断文本可以本地化；错误码、主位置、关联位置与首个诊断的选择必须稳定。

| 类别 / 错误码 | 主位置 |
| --- | --- |
| `TC_CE_SYNTAX` | 非法字节/非法标量定位到首个非法字节或标量，文件开头 BOM 定位到 BOM 首字节；非法记号定位到记号首 Token；未知 opcode/后缀定位到助记符首 Token；普通 Token 区域注释外的 `/`、`//` 或 `;` 定位到首个 `/` 或 `;`；普通 Token 区域的 `"`、`{`、`}` 定位到该字符；asm body 非 ASCII/NUL、语句前缀 directive、`;`/块注释或 `end` 后多余 Token 定位到首个非法字节、`.`、`;`、`/` 或 Token；`DISCARD` 出现在只接受 `IDENT` 的位置定位到 `_` |
| `TC_CE_COND_DIRECTIVE` | 触发错误的 directive Token、行尾多余 Token 或续行反斜线；缺失 `#end` 时定位最早未关闭条件组的 `#if` |
| `TC_CE_COND_DEPTH` | 第 65 层条件组的 `#if`，或第 65 层条件表达式中的括号/`not` Token |
| `TC_CE_COND_EXPRESSION` | 首个非法条件 Token；空条件定位 `then`，缺少 `then` 时定位 directive Token 或行尾 |
| `TC_CE_COND_UNKNOWN_NAME` | 已求值条件中的未知裸名称 Token |
| `TC_CE_LITERAL_LEX_RANGE` | 完整字面量的第一个 Token；负号属于字面量时定位到 `-` |
| `TC_CE_MISSING_END` | 未配对的 `func`/`struct`/`enum`/`unsafe`/`asm` 开启关键字；多个候选时取源位置最早者 |
| `TC_CE_MODULE_LAYER` | 破坏层序的最早构造首 Token |
| `TC_CE_MISSING_VISIBILITY` | 缺少 `public`/`private` 的成员关键字 |
| `TC_CE_PROGRAM_MODE_MISUSE` | 误用的 `func`/`static`/`public`/`private`/`Self` 关键字；`#lib` 顶层 `var`/`label`/`unsafe` 定位到对应关键字，顶层指令定位到助记符 |
| `TC_CE_VAR_MISSING_INIT` | `var` 的标识符 |
| `TC_CE_UNDEFINED_NAME` | 未解析的标识符（含 `var` 初始化器自引用名） |
| `TC_CE_DUPLICATE_NAME` | 第二次及后续的重名声明；关联首次声明 |
| `TC_CE_DUPLICATE_MEMBER` | 第二次及后续的模块成员名；关联首次声明 |
| `TC_CE_DUPLICATE_PARAMETER` | 第二次及后续的形参名；关联首次声明 |
| `TC_CE_FUNCTION_SCOPE_ACCESS` | 值位置裸名引用本模块值成员的标识符 |
| `TC_CE_UNDEFINED_FUNCTION` | 调用目标的函数名 |
| `TC_CE_PRIVATE_ACCESS` | 限定名中的成员名；关联私有声明 |
| `TC_CE_PRIVATE_TYPE` | 出现在公开位置的私有类型名；关联类型声明 |
| `TC_CE_IMPORT_NOT_FOUND` / `TC_CE_IMPORT_NOT_LIB` | `import` 路径的最终组件名 |
| `TC_CE_DUPLICATE_IMPORT` | 第二次及后续 `import` 路径的最终组件名；关联首次导入 |
| `TC_CE_CIRCULAR_IMPORT` | 关闭当前递归环的回边 `import` 路径最终组件名；关联位置为该回边指向的环内目标模块的模块头 Token（`#program`/`#lib`） |
| `TC_CE_IMPORT_NAME_CONFLICT` | `import` 路径的首组件名；关联冲突的本模块成员或局部值声明；多个冲突时取源位置最早者 |
| `TC_CE_DUPLICATE_LABEL` | 第二次及后续标签名；关联首次声明 |
| `TC_CE_LABEL_NOT_FOUND` | 分支指令的标签名 |
| `TC_CE_TYPE_MISMATCH` | 首个不匹配操作数；RHS 结果与接收目标不符时定位到 RHS 首 Token；字段路径中间层不是结构体时定位到该字段名 |
| `TC_CE_LITERAL_TYPE` / `TC_CE_LITERAL_RANGE` | 完整字面量首 Token；负号属于字面量时定位到 `-` |
| `TC_CE_MODE` | 非法的模式后缀 Token |
| `TC_CE_CONDITION_TYPE` | `br_if` 条件操作数 |
| `TC_CE_RETURN_TYPE` | 返回操作数 |
| `TC_CE_RETURN_FORM` | `void` 带操作数时定位操作数首 Token；非 `void` 缺操作数时定位 `return` 关键字 |
| `TC_CE_RETURN_OUTSIDE_FUNCTION` | `return` 关键字 |
| `TC_CE_MISSING_RETURN` | 函数返回类型；关联位置为函数体 `end` |
| `TC_CE_ARGUMENT_COUNT` | 调用助记符 |
| `TC_CE_ARGUMENT_ORDER` | 命名实参乱序时定位第一个名称已知、集合完整但与对应位置形参不同的实参名；位置/命名混用时定位首个命名实参名 |
| `TC_CE_UNKNOWN_ARGUMENT` | 最早未知实参名 |
| `TC_CE_DUPLICATE_ARGUMENT` | 第二个及后续重复实参名 |
| `TC_CE_MISSING_ARGUMENT` | 调用助记符；指出声明顺序最靠前的缺失形参 |
| `TC_CE_UNKNOWN_FIELD` | `make` 或字段访问的未知字段名 |
| `TC_CE_MISSING_FIELD` | `make` 助记符 |
| `TC_CE_DUPLICATE_FIELD` | `make` 中第二个及后续重复字段名；结构体声明中第二个及后续重名字段名 |
| `TC_CE_FIELD_ORDER` | 顺序不符时定位首个顺序不符的字段名；位置/命名混用时定位首个命名字段名 |
| `TC_CE_STRUCT_SELF_VALUE` | 自引用字段的类型 Token |
| `TC_CE_EMPTY_STRUCT` | 结构体名 |
| `TC_CE_EMPTY_ENUM` | 枚举名 |
| `TC_CE_DUPLICATE_ENUMERATOR` | 第二次及后续的枚举器名；关联首次声明 |
| `TC_CE_ENUM_UNDERLYING_TYPE` | 枚举底层类型 Token |
| `TC_CE_ENUM_VALUE_RANGE` | 触发重复或越界的枚举值/枚举器 Token |
| `TC_CE_LAYOUT_OVERFLOW` | 结构体声明名；关联位置可为触发溢出的字段 |
| `TC_CE_IMMUTABLE_FIELD` | 字段路径上首个 `readonly` 字段 |
| `TC_CE_CONST_ASSIGNMENT` | 赋值目标的名称 |
| `TC_CE_PARAMETER_ASSIGNMENT` | 赋值/`read` 目标的参数名 |
| `TC_CE_UNINITIALIZED` | 最早未初始化的读取/目标标识符 |
| `TC_CE_ADDR_OF_CONST` | `addr` 的 `const` 或枚举器目标名 |
| `TC_CE_BITCAST_WIDTH` | 源操作数首 Token |
| `TC_CE_TRUNC_WIDTH` | 目标类型 Token |
| `TC_CE_SWITCH_TYPE` | `switch` 值操作数 |
| `TC_CE_VOID` | `void` 类型 Token |
| `TC_CE_UNSAFE_OPERATION` | unsafe 指令助记符 |
| `TC_CE_UNSAFE_CALL` / `TC_CE_FAST_CALL` | 调用助记符 |
| `TC_CE_SAFE_VIOLATION` | `@safe` 函数内的违规指令/调用；任何 `unsafe` 块定位到 `unsafe` 关键字（关联位置可指向块内首个违规指令） |
| `TC_CE_ANNOTATION` | 未知/位置非法的注解 Token；重复或冲突的第二个/冲突注解 Token；参数不合法时对应参数 Token（`@align` 的 `N`、`@range` 的 `lo`/`hi`） |
| `TC_CE_CONST_FORM` | `const`/`static var` 初始化器或枚举显式值中首个非法子表达式的操作码或目标 Token；初始化器/显式值中的 asm 定位到 `asm` 助记符；带后缀时定位到后缀 Token；`@padding(N)` 的 `N` 形式不合法时定位到 `N` |
| `TC_CE_CONST_OVERFLOW` / `TC_CE_CONST_DIV_ZERO` / `TC_CE_CONST_SHIFT` / `TC_CE_CONST_FLOAT_INVALID` / `TC_CE_CONST_FLOAT_UNDERFLOW` / `TC_CE_CONST_CAST` | 常量/静态变量声明的目标声明，或枚举显式值所在的枚举器 Token |
| `TC_CE_OPERAND_COUNT` | 指令助记符 |
| `TC_CE_ASM_TARGET` | `asm` 助记符 |
| `TC_CE_ASM_OPERAND` | LHS/输出目标、clause 关键字、operand、`reg`/`imm` 类别、raw line 中首个非法 `%`、第二个重叠输出目标；寄存器容量定位 `asm` 助记符 |
| `TC_CE_ASM_CLOBBER` | clobber 标识符 |
| `TC_CE_ASM_LABEL` | 第二个托管标签定义、首个未定义引用、malformed `@@` 的首个 `@`、数值标签定义/引用的首个数字，或非法非托管标签标识符 |
| `TC_CE_ASM_SYMBOL` | raw line 中点号符号候选或保留前缀的首字符，或语句前缀符号赋值 LHS |
| `TC_CE_ASM_VM` | `asm` 助记符 |
| `TC_CE_ASM_EFFECT` | 重复或乱序的 `.volatile`/`.memory` 后缀 Token |
| `TC_RE_INTEGER_OVERFLOW` / `TC_RE_DIV_ZERO` / `TC_RE_NEGATIVE_SHIFT` / `TC_RE_FLOAT_OVERFLOW` / `TC_RE_FLOAT_UNDERFLOW` / `TC_RE_FLOAT_INVALID` / `TC_RE_CAST_OVERFLOW` / `TC_RE_NULL_POINTER` / `TC_RE_PTRDIFF_OVERFLOW` / `TC_RE_WRITE_PROTECTED` / `TC_RE_ADDR_UNAVAILABLE` / `TC_RE_STACK_OVERFLOW` / `TC_RE_NULL_FUNCTION_POINTER` | 当前触发指令首 Token；`STACK_OVERFLOW` 用于 `call`/`call_indirect`，`NULL_FUNCTION_POINTER` 用于 `call_indirect`，`WRITE_PROTECTED` 用于写指令，`ADDR_UNAVAILABLE` 用于访问或指针算术指令 |
| `TC_RE_IO` | 当前 I/O 指令 |
| `TC_RE_TRAP` | `trap` 指令；标准库或宿主运行时规定的 `TC_RE_TRAP` 定位到源码库调用点（直接或间接调用指令），库内实际 `trap` 指令作为关联位置 |

#### 13.5.2 运行时提交与终止

- 每条指令先读取全部实际需要的操作数并完成检查，再提交目标值。
- 算术、移位、转换、指针运算或函数调用发生运行时错误时，不提交当前指令的目标对象、调用返回值或新 `var` 的已初始化状态。
- `memmove` 在产生任何 `TC_RE_*` 的前置检查失败时（包括空指针、写保护、区外/代码区/设备拒绝以及 checked build 失败）不修改目标的任何元素；`store` 在产生任何 `TC_RE_*` 的前置检查失败时不提交写入。UB 路径不承诺提交或回滚。
- `read`/`write`/`writeln` 的提交规则见 §12.1。
- asm 的所有输入按 operand 编号从左到右读取；隐式输出、纯输出/读改写输出在 raw asm 正常返回后
  按 operand 编号从左到右提交。作为 `var` 初始化器时同时标记该变量已初始化。raw asm 不返回时
  按目标平台路径终止，不执行 TC 写回或初始化提交。
- 首个运行时错误立即终止整个程序；不执行清理代码、后续语句或调用者续点，也不回滚此前已成功完成的赋值与 I/O。
- `switch` 的越界值选择默认标签；默认标签必须存在。
- `trap` 立即报告 `TC_RE_TRAP`，不提交任何目标。

#### 13.5.3 实现资源错误

`TC_ERR_OUT_OF_MEMORY` 不属于 95 码语言诊断集，只表示实现为完成当前阶段所需的内部分配实际失败。它不是静态语义或运行时语义的一部分，不能用作固定长度、嵌套深度、标识符长度或程序规模限制的替代诊断。实现若事先施加资源上限，必须文档化并与真实资源失败区分。

固定实现约定：打印名 `OutOfMemory`，诊断消息 `memory allocation failed`，前缀保留 `TC_ERR_` 以区别于语言规范码。该错误不参与语言诊断的首诊排序；发生时应立即终止编译并报告资源失败。

#### 13.5.4 打印名

打印名规则以 §13.3 为准；`TC_ERR_OUT_OF_MEMORY` 的固定打印名与消息见 §13.5.3。

---

## 14. 平台档案与实现验证

本章承载语言规范移交给实现的平台与环境事项。环境定义项与确定性契约见 §1.4；本章规定编译器、VM 与 AOT 共享的档案字段、布局与验证要求。

### 14.1 环境定义项

此外，执行模式、checked 状态与调用方条件集合 `X` 是显式编译输入，不属于环境定义，但参与编译身份与确定性。

以下项目属于环境定义，实现必须文档化，且同一程序、同一已绑定 source/include 根集合、同一档案、同一执行模式、同一 checked 状态、同一 `X`、同一优化级别与后端配置下，除 §11.5 的地址相关结果外，行为必须确定：

- 地址宽度/字长 W 与端序（W 为 32 或 64）；
- 地址空间布局与基址、栈大小；
- 抽象调用深度上限 `D`；
- source root 目录与有序绑定；
- include 根目录与有序绑定；规范包身份与解析规则见 §4.5；
- 进程退出状态；
- 设备内存内容与设备拒绝行为；
- AOT 目标架构、集成汇编器方言、目标 ABI、asm 栈对齐、保留状态与 raw asm 指令效果（仅 unsafe asm；§7）；
- 经 `bitcast` 指针或函数指针→整数观察到的地址值；
- 跨对象/悬垂指针比较、null 与非 null 的序比较，以及跨对象或含 null 与非 null 的 `ptrdiff`、不能按 §3.12 确定原对象关系的悬垂指针 `ptrdiff` 的结果。

依赖地址相关结果的控制流、输出、trap 或终止不属于跨优化确定（§11.5）。

### 14.2 平台档案

平台档案至少包含：

| 字段 | 说明 |
| ---- | ---- |
| 地址宽度/字长 | `W ∈ {32,64}`；`isize`/`usize`/指针/`fnptr`/栈帧地址均为 W 位；`int64`/`uint64`/`float64` 固定 64 位 |
| 端序 | 设备与内存的字节序；多字节 `load`/`store` 按目标端序转换 |
| 区表 | 帧区、静态区、设备区、代码区、宿主（堆）区的基址与范围 |
| source roots | 有序 source root 绑定；规范包路径由根内相对路径确定；点号 import 只使用这些根 |
| 栈大小 | 帧变量区与参数区；必须保证 `D` 个抽象帧可执行 |
| 地址 0 | 保留给 `nullptr`；不得放置 TC 可访问对象 |
| 代码入口 | 复位入口或由装载器提供 |
| stdout 汇 | UART、半主机（semihosting）或等价输出端点 |
| 代码合并 | 必须禁用 ICF 或等价入口合并 |
| asm 目标 | AOT 架构族、selector、集成汇编器方言与保留寄存器契约；VM 不支持 asm |
| asm ABI | AAPCS64/AAPCS32（ARM ABI 2024Q3，含 2021Q1 Rule C.4 澄清）或 RISC-V ELF psABI v1.0 的 ILP32 soft-float；raw asm 调用必须遵循对应 ABI |
| asm 栈对齐 | AArch64 16 字节、ARM32 8 字节、RISC-V32 16 字节 |
| asm 保留状态 | SP、frame/static base、返回地址寄存器（AArch64 `x30`/`lr`、ARM32 `r14`/`lr`、RISC-V32 `ra`）、调用深度、帧表、checked shadow、浮点控制/状态寄存器、FP/SIMD 数据寄存器及平台保留寄存器 |
| asm 外部符号 | `asm_external_symbols` 有序名称集合；四个正式 profile 默认空集，平台档案可由实现定义的私有输入按 §7.5 显式扩展；名称不得以 `.` 或 `$` 开头，点号符号候选、section symbol、mapping symbol 与编译器保留命名空间始终禁止引用，本标准不提供 weak 标记 |
| 条件输入 | 执行模式、checked 状态与调用方条件集合 `X`；不是宿主环境，条件编译语义见 §2.8 |

selector 与 profile 的对应关系固定为：`aarch64` 匹配 `aarch64-linux-user` 与
`aarch64-baremetal`，`arm32` 匹配 `arm32-baremetal`，`riscv32` 匹配 `riscv32-baremetal`。
正式 AOT profile 的字长固定为：`aarch64-linux-user` 与 `aarch64-baremetal` 为 W=64，
`arm32-baremetal` 与 `riscv32-baremetal` 为 W=32。VM 静态档案按其所声明的 W 实例化 §14.2.1/§14.2.2。

同一档案、优化级别与选中 Token 流下，VM 与 AOT 必须生成相同的区内部偏移。本标准同时定义 32 位与 64 位档案；不同档案、执行模式、checked 状态或条件集合可以选择不同源码；同一档案、模式、checked 状态、`X` 与优化级别内必须确定。

#### 14.2.1 字长与类型

- **32 位档案**：`usize`/`isize` 4 字节；`ptr<T>`/`fnptr` 4 字节；上述类型的 `sizeof` 为 4。
- **64 位档案**：`usize`/`isize` 8 字节；`ptr<T>`/`fnptr` 8 字节；上述类型的 `sizeof` 为 8。
- `int8`/`int16`/`int32`/`int64` 与 `float32`/`float64` 的宽度固定；`int64`/`uint64`/`float64` 在 32 位档案中仍是 64 位。
- `isize`/`usize` 的类型身份不随 W 改变：32 位档案中 `isize` 与 `int32`、`usize` 与 `uint32` 同宽但不同型；64 位档案中分别与 `int64`、`uint64` 同宽但不同型。

#### 14.2.2 字长相关静态结果

下表是本标准由 W 决定的代表性静态结果（非穷尽；完整规则见 §6.3/§6.6.1/§6.13）。同一档案、模式、checked 状态与 `X` 内必须确定；不同 W、模式、checked 状态或 `X` 的档案可以不同。

条件编译的 `TC_W32`/`TC_W64` 以及其它内建条件可以使不同档案选择不同源码；调用方条件集合 `X` 也是编译输入的一部分。相同源文件但不同 `X` 不承诺相同静态结果；相同模式、checked 状态与 `X` 内必须确定。跨模式不承诺相同静态结果；只有当选中 Token 流相同时，§14.2 的 VM/AOT 区内部偏移一致性才适用。

| 项 | 32 位档案 | 64 位档案 |
| ---- | ---- | ---- |
| `isize`/`usize` 宽度 | 4 | 8 |
| `ptr<T>`/`fnptr` 宽度 | 4 | 8 |
| `sizeof isize`/`usize`/`ptr`/`fnptr` | 4 | 8 |
| `ptrdiff` 结果 | `isize` 32 位 | `isize` 64 位 |
| `bitcast ptr<T> ↔ int` / `bitcast fnptr<sig> ↔ int` | 仅 `int32`/`uint32`/`isize`/`usize` | 仅 `int64`/`uint64`/`isize`/`usize` |
| `bitcast isize ↔ int32` | 等宽，合法 | `TC_CE_BITCAST_WIDTH` |
| `bitcast isize ↔ int64` | `TC_CE_BITCAST_WIDTH` | 等宽，合法 |
| `bitcast usize ↔ uint32` | 等宽，合法 | `TC_CE_BITCAST_WIDTH` |
| `bitcast usize ↔ uint64` | `TC_CE_BITCAST_WIDTH` | 等宽，合法 |
| `trunc isize, int64` | 合法（32 < 64） | `TC_CE_TRUNC_WIDTH` |
| `trunc int32, isize` | `TC_CE_TRUNC_WIDTH`（32 = 32） | 合法（32 < 64） |
| `trunc usize, int64` | 合法（32 < 64） | `TC_CE_TRUNC_WIDTH` |
| `trunc int32, usize` | `TC_CE_TRUNC_WIDTH`（32 = 32） | 合法（32 < 64） |
| `isize`/`usize` 字面量范围 | 32 位可表示范围 | 64 位可表示范围 |
| `@padding`/结构体求和 | 按 32 位 `usize` 溢出 | 按 64 位 `usize` 溢出 |
| `@range` 的 `isize`/`usize` 参数；`@align` 的 `N` | 按 32 位范围检查 | 按 64 位范围检查 |
| `read`/`write` 的 `isize`/`usize` | 32 位范围 | 64 位范围 |

上述差异可导致以下诊断在不同字长档案下不同；**码本身不增不减**：

- `TC_CE_BITCAST_WIDTH`、`TC_CE_TRUNC_WIDTH`、`TC_CE_LITERAL_RANGE`、`TC_CE_LAYOUT_OVERFLOW`；
- `TC_CE_CONST_CAST`、`TC_CE_CONST_OVERFLOW`、`TC_CE_ANNOTATION`；
- `TC_RE_CAST_OVERFLOW`、`TC_RE_PTRDIFF_OVERFLOW`、`TC_RE_IO`、`TC_RE_INTEGER_OVERFLOW`、`TC_RE_ADDR_UNAVAILABLE`。

`TC_RE_STACK_OVERFLOW` 由档案的 `D` 与栈大小决定，不由 W 直接决定。VM/AOT 各自在相同档案、模式、checked 状态、`X` 与选中 Token 流内保持确定性（§14.4）；跨 32/64、模式、checked 状态或 `X` 不承诺相同静态结果或首诊。

#### 14.2.3 可移植写法（建议性）

以下不是强制语法，而是让同一源码尽量同时适用于 32/64 的建议：

- 地址、大小、计数用 `usize`；指针差用 `isize`；不要把 `int64`/`uint64` 当地址类型。
- 指针↔整数用 `bitcast ptr<T>, usize`，不要用固定 64 位整数；后者在 32 位档案中会 `TC_CE_BITCAST_WIDTH`。
- `sizeof` 结果用 `usize`；不要假设 8。
- `trunc` 不要跨 `isize`/`usize` 与固定 64 位类型使用；需要显式意图时用 `cast`（范围检查）或 `bitcast`（等宽）。
- `int64`/`float64` 只用于真正的 64 位数据，不用于地址/长度。
- `@padding`/结构体大小不要超过 32 位 `usize`；需要跨 32/64 的 `@range` 值保持在 32 位可表示范围内。

#### 14.2.4 asm 目标契约

本文 AAPCS64/AAPCS32 均指 ARM ABI 2024Q3（含 2021Q1 Rule C.4 澄清）。

| target | ABI | SP 对齐 | operand 分配池 | 容量 | 额外允许 clobber | callee-saved 保存/恢复 | frame / static base | 禁止 clobber 的寄存器 |
| --- | --- | ---: | --- | ---: | --- | --- | --- | --- |
| AArch64 | AAPCS64（ARM ABI 2024Q3） | 16 | `x9`–`x15`；≤32 位渲染为 `w9`–`w15` | 7 | `x0`–`x8`、`x16`–`x17`、`cc`、`x19`–`x28` | `x19`–`x28` | `x19` / `x20` | `x18`、`x29(fp)`、`x30(lr)`、`x31(sp/zr)` |
| ARM32 | AAPCS32/ILP32 softfp（ARM ABI 2024Q3） | 8 | `r0`–`r3`、`r12` | 5 | `r0`–`r8`、`r10`–`r12`、`cc` | `r4`–`r8`、`r10`–`r11` | `r9` / `r10` | `r9`、`r13(sp)`、`r14(lr)`、`r15(pc)` |
| RISC-V32 | RISC-V ELF psABI v1.0 ILP32 soft-float | 16 | `t0`–`t2`、`t3`–`t6` | 7 | `a0`–`a7`、`t0`–`t6`、`s2`–`s11` | `s2`–`s11` | `s0` / `s1` | `ra`、`sp`、`gp`、`tp`、`s0(fp)`、`s1(static base)` |

合法 clobber 集合为 operand 分配池与额外允许集合的并集；分配时先扣除 clobber，再按 operand 编号
取最低可用寄存器。AArch64 clobber 只接受 `xN` 与 `cc`，ARM32 只接受 `rN` 与 `cc`，RISC-V32
只接受表中 ABI 名。`cc` 是 TC 对目标条件标志 clobber 的封闭名称：AArch64 对应 `NZCV`，ARM32
对应 `APSR` 中的 `N/Z/C/V` 条件标志；RISC-V32 不接受 `cc`。声明 `cc` 表示 raw asm 可在块出口
改变这些标志，编译器不得假设其跨 asm 保持不变；后端必须将该集合作为 clobber 处理，并保留或重建
其内部跨 asm 所需的标志状态。未声明 `cc` 时，raw asm 不得净修改这些标志，违反属于 unsafe UB。
`cc` 不占用 GPR operand 池，不产生 operand 或结果。容量必须满足
`required_reg_operands <= |operand_pool - clobbers|`；没有 `reg` operand 时，全池被 clobber 不构成
容量错误。后端分配后必须验证 `clobber ∩ allocated_operand_registers = ∅`，否则属于内部错误 71。
raw asm 的保留状态、返回地址/返回值寄存器与输出写回约束以 §7.5 为准；本表只规定 clobber 集合与分配。
frame/static base 与额外允许 clobber 集合重叠时，表示允许声明该 clobber 并由后端按 callee-saved 规则保存/恢复；
该重叠不许可破坏 SP、返回地址寄存器或未列入合法集合的保留状态，输出写回前的恢复义务以 §7.5 为准。

### 14.3 布局与地址

- 静态存储按依赖 DAG 的逆向拓扑序、模块内声明源序排列；每个静态元素按 W 位地址宽度对齐（32 位档案 4 字节，64 位档案 8 字节）；同一档案、模式、checked 状态、`X`、优化级别与选中 Token 流下布局确定。`#program` 顶层 `var` 与 `static var` 同属静态区，按同一规则排列；其地址在程序生命期内有效。
- 结构体布局、padding 与溢出规则以 §3.7 为准。
- 地址翻译是宿主到目标的映射，属实现定义且不可观察；实现可选择恒等映射或维护偏置。翻译不得改变 `bitcast` 观察到的目标地址值（W 位）。
- 诊断构建（checked build）可选；启用时至少覆盖 §3.12 中会产生 UB 的访问：
  - 悬垂指针解引用、指针算术或 `memmove`；
  - 越界访问或指针算术；
  - 对 one-past 的 `load`/`store`/`memmove`；
  - 类型不匹配的 `load`/`store`/`memmove`/`ptradd`/`ptrsub`；
  - 经指针或 `memmove` 读取未初始化存储。
- 对宿主对象，还覆盖地址尚未复用的已释放对象访问。`ptrdiff` 不进行类型匹配检查。
- 函数返回造成的悬垂可用栈水位检查；宿主对象释放造成的悬垂可用对象表、地址 occupant 或代际检查。
- §6.7 的空指针、只读参数对象、区外地址、代码区与设备拒绝等定义好的 trap 在所有构建中必须执行。
- 当访问使用落在 `[stack_base, 当前帧基址)` 的悬垂栈地址，或对象表/类型/影子状态命中 checked 失败条件时报告 `TC_RE_ADDR_UNAVAILABLE`。
- 对悬垂指针的 `copy`/返回/比较/`ptrdiff`/`bitcast ptr↔ptr` 不得触发。诊断构建不得放宽本文规范，也不得改变合法程序集合与已定义语义。
- 静态分析与外部工具不属于语言承诺；其结果不得改变语言定义的合法程序集合与已定义语义。

### 14.4 验证要求

编译器必须通过以下验证：

1. 静态一致性：同一源程序、同一已绑定根集合、同一档案、同一执行模式、同一 checked 状态与同一调用方条件集合 `X` 下，重复编译与优化前后产生相同的诊断码与首个诊断。VM 与 AOT 不要求跨模式相同，因为 `TC_VM`/`TC_AOT` 可选择不同源码；跨模式比较只用于各自独立 Oracle 或显式禁用模式条件的场景。asm 的能力例外仍为：selector 合法时 VM 报告 `TC_CE_ASM_VM`，AOT 按 §7 继续；selector 未知或不匹配时两种模式都先报告 `TC_CE_ASM_TARGET`。
2. 模块顺序：`module_order`、IMPORT 报告顺序、SEM 首诊顺序在重复运行、不同哈希种子与不同线程数下一致。
3. CFG/DI：`br_if` 常量条件不裁剪边；不可达代码不报告错误；DI 最大固定点与路径语义一致；函数末尾检查只使用可达路径。
4. 类型与转换：类别矩阵先于位宽检查；指针不参与 `cast`；`bitcast` 禁止项报告 `TC_CE_TYPE_MISMATCH`；`trunc` 只窄化；位宽按档案 W 计算。
5. 安全：safe 代码在 unsafe 块外不含 unsafe 指令/调用；`@safe` 函数不含任何 `unsafe` 块（含空块）；`@safe` 违规报告 `TC_CE_SAFE_VIOLATION`；承诺违反不在静态阶段报错。
6. 浮点：CT 始终使用 §3.10 的 strict 规则；默认及 `.ieee` 运行时运算与 CT 使用同一精度/舍入/异常优先级，且不使用宿主扩展精度、FMA、FTZ/DAZ；`@fast_math` 仅按 §11.3 放宽非 `.ieee` 浮点计算指令；异常顺序在适用模式下固定。
7. I/O：输入 Token 完整匹配；输入消耗/读取位置与失败消耗规则符合 §12.1–§12.3；输出字节确定；不受 locale 影响。
8. 平台：在同一档案、优化级别与选中 Token 流下，VM 与 AOT 生成相同静态偏移；选中 Token 流不同时不比较跨模式静态结果。32/64 分档案差分，不比较跨档案、模式、checked 状态或 `X` 的静态结果；差分测试按地址字节差对拍，不比对绝对地址；checked build 的 trap 用例与静态诊断分开统计。
9. 内联汇编：safe/CT/VM/目标不匹配、directive、非托管标签、点号符号候选、保留符号和输出重叠按 §7
   拒绝；适用 AOT profile 的 operand、`imm`、clobber、标签、ABI、栈对齐、浮点状态自恢复、外部符号
   允许集合、链接前对象符号审计、汇编器失败关闭、raw line 行表与确定性通过；非 asm 程序零回归。
10. 模块路径：source root 顺序、32 根共享预算、规范包路径、共享前缀、最长导入前缀、单组件 import
      搜索规则、`std.*` 保留根、symlink/硬链接身份、同一模块实例多包路径拒绝、循环/重复、缺失与非库目标
      在 VM/AOT 与其它调用入口使用同一已绑定根输入时遵循同一解析规则，并在各自条件环境下产生一致的选择结果；root 绑定后，模块解析不得依赖 cwd 或裸路径。
11. 枚举：空枚举、重复枚举器/值、底层类型、显式值范围、可见性、const/CT、函数/结构体/指针、比较、
    `cast`、`switch`、W32/W64 与四 AOT profile 覆盖；冻结 IR 降低不得改变 SEM 诊断和 CT 结果。
12. 条件编译：条件环境封闭性、directive 词法边界、嵌套/表达式深度、分支选择、未选中分支诊断抑制、
    条件导入、模块发现与 AOT/`tc --test` 预扫描一致性、原始行列保持、`TC_STATIC`/`TC_VM`、W32/W64 与四 AOT profile
    各自模式内差分通过；相同源文件、根集合、档案、模式、checked 状态和调用方条件集合重复编译必须得到相同 Token 流与首诊。

---

## 15. 形式化语法（EBNF）

### 15.1 约定

- `source_file` 是 §15.3 的开始符号；一个源文件对应一个 `module`。
- 空行、纯注释行、续行由词法层处理；语法层的 `NL` 只表示语句/声明结束。
- Token 形态以 §15.2/§15.5 为准；§2 只规定字符集、记号化顺序、语义、阶段与诊断，不重复定义 Token 产生式。
- `MNEMONIC` 是按最长匹配识别的指令助记符，至多带一个 `.wrap`/`.ieee`/`.volatile`/`.nsw`/`.nuw` 后缀；未知 opcode/后缀或重复/组合后缀 → `TC_CE_SYNTAX`。
- 字长 W 不改变 EBNF；W 相关限制在 SEM/平台档案中处理。
- `op_arg` 的类别（type/value/label/function/struct/named_arg）由 opcode 表决定；EBNF 只描述 Token 形状。
- 模式专用误用形态以 §4.2/§13.3 为准；parser 报告 `TC_CE_PROGRAM_MODE_MISUSE`（SYN），不扩大合法 EBNF。
- `const` 缺 `=` 或初始化器 → `TC_CE_SYNTAX`（SYN）；`static var` 缺 `=` 或初始化器 → `TC_CE_VAR_MISSING_INIT`。
- `op_form` 是通用形态；opcode 表决定字段是 type/value/label/function/struct。字段不匹配 → `TC_CE_OPERAND_COUNT`/`TC_CE_TYPE_MISMATCH`。
- `asm_form` 是 §7 的多行 raw block 例外，不属于 `op_form`；具有单一隐式输出的 asm 可用于
  `var_decl`。EBNF 允许 `const_expr` 中出现 `asm_form`，以便 SEM 报告 `TC_CE_CONST_FORM`。
- asm 的 EBNF 使用 `IDENT` 承载 selector 与 operand 类别，并接受 clause 序列和空参数列表；
  目标封闭集、类别封闭集、clause 顺序、数量、唯一性和输出重叠由 SEM 检查，以产生
  `TC_CE_ASM_TARGET`/`TC_CE_ASM_OPERAND` 等专用诊断。asm 的上下文关键字只在固定位置具有
  特殊含义。
- `enum_def` 的底层类型在语法层接受完整 `type` 形状；SEM 检查其是否属于八种固定宽度整数，
  否则报告 `TC_CE_ENUM_UNDERLYING_TYPE`。
- raw body 在 EBNF 中保持 opaque；`%N`/`%%`、`@@IDENT`、点号符号候选、保留前缀、数值标签引用、
  directive、语句分隔符和块注释的 Token 边界与诊断优先级由 §7.2/§7.4 定义，EBNF 不重复展开。
- 通用 `annotation` 的空参数列表按语法接受，由 SEM 按具体注解参数规则报告 `TC_CE_ANNOTATION`；非空参数的 Token 形状不符仍为 `TC_CE_SYNTAX`。`@padding` 的 `field_padding` 仍要求 `INT`。
- 条件 directive 在 §2.8 的选择阶段处理；§15.3/§15.4 描述的是选择后的 Token 流。条件组的形式与 `cond_expr` 见 §15.6。

### 15.2 词法（Token 形态）

```ebnf
NL        = "\n" | "\r\n" | "\r" ;
IDENT     = letter , { letter | digit | "_" }
          | "_" , ( letter | digit | "_" ) , { letter | digit | "_" } ;
DISCARD   = "_" ;
INT       = ( [ "-" ] , ( dec | hex | bin | oct ) ) | ( ( dec | hex | bin | oct ) , ( "u" | "U" ) ) ;  /* 负号不与 u/U 组合 */
FLOAT     = [ "-" ] , ( digit , { digit } , "." , digit , { digit } , [ exp ]
                      | digit , { digit } , exp ) , [ "f" | "F" ] ;
INF_LIT   = [ "-" ] , "inf" ;
ANNOTATION = "@" , annotation_name ;
annotation_name = IDENT | "unsafe" | "readonly" ;  /* @safe/@fast/... 是 IDENT；@unsafe/@readonly 用关键字 */
exp       = ( "e" | "E" ) , [ "+" | "-" ] , digit , { digit } ;
dec       = non_zero , { [ "_" ] , digit } | "0" ;
hex       = ( "0x" | "0X" ) , hex_digit , { [ "_" ] , hex_digit } ;
bin       = ( "0b" | "0B" ) , ( "0" | "1" ) , { [ "_" ] , ( "0" | "1" ) } ;
oct       = ( "0o" | "0O" ) , ( "0"…"7" ) , { [ "_" ] , ( "0"…"7" ) } ;
letter    = "A"…"Z" | "a"…"z" ;
digit     = "0"…"9" ;
non_zero  = "1"…"9" ;
hex_digit = digit | "A"…"F" | "a"…"f" ;
```

### 15.3 程序/声明

```ebnf
source_file    = module , EOF ;
module         = program_module | library_module ;
program_module = "#program" , NL , import_region , program_type_region , program_body ;
library_module = "#lib" , NL , import_region , library_type_region ,
                 library_value_region , function_region ;

import_region  = { import_decl } ;
import_decl    = "import" , IDENT , { "." , IDENT } , NL ;

program_type_region = { struct_def | enum_def } ;
library_type_region = { visibility , ( struct_def | enum_def ) } ;
program_body   = { statement } ;
library_value_region = { visibility , ( const_decl | static_var_decl ) } ;
function_region = { func_def } ;

struct_def     = "struct" , IDENT , "then" , NL , { field_def } , "end" , NL ;
field_def      = ( "readonly" | "var" ) , IDENT , ":" , type ,
                 [ field_padding ] , NL ;
field_padding  = ANNOTATION , "(" , INT , ")" ;  /* SEM 要求名称为 @padding；其它名称报 TC_CE_ANNOTATION */
enum_def       = "enum" , IDENT , ":" , type , "then" , NL ,
                 { enum_value } , "end" , NL ;
enum_value     = IDENT , [ "=" , const_expr ] , NL ;
const_decl     = "const" , IDENT , ":" , type , "=" , const_expr , NL ;
static_var_decl= "static" , "var" , IDENT , ":" , type , "=" , const_expr , NL ;

func_def       = visibility , { annotation } , "func" , IDENT ,
                 "(" , [ param_list ] , ")" , ret_type , "then" , NL ,
                 { statement } , "end" , NL ;
param_list     = param , { "," , param } ;
param          = { annotation } , IDENT , ":" , type ;
ret_type       = type ;
visibility     = "public" | "private" ;
annotation     = ANNOTATION , [ "(" , annotation_args , ")" ] ;
annotation_args = [ annotation_arg , { "," , annotation_arg } ] ;
annotation_arg = INT | const_path ;
const_path     = qualified_name | "Self" , "." , IDENT ;
qualified_name = IDENT , { "." , IDENT } ;
```

### 15.4 语句/指令

```ebnf
statement      = instruction | asm_stmt | var_decl | const_decl | label_def
               | unsafe_block ;

var_decl       = "var" , IDENT , ":" , type , "=" , ( op_form | asm_form ) , NL ;
instruction    = lhs , "=" , op_form , NL ;
asm_stmt       = lhs , "=" , asm_form , NL ;
asm_form       = "asm" , "." , asm_target , { asm_effect } , { asm_clause } ,
                 "then" , NL , { raw_asm_line } , "end" ;
asm_target     = IDENT ;  /* SEM 封闭集：aarch64/arm32/riscv32 */
asm_effect     = ".volatile" | ".memory" ;
asm_clause     = output_clause | inout_clause | input_clause | clobber_clause ;
output_clause  = "out" , "(" , output_list , ")" ;
inout_clause   = "inout" , "(" , output_list , ")" ;
output_list    = [ output_spec , { "," , output_spec } ] ;
output_spec    = ( assignable | DISCARD ) , ":" , operand_class ;  /* SEM 类别仅 reg，目标不可为 _ */
input_clause   = "in" , "(" , input_list , ")" ;
input_list     = [ input_spec , { "," , input_spec } ] ;
input_spec     = value , ":" , operand_class ;  /* SEM 封闭集：reg/imm */
operand_class  = IDENT ;
clobber_clause = "clobber" , "(" , clobber_list , ")" ;
clobber_list   = [ IDENT , { "," , IDENT } ] ;
raw_asm_line   = raw_asm_content , NL ;
raw_asm_content = { ascii_printable | TAB } ;  /* 不含作为定界符的独立 end 行 */
lhs            = assignable | DISCARD ;
assignable     = IDENT , { "." , IDENT }
               | "Self" , "." , IDENT , { "." , IDENT } ;
op_form        = opcode , [ op_arg , { "," , op_arg } ] ;
op_arg         = type | value | label | function_name | struct_name | named_arg ;
named_arg      = IDENT , ":" , value ;
value          = IDENT , { "." , IDENT }
               | "Self" , "." , IDENT , { "." , IDENT }
               | literal | "nullptr" ;
label          = IDENT ;
function_name  = "Self" , "." , IDENT | qualified_name ;
struct_name    = qualified_name ;
enum_name      = qualified_name ;
label_def      = "label" , label , ":" , NL ;

unsafe_block   = "unsafe" , "then" , NL , { statement } , "end" , NL ;
const_expr     = value | op_form | asm_form ;  /* asm 由 SEM 报 TC_CE_CONST_FORM */
```

### 15.5 类型

```ebnf
type           = scalar_type | "void" | "ptr" , "<" , type , ">"
               | "fnptr" , "<" , ret_type , [ "," , type , { "," , type } ] , ">"
               | struct_name | enum_name ;
scalar_type    = "int8" | "uint8" | "int16" | "uint16"
               | "int32" | "uint32" | "int64" | "uint64"
               | "isize" | "usize" | "float32" | "float64" | "bool" ;
literal        = INT | FLOAT | "true" | "false" | INF_LIT | "nan" ;
opcode         = MNEMONIC ;  /* MNEMONIC 已含合法后缀；未知或未定义组合按 §6.15.1 */
```

### 15.6 条件编译

```ebnf
conditional_group = "#if" , cond_expr , "then" , NL ,
                    { "#else-if" , cond_expr , "then" , NL } ,
                    [ "#else" , NL ] , "#end" , NL ;

cond_expr        = cond_or ;
cond_or          = cond_and , { "or" , cond_and } ;
cond_and         = cond_unary , { "and" , cond_unary } ;
cond_unary       = "not" , cond_unary | cond_atom ;
cond_atom        = "true" | "false" | IDENT
                 | "defined" , "(" , IDENT , ")" | "(" , cond_expr , ")" ;
```

`conditional_group` 的分支体不是普通表达式或单个项，而是由周围文法决定的完整模块项序列或完整语句序列；选择后这些序列按 §15.3/§15.4 解析。directive 行首缩进、行尾注释、raw asm 例外、深度上限和诊断由 §2.8 规定。

---

*— 文档结束 —*
