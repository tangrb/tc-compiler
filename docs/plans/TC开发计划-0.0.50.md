# TC 0.0.50 开发测试计划

本文按三层组织：§1–§5 规定开发范围、质量目标、测试体系与阶段计划；§6–§10 规定专项测试、
G14 门禁、追溯、环境与交付；附录 A 只列 fixture 目录与期望。raw asm、IR、后端、行表与
私有 intrinsics 的详细设计见 [TC 内联汇编与运行时 Intrinsics 设计 0.0.50](../designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md)。
本文不改变公开 C ABI、平台区映射或既有源程序的语义。

## 0. 文档定位

- 基线分支：`tc-0.0.50`。
- 文档状态：已冻结；FD–M4 的范围、能力矩阵、诊断、测试入口与 G14 门槛已经 FD 一致性验证。
- 交付基线：0.0.49 工具链与后端执行效率，G0–G13 已通过。
- 工具链版本目标：`0.0.50`；语言版本目标：`0.0.50`；契约版本目标：`2`。
- 验收门禁：G14。
- 本文是开发测试计划，不是详细设计；实现契约以内联汇编与 intrinsics 设计文档为准，语言
  语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为唯一权威。

### 0.1 规范分层

本文遵循设计文档 §0.1 的 `CONTRACT`/`GUIDANCE`/`EVIDENCE` 分层：

- 出口准则、G14、版本/opcode/诊断、能力矩阵、IR/ABI/退出码是 `CONTRACT`；
- 测试入口、workload、fixture、原始日志和报告是 `EVIDENCE`；
- 模块名、寄存器分配算法、发射序列和工具方案是 `GUIDANCE`，不单独构成失败；
- 0.0.50 不保留 `OPEN` 验收项；M0a 只验证已冻结决策，不改变范围、阈值或报告契约。

## 1. 范围、依据与原则

### 1.1 范围

| 范围 | 内容 |
| --- | --- |
| 规范与版本 | 语言 0.0.50、契约 2、52 源码 opcode、53 IR opcode、87 诊断 |
| 前端 | raw asm 多行块、上下文关键字、目标/安全/CT/VM、directive/标签/符号边界、operand/clobber/effect |
| IR | `TC_ASM`、`TC_INTRINSIC`、aux C 布局/arena 所有权、无结果/单结果/void/terminator、输出对象/`imm` 规范化、打印、冻结与多行 linemap |
| 后端 | AArch64/ARM32/RISC-V32 operand 分配、clobber 保存恢复、ABI/栈对齐、浮点状态、标签、汇编器校验 |
| 调试 | 每 raw line 的 `.loc`、DWARF、linemap、GDB 断点/单步 |
| intrinsics | 私有 registry、I/O 与平台语义迁移、VM/AOT 共用、heap ID 保留 |
| 验证 | 四 profile 执行、差分、checked、ABI、确定性、依赖闭包、对抗与发布审计 |
| 交付 | 0.0.50 版本、G14 记录、文档/测试计数/CHANGELOG 同步 |

不覆盖：公开 FFI/C ABI、动态内存标准库、GC、协程/线程、RTOS、向量/浮点 asm operand、
内存约束、完整 GNU/LLVM asm 兼容集、VM asm 解释器、优化器、C 互操作。

### 1.2 依据

| 依据 | 用途 |
| --- | --- |
| [TC 开发目标规划 0.0.51–0.0.61](TC开发目标规划-0.0.51-0.0.61.md) | 后续版本排期；0.0.50 已交付目标与验收以本计划为准 |
| [TC 内联汇编与运行时 Intrinsics 设计 0.0.50](../designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md) | 语法、诊断、IR、后端、行表、intrinsics 与错误模型 |
| [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) | 0.0.50 语言语义、52 源码 opcode、87 诊断、trap、ABI 与平台要求 |
| [TC 原生编译器设计说明书-0.0.46](../designs/TC原生编译器设计说明书-0.0.46.md) | IR、运行时、后端与验证架构 |
| [TC 运行时模块化设计-0.0.48](../designs/TC运行时模块化设计-0.0.48.md) | 模块、helper、section、GC、帧表与 arena 基线 |
| [TC 后端执行效率设计-0.0.49](../designs/TC后端执行效率设计-0.0.49.md) | 后端能力、帧/调用、浮点与报告基线 |
| [TC 开发调试工具链-0.0.47](../designs/TC开发调试工具链-0.0.47.md) | CLI、输出安全、调试、确定性与退出码基线 |

禁止以历史实现、旧测试或当前编译器输出反推验收期望；除差分对拍外，期望必须来自标准、
设计契约或独立 Oracle。汇编器输出是验证对象，不是 asm 合法性的唯一 oracle。

### 1.3 阶段化原则

1. **计划与设计分离**：本计划规定做什么、怎样算完成；详细设计规定怎样实现。
2. **先可执行、后冻结**：冻结前 FD 必须使用真实 fixture 源码/descriptor、sidecar 与可执行 harness
   证明清单可加载、期望可判定、负向样本失败关闭；文档冻结后 M0a 复跑 FD 并确认正式工具链可行性。
   FD/M0a 不修改产品行为，产品能力由 M1–M4 实现和验证。
3. **逐阶段保存证据**：M0b 保存 B0，M1–M3 保存阶段报告，M4 保存 Bf；未通过不得进入
   下一阶段。
4. **四 profile 同门禁**：AArch64 Linux user、AArch64 baremetal、ARM32、RISC-V32 均须通过
   其适用条目；VM 的 asm 拒绝是必测能力，不以 SKIP 混入。
5. **语义优先**：任何既有语义、ABI、checked、调试、确定性或依赖闭包回归都优先于新能力。
6. **失败关闭**：SKIP、未实现、工具缺失、汇编器失败、IR 契约错误或部分产物均不得计入 PASS。
7. **零 pass 不变**：asm 是 opaque IR 边界，intrinsics 是私有分发，不引入 IR pass 或改变
   O0/O2 的已定义行为。

### 1.4 术语

| 术语 | 含义 |
| --- | --- |
| raw asm | `then … end` 内的目标指令文本；TC 不做指令级解析，但执行冻结的 directive、标签、placeholder 与符号策略词法扫描 |
| managed label | `@@IDENT` 形式的块内托管标签，由后端唯一化 |
| operand pool | 当前目标允许分配给 asm operand 的确定寄存器集合 |
| clobber | raw asm 声明会破坏的寄存器或条件标志 |
| memory effect | `.memory` 后缀声明的未知内存读写屏障 |
| intrinsic | 编译器与运行时之间的私有 IR 操作，无源码级公开语法 |
| B0 | 任何 0.0.50 产品行为改动前的四 profile 基线 |
| Bf | M4 最终报告，用于 G14 回归与依赖判定 |
| raw line | raw asm 主体中的单个 LF 终止源码行 |

### 1.5 冻结决策与验证阶段

下列决策自本文冻结起作为 `CONTRACT`。冻结前 FD 可执行门禁确认文档、追溯、套件名、真实 fixture
harness 和独立工具链探针可行；冻结后 M0a 复跑门禁并确认正式工具链可行性。产品行为分别由 M1–M4 实现和验证。
验证失败必须停止并修订设计、重新冻结，不得自动降级、跳过 profile 或放宽阈值。

| ID | 冻结决策 | 验证阶段与失败动作 |
| --- | --- | --- |
| FD-01 | 四个 AOT profile 全部支持 asm；VM 以 `TC_CE_ASM_VM` 拒绝 | FD/M0a 用 clang/llvm-ar/lld/QEMU 探针验证三 ISA 与四 profile 工具链可用；VM 拒绝由 M1 验证；失败则停止并修订范围 |
| FD-02 | 语言 0.0.50、契约 2、52 源码 opcode、53 IR opcode、87 诊断 | FD 生成版本/opcode/诊断表并与标准 0.0.50 对照，M0a 复跑；失败不得冻结或进入 M0b |
| FD-03 | 使用 `then … end`、`.volatile`/`.memory`、`reg`/`imm`、`out`/`inout`/`in`/`clobber`；支持单一 LHS/`var` 隐式输出；只允许 `@@IDENT` 托管标签并允许同一语句前缀多个定义；raw body 按标准 §7.2/§7.4 封闭 placeholder、托管标签、保留前缀候选起点和数值引用 Token 边界；禁止 directive、非托管/数值标签（包括数值标签冒号前空格/Tab 变体）、全部点号符号候选引用（含 `.5` 与孤立 `.`）、malformed `@@`、`;` 语句分隔符、块注释和输出重叠；纯输出寄存器入口清零；`imm_value` 使用 64 位二进制补码规范化；空 clause 报 `TC_CE_ASM_OPERAND` | FD 用独立脚本与三 ISA 汇编器探针验证词法边界，覆盖 `.5`/`0.5`、孤立 `.`、注释/字符串、标签、placeholder 和符号赋值；M1 验证前端诊断、DI、operand、输出重叠与容量；失败冻结前修订或 M1 停止 |
| FD-04 | 维持 7 个 asm 专用码；语句前缀 directive 复用 `TC_CE_SYNTAX`，其它标签定义后的点号 directive 按点号符号候选报告 `TC_CE_ASM_SYMBOL`；输出重叠与容量复用 `TC_CE_ASM_OPERAND`，非托管/数值/malformed `@@` 标签复用 `TC_CE_ASM_LABEL`，点号符号候选、保留符号与语句前缀符号赋值使用 `TC_CE_ASM_SYMBOL`；同一位置优先级为 `ASM_LABEL` → `ASM_SYMBOL` → `ASM_OPERAND`；容量定位 `asm` 助记符；模块级 const/static 初始化器跳过安全检查直接报 `TC_CE_CONST_FORM`；其它符号定义由对象审计返回 70 | FD 核对诊断表与位置样本；M1 验证首诊、阶段、行列与退出码，包括 `tc_foo:` 同位置双码、`.Lfoo` 引用、容量位置、malformed `@@`、模块级 CT 组合，以及 `$foo: .incbin`/`foo: .incbin` 等 directive 与点号符号归类样本；失败不得发布诊断接口 |
| FD-05 | operand/clobber 矩阵、`cc` 目标条件标志集合与未声明保留义务、AAPCS64/AAPCS32（ARM ABI 2024Q3）/RISC-V ELF psABI v1.0、栈对齐、frame/static base 与浮点状态按标准 §14.2.4 与设计 §8.2–§8.4；返回地址寄存器 `lr`/`ra` 与返回值寄存器 clobber 矩阵区分；内部目标调用期间 output/inout operand 由 raw asm 自行保存/恢复；FP/SIMD 数据寄存器在入口/出口保持原值，临时使用必须自行恢复；浮点控制/状态寄存器同样允许临时使用但必须自行恢复；输出写回前恢复基址与地址计算状态 | FD/M0a 用独立汇编与 C 探针验证 ABI、寄存器矩阵和栈对齐可行；M3 验证产品保存恢复、live value、浮点状态与写回顺序；失败停止并修订矩阵 |
| FD-06 | 一条 `TC_ASM` 对应多个 raw line span；`.loc` 与 DWARF 行覆盖产生目标地址的指令行/标签行，空行与纯注释行只保留 span | FD 核对多行 span 与行表协议；M2 验证 linemap，M3 用 gdb/llvm-dwarfdump 验证可执行行、标签行、空行和纯注释行；失败停止并修订设计 |
| FD-07 | intrinsics 为私有 IR-only；registry 只使用 TC 核心类型，`file` 为 `ptr<uint8>`，地址/大小/对齐为 `usize`，`noreturn` 只是 terminator 属性；helper 调用方式不是契约 ABI；I/O 失败、OOM 与内部错误分类映射；位模式零扩展；I/O/platform 活跃，heap ID 保留且禁止发射 | FD 核对 registry ID、类型、效果与参数域；M2 验证 IR 形状和类型解析，M4 验证状态映射、符号可见性与 VM/AOT 分发；失败不得暴露私有接口或冻结 helper ABI |
| FD-08 | raw asm 仅允许引用 `asm_external_symbols` 名称数组；四个正式 profile 默认空集，测试Descriptor 通过私有测试接口扩展；名称匹配 `[A-Za-z_][A-Za-z0-9_.$]*`，不得以 `.` 或 `$` 开头，完整名称从首字符应用标准 §7.4 的保留前缀规则，section symbol 与 mapping symbol 名称不得进入 `A`，0.0.50 不提供 weak 标记；禁止任何非托管符号定义、点号符号候选引用和保留命名空间引用；对象审计按 raw/编译器/汇编器来源区分实体，强制 `RawSectionRefs = ∅` 并覆盖 `STT_SECTION`、LOCAL mapping symbol 与同名 GLOBAL UND，且不承担 directive 检测 | FD 验证 descriptor schema（含重复名称、`$d` 拒绝）与独立对象探针；M1 验证源码 `.weak`/`.comm` 诊断，M3 验证产品对象审计、GC/链接根和来源分类；失败必须修订链接契约 |

M0a 出口后修改上述任一项必须重新评审语言标准、设计与计划并重新冻结。不得通过替换基线、降低覆盖、
增加例外或把必做项改为 SKIP 维持通过。

## 2. 质量目标与验收维度

### 2.1 正确性与能力目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| Q1 | 既有源程序、51 个原源码 opcode、公开 ABI 与平台映射零回归 | 完整 CTest、S7–S11、发布审计 |
| Q2 | safe、`@safe`、CT 与 VM 路径按冻结规则拒绝 asm | 前端诊断矩阵、conformance |
| Q3 | 四个 AOT profile 的 selector、operand 与 clobber 能力匹配 | profile 矩阵、汇编与执行 |
| Q4 | `%N`、`@@IDENT`、`.volatile`/`.memory` 与 operand 提交正确 | 形态、执行、差分与对抗 |
| Q5 | clobber、live value、栈对齐、保留寄存器与 C/TC ABI 正确 | ABI 预置值、栈预算、平台执行 |
| Q6 | `TC_ASM`/`TC_INTRINSIC` 可打印、可冻结、无目标相关 IR 漂移 | IR 单测、dump、确定性 |
| Q7 | 每个 raw line 有独立 linemap、`.loc`、DWARF 与 GDB 定位 | 调试套件与独立 DWARF 解析 |
| Q8 | asm/ELF/flat/报告重复与跨根构建确定 | `determinism.s12` |
| Q9 | I/O/platform intrinsics 的 VM/AOT 语义一致 | `runtime.intrinsics`、四 profile 差分 |
| Q10 | intrinsics 无公共源码语法、符号或 C ABI；heap ID 不可发射 | 符号审计、负向单测 |
| Q11 | 非 asm 程序依赖闭包、section、GC 根与 BSS 不回归 | `toolchain.runtime_layout`、S11 |
| Q12 | 汇编器、链接器、IR、资源与输出错误失败关闭 | 负向测试、产物身份审计 |

### 2.2 确定性目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| D1 | 相同输入产生相同 asm、ELF、flat 与 IR dump | 重复构建逐字节比较 |
| D2 | operand 分配、clobber 保存与标签后缀稳定 | 汇编形态与规范化比较 |
| D3 | 跨根构建归一化后一致 | 既有确定性基础设施 |
| D4 | release/checked、debug/非 debug 分开报告 | 报告契约与测试标签 |
| D5 | 每个 raw line 的行号、列号与文本偏移稳定 | linemap/DWARF 独立解析 |
| D6 | 外部工具缺失、汇编器失败、符号缺失失败关闭 | 负向测试 |
| D7 | 随机 fuzz 使用固定种子并保留最小化源 | seed、case id、产物摘要 |

### 2.3 不得作为通过依据的项

- 只解析 asm 语法，不验证目标汇编、链接与执行；
- 只运行 AArch64 推断 ARM32/RISC-V32；
- 用 VM 执行 asm，或把 VM 拒绝当成 SKIP；
- 只检查汇编包含某条指令，不检查 operand、clobber、控制流和 ABI；
- 用当前编译器输出回填诊断、寄存器或行表期望；
- 用跳过 profile、放宽约束或修改期望让测试通过；
- 把私有 intrinsic 符号泄露当成交互能力；
- 用墙钟时间、RSS 或单次 benchmark 作为硬门禁。

## 3. 测试体系

### 3.1 测试层级

| 层级 | 对象 | 判定 |
| --- | --- | --- |
| L0 | 版本、opcode、诊断、registry、寄存器/能力表 | 静态断言、表驱动校验 |
| L1 | raw asm 解析、SEM、IR 冻结、打印、linemap | 宿主单元与正负向样本 |
| L2 | 三后端汇编形态、operand/clobber/label、栈对齐 | 独立汇编解析与字符串/结构断言 |
| L3 | 固定 TC fixture 的语义 | stdout、trap、退出状态、TC-EXIT 记录 |
| L4 | 四 profile VM↔AOT 与 intrinsics | 同档案可观察行为一致；asm 仅 AOT |
| L5 | checked、ABI、平台、调试、DWARF、GDB | 既有套件与新增专项 |
| L6 | 确定性、鲁棒性、对抗、发布 | 重复/变异/审计失败关闭 |

### 3.2 套件布局

| 入口 | 覆盖 | 标签 |
| --- | --- | --- |
| `frontend.inline_asm` | 语法、上下文关键字、目标/安全/CT/VM、operand/clobber/label/effect 诊断 | `unit`, `fast` |
| `ir.asm_intrinsics` | payload、打印、冻结、registry、多行 linemap | `unit`, `fast` |
| `backend.inline_asm_shape` | 三后端寄存器、clobber、保存恢复、标签、栈对齐、汇编器拒绝 | `conformance`, `aot`, `slow` |
| `backend.asm_execution` | 四 profile 执行、operand 提交、ABI、checked、外部符号根 | `conformance`, `aot`, `slow` |
| `runtime.intrinsics` | 私有边界、I/O/平台语义、VM/AOT 分发、heap 保留 ID | `unit`, `conformance`, `fast` |
| `conformance.s12_inline_asm` | 固定 fixture、四 profile、差分、trap、退出与产物 | `conformance`, `aot`, `slow` |
| `determinism.s12` | asm/ELF/flat/IR/linemap 重复与跨根确定性 | `determinism`, `conformance`, `aot`, `slow` |
| `adversarial.inline_asm` | 安全/目标/IR/后端/intrinsics/输出负向变异 | `toolchain`, `aot`, `slow` |

`backend.asm_shape` 已由 0.0.49 后端效率套件使用；0.0.50 inline asm 后端形态测试固定使用
`backend.inline_asm_shape`，不得复用或覆盖既有入口。冻结前 FD 可执行门禁必须实现并运行套件名校
校验：计划表与验收命令（含转义正则）中的入口名唯一，且不得与 `tests/CMakeLists.txt` 已注册的
CTest 入口重名，三份索引中的 0.0.50 行与计划表一致；M0a 入口复跑同一校验。该校验不得依赖
人工 grep。

新增入口必须注册到 `tests/CMakeLists.txt` 并更新固定标签、测试计数、CI/ASan/Release 配置。
`fast` 与 `slow` 互斥；不新增 preset 白名单之外的标签。M0b 可注册允许在旧实现上失败的骨架，
M4 前必须全部转为必做项。

### 3.3 fixture 与 case id

- fixture 根目录：`tests/fixtures/inline_asm/`。
- 目录组 case id 从 `TC-ASM-0001` 起编号，与附录 A 一一对应；一个目录可包含多个子用例。
- 子用例 id 使用 `TC-ASM-0001.01` 等形式，由 manifest 显式枚举，不得靠目录遍历推断覆盖。
- 每个子用例记录 profile、selector、构建模式、checked、debug、优化级别、stdin、stdout、
  退出码、trap、诊断码、结构断言、期望来源、契约 ID 和具体测试 ID。
- manifest 使用 schema 2，并显式记录 `fixture_kind`、`source_kind`、`execution_mode` 与
  `expect_target_mismatch`。`fixture_kind=asm-source` 的源码必须为 TC 文件、selector 不得为空，
  AOT profile 必须与 selector 匹配；`execution_mode=vm` 使用 W32/W64 VM 档案。
  `fixture_kind=intrinsic-ir` 的源码必须为私有 IR JSON descriptor、selector 必须为 `null`，
  不得携带 asm 目标元数据。`fixture_kind=asm-ir` 用于源码无法表达的 `TC_ASM` IR 形状或输出路径
  场景，descriptor 必须记录 selector；`fixture_kind=toolchain` 用于独立汇编器/对象审计变体，
  descriptor 必须记录 selector、变异类型与期望退出码。
- `target_mismatch` 子用例必须显式设置 `expect_target_mismatch=true`，列出不匹配的
  profile/selector 对，并期望 `TC_CE_ASM_TARGET`；未知 selector 只允许出现在该路径。
- 一个 case 包含多个互斥期望时，必须拆分为多个子用例和源码/descriptor 变体，不得用单个
  子用例的断言隐式代表多个首诊或退出结果。`TC-ASM-0037`、`0040`、`0042`、`0046`、`0050`
  等复杂 case 至少登记两个子用例。
- `TC-ASM-0027` 与 `TC-ASM-0046` 必须包含非空 `asm_external_symbols` 正向路径；`0046`
  同时保留正式 profile 默认空集拒绝路径。非法 descriptor 名称由 schema 负向测试覆盖，不得
  写入合法 manifest。
- 子用例可选 `asm_external_symbols` 名称数组，默认空集；`name` 匹配
  `[A-Za-z_][A-Za-z0-9_.$]*`，因此不得以 `.` 或 `$` 开头。每个名称作为完整符号，从首字符开始
  应用标准 §7.4 的保留前缀规则：`my_tc_x`、`foo.tc_bar` 不命中，`tc_foo`、`__tc_foo` 必须
  拒绝。section symbol 与 mapping symbol 名称不得进入 `A`；名称不得重复，重复项属于非法
  descriptor。0.0.50 不提供 `weak` 标记或未定义 weak 引用路径。该字段只由测试 harness 通过私有
  测试接口消费，不得改变正式
  profile 或进入公开 CLI/源码 ABI。
- 诊断 fixture 记录首个诊断的码、阶段、文件、行、列与关联位置；不要求所有实现打印相同文本。
- 随机 fuzz 记录固定 seed、生成的 raw body/operand 组合、最小化源码、profile 与产物摘要。
- manifest 字段由本节定义；FD 建立真实 fixture、严格 loader/harness 并冻结具体 `manifest.json`，
  M0a 复跑可执行检查，M0b 消费冻结语料，M4 审计全部子用例。删除或修改 fixture 必须同步 manifest、侧车、traceability 和附录 A。

### 3.4 期望值来源

| 期望类别 | 权威来源 |
| --- | --- |
| 语法、上下文关键字、raw body 边界 | 设计 §5、语言标准 0.0.50 |
| 目标、安全、CT、VM 与诊断 | 设计 §6、标准首诊/位置规则 |
| operand、clobber、标签、效果与提交 | 设计 §5.4–§5.6、§8 |
| IR、打印、冻结与行表 | 设计 §7 |
| I/O、trap、平台出口 | 语言标准、VM、既有 runtime 与独立 Oracle |
| ABI、callee-saved、栈对齐 | AAPCS64/AAPCS32/RISC-V ABI 与 C/TC 互操作 |
| 依赖闭包、section、GC、BSS | 0.0.48/0.0.49 冻结契约与独立 ELF/link map |
| 确定性 | 同环境重复构建、原始 asm/ELF/flat/行表 |

被测编译器、后端报告或汇编器输出不得成为自身唯一 oracle；结构断言必须由独立解析器或
固定期望交叉验证。

### 3.5 结构覆盖清单

- 每个 AOT profile 至少一个 basic asm、operand、clobber、label、debug 与失败关闭 fixture；
- 每个新诊断至少一个正向触发样本和一个相邻非触发样本；
- 每条 `CONTRACT` 分配稳定契约 ID，并映射至少一个测试 ID 或显式豁免；
- 每个负向变异至少被一个结构性质测杀死；
- 8/16/32/64 位 AArch64 operand、≤32 位 ARM32/RISC-V32 operand、立即数与 `inout` 显式登记；
- caller-saved/callee-saved clobber、合法池内 clobber、容量不足、返回值寄存器合法 clobber、返回地址寄存器禁止 clobber、内部目标调用期间 output/inout operand 保存/恢复、保留寄存器与 live value 显式登记；
- 空 raw body、多行、CRLF/CR、`end` 尾随空白/注释/多余 Token、多个托管标签、malformed `@@` 与数值标签拒绝显式登记；数值标签覆盖 `1:`、`1 :`、`1\t:` 及多个数值标签组合；
- `%N`/`%%` 的 `%%%0`、`%01`、`%1foo` 边界，以及 `@@foo.bar`、`@@tc_foo`、`my_tc_x` 等
  托管/保留前缀边界显式登记；全部点号符号候选引用按 `TC_CE_ASM_SYMBOL` 拒绝，覆盖 `.5`、
  `0.5`、孤立 `.` 及注释/字符串中的相同 Token；
- directive（行首、合法托管标签或数值标签定义后，包括数值标签冒号前空格/Tab 变体）、非托管标识符标签、
  `;`/块注释拒绝、点号符号候选、`STT_SECTION`、LOCAL mapping symbol 与同名 GLOBAL UND、保留符号
  引用、语句前缀符号赋值、raw/编译器/汇编器实体分类、literal pool、relaxation relocation、按来源
  区分的链接前对象符号审计、对象审计不承担 directive 检测、正式 profile 默认空集与测试Descriptor
  外部符号允许集合显式登记；
- `foo:`/`foo :`/`foo\t:`、`@@foo :`、`1:`、`1 :`、`1\t:`、`1f`/`1b`、`foo=1`、注释/字符串中的数值引用，以及
  `0x1b` 等相邻非触发 Token 显式登记；
- 输出目标重复/前缀重叠、`out`/`inout` DI、空 body 纯输出清零、`imm` 的 int64/uint64/const 边界、
  负数符号扩展与无符号零扩展规范化显式登记；
- raw asm 非托管符号定义禁止、`@pure`/`@readonly`/`@nounwind`/`@willreturn` 承诺边界、
  FPCR/FPSR/FPSCR/fcsr 自恢复、FP/SIMD 数据寄存器入口/出口保持与临时自恢复、基址 clobber 后
  写回前状态恢复与 checked opaque 语义显式登记；
- 单一 LHS/`var` 隐式输出、`out`/`inout`、空 clause、clause 重复/乱序、缺少 `end` 与普通 Token
  区域拒绝字符串/花括号显式登记；
- `TcInstrAux`/`TcAsmOperand` C 布局、arena 所有权、确定性零初始化、纯输出 `src` 的
  `TC_OP_DISCARD` 规范值、未使用字段规范值、padding 不参与字节比较、冻结只读、`TC_ASM` 无结果与
  `TC_INTRINSIC` 单结果/void、terminator、动态
  `tc_instr_has_result()`、数值 ID、TC 核心类型描述符、
  tag/bits/newline/exit code/file 生命期显式登记；私有 helper 调用方式不得作为 ABI 门禁；
- intrinsics 的 read/write、all-or-nothing、platform exit/trap、heap 保留 ID 与符号可见性
  显式登记；
- 未覆盖项必须列出，不得静默填充。

## 4. 阶段划分总览

| 阶段 | 名称 | 主要开发交付 | 主要测试交付 | 门禁 |
| --- | --- | --- | --- | --- |
| FD | 冻结前可执行门禁 | 文档一致性、套件名/验收命令、87 码追溯、真实 fixture/descriptor/sidecar、可执行 harness | 文件加载、期望判定、负向变异、三 ISA 独立探针 | 冻结确认 |
| M0a | 冻结后复核与工具链可行性 | FD 复跑、正式工具链探针、B0 与观察协议 | 四 profile 外部探针、契约矩阵、证据身份 | M0a 退出 |
| M0b | 实施基线与接口骨架 | 前端/IR/后端接口、registry、B0 | 单元骨架、产品 CTest 骨架 | M0b 退出 |
| M1 | 前端 | raw asm LEX/SYN/SEM 与诊断 | 语法、首诊、位置、安全/CT/VM 矩阵 | M1 退出 |
| M2 | IR 与行表 | `TC_ASM`/`TC_INTRINSIC`、打印、冻结、linemap | IR 单测、dump、多行 span、确定性 | M2 退出 |
| M3 | 后端 | 三后端 operand/clobber/label/栈对齐/汇编器校验 | 汇编形态、执行、ABI、调试、失败关闭 | M3 退出 |
| M4 | intrinsics、集成与对抗 | I/O/platform 迁移、四 profile 回归、G14 | 完整 CTest、确定性、对抗、发布审计 | G14 |

FD/M0a/M0b 是路线图 M0 的可执行门禁、冻结后复核与实施基线拆分。阶段是依赖顺序，不是日历顺序；
前一阶段未通过不得进入下一阶段。

## 5. 各阶段开发与测试

### 冻结前可执行门禁（FD）

**进入条件**：三份文档完成评审，候选文本一致，§1.5 的冻结决策可执行；50 个 fixture case 已具备
真实源码/descriptor 与 sidecar，harness 可读取并判定期望。

**开发交付**：

- 实现并运行 §3.2 的 CTest 套件名校校验：计划表、验收命令（含转义正则）、`tests/CMakeLists.txt`
  和三份索引一致，不得依赖人工 grep；
- 实现并运行 0.0.50 追溯检查模式，解析标准 §13.3/§13.5.1，校验 72 CE + 15 RE、52/53 opcode
  与 50 个 fixture ID；
- 建立真实 fixture 语料：asm 源码、私有 IR descriptor、sidecar 和多子用例变体；manifest 必须从
  实际文件生成，不得只保存计划元数据；
- 实现严格 fixture loader/harness，校验文件存在、source kind、selector/profile、执行模式、期望诊断、
  退出码、外部符号 allowlist 与契约映射；缺失、损坏或不可判定的 fixture 必须失败关闭；
- 注册 `toolchain.inline_asm_fd` 与 `adversarial.inline_asm_gate`，覆盖契约错配、null selector、
  profile 不匹配、intrinsic 源码误用、VM 模式缺失、正向 allowlist 缺失和文件损坏等负向变异；
- 用三 ISA clang 集成汇编器与独立对象探针验证词法和符号规则可行性，覆盖 `.5`、`0.5`、孤立 `.`、
  注释/字符串、数值标签、点号符号候选和 `$d` 分类；这些探针不验证产品实现；
- 核对四 profile B0 采集协议与测量/观察协议。

**测试活动**：

- 运行套件名、追溯、真实 fixture 加载、期望判定、manifest 生成一致性和文档一致性检查；
- 运行三 ISA 最小 asm 与负向探针，确认冻结的封闭子集可被目标工具链表达；
- 核对非法 descriptor（含 `$d`、重复名称）由 schema 拒绝；私有对象变异仅用于独立审计原型。

**出口准则**：FD 全部通过；三份文档、真实 fixture 语料、manifest 和契约矩阵可重新冻结。FD 不修改
产品源码、目标运行时或 lowering。

### M0a：冻结后复核与工具链可行性

**进入条件**：FD 通过，三份文档已重新冻结，§1.5 的冻结决策已生效。

**开发交付**：

- 复跑 FD 可执行门禁，确认真实 fixture、harness 与冻结后文档无漂移；
- 核对 [语言标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md)、设计 §3、§5–§7 与计划一致，
  并核对 52/53 opcode、87 诊断、registry 和 fixture manifest；
- 用正式工具链运行三 ISA/四 profile 外部探针，验证 operand、立即数、clobber、托管标签、ABI/栈对齐
  和对象符号分类规则的工具链可行性；
- 确认 B0 采集协议、非 asm 程序探针产物及 asm/ELF/flat、依赖闭包与 BSS 比对方法；正式 B0 由 M0b
  采集；
- 固化 M0a 报告的 commit、worktree/diff 身份、工具版本、协议摘要与产物摘要，并由 CI/Release
  artifact 保留；未固化证据不得作为准入结论。

**测试活动**：

- 运行三 ISA 最小 asm、未解析符号、非法指令和对象审计原型探针；
- 核对首诊、阶段、行列位置与退出码样本；产品实现验证分别由 M1–M4 执行。

**出口准则**：FD 可执行门禁复跑通过，§1.5 决策的外部工具链可行性确认；标准/设计/计划一致，
真实 fixture/manifest 和测量/观察协议冻结，M0a 证据身份完整。M0a 不验证尚未实现的产品行为，不修改
产品源码、目标运行时或 lowering。

### M0b：实施基线与接口骨架

**进入条件**：M0a 通过，三份文档已冻结。

**开发交付**：

- 建立 `TcParseAsm`、`TcInstrAux`、`TcAsmOperand`、`TcIntrinsicId` 和 linemap 扩展接口；
- 落地诊断表、opcode 表与 registry，消费 FD 已冻结的真实 fixture/manifest；
- 采集四 profile B0，记录既有 asm/ELF/flat、section、依赖与 BSS；
- 使用 §3.2 的唯一入口名注册允许在旧实现上失败的 CTest 骨架，不得与既有 CTest 重名；
- 不改变既有 parser、SEM、IR 或 lowering 的产品行为。

**测试活动**：

- 验证冻结 fixture 可被产品测试骨架加载，并确认旧实现按预期失败；
- 验证 B0 重复构建逐字节一致；
- 验证版本、opcode、诊断和 registry 表驱动单测；
- 验证新接口在旧实现上按预期失败，而非误报 PASS。

**出口准则**：B0 可复现；接口、诊断、registry 和产品测试骨架落地。M0b 不引入新的产品接受集或
生成指令。

### M1：前端

**进入条件**：M0b 通过。

**开发交付**：实现 raw asm 头部/body 扫描、上下文关键字、目标/安全/CT/VM 检查、语句前缀
directive/`;`/块注释/非托管标签/数值标签/符号策略边界、operand/clobber/label/effect SEM 和 7 个
asm 专用诊断；保留每个 raw line 的 span。

**测试活动**：

- 执行 §6.1 的语法、空 clause、clause 重复/顺序、CRLF/CR、`end` 恢复、行首/托管或数值标签后
  directive、语句分隔符、块注释、标签/符号词法边界与上下文关键字兼容样本；
- 执行 §6.2 的首诊、位置、安全、CT、VM、目标、operand、输出重叠、`imm`、clobber、label 与
  effect 矩阵；
- 验证不可达 asm 仍做静态检查，raw label 不进入 TC 标签命名空间；
- 普通构建与 ASan/UBSan 的 `frontend.inline_asm`。

**出口准则**：所有前端正负向样本通过；首个诊断码、阶段、文件、行列与关联位置稳定；既有
源程序接受集不变。

### M2：IR 与行表

**进入条件**：M1 通过。

**开发交付**：实现 `TC_ASM`/`TC_INTRINSIC`、完整 aux/operand C 布局与 arena 所有权、确定性
零初始化与未使用字段规范值、`TC_ASM` 无结果模型、IR 冻结/校验、文本打印、registry 的 TC 类型
描述符解析、动态结果/terminator 校验和多 raw line linemap；不冻结 helper ABI，不改变后端生成
代码。

**测试活动**：

- 执行 §6.2 的 payload、operand 顺序、输出对象 ID、`imm` 规范化、clobber、label、line span 与
  registry 单测；
- 验证 `--dump-ir`、`--dump-linemap`、IR 统计和观察输出的确定性；
- 验证未知 intrinsic、空 aux、越界 span、重复标签、TC 类型描述符解析失败和签名漂移退出 71；
- 验证非 asm IR 打印与冻结布局兼容既有 golden。

**出口准则**：IR 契约全部通过；asm/intrinsic 可打印、可定位、可冻结；既有 IR 与观察输出
零回归。

### M3：后端

**进入条件**：M2 通过。

**开发交付**：实现三后端 operand 分配、纯输出寄存器清零、clobber 保存恢复、live value 溢出、
ABI/栈对齐、浮点状态自恢复契约、托管标签、编译器本地标签 `.Ltc_` 化、外部符号重定位与允许集合、
raw/编译器/汇编器实体分类、按来源区分的链接前对象符号审计、`.loc`/DWARF 和汇编器失败关闭。

**测试活动**：

- 执行 §6.4 的四 profile 汇编、链接与执行矩阵；
- 检查 operand 宽度、`imm` 边界、`out`/`inout` 提交、caller/callee-saved clobber、容量不足与保留寄存器；
- 检查栈对齐、C/TC ABI、callee-saved 预置值、FPCR/FPSR/FPSCR/fcsr、checked、递归与调用深度；
- 执行 §6.6 的 raw line GDB/DWARF/linemap 与 `--debug` 非 debug 字节不变；
- 验证点号符号候选引用拒绝、`STT_SECTION`、LOCAL mapping symbol 与同名 GLOBAL UND 分类、literal pool、
  relaxation relocation、非法指令、未解析符号、源码 `.weak`/`.comm` 的 `TC_CE_SYNTAX`、对象级
  weak/common 的 70、来源混淆的 71、汇编器/链接器失败不发布部分产物。

**出口准则**：四 profile asm 全部通过；ABI、checked、调试、确定性与失败关闭无回归；VM
继续明确拒绝 asm。

### M4：intrinsics、集成与对抗

**进入条件**：M3 通过。

**开发交付**：将核心 I/O 与平台出口迁移到私有 intrinsics，完成 registry、I/O/OOM/内部错误
分类映射、位模式零扩展、VM/AOT 分发、heap 保留 ID 拒绝、四 profile 回归、文档、计数、
CHANGELOG 和 G14 记录。

**测试活动**：

- 执行 §6.5 的 I/O 读取/写入、all-or-nothing、short-read/EOF/error、platform exit/trap 与
  VM/AOT 一致性；
- 审计私有符号、无公共源码语法、无公共 C ABI，heap ID 内部发射退出 71；
- 完整 CTest，无 FAIL、无 SKIP；
- 四 profile release/checked、VM↔AOT、平台、ABI、调试、确定性、S11 依赖与 BSS；
- 执行 §6.7 全部负向变异并确认全部被杀死；
- 发布审计、`docs.cleanup` 与签名 G11 证据验证。

**出口准则**：第 7 节 G14 条件全部满足；所有变异被杀死；四 profile 与既有程序无语义回归；
未通过前不得启动 0.0.51。

## 6. 专项测试设计

### 6.1 前端语法、诊断与兼容性

- 验证 `asm` 在指令或 `var` 初始化器位置且跟目标选择器时成为助记符；既有名为 `asm`、
  `reg`、`imm`、`out`、`inout`、`in`、`clobber` 的标识符保持兼容。
- 验证头部以 `then` 结束、空 body、CRLF/CR 规范化、NUL/非 ASCII、缺少 `end` 报告
  `TC_CE_MISSING_END`，以及 `end` 尾随空白、TC 注释和多余 Token 的恢复规则。
- 验证 raw body 行首、合法托管标签或数值标签定义后的 directive、点号符号候选标签定义、`;`/块注释
  拒绝；数值标签覆盖 `1:`、`1 :`、`1\t:`、多个数值标签及托管标签后数值标签，directive 命中时
  报告 `TC_CE_SYNTAX`，无 directive 的数值标签定义报告 `TC_CE_ASM_LABEL`；验证 `foo:`、`foo :`、
  `foo\t:`、`@@foo :`、`1:` 报告 `TC_CE_ASM_LABEL`，`1f`/`1b` 引用按 Token 边界盲扫描拒绝，
  `0x1b` 等相邻非触发形态不误报；全部点号符号候选引用（包括 `.Lfoo`、`.Ltc_*`、`.text`、`.rodata`、
  `.5`、孤立 `.` 及注释/字符串中的 Token）统一报告 `TC_CE_ASM_SYMBOL`，`0.5` 不误报。验证
  `$foo: .incbin "x"`、`"foo": .incbin "x"`、`foo@: .incbin "x"`、`foo$: .incbin "x"`
  在 SEM 报告 `TC_CE_ASM_SYMBOL`，`foo: .incbin "x"` 按源序先报告 `TC_CE_ASM_LABEL`；同行
  存在 `;`、块注释或非 ASCII 时仍按阶段优先报告 LEX/SYN 诊断。
- 验证同一语句前缀多个 `@@IDENT:` 定义合法，malformed `@@`、`@@foo.bar` 和未定义/重复托管
  标签按 `TC_CE_ASM_LABEL` 拒绝；验证 `%%%0`、`%01`、`%1foo`、`%w1` 的 placeholder 边界。
- 验证普通 Token 区域不接受 `"`、`{`、`}`，raw body 内这些字符按目标汇编器保留。
- 验证空 clause、clause 重复/顺序、LHS 与 `out`/`inout` 冲突、重复/前缀重叠输出、`out`/`inout`
  未初始化、operand 类型/宽度/`reg`/`imm`、`imm` int64/uint64/const 边界、寄存器容量、clobber
  保留/重复、`%N` 与 `@@IDENT`。验证 AArch64/ARM32 接受 `cc`，RISC-V32 以
  `TC_CE_ASM_CLOBBER` 拒绝；`cc` 不占用 GPR 容量，未声明 `cc` 时净修改条件标志属于 unsafe UB。
- 验证 `.volatile`/`.memory` 仅对重复和乱序报告 `TC_CE_ASM_EFFECT`。
- 验证全部点号符号候选引用和保留命名空间闭集 `tc_`、`__tc_`、`.Ltc_` 在指令、注释、字符串和
  relocation 操作数中均被盲目扫描并报告 `TC_CE_ASM_SYMBOL`，覆盖 `.5` 与孤立 `.`；保留前缀从
  符号候选起点匹配，`tc_foo`、`__tc_foo`、`@@tc_foo`、`foo@tc_bar`、`#tc_foo` 命中，
  `0.5`、`my_tc_x`、`foo.tc_bar`、`foo$tc_bar` 不误报；`asm_external_symbols` 的完整名称
  从首字符应用同一规则，`my_tc_x`/`foo.tc_bar` 允许，`tc_foo`/`__tc_foo` 拒绝。语句前缀
  `foo=1`/`foo = 1` 报告 `TC_CE_ASM_SYMBOL`，其它无法词法识别的符号定义由对象审计返回 70。
- 验证 safe/`@safe`/CT/VM/目标不匹配的首诊、阶段、行列和关联位置，包括 VM+safe、
  unknown target+CT、`@safe`+VM、模块级 const/static asm 直接报 `TC_CE_CONST_FORM`；验证
  `tc_foo:` 同位置按 `ASM_LABEL` → `ASM_SYMBOL` → `ASM_OPERAND` 优先级，容量定位 `asm`
  助记符。
- 验证不可达 asm 仍做静态检查，raw label 不参与 TC `DUPLICATE_LABEL`/`LABEL_NOT_FOUND`。

### 6.2 IR、打印与多行 linemap

- 验证 `TcInstrAux`/`TcAsmOperand`/`TcAsmClobber`/`TcAsmLabel`/`TcAsmLineSpan` 的 C 布局、
  IR arena 所有权、确定性零初始化、纯输出 `src` 的 `TC_OP_DISCARD` 与 union 零值、未使用字段
  规范值、padding 不参与字节比较、冻结只读、空数组/空 body 和 `TC_ASM`/`TC_INTRINSIC` 的 aux kind。
  验证 `cc` 不对应 GPR、不参与 operand 分配且 `reg_id` 必须为 `UINT32_MAX`；非 `cc` clobber
  的 `reg_id` 必须与名称解析结果一致且不得为该哨兵。
- 验证 `TC_ASM` 始终 `type=void`、`dst=TC_OP_DISCARD`、无结果且非 terminator；隐式 LHS 与显式
  输出均通过 aux 表达，`reg`/`imm` 的 `type`/`imm_type` 规则正确；`imm_value` 对负数符号扩展、
  非负有符号值和无符号值零扩展，并与 `imm_type` 共同保留源数学值。
- 验证 operand 顺序、隐式/显式输出、`inout` 单一分配、输出对象 ID 重复与 `TcObject.parent`
  前缀重叠、clobber 扣除、raw body 与 line span 数量、文本偏移和 LF 规范化。
- 验证合法池内 clobber（如 `clobber(x9)`）和 `clobber(cc)` 不会在 IR 冻结阶段被拒绝；
  `cc.reg_id` 冻结为 `UINT32_MAX`，非 `cc` clobber 使用该哨兵或 `cc` 使用其它值时失败关闭。
  后端分配后验证 `clobber ∩ allocated_operand_registers = ∅`。
- 验证 `TC_INTRINSIC` 的单结果/void 形状、platform exit/trap terminator 属性、动态
  `tc_instr_has_result()`、ID/参数/结果与 registry 精确一致；registry 类型描述符解析为 TC
  核心类型，`file` 为 `ptr<uint8>`、地址/大小/对齐为 `usize`；未知 ID/类型描述符/签名漂移
  退出 71，helper 调用方式不作为 ABI 断言。
- 验证 `--dump-ir` 的稳定后缀/operand 类别/clobber 打印、raw line 编号、intrinsic 名称和
  重复构建逐字节一致。
- 验证 linemap 能从“指令 + raw line”定位到正确行列；空行和纯注释行保留 span/行号但不要求
  独立机器码行。
- 验证既有非 asm IR 打印、golden、统计和调试地址不回归。

### 6.3 后端形态、执行与失败关闭

- 验证三后端 operand 分配池、容量、最低寄存器选择、clobber 扣除和立即数渲染。
- 验证 AArch64 8/16/32/64 位 operand、ARM32/RISC-V32 ≤32 位 operand；64 位值在 32 位
  目标上静态拒绝，不隐式分配寄存器对。
- 验证隐式/纯输出寄存器的入口清零、`inout` 的读入/写回、空 body 纯输出提交零值、`var`
  初始化器的 DI 提交、asm 不返回时不写回、live value 溢出和 caller-saved clobber 不破坏编译器
  临时状态。
- 验证 callee-saved clobber 的保存/恢复、与函数 prologue 的复用、栈预算和 C/TC ABI 预置值。
- 验证 SP 对齐、保留寄存器、调用深度、帧表 count 和 checked shadow 不受 asm 保存序列影响。
- 验证 raw asm 不净修改 AArch64 `FPCR/FPSR`、ARM32 `FPSCR`、RISC-V32 `fcsr`；临时修改必须
  由 raw asm 自行保存/恢复，后端不增加自动保存/恢复，后续 TC 浮点 trap/舍入不变。
- 验证 AArch64 `v`/`q`、ARM32 `s`/`d`、RISC-V32 `f` 数据寄存器在 asm 入口/出口保持原值；
  临时使用（包括 raw asm 内目标调用造成的破坏）由 raw asm 自行保存/恢复。定义的 asm 程序在
  FP/SIMD 数据寄存器预置值下保持 ABI 可见状态，净修改该状态按 UB 处理。
- 验证 frame/static base 被合法 clobber 时，后端在输出写回前恢复基址和地址计算状态；若采用
  先写回后恢复，必须证明输出地址不依赖被 clobber 的寄存器。
- 验证 raw body 不得发射 `.loc`/`.file`/`.cfi_*` 或 section/BSS directive，不得使用 `;` 语句
  分隔符或块注释；编译器独占行表和 section 布局。
- 验证 checked build 不为 raw asm 内部访问插入 TC 对象、边界或未初始化检查。
- 验证 raw asm 内调用自行保存/恢复返回地址寄存器 `lr`/`ra` 和所有 output/inout operand 寄存器，
  input operand 若调用后仍需使用也自行保存/恢复；调用满足目标 ABI，且不进入 TC 调用图或 `D`
  检查。返回值寄存器 `x0`/`x1`、`r0`/`r1`、`a0`/`a1` 按 clobber 矩阵处理，返回地址寄存器不得
  声明为 clobber。
- 验证 `%N`、`%%`、`@@IDENT`、块内分支、跨块标签隔离和外部符号重定位根。
- 规范不变式见标准 §7.5，实体分类与来源映射机制见设计 §8.5。验证 raw asm 不得定义任何非托管
  符号，或引用点号符号候选、section symbol、mapping symbol 与保留命名空间；四个正式 profile 的
  `asm_external_symbols` 默认空集，测试Descriptor 通过 manifest 名称数组和私有测试接口加入非保留
  符号，名称匹配 `[A-Za-z_][A-Za-z0-9_.$]*` 且不得重复，0.0.50
  不提供 weak 标记。链接前对象符号审计满足 `U_asm ⊆ A`、`RawAsmDefs = ∅`、`RawSectionRefs = ∅`、
  `U_compiler ⊆ D_compiler ∪ D_runtime`、`RawReservedRefs = ∅`；`U_asm` 由 raw asm 来源标记确定，
  不得从对象级未定义符号集合反推。审计必须区分 raw 显式定义、后端托管标签、编译器本地标签、
  `STT_SECTION`、汇编器本地标签、LOCAL mapping symbol、raw 同名 GLOBAL UND、relaxation relocation
  与 literal pool；合法伪指令生成的汇编器产物不视为 `RawAsmDefs`，但必须纳入来源映射、layout 和
  确定性验证。`$d` 测试拆为非法 descriptor 拒绝与私有对象变异审计两条路径，后者不得放宽合法
  schema。源码 `.weak`/`.comm` 由前端报告 `TC_CE_SYNTAX`，对象级 raw weak/common 定义返回 70，
  来源追踪失败返回 71；正式 profile 不得被测试描述符扩大允许集合。对象符号审计不承担
  directive 检测，`.incbin` 等无符号 directive 必须由前端词法规则拒绝。
- 验证 `@pure`/`@readonly`/`@nounwind`/`@willreturn` 不会从 raw asm 自动获得；优化器保持
  保守，实际承诺违反按 UB 处理。
- 验证非法指令、越界立即数、未解析符号、汇编器/链接器失败返回 70，且不发布部分
  asm/obj/elf/flat；宿主内部 IR 错误返回 71。

### 6.4 四 profile 矩阵

| 验证项 | AArch64 Linux user | AArch64 baremetal | ARM32 baremetal | RISC-V32 baremetal |
| --- | --- | --- | --- | --- |
| selector | `aarch64` | `aarch64` | `arm32` | `riscv32` |
| basic asm 汇编/链接/执行 | 必做 | 必做 | 必做 | 必做 |
| operand/clobber/label/effect | 必做 | 必做 | 必做 | 必做 |
| 返回值寄存器 clobber 与返回地址寄存器保留 | 必做 | 必做 | 必做 | 必做 |
| callee-saved 与 C/TC ABI | AAPCS64（ARM ABI 2024Q3） | AAPCS64（ARM ABI 2024Q3） | AAPCS32/ILP32（ARM ABI 2024Q3） | RISC-V ELF psABI v1.0 ILP32 |
| checked、差分、确定性 | 必做 | 必做 | 必做 | 必做 |
| raw line GDB/DWARF/linemap | 必做 | 必做 | 必做 | 必做 |
| 汇编器/链接器失败关闭 | 必做 | 必做 | 必做 | 必做 |
| VM asm | `TC_CE_ASM_VM` | `TC_CE_ASM_VM` | `TC_CE_ASM_VM` | `TC_CE_ASM_VM` |

freestanding 目标运行时不由宿主 ASan/UBSan 直接执行；主要由 QEMU、平台测试、结构审计和
对抗测试覆盖，并在 G14 记录中说明 sanitizer 边界。

### 6.5 intrinsics 语义与私有边界

- 验证 registry 的数值 ID、名称、单结果/void 签名、terminator 属性、效果、trap 集合、VM
  handler、AOT lowering 和可用版本；新增 ID 只追加，不重排。
- 验证 read 的 short-read、EOF、非法 Token、范围错误、失败 trap 且不提交目标、负零/NaN 与
  type-width 零扩展 bit pattern 规则；验证 write 的精确格式、整条 all-or-nothing、broken pipe/
  closed stdout 和此前已提交字节保留。I/O 失败映射 `TC_RE_IO`，OOM 保持 70，内部参数/签名
  错误为 71。
- 验证 platform exit/trap 的 terminator 属性、记录、退出状态、trap span、file 字符串生命期和
  不返回语义；非法 tag、newline、exit code 或 trap code 退出 71。
- 验证 VM 与 AOT 对同一档案调用同一语义实现，不产生第二套格式化/输入/提交逻辑。
- 审计目标符号与安装产物：不存在公共 `tc_rt_i_*` 头文件、导出符号或源码可引用名称。
- 验证内部发射 `TC_INTR_RT_HEAP_ALLOC`/`TC_INTR_RT_HEAP_FREE` 返回 71，不链接占位实现。
- 验证非 I/O 程序不因 registry 拉入 format/input/arena，非浮点程序不拉入 softfloat64。

### 6.6 调试、确定性与输出安全

- 对 asm 块首行、中间行、标签行和块后 TC 指令设置 GDB 断点；单步进入/离开 raw asm，
  核对源码行、函数名和列位置。
- 用 `llvm-dwarfdump` 独立解析行表，核对每个产生目标地址的 raw line（指令行、托管标签行）
  至少一条正确行记录；空行和纯注释行只核对 span/行号保留，不要求独立机器码行记录。
- 验证 `--dump-linemap`、`--dump-ir`、`--stats` 与 asm 观察输出组合时无身份冲突。
- 验证 `--debug` 不改变非 debug asm/ELF 代码字节、operand 分配、标签后缀和 section 布局。
- 重复构建 asm/ELF/flat/IR/linemap 逐字节一致；跨根构建归一化后一致。
- release/checked、debug/非 debug 分开报告；raw body、寄存器分配和标签顺序不依赖哈希表
  遍历、线程数或绝对路径。
- 汇编器、链接器、报告或输出文件失败时不得发布部分产物；正式产物与观察输出遵守既有
  联合身份预检与原子提交规则。

### 6.7 对抗验证

每个变异必须在 `.tmp/` 私有副本中进行，并由对应结构性质测杀死。禁止用删除测试、放宽
阈值或跳过 profile 的方式让变异通过。

| 变异 | 必须被杀死的测试 |
| --- | --- |
| safe/`@safe` 接受 asm | `frontend.inline_asm`、`TC-ASM-0013/0014` |
| CT 接受 asm | `TC-ASM-0015`、const 回归 |
| VM 解释或忽略 asm | `TC-ASM-0016`、VM 协议 |
| 错误 target selector 被接受 | `TC-ASM-0017`、profile 矩阵 |
| 32 位目标隐式分配 64 位寄存器对 | `backend.inline_asm_shape`、operand 单测 |
| clobber 未保存/恢复或与 operand 重叠 | `TC-ASM-0007/0008`、ABI 预置值 |
| `cc` 被当作普通 GPR、RISC-V32 接受 `cc`，或声明 `cc` 后仍假设条件标志保持不变 | `TC-ASM-0007/0019/0047`、`frontend.inline_asm`、ABI 预置值 |
| FP/SIMD 数据寄存器被错误加入 operand/clobber 池或编译器保存序列破坏其入口/出口值 | `backend.inline_asm_shape`、`TC-ASM-0039`、ABI 预置值 |
| 基址 clobber 后未恢复即写回输出 | `TC-ASM-0008`、`backend.asm_execution` |
| 合法池内 clobber 被 IR 冻结错误拒绝 | `TC-ASM-0043`、`ir.asm_intrinsics` |
| `cc.reg_id` 未使用 `UINT32_MAX`，或非 `cc` clobber 错误使用该哨兵 | `TC-ASM-0043`、`ir.asm_intrinsics` |
| 容量检查先于 clobber 验证导致首诊错误 | `TC-ASM-0047`、首诊矩阵 |
| live value 被 caller-saved clobber 破坏 | `backend.asm_execution` |
| SP 对齐或保留寄存器被破坏 | 栈预算、平台执行 |
| `%N` 越界或替换错误 | `TC-ASM-0018`、汇编形态 |
| `%N`/`%%`、malformed `@@`、点号符号候选或保留前缀边界误判 | `TC-ASM-0040/0050`、`frontend.inline_asm` |
| 托管标签跨函数/跨块冲突 | `TC-ASM-0011/0020`、确定性 |
| raw line 行表压成一行或偏移错误 | `TC-ASM-0012`、DWARF/GDB |
| `--debug` 改变非 debug 代码字节 | `determinism.s12` |
| 汇编器失败仍发布部分产物 | `TC-ASM-0025`、输出身份审计 |
| 外部符号引用未保留 | `TC-ASM-0027`、GC/link map |
| 正式 profile 默认允许集合被意外扩大 | `TC-ASM-0046`、平台档案/符号审计 |
| 测试Descriptor 字段/私有注入校验缺失或泄漏到正式 profile | `TC-ASM-0046`、manifest/平台档案审计 |
| raw asm 定义全局/保留符号 | `TC-ASM-0030`、符号审计 |
| raw asm 引用点号符号候选、section symbol、mapping symbol 或 `tc_rt_i_*`/`__tc_*` 等保留符号 | `TC-ASM-0038/0040/0046`、保留符号扫描/对象审计 |
| `.text`/`.rodata` 等 section symbol 绕过 `U_asm` 审计 | `TC-ASM-0046`、`backend.asm_execution` |
| LOCAL mapping symbol 与 raw 同名 GLOBAL UND 被按名称一并排除 | `TC-ASM-0046`、`backend.asm_execution` |
| 汇编器本地标签、relaxation 或 literal pool 被误判为 `RawAsmDefs` 或无法归属 | `TC-ASM-0046`、`backend.asm_execution` |
| 内部目标调用破坏 output/inout operand 且 raw asm 未保存/恢复 | `TC-ASM-0007/0008`、`backend.asm_execution` |
| IR 未使用字段或 padding 未确定性初始化 | `ir.asm_intrinsics`、IR 确定性单测 |
| 纯输出 operand 的 `src` 不是 `TC_OP_DISCARD` 或 union 非零 | `ir.asm_intrinsics`、IR 冻结单测 |
| raw asm 通过符号赋值定义非托管符号 | `TC-ASM-0050`、`frontend.inline_asm` |
| 带空白的非托管标签定义被接受 | `TC-ASM-0040`、`frontend.inline_asm` |
| 数值局部标签定义/引用被接受或跨块解析 | `TC-ASM-0040`、`frontend.inline_asm` |
| 数值标签正则退化为 `[0-9]+:`，漏检冒号前空格/Tab | `TC-ASM-0033/0040`、`frontend.inline_asm` |
| directive 扫描未跳过数值标签或跳过多个数值标签失败 | `TC-ASM-0033`、`frontend.inline_asm` |
| exotic label 后的点号 directive 被误报为 `TC_CE_SYNTAX` 或漏报 | `TC-ASM-0033/0040/0042`、`frontend.inline_asm` |
| 数值标签引用盲扫描漏检或误报 `0x1b` | `TC-ASM-0040`、`frontend.inline_asm` |
| 返回地址寄存器被误当返回值寄存器允许 clobber | `TC-ASM-0007/0008`、`backend.asm_execution` |
| 空 body 纯输出提交未初始化寄存器 | `TC-ASM-0048`、`backend.asm_execution` |
| `TC_ASM` 被错误建模为有 `dst` 结果 | `TC-ASM-0049`、`ir.asm_intrinsics` |
| directive 通过标签、语句分隔符、宏、条件汇编或块注释绕过 | `TC-ASM-0033`、`frontend.inline_asm` |
| 对象符号审计被误当作无符号 directive 的兜底 | `TC-ASM-0033`、`frontend.inline_asm` |
| 输出目标整体/字段前缀重叠被接受 | `TC-ASM-0034`、SEM/IR 冻结 |
| `imm` 在 W32/W64 或三目标重新解释 | `TC-ASM-0035`、IR/后端形态 |
| `imm_value` 负数未符号扩展或无符号值未零扩展 | `TC-ASM-0035`、`ir.asm_intrinsics` |
| 空 clause 退化为通用语法错误 | `TC-ASM-0036`、首诊矩阵 |
| `end extra` 被当作 raw body 或错误诊断 | `TC-ASM-0037`、词法恢复 |
| raw asm 修改浮点控制/状态寄存器 | `TC-ASM-0039`、平台执行/ABI |
| `@pure`/`@readonly`/`@nounwind`/`@willreturn` 被错误推断 | `TC-ASM-0031`、优化保守性 |
| checked build 向 raw asm 插入 TC 检查 | `TC-ASM-0032`、汇编形态 |
| unknown intrinsic 被接受 | `ir.asm_intrinsics`、`runtime.intrinsics` |
| read intrinsic 产生 status 结果或失败提交 dst | `TC-ASM-0044`、IR/VM/AOT 差分 |
| platform exit/trap 未标记 terminator | `TC-ASM-0044`、CFG/IR 冻结 |
| intrinsic tag/bits/exit code/file 生命期分叉 | `TC-ASM-0045`、`runtime.intrinsics` |
| intrinsic OOM 被映射为 `TC_RE_IO` | `TC-ASM-0045`、`runtime.intrinsics`、退出码断言 |
| intrinsic registry 使用 `char`/`uintptr` 或冻结 helper ABI | `TC-ASM-0045`、`ir.asm_intrinsics`、`runtime.intrinsics` |
| raw asm 借用编译器运行时符号绕过外部允许集合 | `TC-ASM-0046`、按来源的符号审计 |
| I/O intrinsic 破坏 all-or-nothing/Token 规则 | `TC-ASM-0022`、S7/S8 差分 |
| platform trap/exit 语义分叉 | `TC-ASM-0023`、平台套件 |
| heap intrinsic 被暴露或执行 | `TC-ASM-0024`、符号审计 |
| intrinsics 拉入禁止依赖或新增 BSS | `toolchain.runtime_layout`、S11 |
| 寄存器分配/标签顺序不确定 | `determinism.s12`、跨根构建 |

## 7. G14 门禁与出口准则

### 7.1 通用门禁

| 门禁 | 内容 | 判定 |
| --- | --- | --- |
| G14-A 契约 | 语言 0.0.50、契约 2、52/53 opcode、87 诊断、公开 ABI/平台映射 | 标准增量、表驱动单测、发布审计 |
| G14-B 前端 | raw asm 语法、目标、安全、CT、VM、operand/clobber/label/symbol/effect 与首诊 | `frontend.inline_asm`、conformance |
| G14-C IR | `TC_ASM`/`TC_INTRINSIC` aux C 布局/arena 所有权、无结果/单结果/void/terminator、payload、打印、冻结、多行 linemap | `ir.asm_intrinsics`、观察输出 |
| G14-D 后端 | 四 profile operand/clobber/label/ABI/栈对齐/浮点状态自恢复/外部符号允许集合/汇编器校验与执行 | `backend.inline_asm_shape`、`backend.asm_execution` |
| G14-E intrinsics | 私有 registry 的 TC 类型/数值/参数域、I/O/platform VM/AOT 一致、heap 保留拒绝、helper 调用方式非 ABI | `runtime.intrinsics`、符号审计、差分 |
| G14-F 回归 | 既有程序、checked、ABI、调试、确定性、S11 依赖/BSS 零回归 | 完整 CTest、`determinism.s12` |
| G14-G 工程 | 无 SKIP、无未实现冒充、消毒器与对抗通过 | CTest/变异/单元报告 |
| G14-H 文档 | 版本、计数、CHANGELOG、门禁与 docs.cleanup | 发布审计/文档检查 |

### 7.2 退出准则

- FD–M4 全部完成，G14-A–G14-H 全部通过；
- 语言标准 0.0.50 已冻结，52 个源码 opcode、53 个 IR opcode 和 87 个诊断与设计一致；
- 四个 AOT profile 的 asm 汇编、链接、执行、checked、ABI、浮点状态自恢复、外部符号允许集合、
  调试和确定性通过；VM 明确拒绝；
- safe、`@safe`、CT、目标不匹配、directive、非托管/数值标签（包括冒号前空格/Tab 变体）、点号符号候选、
  `STT_SECTION`、保留符号候选起点、非标签符号定义、输出重叠和非法 operand/clobber/label/symbol/effect 均按冻结诊断拒绝；
  `cc` 的三 ISA 合法集合与未声明保留义务正确；返回地址寄存器 `lr`/`ra` 保持，返回值寄存器按 clobber 矩阵处理；
- `TC_ASM`/`TC_INTRINSIC` 的 aux C 布局、arena 所有权、无结果/单结果/void/terminator、打印、冻结和
  定位通过，raw line 行表/DWARF/GDB 正确；
- I/O/platform intrinsics 的 registry 数值/参数域与 VM/AOT 语义一致，heap ID 保留且不可发射，
  无公共 C ABI；
- 既有源程序、依赖闭包、section、GC 根、BSS 和平台映射零回归；
- 汇编器/链接器/IR/资源/输出错误失败关闭，无部分产物；
- §6.7 负向变异全部被杀死；
- G14 一页记录写入 `docs/gates/TC-G14门禁报告-0.0.50.md`。

### 7.3 缺陷等级

| 等级 | 定义 | 处理 |
| --- | --- | --- |
| SEV-1 | 语义/ABI/诊断/接受集/trap/差分/输出偏差 | 阻塞 G14，必须修复 |
| SEV-2 | 结构覆盖缺失、profile/平台/错误路径未测 | 阻塞 G14，补齐 |
| SEV-3 | 确定性、资源失败、测试误判、部分产物或私有边界泄露 | 阻塞 G14，修复或回退 |
| SEV-4 | 文档、计数、链接或可维护性 | 门禁前修复 |

### 7.4 证据清单

- 语言标准增量、版本/opcode/诊断表、冻结决策验证记录；
- fixture manifest、目录组/子用例 id、侧车期望、契约 ID 与 traceability；
- 前端正负向诊断、首诊、阶段、行列与关联位置报告；
- IR payload、打印、冻结、registry 与多行 linemap 单测；
- 三后端汇编形态、operand/clobber/label、栈对齐、ABI 与执行报告；
- 四 profile asm/ELF/flat、VM 拒绝、checked、差分与失败关闭结果；
- raw line DWARF、GDB、linemap、确定性与跨根报告；
- intrinsics I/O/platform 语义、私有符号审计、heap 保留 ID 拒绝与依赖闭包；
- 普通构建与 ASan/UBSan 宿主单元结果；
- 对抗变异、发布审计、`docs.cleanup` 与签名 G11 证据。

## 8. 可追溯性

### 8.1 路线图 → 工作包 → 测试

| 路线图要求 | 阶段/工作包 | 主要证据 |
| --- | --- | --- |
| M0 规范冻结 | FD | 标准增量、FD-01–FD-08、真实 fixture 与 manifest |
| M0 实施基线 | M0b | 接口/registry、B0、CTest 骨架 |
| M1 前端 | M1 | `frontend.inline_asm`、诊断矩阵 |
| M2 IR | M2 | `ir.asm_intrinsics`、dump/linemap |
| M3 后端 | M3 | `backend.inline_asm_shape`、`backend.asm_execution` |
| M4 intrinsics | M4 | `runtime.intrinsics`、VM/AOT 差分 |
| 退出条件与发布 | M4 | `conformance.s12_inline_asm`、`determinism.s12`、G14 |

### 8.2 设计契约 → 测试

| 契约 ID | 设计契约 | 测试入口 |
| --- | --- | --- |
| ASM-C-001 | 版本、52/53 opcode、87 诊断与公开 ABI | 表驱动单测、发布审计、S7–S11 |
| ASM-C-010 | raw asm 语法、上下文关键字、body/语句前缀 directive/`;`/块注释、数值标签冒号前空白变体、点号符号候选、placeholder/托管标签/保留前缀候选起点与 directive 诊断归类 | `frontend.inline_asm`、`TC-ASM-0001`–`0003`、`0033`、`0037`、`0040`、`0042` |
| ASM-C-011 | 目标/profile/VM 能力 | `frontend.inline_asm`、`TC-ASM-0016/0017` |
| ASM-C-012 | safe/`@safe`/CT 拒绝、模块级 CT 优先级与同位置 asm 首诊组合 | `TC-ASM-0013`–`0015`、`0042` |
| ASM-C-013 | LHS/输出、operand 类别、clobber（含 `cc` 条件标志集合与未声明保留义务）、纯输出清零、内部调用 operand 保存/恢复、写回前状态恢复、提交与 DI | `backend.inline_asm_shape`、`backend.asm_execution`、`TC-ASM-0007/0008`、`0019`、`0034`、`0041`、`0047`、`0048` |
| ASM-C-014 | placeholder、托管标签、数值标签拒绝（含冒号前空格/Tab 变体）与效果 | `TC-ASM-0009`–`0011`、`TC-ASM-0018`–`0021`、`0040` |
| ASM-C-015 | `imm` 源类型、64 位二进制补码规范化值与目标渲染 | `ir.asm_intrinsics`、`backend.inline_asm_shape`、`TC-ASM-0035` |
| ASM-C-020 | IR aux C 布局、arena 所有权、确定性零初始化、纯输出 `src` 规范值、未使用字段规范值、`cc.reg_id` 的 `UINT32_MAX` 哨兵、padding 比较边界、`TC_ASM` 无结果、payload、打印与冻结 | `ir.asm_intrinsics`、`TC-ASM-0043`、`0044`、`0049` |
| ASM-C-021 | 多 raw line linemap | `ir.asm_intrinsics`、`TC-ASM-0012` |
| ASM-C-030 | operand 寄存器分配与容量 | `backend.inline_asm_shape` |
| ASM-C-031 | clobber 保存恢复、live value、返回值寄存器合法 clobber、`cc` 条件标志 clobber、返回地址寄存器保留、浮点控制/状态自恢复与 FP/SIMD 数据寄存器保留 | `TC-ASM-0007/0008`、`0019`、`0039`、ABI 预置值 |
| ASM-C-032 | ABI、栈对齐、frame/static base、返回地址寄存器 `lr`/`ra`、内部调用 operand 保存/恢复、保留寄存器、写回前状态恢复与调用状态 | `backend.asm_execution`、栈预算 |
| ASM-C-033 | 标签、确定性、汇编器/链接器失败 | `TC-ASM-0011/0020/0025/0026` |
| ASM-C-034 | 外部符号允许集合、manifest 测试Descriptor、完整名称保留前缀匹配、点号符号候选/`STT_SECTION`/保留命名空间拒绝、LOCAL mapping symbol 与同名 GLOBAL UND 分类、raw/编译器/汇编器实体分类、literal pool/relaxation、按来源区分的链接前对象符号审计；对象审计不承担 directive 检测 | `TC-ASM-0027/0030/0033/0038/0040/0046`、GC/link map |
| ASM-C-035 | intrinsics 单结果/void IR 形状、动态结果判定与 terminator | `ir.asm_intrinsics`、`TC-ASM-0044` |
| ASM-C-036 | clobber 先于容量检查、`cc` 不占 GPR 容量、容量定位与同位置 asm 首诊顺序 | `frontend.inline_asm`、`TC-ASM-0042/0047` |
| ASM-C-037 | raw asm 符号策略、点号符号候选、保留前缀符号候选起点、allowlist 完整名称匹配与 `TC_CE_ASM_SYMBOL` | `frontend.inline_asm`、`TC-ASM-0038/0040/0046/0050`、符号审计 |
| ASM-C-040 | intrinsics registry 数值、TC 核心类型描述符、参数域与私有边界；helper 调用方式非 ABI | `runtime.intrinsics`、`TC-ASM-0044/0045`、符号审计 |
| ASM-C-041 | I/O/platform VM/AOT 语义 | `TC-ASM-0022/0023`、S7–S10 |
| ASM-C-042 | heap intrinsic 保留拒绝 | `TC-ASM-0024`、内部错误单测 |
| ASM-C-050 | section、GC、依赖闭包与 BSS | `toolchain.runtime_layout`、S11 |
| ASM-C-060 | DWARF、GDB、linemap 与确定性 | `t2.debug`、`determinism.s12` |
| ASM-C-070 | 对抗、输出安全与发布 | `adversarial.inline_asm`、release audit |

每条契约的测试映射必须细化到 `TC-ASM-xxxx.yy` 子用例 ID 和 CTest 入口；豁免只能在 FD
冻结的 manifest 中显式登记理由，不得静默缺失。

### 8.3 fixture 追溯

`tests/fixtures/inline_asm/manifest.json` 按 §3.3 的字段契约严格解析，将目录组 case id 和
子用例 id 映射到源码、侧车、profile/构建模式、契约 ID、测试 ID 和可选 `asm_external_symbols`
测试Descriptor。FD 冻结具体 manifest，M0a 复跑一致性检查，M0b 登记覆盖入口，M4 审计全部子用例
在适用 profile 上的执行与结构断言。删除或修改 fixture 必须同步 manifest、侧车期望、traceability
与本计划附录 A。

追溯工具采用双基线策略：FD 增加 0.0.50 检查模式，解析标准 §13.3/§13.5.1 并校验 72 CE +
15 RE；当前 0.0.46/80 码生成物和发布审计在 M0b 前保持不动。M0b 再迁移
`tests/traceability/`、harness 诊断表、`src/diagnostic/` 生成表和发布审计到 87 码。

## 9. 配置与环境矩阵

| 维度 | 取值 | 用途 |
| --- | --- | --- |
| profile | 四 AOT profile | asm 全量门禁 |
| W | 32/64 | VM 静态/运行时回归；产物分档案 |
| 构建 | release/checked | 分开报告，不互比大小 |
| 优化 | O0/O2 | 同一后端 lowering 的语义与确定性回归 |
| 消毒器 | host ASan/UBSan | 前端、IR、registry 与宿主工具 |
| 执行 | VM/QEMU | 同档案差分与裸机平台；VM 拒绝 asm |
| 工具 | clang、llvm-ar、ld.lld、llvm-nm/readelf、llvm-dwarfdump、QEMU、gdb | 构建、结构解析、汇编、平台与调试 |
| 文件系统 | 记录类型/block size | 磁盘占用只做同文件系统比较 |

环境固定：`LC_ALL=C`、`LANG=C`、`TZ=UTC`、固定 stdin、固定工作目录、禁网络。报告记录
profile、selector、构建模式、checked、debug、优化级别、工具链版本、QEMU/gdb 版本、case id、
seed、raw body/产物 SHA-256 和原始诊断。墙钟时间、RSS 与 QEMU 耗时只作观测。

### 9.1 验收命令

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build

ctest --test-dir .tmp/build --output-on-failure \
  -R '^(frontend\.inline_asm|ir\.asm_intrinsics|runtime\.intrinsics)$'

ctest --test-dir .tmp/build --output-on-failure \
  -R '^(backend\.inline_asm_shape|backend\.asm_execution|conformance\.s12_inline_asm|determinism\.s12)$'

ctest --test-dir .tmp/build --output-on-failure \
  -R '^(conformance\.s(7|8|9|10|11)_|determinism\.s(7|8|9|10|11|12)|release\.(t6_repro|s10_audit|layout))'

ctest --test-dir .tmp/build --output-on-failure \
  -R '^adversarial\.inline_asm$'

ctest --test-dir .tmp/build --show-only=json-v1

cmake -S . -B .tmp/build-asan -DCMAKE_C_COMPILER=clang \
  -DCMAKE_C_FLAGS="-fsanitize=address,undefined -fno-sanitize-recover=undefined -g" \
  -DCMAKE_EXE_LINKER_FLAGS="-fsanitize=address,undefined"
cmake --build .tmp/build-asan
ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 \
  UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1 \
  ctest --test-dir .tmp/build-asan --output-on-failure \
  -R '^(frontend\.inline_asm|ir\.asm_intrinsics|runtime\.intrinsics)$'

ctest --test-dir .tmp/build --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
python3 tests/closeout.py --build-dir .tmp/build
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/s10_release_audit.py --check
```

发布验证还必须执行：

```sh
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/s10_release_audit.py --check \
  --require-g11-evidence="$SIGNED_G11_EVIDENCE" \
  --g11-repo="$GITHUB_REPOSITORY"
```

此外必须执行 `AGENTS.md`“收尾工作”第 6 步所链接的
[详细收尾清单](../../.stepcode/constraints/closeout.md) 中全部静态用例表、fuzz、golden、traceability
与文档检查；聚焦命令不能替代完整清单。

## 10. 交付物、评审与变更控制

### 10.1 交付物

| 交付物 | 内容 |
| --- | --- |
| 开发测试计划 | 本文 |
| 内联汇编与 intrinsics 设计 | 语法、诊断、IR、后端、行表、registry 与风险 |
| 语言标准 0.0.50 | 已冻结的源码契约；M0a 核对与设计/计划一致 |
| fixture 语料 | `tests/fixtures/inline_asm/` 与 manifest |
| 基线与阶段报告 | B0、M1–M3 阶段报告、Bf、产物与诊断摘要 |
| 测试套件 | 新增 CTest 与既有回归 |
| G14 记录 | 一页结论、范围、证据、复现命令、限制 |
| 版本文档 | README/AGENTS/src/tests/docs map/CHANGELOG/发布审计 |

### 10.2 评审

- 计划评审：范围、质量目标、阶段、测试体系、G14 门槛；
- 设计评审：语法、诊断、IR、寄存器/clobber、行表与 intrinsics 边界；
- fixture 评审：期望来源、侧车、case id、traceability；
- 门禁评审：四 profile 结果、VM 拒绝、调试、确定性、对抗、发布审计。

### 10.3 变更控制

- 计划变更：影响范围、阶段或验收门槛时，先修订计划并重新冻结；
- 设计变更：影响语法、诊断、IR、寄存器、行表或 intrinsics 时，先修订设计并同步计划测试映射；
- fixture 变更：同步 manifest、侧车、traceability 与附录 A；
- 禁止通过放宽约束、增加例外、跳过 profile 或修改期望来让门禁通过；
- 0.0.50 不改变既有公开 ABI、平台映射或非 asm 程序语义；语言增量必须先在标准 0.0.50
  冻结，不得隐藏在实现补丁中。

## 附录 A：fixture 目录与期望

| case id | 目录 | 期望 |
| --- | --- | --- |
| `TC-ASM-0001` | `aarch64_basic/` | AArch64 两 profile 基本整数 asm；正常退出 |
| `TC-ASM-0002` | `arm32_basic/` | ARM32 基本整数 asm；AAPCS32/栈对齐正确 |
| `TC-ASM-0003` | `riscv32_basic/` | RISC-V32 基本整数 asm；ILP32/栈对齐正确 |
| `TC-ASM-0004` | `operands_outputs_inputs/` | 多输出/输入、宽度、立即数与 `%N` 正确 |
| `TC-ASM-0005` | `tied_operand/` | `inout` 读改写、单一分配与写回正确 |
| `TC-ASM-0006` | `immediate/` | AArch64/ARM32 `#` 与 RISC-V32 立即数渲染正确 |
| `TC-ASM-0007` | `clobber_caller_saved/` | caller-saved clobber 不破坏 live value；返回值寄存器可合法 clobber，返回地址寄存器 `lr`/`ra` 禁止 clobber；AArch64/ARM32 的 `cc` 正确视为条件标志 clobber |
| `TC-ASM-0008` | `clobber_callee_saved/` | callee-saved clobber 保存/恢复、基址 clobber 后写回前状态恢复与 ABI 正确；覆盖返回地址寄存器保留 |
| `TC-ASM-0009` | `volatile_order/` | `.volatile` asm 相对 volatile 访问/I/O 保持源序 |
| `TC-ASM-0010` | `memory_effect/` | `.memory` 屏障禁止不安全重排；缺失声明按 UB 契约 |
| `TC-ASM-0011` | `managed_labels/` | `@@IDENT` 块内分支、唯一化与跨块隔离 |
| `TC-ASM-0012` | `multi_line_debug/` | 每 raw line 的 span 正确；可执行行/标签行的 linemap/DWARF/GDB 正确定位，空行与纯注释行不要求独立机器码行 |
| `TC-ASM-0013` | `unsafe_rejection/` | 非 unsafe 上下文报告 `TC_CE_UNSAFE_OPERATION` |
| `TC-ASM-0014` | `safe_violation/` | `@safe` 函数报告 `TC_CE_SAFE_VIOLATION` |
| `TC-ASM-0015` | `ct_rejection/` | const/static 初始化器报告 `TC_CE_CONST_FORM` |
| `TC-ASM-0016` | `vm_rejection/` | W32/W64 VM 报告 `TC_CE_ASM_VM` |
| `TC-ASM-0017` | `target_mismatch/` | selector 与 profile 不匹配报告 `TC_CE_ASM_TARGET` |
| `TC-ASM-0018` | `invalid_operand/` | LHS/输出冲突、空 clause、clause 重复/乱序、operand 类别/类型/宽度/容量/`%N` 报告 `TC_CE_ASM_OPERAND` |
| `TC-ASM-0019` | `invalid_clobber/` | 未知/重复/保留 clobber 报告 `TC_CE_ASM_CLOBBER`；AArch64/ARM32 接受 `cc`，RISC-V32 拒绝 `cc`，AArch64 拒绝独立 `wN` clobber 名 |
| `TC-ASM-0020` | `invalid_label/` | 重复/未定义托管标签报告 `TC_CE_ASM_LABEL` |
| `TC-ASM-0021` | `invalid_effect/` | `.volatile`/`.memory` 重复或乱序报告 `TC_CE_ASM_EFFECT` |
| `TC-ASM-0022` | `intrinsic_io_parity/` | I/O intrinsics 的 VM/AOT、short-read/EOF/error、提交一致 |
| `TC-ASM-0023` | `intrinsic_platform_parity/` | platform exit/trap 记录、状态、span 与不返回一致 |
| `TC-ASM-0024` | `heap_intrinsic_reserved/` | 内部发射 heap intrinsic 退出 71；无公开符号 |
| `TC-ASM-0025` | `assembler_failure_no_output/` | 非法指令/未解析符号退出 70；无部分产物 |
| `TC-ASM-0026` | `determinism_cross_root/` | asm/ELF/flat/IR/linemap 重复与跨根一致 |
| `TC-ASM-0027` | `external_symbol_root/` | raw asm 外部符号引用由重定位/GC 正确保留 |
| `TC-ASM-0028` | `var_asm_init/` | 单一 asm 输出初始化 `var`，正常返回后 DI 提交 |
| `TC-ASM-0029` | `missing_end/` | asm 缺少 `end` 报告 `TC_CE_MISSING_END` |
| `TC-ASM-0030` | `global_symbol_definition/` | raw asm 定义全局/`tc_*`/`.Ltc_*` 或其它非托管符号失败关闭 |
| `TC-ASM-0031` | `fast_promise_asm/` | asm 不自动获得 `@pure`/`@readonly`/`@nounwind`/`@willreturn` 承诺 |
| `TC-ASM-0032` | `checked_asm_opaque/` | checked build 不为 raw asm 内部访问插入 TC 检查 |
| `TC-ASM-0033` | `forbidden_directive/` | 行首、合法托管标签或数值标签定义后的 `.incbin`/`.include`/`.section`/`.globl`/`.loc`/`.macro` 等、语句分隔符及块注释绕过均报告 `TC_CE_SYNTAX`；数值标签覆盖 `1:`、`1 :`、`1\t:`、多个数值标签和托管标签后数值标签；`$foo: .incbin` 等其它标签定义后的点号 directive 在 SEM 报告 `TC_CE_ASM_SYMBOL`；无符号 directive 不得依赖对象审计兜底 |
| `TC-ASM-0034` | `output_overlap/` | 整体结构体与字段输出、跨 clause 前缀重叠报告 `TC_CE_ASM_OPERAND` |
| `TC-ASM-0035` | `immediate_boundary/` | `imm` int64/uint64、负数、`u`、64 位 const 与 W32/W64 边界正确；负数符号扩展、非负有符号/无符号值零扩展 |
| `TC-ASM-0036` | `empty_clause/` | `in()`/`out()`/`inout()`/`clobber()` 报告 `TC_CE_ASM_OPERAND` |
| `TC-ASM-0037` | `end_recovery/` | `end` 尾随空白/TC 注释合法，多余 Token 报告 `TC_CE_SYNTAX`，缺 `end` 报告 `TC_CE_MISSING_END` |
| `TC-ASM-0038` | `private_symbol_reference/` | 全部点号符号候选（含 `.L*`、`.text`、`.rodata`）、`tc_rt_i_*`/`__tc_*` 等报告 `TC_CE_ASM_SYMBOL`；保留前缀从符号候选起点匹配，`tc_foo`、`__tc_foo`、`@@tc_foo`、`foo@tc_bar`、`#tc_foo` 命中，`my_tc_x`、`foo.tc_bar`、`foo$tc_bar` 不误报，对象审计失败关闭 |
| `TC-ASM-0039` | `floating_state/` | raw asm 不净修改 FPCR/FPSR/FPSCR/fcsr 与 FP/SIMD 数据寄存器；临时修改由 raw asm 自行保存/恢复，后端不自动保存/恢复 |
| `TC-ASM-0040` | `unmanaged_label/` | `foo:`/`foo :`/`foo\t:`、`@@foo :`、`1:`、`1 :`、`1\t:`、`1f`/`1b`、malformed `@@` 报告 `TC_CE_ASM_LABEL`；多个 `@@IDENT:` 定义合法；注释/字符串中的数值引用同样拒绝，`0x1b` 不误报；`.Lfoo:` 定义报告 `TC_CE_SYNTAX`，全部点号符号候选引用（含 `.Lfoo`、`.Ltc_*`、`.text`、`.rodata`、`.5`、孤立 `.`、注释/字符串/relocation 操作数）报告 `TC_CE_ASM_SYMBOL`，`0.5` 不误报；`$foo: .incbin`、`"foo": .incbin`、`foo@: .incbin`、`foo$: .incbin` 在 SEM 报告 `TC_CE_ASM_SYMBOL`，`foo: .incbin` 按源序先报告 `TC_CE_ASM_LABEL` |
| `TC-ASM-0041` | `pure_output_di/` | `out`/`inout` 要求已初始化；`out` 不改变 DI |
| `TC-ASM-0042` | `diagnostic_precedence/` | VM+safe、unknown target+CT、`@safe`+VM、模块级 const/static asm 首诊组合正确；`tc_foo:` 同位置优先级与容量定位正确；`$foo: .incbin` 与 `foo: .incbin` 的阶段、首诊和位置符合标准 §7.2 |
| `TC-ASM-0043` | `clobber_pool_valid/` | 合法池内 clobber（如 `clobber(x9)`）和 `clobber(cc)` 通过 IR 冻结；`cc.reg_id` 为 `UINT32_MAX`，非 `cc` clobber 不得使用该哨兵；后端扣除后分配且无重叠 |
| `TC-ASM-0044` | `intrinsic_ir_shape/` | read 单 `uint64` 结果、write/exit/trap `void`、exit/trap terminator；动态结果判定正确，失败不提交 dst |
| `TC-ASM-0045` | `intrinsic_registry_domain/` | 数值 ID、TC 核心类型描述符、`ptr<uint8>`/`usize`、tag/bits/newline/exit code/trap code/file 生命期、I/O/OOM/内部错误分类与零扩展位模式；IR 签名无 `char`/`uintptr`，不冻结 helper ABI |
| `TC-ASM-0046` | `external_symbol_allowlist/` | 正式 profile 默认空集拒绝外部符号；manifest `asm_external_symbols` 名称数组经私有测试接口注入并由重定位/GC 保留，名称匹配 `[A-Za-z_][A-Za-z0-9_.$]*`，不得以 `.` 或 `$` 开头且不得重复，完整名称从首字符应用标准 §7.4 的保留前缀规则（`my_tc_x`/`foo.tc_bar` 允许，`tc_foo`/`__tc_foo` 拒绝），0.0.50 无 weak 标记；非法 `$d` descriptor 由 schema 拒绝，私有对象变异验证 raw 同名 GLOBAL UND 仍失败关闭且不放宽 schema；raw asm 不得借用编译器运行时符号；审计强制 `RawSectionRefs = ∅`，区分 raw/编译器/汇编器实体，覆盖 `STT_SECTION`、LOCAL mapping symbol 与 raw 同名 GLOBAL UND、relaxation 与 literal pool；源码 `.weak`/`.comm` 报 `TC_CE_SYNTAX`，对象级 weak/common 返回 70，来源追踪失败返回 71，正式 profile 不被描述符扩大 |
| `TC-ASM-0047` | `capacity_clobber_precedence/` | 非法/重复 clobber 先于容量诊断；合法 clobber 扣除后计算容量；容量定位 `asm` 助记符；零寄存器 operand 允许全池 clobber；`cc` 不占用 GPR 容量 |
| `TC-ASM-0048` | `empty_output_init/` | 空 body 的隐式/纯输出寄存器入口清零并确定性提交零值 |
| `TC-ASM-0049` | `asm_ir_shapes/` | `TC_ASM` 无结果、非 terminator，隐式/显式输出均走 aux；纯输出 operand 的 `src` 为 `TC_OP_DISCARD` 且 union 值为 0 |
| `TC-ASM-0050` | `symbol_definition_policy/` | `foo=1`/`foo = 1` 与保留命名空间引用报告 `TC_CE_ASM_SYMBOL`；其它符号定义由对象审计返回 70 |
