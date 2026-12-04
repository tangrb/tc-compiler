# TC 0.0.49 开发测试计划

本文按三层组织：§1–§5 规定开发范围、质量目标、测试体系与阶段计划；§6–§10 规定专项测试、
G13 门禁、追溯、环境与交付；附录 A 只列 fixture 目录与期望。模块边界、访问事实、帧/调用、
浮点、报告与错误模型等详细设计见
[TC 后端执行效率设计 0.0.49](TC后端执行效率设计-0.0.49.md)。本文不改变语言标准、公开 ABI
或平台区映射。

## 0. 文档定位

- 基线分支：`tc-0.0.49`。
- 文档状态：冻结候选；M0 尚未开始，当前不代表实现或门禁通过。
- 交付基线：0.0.48 工具链与运行时模块化，G0–G12 已通过。
- 工具链版本目标：`0.0.49`；语言版本保持 `0.0.46`；契约版本保持 `1`。
- 验收门禁：G13。
- 本文是开发测试计划，不是详细设计；实现契约以后端执行效率设计文档为准，语言语义仍以
  [TC 语言及编译器标准 0.0.46](TC语言及编译器标准-0.0.46.md) 为唯一权威。

### 0.1 规范分层

本文遵循[设计说明书](TC后端执行效率设计-0.0.49.md) §0.1 的 `CONTRACT`/`GUIDANCE`/
`OPEN`/`EVIDENCE` 分层：

- 出口准则、G13、语义/ABI/退出码和最终 schema 是 `CONTRACT`；
- 测试入口、workload、fixture 和报告格式是 `EVIDENCE`；
- 模块名、分析算法、lowering 序列和工具方案是 `GUIDANCE`，不单独构成失败；
- §1.5 的未决事项在 M0 冻结前不得作为验收依据。

## 1. 范围、依据与原则

### 1.1 范围

| 范围 | 内容 |
| --- | --- |
| 能力与基线 | 四 profile 后端私有能力矩阵、固定 workload、B0、reason code、报告 schema |
| 字段/复制 | 1/2/4/8 字节宽度、紧凑布局、bool、端序、未对齐、1–16 字节 `copy` |
| 帧/调用 | 保守逃逸、内联帧表、saved mask、machine leaf、base 省略、outgoing 预算 |
| 浮点 | AArch64 F32/F64、ARM32 F32、RISC-V32 F/D（M0 冻结）、strict fallback、FP 状态 |
| 报告 | `tc-opt-report-v1`、稳定 reason code、确定性与失败关闭 |
| 验证 | 汇编形态、未对齐、重叠、浮点 fuzz、`D`/递归/ABI、checked、调试、确定性、性能、对抗 |
| 交付 | 0.0.49 版本、G13 记录、文档/测试计数/CHANGELOG 同步 |

不覆盖：语言特性、opcode/诊断码增删、公开 ABI 变化、SSA/regalloc/内联、向量化、标准库、
RTOS、C 互操作、ARM32 `float64` 硬件化、RISC-V 未对齐同步异常处理器、静态 fnptr 根元数据、
packed/sparse flat。

### 1.2 依据

| 依据 | 用途 |
| --- | --- |
| [TC 开发目标规划 0.0.48–0.0.56](TC开发目标规划-0.0.48-0.0.56.md) §3.2 | 0.0.49 目标、M0–M4 与退出条件 |
| [TC 后端执行效率设计 0.0.49](TC后端执行效率设计-0.0.49.md) | 能力、模块、lowering、帧/调用、浮点、报告与错误模型 |
| [TC 语言及编译器标准 0.0.46](TC语言及编译器标准-0.0.46.md) | 语义、51 opcode、80 码、trap、ABI 与平台要求 |
| [TC 原生编译器设计说明书 0.0.46](TC原生编译器设计说明书-0.0.46.md) | IR、运行时、后端与验证架构 |
| [TC 运行时模块化设计 0.0.48](TC运行时模块化设计-0.0.48.md) | 模块边界、私有 helper、section、GC、帧表与 arena 基线 |
| [TC 开发调试工具链 0.0.47](TC开发调试工具链-0.0.47.md) | CLI、输出安全、调试、确定性与退出码基线 |
| [TC 工程模型 0.0.47](TC工程模型-0.0.47.md) | 工程根、路径、测试布局与文件身份基线 |

禁止以历史实现、旧测试或当前编译器输出反推验收期望；除差分对拍外，期望必须来自标准、
设计契约或独立 Oracle。被测模块或编译器生成的报告不得作为自身的唯一 oracle；报告计数必须
由独立汇编、符号、依赖闭包或平台探针交叉验证。

### 1.3 阶段化原则

1. **计划与设计分离**：本计划规定做什么、怎样算完成；详细设计规定怎样实现。
2. **先冻结、后 lowering**：M0 冻结能力、workload、schema、reason code、fixture 和性能口径。
3. **逐阶段保存证据**：M1 保存 B1，M2 保存 B2，M3 保存 B3，M4 保存 Bf；未通过不得进入
   下一阶段。
4. **四 profile 对 M0 冻结范围同门禁**：AArch64 Linux user、AArch64 baremetal、ARM32、
   RISC-V32 均须通过其适用条目；显式后移项不得以 SKIP 混入，也不得以部分 profile 冒充全量支持。
5. **语义优先**：任何语义、ABI、checked、调试或确定性回归都优先于性能收益。
6. **失败关闭**：SKIP、未实现、工具缺失、schema 错误、基线缺失或性能未达标均不得计入 PASS。
7. **零 pass 不变**：快速路径是后端局部 lowering，不引入 IR pass，不改变 O0/O2 的已定义行为。

### 1.4 术语

| 术语 | 含义 |
| --- | --- |
| B0 | 任何 0.0.49 产品 lowering 改动前的四 profile 基线 |
| B1 | M1 字段/复制完成后的阶段报告 |
| B2 | M2 帧/调用完成后的阶段报告 |
| B3 | M3 浮点完成后的阶段报告 |
| Bf | M4 最终报告，用于 G13 性能与体积判定 |
| access fact | 类型宽度、字段 offset、紧凑布局、bool、端序与地址来源 |
| frame escape | 帧对象地址或内容可能被运行时、间接访问或外部代码观察 |
| saved mask | 函数实际使用并需要保存的 callee-saved 寄存器集合 |
| machine leaf | 最终机器码不调用其他函数、无需保存链接寄存器的叶函数 |
| trap fallback | 保留原始操作数后调用 helper 判定 strict/边界 trap 的路径 |
| dynamic insns | 固定 QEMU 执行配置下实际执行的 guest 指令数，是性能硬门禁指标 |
| reason code | 稳定、枚举化的后端优化决策或内部诊断代码 |

### 1.5 开放决策与冻结条件

以下事项在 M0 出口前必须关闭；未关闭时不得宣称文档冻结，也不得进入 M1。

| ID | 开放决策 | 冻结条件 | 未决时默认行为 |
| --- | --- | --- | --- |
| OD-01 | RISC-V32 F/D 是否纳入 0.0.49 | 四 profile FP 状态、ILP32 ABI 与平台执行方案可验证 | 显式后移，不自动并入 0.0.50 |
| OD-02 | 性能阈值与 workload 迭代规模 | B0 provenance、测量重复性和启动开销影响已验证，并记录阈值理由 | 仅作观测，不构成 G13 硬门禁 |
| OD-03 | 浮点 cast/操作硬件required 矩阵 | 按 opcode×类型×profile 明确“必须原生/允许 helper/本版不优化” | 未明确操作走 helper，且不进入硬件性能 workload |
| OD-04 | `tc-opt-report-v1` 字段类型、枚举数值与输出顺序 | schema 正负向测试、稳定排序和 CLI 组合规则通过 | 不发布报告接口 |
| OD-05 | dynamic insns 工具、解析器和 ELF 体积指标 | QEMU 版本/参数、计数解析、ELF 文本段/总大小与舍入规则可复现 | 性能/体积门禁失败关闭 |
| OD-06 | fixture manifest、子用例 ID 与契约追溯矩阵 | 每条 `CONTRACT` 至少映射一个测试或明确豁免 | 不得声明 fixture 完整 |

M0 冻结后修改上述事项必须重新评审计划和设计，不得通过放宽阈值、替换基线或增加例外
维持通过。

## 2. 质量目标与验收维度

### 2.1 正确性与性能目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| Q1 | 语言、51 opcode、80 码、公开 ABI、平台映射不变 | 既有契约、发布审计、差分 |
| Q2 | 字段 offset/size、紧凑布局、bool、端序不变 | 事实单测、结构体边界 fixture、VM/AOT |
| Q3 | 1/2/4/8 字节访问选择最小合法宽度 | 汇编形态、未对齐矩阵 |
| Q4 | 小 `copy` 保持值复制、padding、bool 与 checked shadow；`memmove` 保持重叠和既有检查 | `copy` 恒等/不同对象矩阵、`memmove` 重叠矩阵、VM/AOT |
| Q5 | 帧省略不改变 checked、悬垂、逃逸语义 | checked、对抗、混合递归 |
| Q6 | machine leaf 不保存链接寄存器 | 汇编形态、调用返回 |
| Q7 | 可省略帧不登记，不可省略帧正确登记 | 优化报告、运行时对象查询、BSS |
| Q8 | 只保存实际使用的 callee-saved 寄存器 | saved mask 单测、C/TC ABI |
| Q9 | 无 static slot 不加载 static base | 汇编形态、优化报告 |
| Q10 | outgoing 区按最大调用计划分配 | 栈预算、大参数、sret、递归 |
| Q11 | strict trap、canonical NaN、精确 underflow 与 trap span 不变 | 浮点边界 fuzz、VM/AOT、独立 Oracle |
| Q12 | M0 冻结后，结构体、调用、浮点 workload 达到性能目标 | 固定 dynamic insns 与 ELF 比较 |
| Q13 | M0 冻结后，单用例 ELF 文本段/总大小回退不超过 3% | 独立 ELF 解析，口径见 §6.1.2 |

### 2.2 性能门槛

所有比较使用相同 profile、构建模式、优化级别、fixture、输入、工具链和重复次数。下表为
`OPEN` 候选目标，M0 冻结前不构成 G13 硬门禁。冻结后硬门禁只使用确定性 dynamic insns；
墙钟时间、RSS 和 QEMU 耗时记录为观测值，不参与判定。

| workload | 对比 | 候选门槛 |
| --- | --- | --- |
| `struct.field` | B0→B1→Bf dynamic insns | ≥15% |
| `struct.copy` | B0→B1→Bf dynamic insns | ≥12% |
| `call.leaf` | B0→B2→Bf dynamic insns | ≥10% |
| `call.nested` | B0→B2→Bf dynamic insns | ≥6% |
| `float.normal.f32` | B0→B3→Bf，AArch64/ARM32/RISC-V32（若纳入） | ≥20% |
| `float.normal.f64` | B0→B3→Bf，AArch64/RISC-V32（若纳入） | ≥20% |
| 综合几何均值 | 所有适用 profile×workload 加速比 | ≥1.10× |
| 单用例体积回退 | B0→Bf ELF 文本段/总大小 | ≤3% |

百分比下降按 `(B0 - Bf) / B0` 计算，阶段出口使用对应阶段报告，G13 使用 Bf。综合几何均值
只对 M0 冻结的适用 profile×workload 对计算，加速比为 `B0 / Bf`，各对等权；ARM32 F64 与
未纳入的 RISC-V32 F/D 不参与，除此之外不得静默排除。

M0 采集 B0 后确认上述目标；若需调整，必须在 M0 冻结前完成并记录理由。M0 冻结后不得通过
修改 workload、降低重复次数、更换基线或放宽阈值来通过。ARM32 `float64` 不参与 F64 硬件
性能门槛，但必须保持软件语义与依赖隔离。

### 2.3 确定性目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| D1 | 相同输入产生相同 asm、ELF、flat 和优化报告 | 重复构建逐字节比较 |
| D2 | 跨根构建归一化后一致 | 既有确定性套件 |
| D3 | release/checked 分开报告 | 报告 schema 与测试标签 |
| D4 | reason code、函数顺序、字段顺序稳定 | JSON 规范化比较 |
| D5 | 随机 fuzz 使用固定种子并可复现 | seed、case id、最小化产物 |
| D6 | 外部工具缺失、schema 错误、基线缺失失败关闭 | 负向测试 |
| D7 | dynamic insns 在固定 QEMU 配置下重复一致 | 原始计数日志与解析结果比较 |

### 2.4 不得作为通过依据

- 单次 benchmark 或不同机器上的绝对时间；
- 只检查汇编包含某条指令，不检查控制流、ABI 和 trap；
- 只运行 AArch64 推断 ARM32/RISC-V32；
- 用 VM 通过替代 freestanding 平台执行；
- 用跳过 profile、放宽阈值或修改期望让测试通过；
- 把 strict trap fallback 或 `mod` helper 当作硬件正常路径性能；
- 用静态分析“无警告”替代语义和对抗测试。

## 3. 测试体系

### 3.1 层级

| 层级 | 目标 | 主要入口 |
| --- | --- | --- |
| 宿主单元 | 事实、布局、帧分析、报告 schema | `backend.opt_facts`、`backend.frame_analysis`、`backend.report` |
| 结构/汇编 | 指令宽度、section、prologue/epilogue、FPU 形态 | `backend.asm_shape` |
| 执行/差分 | VM↔AOT、四 profile、checked、平台 | `backend.execution`、`backend.frame_abi` |
| 浮点 fuzz | 位模式、边界、trap、NaN、underflow | `backend.float_fuzz` |
| 性能/体积 | workload、B0/B1/B2/B3/Bf、dynamic insns | `backend.perf` |
| 对抗 | 负向变异、失败关闭、错误事实 | `adversarial.backend_efficiency` |
| 发布 | 完整 CTest、G13、发布审计 | 既有 release/closeout 流程 |

### 3.2 套件布局

| 套件 | 覆盖 | 标签 |
| --- | --- | --- |
| `backend.opt_facts` | access fact、alignment、frame escape、浮点能力事实 | `unit`, `fast` |
| `backend.frame_analysis` | registry、frame pointer 候选、checked shadow | `unit`, `fast` |
| `backend.asm_shape` | 三后端汇编形态、prologue/epilogue、FPU 指令 | `conformance`, `aot`, `slow` |
| `backend.execution` | 字段/复制/未对齐/平台执行/差分 | `conformance`, `aot`, `slow` |
| `backend.float_fuzz` | F32/F64 边界、trap、NaN、underflow、fcsr | `conformance`, `aot`, `slow` |
| `backend.frame_abi` | 递归、sret、callee-saved、C/TC ABI、调试 | `conformance`, `aot`, `slow` |
| `backend.perf` | 固定 workload、阶段报告、dynamic insns 与体积门槛 | `toolchain`, `aot`, `slow` |
| `backend.report` | JSON schema、确定性、reason code、负向输入 | `unit`, `toolchain`, `fast` |
| `adversarial.backend_efficiency` | 错误宽度/布局/帧/浮点/报告/性能失败关闭 | `toolchain`, `aot`, `slow` |

新增测试必须注册到 CMake/CTest，并使用上述稳定名称。标签只能使用现有 preset 白名单，
不新增 `backend` 标签；`fast` 与 `slow` 互斥。实现时同步更新固定标签、测试计数、CI/ASan/
Release 配置和既有汇编断言。

### 3.3 fixture 与 case id

- fixture 根目录：`tests/fixtures/backend_efficiency/`。
- 目录组 case id 采用 `TC-BE-0001` 起编号，与附录 A 一一对应；一个目录可包含多个子用例。
- 子用例 id 采用 `TC-BE-0001.01`、`TC-BE-0001.02` 等形式，由 manifest 显式枚举，不得靠目录遍历
  推断覆盖。
- 每个子用例记录 profile、构建模式、checked、debug、优化级别、stdin、stdout、退出码、trap、
  结构断言、期望来源和对应契约 ID。
- 随机 fuzz 额外记录 seed、操作数位模式、最小化后的 TC 源码、profile、优化报告和 VM/AOT 输出。
- 删除或修改 fixture 必须同步 manifest、侧车、traceability 和附录 A；M0 冻结 manifest schema。

### 3.4 期望值来源

| 期望类别 | 权威来源 |
| --- | --- |
| 字段布局、紧凑布局、bool、端序 | 语言标准、SEM 产生的 `TcStructDef` 与独立 Python Oracle |
| trap、NaN、underflow、优先级 | 语言标准、VM、既有 helper 与独立位模式 Oracle |
| ABI、callee-saved、sret | AAPCS64/AAPCS32/RISC-V ABI 与 C/TC 互操作 |
| 性能 | 同环境 B0/阶段/Bf 的确定性 dynamic insns |
| 体积 | 独立 ELF 解析，不使用 `tc-aot` 自报大小 |
| 报告 | `tc-opt-report-v1` 与稳定枚举；计数另由独立汇编/符号/依赖审计交叉验证 |

`backend.opt_facts`、`backend.frame_analysis` 和优化报告是被测消费者/验证器，不是自身期望
值的权威来源。

### 3.5 结构覆盖清单

- 每个 workload 类别至少一个固定 fixture；
- 每个 profile 至少覆盖字段、复制、调用、浮点、checked 和调试；
- 每条 `CONTRACT` 分配稳定契约 ID，并映射至少一个测试 ID 或明确豁免；
- 每个负向变异至少被一个结构性质测杀死；
- 1/2/4/8 字节字段、紧凑布局、bool、端序和未对齐组合显式登记；
- 叶/非叶、可省略/不可省略 registry、saved mask 0/非 0、outgoing 0/非 0 显式登记；
- F32/F64 正常、strict 和所有特殊位模式显式登记；soft 能力只要求宿主能力表单测，当前
  不存在 soft runtime profile，不得据此虚构平台执行覆盖；
- 未覆盖项必须列出，不得静默填充。

## 4. 阶段划分总览

| 阶段 | 名称 | 主要开发交付 | 主要测试交付 | 门禁 |
| --- | --- | --- | --- | --- |
| M0 | 能力、基线与冻结验证 | 能力矩阵、workload、B0、reason code、报告 schema | 事实单测骨架、fixture 验证、基线工具 | M0 退出 |
| M1 | 字段访问与小结构体复制 | 宽度选择、未对齐策略、1–16 字节内联复制 | 汇编、重叠、紧凑布局/bool/endian/checked、差分 | M1 退出 |
| M2 | 栈帧与调用快速路径 | 帧逃逸、内联帧表、saved mask、叶函数、base 省略、outgoing | ABI、递归、栈边界、调试、报告 | M2 退出 |
| M3 | 浮点硬件快速路径 | AArch64/ARM32 F32、RISC-V32 F/D（M0 冻结）、strict fallback、FPU 状态 | 浮点 fuzz、trap/NaN/underflow、平台执行 | M3 退出 |
| M4 | 集成、性能与对抗 | 四 profile 回归、报告与文档 | 完整 CTest、性能/体积、确定性、对抗、G13 | G13 |

阶段是依赖顺序，不是日历顺序；前一阶段未通过不得进入下一阶段。

## 5. 各阶段开发与测试

### M0：能力、基线与冻结验证

**进入条件**：范围、能力矩阵、workload 与验收口径已确认。

**开发交付**：

- 建立 `target_caps`、`opt_facts` 与 `frame_analysis` 的接口和单元测试骨架；
- 冻结四 profile 能力矩阵、workload、case id、reason code 和报告 schema；
- 确认 RISC-V32 F/D 纳入 0.0.49；若无法满足 FP 状态/ILP32 契约，则修订设计并显式后移；
- 扩展性能工具，采集四 profile B0、dynamic insns 和独立 ELF 数据；
- 登记 fixture、侧车与 traceability；
- 表达结构断言，允许在旧实现上失败。

**测试活动**：

- 验证全部 fixture 的静态与运行期望；
- 验证 B0 的 asm/ELF/flat/报告重复构建逐字节一致；
- 验证固定 QEMU 配置下 dynamic insns 重复一致；
- 验证报告 schema、字段顺序和 reason code 枚举；
- 确认 ARM32 F64 保持软件路径，AArch64 F32/F64 与 RISC-V32 F/D 的候选范围。

**出口准则**：B0 可复现；fixture 完整；能力矩阵、schema、性能口径和 reason code 冻结。
M0 可新增不参与 lowering 的接口和测试骨架，但不得改变既有产品 lowering 行为或生成指令。

### M1：字段访问与小结构体复制

**进入条件**：M0 通过。

**开发交付**：

- 实现字段宽度、offset、紧凑布局、bool、端序和地址来源事实；
- AArch64 使用最小合法宽度，消除 1/2/4/8 字节字段的字节拆裂；
- ARM32 使用 1/2/4 字节未对齐访问和保持端序的 8 字节策略；
- RISC-V32 实现对齐快路径与不对齐字节回退，不引入同步异常处理器；
- 对 1–16 字节小结构体 `copy` 实现保持值语义的内联；
- 保存 B1。

**测试活动**：

- 1/2/4/8 字节字段的汇编形态；
- 紧凑布局、bool、端序、跨字段边界和未对齐地址；
- 小 `copy` 的恒等、不同对象/字段、padding、bool、checked `define_range` 与 VM/AOT differential；
- `memmove` 继续 helper 的重叠、越界、悬垂和未初始化读取；
- RISC-V 字节回退的端序、对齐检查和异常状态；
- B0→B1 性能与体积比较。

**出口准则**：字段访问与复制语义零回归；`struct.field` 至少下降 15%，`struct.copy`
至少下降 12%；单用例体积回退不超过 3%。

### M2：栈帧与调用快速路径

**进入条件**：M1 通过。

**开发交付**：

- 实现保守帧逃逸分析和 registry/frame pointer 候选；
- 合并私有帧表数据布局，内联不可省略帧的 push/pop；
- 由后端 `frame_plan` 计算 saved mask、machine leaf、base 需求和 outgoing budget；
- 可省略帧不登记，不可省略帧保持对象表与 checked shadow 契约；
- 叶函数不保存 `lr/ra`；无 static slot 不加载 static base；
- 按最大调用计划一次预留 outgoing 区；
- 扩展优化报告并保存 B2。

**测试活动**：

- 帧逃逸、悬垂、间接访问、运行时对象查询；
- checked shadow 与 `TC_RE_ADDR_UNAVAILABLE`；
- `D-1`、`D`、`D+1` 递归和调用深度；
- C/TC 双向调用、sret、by-reference、大参数、栈对齐；
- callee-saved 预置特殊值并逐寄存器验证；
- GDB 断点、单步、源码行、函数名、backtrace；
- B1→B2 性能、栈预算和 BSS 比较。

**出口准则**：ABI、checked、调试和递归零回归；`call.leaf` 至少下降 10%，`call.nested`
至少下降 6%；栈预算、帧表和帧登记断言通过。

### M3：浮点硬件快速路径

**进入条件**：M2 通过。

**开发交付**：

- AArch64 F32/F64 原生算术、比较、符号位一元运算和可证明 cast；
- ARM32 F32 使用 `s0-s15`/`d0-d7`；F64 保持软件 helper；
- RISC-V32 F32 使用 F 扩展，F64 使用 D 扩展，保持 ILP32 soft-float ABI（若 M0 纳入）；
- strict/边界路径保留原始操作数后调用既有 helper oracle；
- 保持 canonical NaN、异常优先级、trap span 和精确 underflow；
- 禁止 FMA、FTZ、DAZ，保持或恢复默认舍入；
- 报告 `native_float_ops`、`software_arithmetic_ops`、`trap_fallbacks` 与
  `helper_fallbacks`，保存 B3。

**测试活动**：

- 正常数值、零、Inf、sNaN、qNaN、非规格数；
- overflow、underflow、div-zero、invalid 和 strict trap；
- `tininess-after-rounding` 与精确非规格数；
- strict 探测前后原始操作数、NaN 位模式和 FP 状态；
- VM↔AOT、四 profile 平台执行、FPCR/FPSCR/fcsr；
- ARM32 `d8-d15` 不使用与 F64 无 D 寄存器审计；
- RISC-V `mstatus.FS`、`fcsr` 和默认舍入；
- 浮点 fuzz 固定种子、最小化和复现；
- B2→B3 性能与体积比较。

**出口准则**：适用 profile 的正常硬件路径 `software_arithmetic_ops=0`；F32/F64 workload
在适用后端均至少下降 20%；特殊位模式、trap、ABI 和平台状态零回归。

### M4：集成、性能与对抗

**进入条件**：M3 通过。

**开发交付**：修复四 profile 回归，完成报告、文档、计数、CHANGELOG 和 G13 记录。

**测试活动**：

- 完整 CTest，无 FAIL、无 SKIP；
- 四 profile release/checked、VM↔AOT、平台、ABI、调试和确定性；
- B0→B1→B2→B3→Bf 性能、体积、观测时间和回退分析；
- 普通构建与 ASan/UBSan 的宿主单元测试；
- 负向变异：错误宽度、忽略紧凑布局/bool/端序、错误对齐、`copy` 值语义/padding/bool 错误、帧错误省略、
  saved mask 遗漏、outgoing 低估、叶函数误判、软件算术冒充硬件、FMA/FTZ/DAZ、strict trap
  丢失、underflow 误判、报告字段漂移；
- 发布审计和 `docs.cleanup`。

**出口准则**：第 7 节 G13 条件全部满足；所有变异被杀死；四 profile 无语义回归；未通过前
不得进入后续优化阶段。

## 6. 专项测试设计

### 6.1 workload 与性能测量

固定 workload：

| workload | 内容 | 主要阶段 |
| --- | --- | --- |
| `struct.field` | 1/2/4/8 字节直接字段读写、紧凑布局、bool、端序 | M1 |
| `struct.copy` | 1–16 字节小结构体 `copy` 内联路径 | M1 |
| `call.leaf` | 最终机器码无 TC/helper/trap 调用的叶子函数 | M2 |
| `call.nested` | 多层调用、sret、大参数、递归 | M2 |
| `float.normal.f32` | 正常 F32 原生算术/比较/OD-03 冻结的必须原生 cast | M3 |
| `float.normal.f64` | 正常 F64 原生算术/比较/OD-03 冻结的必须原生 cast | M3 |
| `float.boundary` | NaN/Inf/非规格数/overflow/underflow/trap | M3 |
| `checked.frame` | 帧省略、逃逸、shadow、间接访问 | M2/M4 |

大结构体 `copy`、`memmove`、未知地址回退和 helper cast 只作为正确性、依赖闭包与失败路径
覆盖，不进入对应性能 workload 的 dynamic insns 计数。重叠语义由独立矩阵验证，不得与
`struct.copy` 的内联快路径混合计量。

测量规则：

- 硬门禁使用 `dynamic_insns`。它是 QEMU guest 指令数量的代理指标，不等同真实周期、缓存
  行为或墙钟时间；文档不得把它表述为完整“执行效率”证明。
- M0 冻结 QEMU 版本、插件或日志参数、解析器和原始日志格式。若使用 TCG `insn` 插件，必须
  固定插件 API/构建方式；若使用 `-singlestep -d exec -D <log>`，必须验证 `Trace` 记录计数。
- 计数覆盖固定镜像的完整执行。M0 必须冻结每个 workload 的迭代次数，并验证启动/运行时可占
  比例低于冻结上界，避免启动开销淹没优化效果。
- 相同配置重复计数必须一致；原始日志、解析结果和产物摘要一并保存。墙钟时间、RSS 和 QEMU
  耗时只作观测。
- 性能 JSON 由独立测试工具生成，编译器优化报告只解释 lowering，不得替代测量工具。
- 性能与体积分开判定，不以体积下降抵消语义失败。
- 工具链、QEMU、fixture 或测量脚本变化必须重新采集 B0，不得混比。

### 6.1.1 基线 provenance

B0 必须绑定不可变基线 manifest，至少包含：`v0.0.48` tag/完整 commit、源码与 fixture 哈希、
clang/llvm-ar/lld/QEMU/gdb 版本、profile、构建模式、checked/debug/O0/O2、QEMU 参数、测量
脚本版本、产物 SHA-256 和原始计数日志摘要。B1/B2/B3/Bf 报告必须引用父报告摘要和对应提交，
只追加不覆盖。缺少 provenance 的性能或体积报告不得进入 G13。

### 6.1.2 体积口径

- `text_bytes`：ELF 中带 `SHF_EXECINSTR` 的已分配 section 的 `sh_size` 之和，不含调试 section。
- `file_bytes`：ELF 文件总字节数；`flat_bytes` 可作补充观测。
- release/checked、debug/非 debug 分开报告；体积门禁只使用 release、非 debug 产物。
- 3% 比较使用整数有理式 `100 * (Bf - B0) <= 3 * B0`，不先做百分比舍入。M0 必须冻结最小
  分母或绝对字节容差，避免小用例被对齐放大；未冻结前该门槛不生效。

### 6.2 access fact 与汇编形态

- 字段宽度必须来自类型与 `TcStructDef`，不得从指针或自然对齐推断；
- 1 字节字段不得出现更宽 load/store；
- 2/4/8 字节字段在目标允许时不得拆成字节；
- 紧凑布局字段不得按自然对齐访问；
- bool 写入必须归一化，读取不得把非 0/1 位模式当作未定义；
- 端序跨字段、跨结构和未对齐地址必须与 VM 一致；
- 汇编断言同时检查指令、寄存器、控制流和 section，不只做字符串包含。

### 6.3 未对齐与重叠

- AArch64 两 profile 分别验证已知 TC 内存的未对齐访问；
- ARM32 验证 1/2/4 字节未对齐访问和 8 字节端序；
- RISC-V32 验证对齐检查、原生快路径、字节回退和 fallback 不再触发异常；
- 外部指针、设备区域和不确定来源地址保持保守 helper 回退；
- 小 `copy` 对恒等、不同对象/字段、padding 和 bool 组合保持值复制语义；
- `memmove` 对前、后、相同、部分重叠和边界组合与既有 runtime 一致；
- checked 路径在越界、悬垂和未定义字节上保持语言 trap/UB 分离。

### 6.4 帧、调用与 ABI

- 直接局部标量访问且无逃逸：registry 可省略；
- 地址逃逸、可能查询该帧对象地址的运行时访问、checked shadow、间接访问、对象边界不确定：
  registry 必须保留；
- machine leaf 不保存链接寄存器，非叶函数按 ABI 保存；
- saved mask 只包含实际使用且需要保存的 callee-saved；
- 无 static slot 不加载 static base；
- outgoing 区覆盖最大调用计划、helper、sret、by-reference、对齐和递归；
- `D-1` 成功、`D` 成功、`D+1` 在正确调用点 trap；
- C 调用者预置 callee-saved 特殊值，返回后逐寄存器验证；
- GDB 断点、单步、源码行、函数名和 backtrace 通过。

### 6.5 浮点语义与 FPU 状态

- OD-03 冻结为“必须原生”的 F32/F64 操作在适用 profile 使用硬件；ARM32 F64 保持软件 helper；
- `mod` 保持 helper，单独计入 `helper_fallbacks`；
- 未证明场景必须正确回退；`trap_fallbacks` 单独报告且不混入正常软件算术，但调用次数不作
  独立通过 oracle；
- canonical NaN、异常优先级、trap span 和 `tininess-after-rounding` 与 VM 一致；
- 精确非规格数不触发 underflow；
- 禁止 FMA、FTZ、DAZ，保持默认舍入；
- AArch64 只使用 `v0-v7`；ARM32 只使用 caller-saved VFP；RISC-V32（若纳入）验证
  `mstatus.FS`、`fcsr` 和 cast 的 RTZ 临时状态；
- FP 状态由独立 C harness、调试器或平台探针观察，M0 冻结观察者和保存/恢复范围；
- soft 能力只要求宿主能力表回退单测；当前没有 soft runtime profile，不虚构平台覆盖。

### 6.6 报告、诊断与失败关闭

- JSON schema 为 `tc-opt-report-v1`，字段和 reason code 稳定；
- 报告包含 profile、优化级别、checked、debug、函数、registry、frame pointer、leaf、
  saved mask、outgoing、浮点计数和 reasons；
- `frame_registry` 只允许 `omitted`、`inline` 或 `helper`；
- 相同输入重复生成逐字节一致；跨根构建归一化后一致；
- 非法 schema、缺失字段、未知 reason code、错误排序均失败关闭；
- 宿主内部契约错误退出 71，报告文件 I/O 失败退出 70；
- 内部诊断包含 reason code、profile、函数和阶段，不包含随机地址；
- 报告不得进入目标运行时，不得改变语言诊断集合。
- 报告计数只作解释；G13-C 必须由独立汇编、符号和依赖闭包审计交叉验证。
- 测试 `--opt-report` 与 `--emit=asm|obj|elf|flat`、`--debug`、`--checked`、O0/O2 的组合，
  以及部分检查拒绝、stderr 单文档顺序、显式路径原子发布和别名拒绝。

### 6.7 checked、调试与确定性

- 可省略 registry 的直接访问不得产生伪 `TC_RE_ADDR_UNAVAILABLE`；
- 逃逸后的间接访问正确查询对象并 trap；
- 内联复制保持 checked defined-byte shadow；
- release/checked 分开报告，不互比大小；
- 重复 asm/ELF/flat/报告构建逐字节一致；
- 跨根构建归一化后一致；
- 外部工具缺失、基线缺失、schema 错误和符号歧义失败关闭；
- `--debug` 不改变非 debug 代码字节，非叶函数保留 backtrace 所需 frame pointer。

### 6.8 对抗验证

每个变异必须在 `.tmp/` 私有副本中进行，并由对应结构性质测杀死。禁止用删除测试、放宽
阈值或跳过 profile 的方式让变异通过。

| 变异 | 必须被杀死的测试 |
| --- | --- |
| 字段宽度放大或缩小 | `backend.opt_facts`、`backend.asm_shape` |
| 忽略紧凑布局/bool/端序 | `backend.execution`、VM/AOT |
| RISC-V 字节回退再次未对齐 | 平台执行、异常状态测试 |
| 小 `copy` 破坏值语义、padding 或 bool | `copy` 恒等/不同对象矩阵、checked |
| `memmove` 重叠顺序错误 | `memmove` 前向/后向/部分重叠矩阵 |
| 帧错误省略 | checked、运行时对象查询、对抗 |
| saved mask 遗漏 | C/TC ABI、callee-saved 预置值 |
| outgoing 低估 | 栈预算、大参数、递归 |
| 叶函数误判 | 汇编形态、调用返回 |
| 当前 profile 正常路径调用软件算术 | 优化报告、依赖审计 |
| 引入 FMA/FTZ/DAZ | 汇编扫描、浮点 fuzz |
| strict trap 丢失 | 浮点边界、trap span |
| underflow 使用错误 tininess | 位模式 Oracle、fuzz |
| 报告字段或 reason code 漂移 | schema、确定性、负向测试 |

### 6.9 四 profile 矩阵

| 验证项 | AArch64 Linux user | AArch64 baremetal | ARM32 baremetal | RISC-V32 baremetal |
| --- | --- | --- | --- | --- |
| 字段宽度与未对齐 | 必做 | 必做 | 必做 | 必做 |
| 小 `copy`/`memmove` | 必做 | 必做 | 必做 | 必做 |
| 帧/调用/ABI | AAPCS64 | AAPCS64 | AAPCS32/ILP32 | RISC-V ILP32 |
| F32 硬件 | 必做 | 必做 | VFP | M0 冻结；纳入后 F 扩展必做 |
| F64 路径 | 必做 | 必做 | 软件 helper | M0 冻结；纳入后 D 扩展必做 |
| strict/NaN/underflow | 必做 | 必做 | 必做 | 必做 |
| checked/差分 | 必做 | 必做 | 必做 | 必做 |
| 调试/GDB | 必做 | 必做 | 必做 | 必做 |
| 确定性/性能/体积 | 必做 | 必做 | 必做 | 必做 |

freestanding 目标运行时不由宿主 ASan/UBSan 直接执行；主要由 QEMU、平台测试、结构审计和
对抗测试覆盖，并在 G13 记录中说明 sanitizer 边界。

## 7. G13 门禁与出口准则

### 7.1 通用门禁

| 门禁 | 内容 | 判定 |
| --- | --- | --- |
| G13-A 契约 | 语言/opcode/80 码/公开 ABI/平台映射不变 | 既有契约与发布审计 |
| G13-B 语义 | 字段、复制、帧、调用、浮点、checked 零回归 | 完整 CTest 与差分 |
| G13-C 能力 | 适用 profile 正常 F32/F64 走硬件；ARM32 F64 保持软件 | 优化报告 + 独立汇编/符号/依赖审计 + 平台执行 |
| G13-D 浮点 | canonical NaN、strict trap、underflow、无 FMA/FTZ/DAZ | fuzz、位模式、trap span |
| G13-E 性能 | §2.2 全部 deterministic dynamic insns 阈值 | §6.1 测量规范、B0/阶段/Bf JSON 与原始日志 |
| G13-F 体积 | 单用例 ELF 文本段/总大小回退不超过 3% | §6.1.2 独立 ELF 解析 |
| G13-G 工程 | 无 SKIP、报告稳定、对抗通过、宿主消毒器通过；freestanding 由平台/结构/对抗覆盖 | CTest/变异/单元报告 |
| G13-H 文档 | 版本、计数、CHANGELOG、门禁与 docs.cleanup | 发布审计/文档检查 |

### 7.2 退出准则

- M0–M4 全部完成；
- 字段访问、小 `copy`、帧/调用和适用浮点快速路径符合设计；
- ARM32 F64 保持软件实现；RISC-V32 F/D 按 M0 冻结结果完成或显式后移；
- 适用正常路径 `software_arithmetic_ops=0`；`mod` 单独计入 `helper_fallbacks`；
- 未证明场景正确回退；报告中的 fallback 计数与独立审计一致，但不以特定 helper 调用次数作为通过条件；
- 四 profile 差分、checked、确定性、ABI、平台、调试和发布审计通过；
- 性能和体积门槛全部通过，无例外；
- 负向变异全部被杀死；
- G13 一页记录写入 `docs/gates/TC-G13门禁报告-0.0.49.md`。

### 7.3 缺陷等级

| 等级 | 定义 | 处理 |
| --- | --- | --- |
| SEV-1 | 语义/ABI/诊断/接受集/trap/浮点/差分偏差 | 阻塞 G13，必须修复 |
| SEV-2 | 结构覆盖缺失、profile/平台/错误路径未测 | 阻塞 G13，补齐 |
| SEV-3 | 确定性、资源失败、测试误判、性能或体积门槛未达标 | 阻塞 G13，修复或回退 |
| SEV-4 | 文档、计数、链接或可维护性 | 门禁前修复 |

### 7.4 证据清单

- 不可变 B0 基线 manifest、四 profile B1/B2/B3/Bf 性能/体积 JSON、原始计数日志与产物摘要；
- fixture manifest、目录组/子用例 id、侧车期望、契约 ID 与 traceability；
- access fact、帧分析、saved mask、outgoing 和报告 schema 单测；
- 三后端汇编形态、未对齐、`copy`/`memmove` 和平台执行报告；
- 独立的浮点 helper/硬件路径汇编、符号与依赖闭包审计；
- 浮点边界 fuzz、trap span、NaN/underflow/FP 状态证据及观察者说明；
- 四 profile 差分、checked、确定性、ABI、调试结果；
- 宿主单元普通构建与 ASan/UBSan 结果；
- 对抗变异、发布审计、`docs.cleanup` 与签名 G11 证据。

## 8. 可追溯性

### 8.1 路线图 → 工作包 → 测试

| 路线图要求 | 阶段/工作包 | 主要证据 |
| --- | --- | --- |
| M0 范围冻结 | M0 | 能力矩阵、B0、schema、fixture |
| M1 struct-access | M1 | `backend.opt_facts`、`backend.asm_shape`、`backend.execution` |
| M2 frame/call | M2 | `backend.frame_analysis`、`backend.frame_abi` |
| M3 float hardware | M3 | `backend.float_fuzz`、`backend.execution` |
| M4 验证与发布 | M4 | `backend.perf`、`backend.report`、完整 CTest、G13 |

### 8.2 设计契约 → 测试

| 契约 ID | 设计契约 | 测试入口 |
| --- | --- | --- |
| BE-C-001 | 语言、opcode、80 码、公开 ABI、平台映射不变 | 既有契约、发布审计、S7–S10 |
| BE-C-010 | 字段宽度、紧凑布局、bool/endian、未对齐 | `backend.opt_facts`、`backend.asm_shape`、`backend.execution` |
| BE-C-020 | `copy` 值语义与 `memmove` 重叠/检查 | `backend.execution`、checked |
| BE-C-030 | 帧逃逸、registry、checked shadow | `backend.frame_analysis`、`backend.frame_abi` |
| BE-C-031 | saved mask、base、outgoing、machine leaf | `backend.frame_abi`、C/TC ABI、栈预算 |
| BE-C-040 | 浮点硬件路径、trap、NaN、underflow | `backend.float_fuzz`、`backend.execution`、独立审计 |
| BE-C-041 | FP 平台/ABI 状态保存与恢复 | 独立 C harness/调试器/平台探针 |
| BE-C-050 | 报告 schema、reason code、确定性 | `backend.report`、`determinism.s11` |
| BE-C-060 | 性能与体积 | `backend.perf`、独立 ELF/计数解析 |
| BE-C-070 | 构建、section、链接、GC 与依赖隔离 | `conformance.s11_artifact`、`determinism.s11`、`toolchain.runtime_layout` |

每条契约的测试映射必须细化到测试 ID；豁免只能在 M0 manifest 中显式登记理由，不得静默缺失。

### 8.3 fixture 追溯

`tests/fixtures/backend_efficiency/manifest.json` 将目录组 case id 和子用例 id 映射到源码、
侧车、profile/构建模式、契约 ID 和测试 ID；M0 冻结 schema 并登记覆盖入口，M4 审计全部
子用例在四 profile 上的执行与结构断言。删除或修改 fixture 必须同步 manifest、侧车期望、
traceability 与本计划附录 A。

## 9. 配置与环境矩阵

| 维度 | 取值 | 用途 |
| --- | --- | --- |
| profile | 四 AOT profile | 全量门禁 |
| W | 32/64 | VM 静态/运行时回归；产物分档案 |
| 构建 | release/checked | 分开报告，不互比大小 |
| 优化 | O0/O2 | 同一后端 lowering 的语义与确定性回归 |
| 消毒器 | host ASan/UBSan | 宿主事实、帧分析、报告与工具 |
| 执行 | VM/QEMU | 同档案差分与裸机平台 |
| 工具 | clang、llvm-ar、ld.lld、llvm-nm/readelf、QEMU、gdb | 构建、结构解析、平台与调试 |
| 性能环境 | 固定 QEMU 版本/参数、测量脚本版本、固定输入与工作目录 | dynamic insns 可复现 |

环境固定：`LC_ALL=C`、`LANG=C`、`TZ=UTC`、固定 stdin、固定工作目录、禁网络。报告记录
profile、构建模式、checked、debug、优化级别、工具链版本、QEMU 版本、case id、seed 和性能
环境。墙钟时间、RSS 与 QEMU 耗时只作观测。

### 9.1 验收命令

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build

ctest --test-dir .tmp/build --output-on-failure \
  -R '^backend\.(opt_facts|frame_analysis|report)$'

ctest --test-dir .tmp/build --output-on-failure \
  -R '^backend\.(asm_shape|execution|float_fuzz|frame_abi)$'

ctest --test-dir .tmp/build --output-on-failure \
  -R '^backend\.perf$'

ctest --test-dir .tmp/build --output-on-failure \
  -R '^(conformance\.s(7|8|9|10|11)_|determinism\.s(7|8|9|10|11)|release\.(t6_repro|s10_audit|layout))'

ctest --test-dir .tmp/build --show-only=json-v1

cmake -S . -B .tmp/build-asan -DCMAKE_C_COMPILER=clang \
  -DCMAKE_C_FLAGS="-fsanitize=address,undefined -fno-sanitize-recover=undefined -g" \
  -DCMAKE_EXE_LINKER_FLAGS="-fsanitize=address,undefined"
cmake --build .tmp/build-asan
ASAN_OPTIONS=detect_leaks=1:halt_on_error=1 \
  UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1 \
  ctest --test-dir .tmp/build-asan --output-on-failure \
  -R '^backend\.(opt_facts|frame_analysis|report)$'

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

此外必须执行 `AGENTS.md`“收尾工作”第 6 步列出的全部静态用例表、fuzz、golden、traceability
与文档检查；聚焦命令不能替代完整清单。

## 10. 交付物、评审与变更控制

### 10.1 交付物

| 交付物 | 内容 |
| --- | --- |
| 开发测试计划 | 本文 |
| 后端执行效率设计 | 事实、模块、lowering、帧/调用、浮点、报告与风险 |
| fixture 语料 | `tests/fixtures/backend_efficiency/` 与 manifest |
| 基线与阶段报告 | 不可变 B0 manifest、B1/B2/B3/Bf JSON、原始计数日志与产物摘要 |
| 测试套件 | 新增 CTest 与既有回归 |
| G13 记录 | 一页结论、范围、证据、复现命令、限制 |
| 版本文档 | README/AGENTS/src/tests/docs map/CHANGELOG/发布审计 |

### 10.2 评审

- 计划评审：范围、质量目标、阶段、测试体系、G13 门槛；
- 设计评审：共享事实、后端能力、帧分析、lowering、浮点与报告；
- fixture 评审：期望来源、侧车、case id、traceability；
- 性能评审：B0/阶段/Bf、dynamic insns、体积和回退决策；
- 门禁评审：四 profile 结果、对抗、调试、发布审计。

### 10.3 变更控制

- 计划变更：影响范围、阶段或验收门槛时，先修订计划并重新冻结；
- 设计变更：影响事实、模块、能力、helper、栈、浮点或报告时，先修订设计并同步计划测试映射；
- fixture 变更：同步 manifest、侧车、traceability 与附录 A；
- 禁止通过放宽阈值、增加例外、跳过 profile 或修改期望来让门禁通过；
- 0.0.49 不改变标准、opcode、80 码、公开 ABI 或平台映射的语义条款。

## 附录 A：fixture 目录与期望

| case id | 目录 | 期望 |
| --- | --- | --- |
| `TC-BE-0001` | `struct_fields/` | 1/2/4/8 字节字段、紧凑布局、bool、端序自检；正常退出 |
| `TC-BE-0002` | `struct_unaligned/` | 四 profile 未对齐字段读写与 VM 一致；正常退出 |
| `TC-BE-0003` | `copy_small/` | 1–16 字节 `copy` 的恒等、不同对象/字段、padding、bool 与 checked；正常退出 |
| `TC-BE-0004` | `memmove_fallback/` | `memmove` 保持 helper、重叠与 checked 语义；正常/trap 分侧车 |
| `TC-BE-0005` | `frame_omit/` | 无逃逸局部帧不登记；报告 `frame_registry=omitted` |
| `TC-BE-0006` | `frame_escape/` | 地址逃逸后帧登记并正确查询/trap |
| `TC-BE-0007` | `call_leaf/` | machine leaf 不保存 `lr/ra`；正常返回 |
| `TC-BE-0008` | `call_nested/` | 多层调用、sret、大参数、outgoing 预算；正常返回 |
| `TC-BE-0009` | `call_recursion_d/` | 深度 `D-1`、`D` 成功；`D+1` 在正确调用点 trap |
| `TC-BE-0010` | `callee_saved/` | C/TC 双向调用后 callee-saved 保持 |
| `TC-BE-0011` | `float_normal_f32/` | 适用 profile F32 硬件正常路径；`software_arithmetic_ops=0` |
| `TC-BE-0012` | `float_normal_f64/` | AArch64/RISC-V32（若纳入）F64 硬件；ARM32 F64 helper；报告分开断言 |
| `TC-BE-0013` | `float_special/` | NaN/Inf/零/非规格数/overflow/underflow 位模式一致 |
| `TC-BE-0014` | `float_strict_trap/` | strict trap 优先级、span、FP 状态和 fallback 计数正确 |
| `TC-BE-0015` | `checked_frame/` | registry 省略/逃逸/shadow/间接访问 checked 语义正确 |
| `TC-BE-0016` | `debug_frame/` | GDB 断点、单步、源码行、函数名、backtrace |
| `TC-BE-0017` | `opt_report/` | JSON schema、确定性、reason code 和负向输入 |
| `TC-BE-0018` | `perf_workloads/` | 固定 workload、dynamic insns、ELF 文本段/总大小与阶段报告 |
