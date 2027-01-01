# TC 0.0.49 开发测试计划

本文按三层组织：§1–§5 规定开发范围、质量目标、测试体系与阶段计划；§6–§10 规定专项测试、
G13 门禁、追溯、环境与交付；附录 A 只列 fixture 目录与期望。模块边界、访问事实、帧/调用、
浮点、报告与错误模型等详细设计见
[TC 后端执行效率设计 0.0.49](../designs/TC后端执行效率设计-0.0.49.md)。本文不改变语言标准、公开 ABI
或平台区映射。

## 0. 文档定位

- 基线分支：`tc-0.0.49`。
- 文档状态：已冻结；M0a–M4 开发完成，G13 PASS；v0.0.49 已正式发布。
- 交付基线：0.0.48 工具链与运行时模块化，G0–G12 已通过。
- 工具链版本目标：`0.0.49`；语言版本保持 `0.0.46`；契约版本保持 `1`。
- 验收门禁：G13。
- 本文是开发测试计划，不是详细设计；实现契约以后端执行效率设计文档为准，语言语义仍以
  [TC 语言及编译器标准 0.0.46](../standards/TC语言及编译器标准-0.0.46.md) 为唯一权威。

### 0.1 规范分层

本文遵循[设计说明书](../designs/TC后端执行效率设计-0.0.49.md) §0.1 的 `CONTRACT`/`GUIDANCE`/
`EVIDENCE` 分层：

- 出口准则、G13、语义/ABI/退出码和最终报告契约是 `CONTRACT`；
- 测试入口、workload、fixture、原始计数日志和报告是 `EVIDENCE`；
- 模块名、分析算法、lowering 序列和工具方案是 `GUIDANCE`，不单独构成失败；
- 0.0.49 不再保留 `OPEN` 验收项；M0a 只验证已冻结决策，不改变范围、阈值或报告契约。

## 1. 范围、依据与原则

### 1.1 范围

| 范围 | 内容 |
| --- | --- |
| 能力与基线 | 四 profile 后端私有能力矩阵、固定 workload、B0、reason code、报告契约 |
| 字段/复制 | 1/2/4/8 字节宽度、紧凑布局、bool、端序、未对齐、1–16 字节 `copy` |
| 帧/调用 | 保守逃逸、内联帧表、saved mask、machine leaf、base 省略、outgoing 预算 |
| 浮点 | AArch64 F32/F64、ARM32 F32、RISC-V32 F/D、strict fallback、FP 状态 |
| 报告 | `tc-opt-report-v1`、稳定 reason code、确定性与失败关闭 |
| 验证 | 汇编形态、未对齐、重叠、浮点 fuzz、`D`/递归/ABI、checked、调试、确定性、性能、对抗 |
| 交付 | 0.0.49 版本、G13 记录、文档/测试计数/CHANGELOG 同步 |

不覆盖：语言特性、opcode/诊断码增删、公开 ABI 变化、SSA/regalloc/内联、向量化、标准库、
RTOS、C 互操作、ARM32 `float64` 硬件化、RISC-V 未对齐同步异常处理器、静态 fnptr 根元数据、
packed/sparse flat。

### 1.2 依据

| 依据 | 用途 |
| --- | --- |
| [TC 开发目标规划 0.0.51–0.0.61](TC开发目标规划-0.0.51-0.0.61.md) | 后续版本排期；0.0.49 已交付目标与验收以本计划为准 |
| [TC 后端执行效率设计 0.0.49](../designs/TC后端执行效率设计-0.0.49.md) | 能力、模块、lowering、帧/调用、浮点、报告与错误模型 |
| [TC 语言及编译器标准 0.0.46](../standards/TC语言及编译器标准-0.0.46.md) | 语义、51 opcode、80 码、trap、ABI 与平台要求 |
| [TC 原生编译器设计说明书 0.0.46](../designs/TC原生编译器设计说明书-0.0.46.md) | IR、运行时、后端与验证架构 |
| [TC 运行时模块化设计 0.0.48](../designs/TC运行时模块化设计-0.0.48.md) | 模块边界、私有 helper、section、GC、帧表与 arena 基线 |
| [TC 开发调试工具链 0.0.47](../designs/TC开发调试工具链-0.0.47.md) | CLI、输出安全、调试、确定性与退出码基线 |
| [TC 工程模型 0.0.47](../designs/TC工程模型-0.0.47.md) | 工程根、路径、测试布局与文件身份基线 |

0.0.47/0.0.48 是 0.0.49 必须继承的冻结基线；允许的增量边界由
[后端设计 §0.2](../designs/TC后端执行效率设计-0.0.49.md#02-继承的冻结契约) 统一维护，本计划不重复列表。

禁止以历史实现、旧测试或当前编译器输出反推验收期望；除差分对拍外，期望必须来自标准、
设计契约或独立 Oracle。被测模块或编译器生成的报告不得作为自身的唯一 oracle；报告计数必须
由独立汇编、符号、依赖闭包或平台探针交叉验证。

### 1.3 阶段化原则

1. **计划与设计分离**：本计划规定做什么、怎样算完成；详细设计规定怎样实现。
2. **先冻结、后 lowering**：M0a 验证并确认冻结能力、workload、报告契约、reason code、fixture 和性能口径；M0a 不修改产品 lowering。
3. **逐阶段保存证据**：M1 保存 B1，M2 保存 B2，M3 保存 B3，M4 保存 Bf；未通过不得进入
   下一阶段。
4. **四 profile 对 M0a 冻结范围同门禁**：AArch64 Linux user、AArch64 baremetal、ARM32、
   RISC-V32 均须通过其适用条目；显式后移项不得以 SKIP 混入，也不得以部分 profile 冒充全量支持。
5. **语义优先**：任何语义、ABI、checked、调试或确定性回归都优先于性能收益。
6. **失败关闭**：SKIP、未实现、工具缺失、报告契约错误、基线缺失或性能未达标均不得计入 PASS。
7. **零 pass 不变**：快速路径是后端局部 lowering，不引入 IR pass，不改变 O0/O2 的已定义行为。

### 1.4 术语

| 术语 | 含义 |
| --- | --- |
| B0 | 任何 0.0.49 产品 lowering 改动前的四 profile 基线 |
| B1 | M1 字段/复制完成后的阶段报告 |
| B2 | M2 帧/调用完成后的阶段报告 |
| B3 | M3 浮点完成后的阶段报告 |
| Bf | M4 最终报告，用于 G13 性能与体积判定 |
| access fact | 类型宽度、字段 offset、紧凑布局、bool、端序、写保护、边界、defined-byte 与地址来源 |
| frame escape | 帧对象地址或内容可能被运行时、间接访问或外部代码观察 |
| saved mask | 函数实际使用并需要保存的 callee-saved 寄存器集合 |
| machine leaf | 最终机器码不调用其他函数、无需保存链接寄存器的叶函数 |
| trap fallback | 保留原始操作数后调用 helper 判定 strict/边界 trap 的路径 |
| dynamic insns | 固定 QEMU 执行配置下实际执行的 guest 指令数，是性能硬门禁指标 |
| reason code | 稳定、枚举化的后端优化决策或内部诊断代码 |

### 1.5 冻结决策与 M0a 验证

0.0.49 不在实施阶段保留开放验收项。下列决策自本文冻结起作为 `CONTRACT`；M0a 只负责验证
其可执行性。验证失败必须停止并修订设计、重新冻结，不得通过自动降级、跳过 profile 或放宽阈值
维持通过。

| ID | 冻结决策 | M0a 验证与失败动作 |
| --- | --- | --- |
| FD-01 | RISC-V32 F/D 纳入 0.0.49；F32/F64 内部使用 F/D，保持 ILP32 soft-float ABI | 验证 `mstatus.FS`、`fcsr`、`frm`、`fflags` 恢复和平台执行；失败则停止并修订范围，不自动后移 |
| FD-02 | 阈值按 profile×workload 分别判定，阶段与最终均相对 B0；重复 3 次；startup 占比 ≤1%；体积最小分母 4096 字节；迭代数取同时满足 ≥1,000,000 guest 指令与 startup≤1% 的最小值 | 验证 `v0.0.48` 临时基线 provenance、计数重复性和启动开销；失败则停止并修订测量方案 |
| FD-03 | 浮点 required-native 矩阵以设计 §8.1 为准；float↔int cast 本版保持 helper | 逐 opcode×类型×profile 核对能力表、workload 和报告计数；失败则修订矩阵后再冻结 |
| FD-04 | `tc-opt-report-v1` 的字段、类型、顺序、reason code 与 invariants 以设计 §9 为准 | 由 `backend.report` 正负向测试校验结构、排序、计数和 CLI 组合；失败不得发布报告接口 |
| FD-05 | dynamic insns 使用 QEMU `-accel tcg,one-insn-per-tb=on -d exec -D <log>`；独立解析 `Trace` 记录，忽略 TCG TB-chain 重启产生的连续重复 PC，计数截至目标退出指令且不计 QEMU 关闭尾；ELF 独立解析 | 验证原始日志、解析器、ELF32/ELF64 和跨根重复；失败则性能/体积门禁失败关闭 |
| FD-06 | fixture manifest 字段以本计划 §3.3 为准，具体 manifest 在 M0a 冻结 | 严格解析器与 traceability 测试校验每条 `CONTRACT` 映射具体测试 ID，豁免显式登记；缺失则不得宣称 fixture 完整 |

M0a 出口后修改上述任一项必须重新评审两份文档并重新冻结。不得通过替换基线、降低重复次数、
增加例外或把必做项改为 SKIP 维持通过。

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
| Q12 | M0a 确认后，结构体、调用、浮点 workload 达到性能目标 | 固定 dynamic insns 与 ELF 比较 |
| Q13 | M0a 确认后，单用例 ELF 文本段/总大小回退不超过 3% | 独立 ELF 解析，口径见 §6.1.2 |

### 2.2 性能门槛

所有比较使用相同 profile、构建模式、优化级别、fixture、输入、工具链和重复次数。硬门禁只
使用确定性 dynamic insns 和独立 ELF 结构指标；墙钟时间、RSS 与 QEMU 耗时仅作观测。

| workload | 适用 profile | 阶段出口 | G13 | 动态指令下降门槛 |
| --- | --- | --- | --- | --- |
| `struct.field` | 四 profile 分别 | B0→B1 | B0→Bf | ≥15% |
| `struct.copy` | 四 profile 分别 | B0→B1 | B0→Bf | ≥12% |
| `call.leaf` | 四 profile 分别 | B0→B2 | B0→Bf | ≥10% |
| `call.nested` | 四 profile 分别 | B0→B2 | B0→Bf | ≥6% |
| `float.normal.f32` | 四 profile 分别 | B0→B3 | B0→Bf | ≥20% |
| `float.normal.f64` | AArch64 两 profile、RISC-V32 | B0→B3 | B0→Bf | ≥20% |

判定规则：

- 每个 profile×workload 对独立达标，不得用跨 profile 平均值掩盖失败；
- 百分比下降按 `(B0 - Bstage) / B0` 计算，阶段出口和 G13 都相对 B0；
- B1→B2、B2→B3 的增量视图只作观测，不替代 B0 基线；
- 综合几何均值对全部适用 profile×workload 对等权计算，加速比为 `B0 / Bf`，必须 ≥1.10×；
- ARM32 F64 不参与 F64 硬件性能门槛，但必须保持软件语义与依赖隔离；
- 迭代次数、startup 占比、重复次数和 dynamic insns 测量方法见 §6.1；
- 单用例 release、非 debug ELF 的 `text_bytes` 和 `file_bytes` 分别相对 B0 判定，公式见
  §6.1.2。

M0a 只验证上述已冻结规则。失败时停止并修订测量方案；M0a 后不得通过修改 workload、降低重复
次数、更换基线或放宽阈值来通过。

### 2.3 确定性目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| D1 | 相同输入产生相同 asm、ELF、flat 和优化报告 | 重复构建逐字节比较 |
| D2 | 跨根构建归一化后一致 | 既有确定性套件 |
| D3 | release/checked 分开报告 | 报告契约与测试标签 |
| D4 | reason code、函数顺序、字段顺序稳定 | JSON 规范化比较 |
| D5 | 随机 fuzz 使用固定种子并可复现 | seed、case id、最小化产物 |
| D6 | 外部工具缺失、报告契约错误、基线缺失失败关闭 | 负向测试 |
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

测试分为宿主单元、结构/汇编、执行/差分、浮点 fuzz、性能/体积、对抗和发布七层；具体套件、
覆盖与标签统一由 §3.2 维护，不再重复列表。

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
| `backend.report` | 报告契约、确定性、reason code、负向输入 | `unit`, `toolchain`, `fast` |
| `adversarial.backend_efficiency_m0a` / `m0b` / `m1` / `m2` / `m3` / `m4` | 错误宽度/布局/帧/浮点/报告/性能失败关闭 | `toolchain`；`m2`/`m4` 另有 `aot`, `slow` |

新增测试必须注册到 CMake/CTest，并使用上述稳定名称。标签只能使用现有 preset 白名单，
不新增 `backend` 标签；`fast` 与 `slow` 互斥。实现时同步更新固定标签、测试计数、CI/ASan/
Release 配置和既有汇编断言。

### 3.3 fixture 与 case id

- fixture 根目录：`tests/fixtures/backend_efficiency/`。
- 目录组 case id 采用 `TC-BE-0001` 起编号，与附录 A 一一对应；一个目录可包含多个子用例。
- 子用例 id 采用 `TC-BE-0001.01`、`TC-BE-0001.02` 等形式，由 manifest 显式枚举，不得靠目录遍历
  推断覆盖。
- 每个子用例记录 profile、构建模式、checked、debug、优化级别、stdin、stdout、退出码、trap、
  结构断言、期望来源、契约 ID 和具体测试 ID。
- 随机 fuzz 额外记录 seed、操作数位模式、最小化后的 TC 源码、profile、优化报告和 VM/AOT 输出。
- manifest 字段由本节定义；M0a 冻结具体 `manifest.json`，M0b 实现严格解析器并登记测试入口，
  M4 审计全部子用例。
- 删除或修改 fixture 必须同步 manifest、侧车、traceability 和附录 A。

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
| M0a | 前置证据与冻结验证 | 决策验证、测量协议、报告契约确认/manifest 草案 | B0 工具原型、RISC-V FP 探针、fixture 草案 | 冻结确认 |
| M0b | 实施基线与接口骨架 | 能力表、B0、reason code、报告契约落地 | 事实单测骨架、fixture 验证、基线工具 | M0b 退出 |
| M1 | 字段访问与小结构体复制 | 宽度选择、未对齐策略、1–16 字节内联复制 | 汇编、重叠、紧凑布局/bool/endian/checked、差分 | M1 退出 |
| M2 | 栈帧与调用快速路径 | 帧逃逸、内联帧表、saved mask、叶函数、base 省略、outgoing | ABI、递归、栈边界、调试、报告 | M2 退出 |
| M3 | 浮点硬件快速路径 | AArch64/ARM32 F32、RISC-V32 F/D、strict fallback、FPU 状态 | 浮点 fuzz、trap/NaN/underflow、平台执行 | M3 退出 |
| M4 | 集成、性能与对抗 | 四 profile 回归、报告与文档 | 完整 CTest、性能/体积、确定性、对抗、G13 | G13 |

M0a/M0b 是路线图 M0 的前置证据与实施基线拆分。阶段是依赖顺序，不是日历顺序；前一阶段
未通过不得进入下一阶段。

## 5. 各阶段开发与测试

### M0a：前置证据与冻结验证

**进入条件**：两份文档已冻结，§1.5 的冻结决策已生效。

**开发交付**：

- 验证 RISC-V32 F/D 的 `mstatus.FS`、`fcsr`、`frm`、`fflags` 恢复与 ILP32 ABI；
- 扩展性能工具原型，验证 `-accel tcg,one-insn-per-tb=on -d exec -D` 计数、ELF 解析和 `v0.0.48` 临时基线 provenance；
- 校准 workload 迭代次数与 startup 占比；
- 完成 `tc-opt-report-v1` 正负向测试草案和 fixture manifest 草案；
- 建立契约→测试 ID 矩阵草案。

**测试活动**：

- 运行 RISC-V FP 平台探针；
- 验证空 workload 与固定 workload 的 dynamic insns 重复性；
- 验证报告契约、字段顺序和 reason code 枚举；
- 验证 fixture manifest 结构和追溯矩阵。

**出口准则**：§1.5 全部决策通过验证，冻结确认；具体 fixture manifest 和测量协议冻结，
报告契约确认。验证失败时修订设计并重新冻结。M0a 不得修改产品源码、目标运行时或既有
lowering 行为。

### M0b：实施基线与接口骨架

**进入条件**：M0a 通过，两份文档已冻结。

**开发交付**：

- 建立 `target_caps`、`opt_facts` 与 `frame_analysis` 的接口和单元测试骨架；
- 落地 reason code、报告契约和 fixture manifest；
- 采集四 profile B0、dynamic insns 和独立 ELF 数据；
- 登记 fixture、侧车、traceability 与 CTest 入口；
- 表达结构断言，允许在旧实现上失败。

**测试活动**：

- 验证全部 fixture 的静态与运行期望；
- 验证 B0 的 asm/ELF/flat/报告重复构建逐字节一致；
- 验证固定 QEMU 配置下 dynamic insns 重复一致；
- 验证报告契约、字段顺序和 reason code 枚举；
- 确认 ARM32 F64 保持软件路径，RISC-V32 F/D 按冻结范围执行。

**出口准则**：B0 可复现；fixture 完整；能力矩阵、报告契约、性能口径和 reason code 落地。
M0b 可新增不参与 lowering 的接口和测试骨架，但不得改变既有产品 lowering 行为或生成指令。

### M1：字段访问与小结构体复制

**进入条件**：M0b 通过。

**开发交付**：按设计 §6 实现访问事实、字段 load/store 和 1–16 字节小结构体 `copy` 内联；
`memmove` 保持既有 helper。保存 B1。

**测试活动**：执行 §6.2、§6.3 的字段宽度、紧凑布局、bool/endian、未对齐、写保护、checked
shadow、一次提交、`copy`/`memmove` 矩阵和 VM/AOT differential；按 §2.2、§6.1 比较 B0→B1。

**出口准则**：字段访问与复制语义零回归；`struct.field`、`struct.copy` 和体积门槛按 §2.2、
§6.1.2 达标。

### M2：栈帧与调用快速路径

**进入条件**：M1 通过。

**开发交付**：按设计 §7 实现保守帧逃逸、内联帧表、saved mask、machine leaf、base 省略和
outgoing 预算；扩展优化报告并保存 B2。

**测试活动**：执行 §6.4 的 registry/shadow、逃逸、`D` 边界、`call_indirect` 优先级、C/TC ABI、
sret、callee-saved、栈预算、BSS 和 GDB 断点/单步；按 §2.2、§6.1 比较 B0→B2，B1→B2 仅作
增量观测。

**出口准则**：ABI、checked、调试和递归零回归；`call.leaf`、`call.nested`、栈预算、帧表和体积
门槛按 §2.2、§6.1.2 达标。

### M3：浮点硬件快速路径

**进入条件**：M2 通过。

**开发交付**：按设计 §8 实现 required-native 浮点路径、strict/边界 helper oracle、FP 状态
保存/恢复和报告计数；ARM32 F64 保持软件 helper。保存 B3。

**测试活动**：执行 §6.5 的正常/特殊位模式、strict trap、NaN/cast、underflow、FP 状态、四 profile
平台执行和固定种子 fuzz；按 §2.2、§6.1 比较 B0→B3，B2→B3 仅作增量观测。

**出口准则**：适用正常路径 `software_arithmetic_ops=0`；F32/F64 性能、体积、特殊位模式、trap、
ABI 和平台状态按 §2.2、§6.1.2 及设计 §8 达标。

### M4：集成、性能与对抗

**进入条件**：M3 通过。

**开发交付**：修复四 profile 回归，完成报告、文档、计数、CHANGELOG 和 G13 记录。

**测试活动**：

- 完整 CTest，无 FAIL、无 SKIP；
- 四 profile release/checked、VM↔AOT、平台、ABI、调试和确定性；
- B0→B1→B2→B3→Bf 性能、体积、观测时间和回退分析；
- 普通构建与 ASan/UBSan 的宿主单元测试；
- 执行 §6.8 全部负向变异并确认全部被杀死；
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
| `float.normal.f32` | 正常 F32 原生算术/比较/设计 §8.1 中必须原生的 float↔float cast | M3 |
| `float.normal.f64` | 正常 F64 原生算术/比较/设计 §8.1 中必须原生的 float↔float cast | M3 |
| `float.boundary` | NaN/Inf/非规格数/overflow/underflow/trap | M3 |
| `checked.frame` | 帧省略、逃逸、shadow、间接访问 | M2/M4 |

大结构体 `copy`、`memmove`、未知地址回退和 helper cast 只作为正确性、依赖闭包与失败路径
覆盖，不进入对应性能 workload 的 dynamic insns 计数。重叠语义由独立矩阵验证，不得与
`struct.copy` 的内联快路径混合计量。

测量规则：

- 硬门禁使用 `dynamic_insns`。它是 QEMU guest 指令数量的代理指标，不等同真实周期、缓存
  行为或墙钟时间；文档不得把它表述为完整“执行效率”证明。
- 0.0.49 固定使用 QEMU `-accel tcg,one-insn-per-tb=on -d exec -D <log>`，由独立解析器统计有效 `Trace` 记录；
  QEMU 版本和每个 profile 的完整参数写入 B0 manifest。不得使用 TCG 插件或第二套计数口径。
- 计数覆盖固定镜像的完整程序执行，不减去 startup；解析器忽略 TCG TB-chain 重启产生的连续重复
  PC，计数截至目标退出指令，不计目标退出后的 QEMU 关闭尾。空 workload 的计数占每个 workload
  B0 的比例不得超过 1%。
- workload 迭代次数在 M0a 使用 `v0.0.48` 临时基线校准：取同时使完整执行达到至少 1,000,000
  guest 指令且空 workload 占比不超过 1% 的最小固定迭代数，写入 fixture manifest；M0b 使用该
  迭代次数重新采集正式 B0，校准后不得降低。
- 相同配置重复 3 次，三次计数必须完全一致；原始日志、解析结果和产物摘要一并保存。墙钟
  时间、RSS 和 QEMU 耗时只作观测。
- 性能 JSON 由独立测试工具生成，编译器优化报告只解释 lowering，不得替代测量工具。
- 性能与体积分开判定，不以体积下降抵消语义失败。
- 工具链、QEMU、fixture、解析器或测量脚本变化必须重新采集 B0，不得混比。

### 6.1.1 基线 provenance

B0 必须绑定不可变基线 manifest，至少包含：`v0.0.48` tag/完整 commit、源码与 fixture 哈希、
clang/llvm-ar/lld/QEMU/gdb 版本、profile、构建模式、checked/debug/O0/O2、QEMU 参数、测量
脚本版本、产物 SHA-256 和原始计数日志摘要。B1/B2/B3/Bf 报告必须引用父报告摘要和对应提交，
只追加不覆盖。缺少 provenance 的性能或体积报告不得进入 G13。

### 6.1.2 体积口径

- `text_bytes`：ELF 中带 `SHF_EXECINSTR` 的已分配 section 的 `sh_size` 之和，不含调试 section。
- `file_bytes`：ELF 文件总字节数；`flat_bytes` 可作补充观测。
- release/checked、debug/非 debug 分开报告；体积门禁只使用 release、非 debug 产物。
- `text_bytes` 与 `file_bytes` 分别使用整数有理式
  `100 * (Bf - B0) <= 3 * max(B0, 4096)`，不先做百分比舍入；两项都必须通过。
- `flat_bytes` 只作补充观测，不参与 3% 硬门禁。

### 6.2 access fact 与汇编形态

访问事实模型与直接原生访问资格以设计 §6.1、§6.2 为准。测试至少断言：

- 字段宽度来自类型与 `TcStructDef`，1 字节字段不出现更宽访问，2/4/8 字节字段按目标能力选择；
- 紧凑布局、bool 归一化、端序和未对齐地址与 VM 一致；
- 只读参数地址的 store 保持 `TC_RE_WRITE_PROTECTED`；
- 外部、设备、代码区和不确定来源保持 helper 回退；
- 汇编断言同时检查指令、寄存器、控制流、shadow 操作和 section，不只做字符串包含。

### 6.3 未对齐与重叠

未对齐、`copy`/`memmove` 和提交语义以设计 §6.2、§6.3、§7.1 为准。测试矩阵覆盖：

- AArch64 两 profile 的已知 TC 内存未对齐访问；
- ARM32 1/2/4 字节未对齐访问和 8 字节端序；
- RISC-V32 对齐快路径、字节回退及 fallback 不再触发异常；
- 小 `copy` 的恒等、不同对象/字段、padding、bool 和 checked shadow；
- `memmove` 的前向、后向、相同、部分重叠和边界组合；
- checked 越界、悬垂、未定义字节，以及拆分访问失败时不部分提交；
- registry 省略时的 shadow 维护与 helper 回退。

### 6.4 帧、调用与 ABI

帧、调用和私有运行时契约以设计 §7 为准。测试至少覆盖：

- registry 省略/保留、帧逃逸、悬垂、间接访问和 checked shadow；
- machine leaf、saved mask、frame/static base 和 outgoing 预算；
- `D-1`、`D`、`D+1` 边界及 `call_indirect` null/depth 优先级；
- C/TC 双向调用、sret、by-reference、大参数、栈对齐和 callee-saved 预置值；
- GDB 断点、单步、源码行和函数名；0.0.49 不新增原生 backtrace/CFI 验收项。

### 6.5 浮点语义与 FPU 状态

浮点能力、trap 和 FP 状态契约以设计 §8 为准。测试至少覆盖：

- required-native 矩阵、ARM32 F64 软件 helper 和未证明场景回退；
- 正常数值、零、Inf、sNaN/qNaN、非规格数、overflow、underflow、div-zero、invalid 和 strict trap；
- canonical NaN、负零、cast 溢出、异常优先级、trap span 和精确非规格数；
- AArch64/ARM32/RISC-V32 FP 状态保存/恢复与独立探针观察；
- 禁止 FMA、FTZ、DAZ，报告计数只作解释；
- soft 能力只做宿主能力表回退单测，不虚构平台执行覆盖。

### 6.6 报告、诊断与失败关闭

报告字段、计数语义、reason code 和 CLI/输出规则以设计 §9 为准。测试至少覆盖：

- `backend.report` 对报告契约的正向、缺字段、未知枚举、重复 symbol、错误排序、saved mask
  越界和计数 invariants 负向校验；
- 相同输入与跨根构建的报告确定性；
- 设计 §9.1 的 partial check 拒绝、CLI 组合、stderr 单文档、显式路径原子发布、别名拒绝和
  双输出提交规则；
- 宿主内部契约错误退出 71、报告文件 I/O 失败退出 70；
- 报告不进入目标运行时、不改变 80 码语言诊断集合；
- G13-C 的独立汇编、符号和依赖闭包审计，不以报告计数作为唯一 oracle。

### 6.7 checked、调试与确定性

checked shadow 按 §6.3、§6.4 测试，调试按 §6.4 测试，确定性按 §2.3 测试。本节只补充：
可省略 registry 的直接访问不得产生伪 `TC_RE_ADDR_UNAVAILABLE`，逃逸后的间接访问必须正确
查询对象并 trap；release/checked 分开报告；外部工具、基线、报告契约或符号歧义失败关闭；
`--debug` 不改变非 debug 代码字节。

### 6.8 对抗验证

每个变异必须在 `.tmp/` 私有副本中进行，并由对应结构性质测杀死。禁止用删除测试、放宽
阈值或跳过 profile 的方式让变异通过。

| 变异 | 必须被杀死的测试 |
| --- | --- |
| 字段宽度放大或缩小 | `backend.opt_facts`、`backend.asm_shape` |
| 忽略紧凑布局/bool/端序 | `backend.execution`、VM/AOT |
| 直接 store 绕过参数写保护 | `TC-BE-0019`、checked/必选 trap |
| checked shadow 漏检或伪报 | `TC-BE-0020`、`TC-BE-0022` |
| 拆分 load/store 部分提交 | `TC-BE-0021`、trap 后对象状态 |
| RISC-V 字节回退再次未对齐 | 平台执行、异常状态测试 |
| 小 `copy` 破坏值语义、padding 或 bool | `copy` 恒等/不同对象矩阵、checked |
| `memmove` 重叠顺序错误 | `memmove` 前向/后向/部分重叠矩阵 |
| 帧错误省略 | checked、运行时对象查询、对抗 |
| registry 省略但 shadow 未维护 | `TC-BE-0022`、checked |
| saved mask 遗漏 | C/TC ABI、callee-saved 预置值 |
| outgoing 低估 | 栈预算、大参数、递归 |
| 叶函数误判 | 汇编形态、调用返回 |
| `call_indirect` null/depth 顺序反转 | `TC-BE-0023` |
| 当前 profile 正常路径调用软件算术 | 优化报告、依赖审计 |
| 引入 FMA/FTZ/DAZ | 汇编扫描、浮点 fuzz |
| FP 状态未保存/恢复 | `TC-BE-0024`、独立探针 |
| NaN 未 canonicalize 或 sNaN 被静默 quiet | `TC-BE-0025`、位模式 Oracle |
| float cast 溢出未 trap | `TC-BE-0025`、VM/AOT |
| strict trap 丢失 | 浮点边界、trap span |
| underflow 使用错误 tininess | 位模式 Oracle、fuzz |
| 报告字段、reason code 或计数口径漂移 | 报告契约、确定性、负向测试 |
| 基线/产物哈希被替换 | `TC-BE-0026`、provenance 校验 |
| dynamic insns 解析漏计 | `TC-BE-0026`、原始日志交叉检查 |
| ELF `text_bytes`/`file_bytes` 统计错误 | `TC-BE-0026`、独立 ELF Oracle |

### 6.9 四 profile 矩阵

| 验证项 | AArch64 Linux user | AArch64 baremetal | ARM32 baremetal | RISC-V32 baremetal |
| --- | --- | --- | --- | --- |
| 字段、复制、帧/调用、checked、差分、调试、确定性、性能、体积 | 必做 | 必做 | 必做 | 必做 |
| ABI | AAPCS64 | AAPCS64 | AAPCS32/ILP32 | RISC-V ILP32 |
| 浮点范围 | 按设计 §5.2、§8.1 | 按设计 §5.2、§8.1 | F32 硬件；F64 软件 helper | F/D 硬件 |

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

- M0a–M4 全部完成，G13-A–G13-H 全部通过；
- 设计 §5–§10 的 `CONTRACT` 全部实现；ARM32 F64 保持软件 helper，RISC-V32 F/D 按冻结范围完成；
- required-native 正常路径 `software_arithmetic_ops=0`，`mod` 单独计入 `helper_fallbacks`，未证明
  场景正确回退；
- 四 profile 差分、checked、确定性、ABI、平台、调试和发布审计通过；
- 性能与体积按 §2.2、§6.1、§6.1.2 全部达标，无例外；
- §6.8 负向变异全部被杀死；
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
- access fact、帧分析、saved mask、outgoing 和报告契约单测；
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
| M0a 冻结确认 | M0a | 决策验证、测量协议、报告契约确认/manifest 草案 |
| M0b 实施基线 | M0b | 能力矩阵、B0、报告契约、fixture、CTest 骨架 |
| M1 struct-access | M1 | `backend.opt_facts`、`backend.asm_shape`、`backend.execution` |
| M2 frame/call | M2 | `backend.frame_analysis`、`backend.frame_abi` |
| M3 float hardware | M3 | `backend.float_fuzz`、`backend.execution` |
| M4 验证与发布 | M4 | `backend.perf`、`backend.report`、完整 CTest、G13 |

### 8.2 设计契约 → 测试

| 契约 ID | 设计契约 | 测试入口 |
| --- | --- | --- |
| BE-C-001 | 语言、opcode、80 码、公开 ABI、平台映射不变 | 既有契约、发布审计、S7–S10 |
| BE-C-010 | 字段宽度、紧凑布局、bool/endian、未对齐 | `backend.opt_facts`、`backend.asm_shape`、`backend.execution` |
| BE-C-011 | 直接访问资格、写保护与 helper 回退 | `backend.opt_facts`、`TC-BE-0019`、必选 trap 回归 |
| BE-C-020 | `copy` 值语义与 `memmove` 重叠/检查 | `backend.execution`、checked |
| BE-C-021 | 拆分访问预检与一次提交 | `TC-BE-0021`、trap 后对象状态 |
| BE-C-030 | 帧逃逸、registry、checked shadow | `backend.frame_analysis`、`backend.frame_abi` |
| BE-C-031 | saved mask、base、outgoing、machine leaf | `backend.frame_abi`、C/TC ABI、栈预算 |
| BE-C-032 | `call_indirect` null/depth trap 优先级 | `TC-BE-0023`、VM/AOT |
| BE-C-033 | 内联帧表数据契约、容量与 BSS | 静态断言、`toolchain.runtime_layout`、递归 |
| BE-C-040 | 浮点硬件路径、trap、NaN、underflow | `backend.float_fuzz`、`backend.execution`、独立审计 |
| BE-C-041 | FP 平台/ABI 状态保存与恢复 | 独立 C harness/调试器/平台探针 |
| BE-C-050 | 报告契约、reason code、确定性 | `backend.report`、`determinism.s11` |
| BE-C-051 | 报告 CLI、stderr 与输出安全 | `backend.report`、filesystem、diag、release |
| BE-C-060 | 性能与体积 | `backend.perf`、独立 ELF/计数解析 |
| BE-C-070 | 构建、section、链接、GC 与依赖隔离 | `conformance.s11_artifact`、`determinism.s11`、`toolchain.runtime_layout` |

每条契约的测试映射必须细化到 `TC-BE-xxxx.yy` 子用例 ID 和 CTest 入口；豁免只能在 M0a
冻结的 manifest 中显式登记理由，不得静默缺失。

### 8.3 fixture 追溯

`tests/fixtures/backend_efficiency/manifest.json` 按 §3.3 的字段契约严格解析，将目录组
case id 和子用例 id 映射到源码、侧车、profile/构建模式、契约 ID 和测试 ID。M0a 冻结具体
manifest，M0b 登记覆盖入口，M4 审计全部子用例在四 profile 上的执行与结构断言。删除或修改
fixture 必须同步 manifest、侧车期望、traceability 与本计划附录 A。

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

此外必须执行 `AGENTS.md`“收尾工作”第 6 步所链接的
[详细收尾清单](../../.stepcode/constraints/closeout.md) 中全部静态用例表、fuzz、golden、traceability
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
| `TC-BE-0012` | `float_normal_f64/` | AArch64/RISC-V32 F64 硬件；ARM32 F64 helper；报告分开断言 |
| `TC-BE-0013` | `float_special/` | NaN/Inf/零/非规格数/overflow/underflow 位模式一致 |
| `TC-BE-0014` | `float_strict_trap/` | strict trap 优先级、span、FP 状态和 fallback 计数正确 |
| `TC-BE-0015` | `checked_frame/` | registry 省略/逃逸/shadow/间接访问 checked 语义正确 |
| `TC-BE-0016` | `debug_frame/` | GDB 断点、单步、源码行和函数名 |
| `TC-BE-0017` | `opt_report/` | 报告契约、确定性、reason code 和负向输入 |
| `TC-BE-0018` | `perf_workloads/` | 固定 workload、dynamic insns、ELF 文本段/总大小与阶段报告 |
| `TC-BE-0019` | `param_write_protected/` | 参数地址直接 store 必须 `TC_RE_WRITE_PROTECTED` |
| `TC-BE-0020` | `checked_direct_access/` | registry 省略下的未初始化读与 shadow 更新 |
| `TC-BE-0021` | `unaligned_checked_commit/` | ARM32/RISC-V 拆分访问失败时不部分提交 |
| `TC-BE-0022` | `frame_shadow_omit/` | omitted registry 与 checked shadow 共存 |
| `TC-BE-0023` | `call_indirect_null_at_depth/` | 深度 D 且 fnptr 为 null 时优先 `TC_RE_NULL_FUNCTION_POINTER` |
| `TC-BE-0024` | `fp_state_restore/` | FPCR/FPSR/FPSCR/fcsr/FS 保存恢复 |
| `TC-BE-0025` | `float_nan_cast/` | canonical NaN、sNaN、负零和 cast 溢出 |
| `TC-BE-0026` | `perf_evidence_negative/` | 基线替换、日志漏计和 ELF 指标篡改必须失败关闭 |
