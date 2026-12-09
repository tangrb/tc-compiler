# TC 0.0.48 开发测试计划

本文按三层组织：§1–§5 规定开发范围、质量目标、测试体系与阶段计划；§6–§10 规定专项测试、
G12 门禁、追溯、环境与交付；附录 A 只列 fixture 目录与期望。模块边界、私有 API、arena、
section 与错误模型等详细设计见 [TC 运行时模块化设计 0.0.48](../designs/TC运行时模块化设计-0.0.48.md)。
本文不改变语言标准、公开 ABI 或平台区映射。

## 0. 文档定位

- 基线分支：`tc-0.0.48`。
- 文档状态：已冻结；M0–M3 已通过，当前证据见 [M0 记录](../gates/TC-M0基线记录-0.0.48.md)、[M1 记录](../gates/TC-M1链接布局记录-0.0.48.md)、[M2 记录](../gates/TC-M2运行时模块记录-0.0.48.md)与 [M3 记录](../gates/TC-M3运行时缓冲记录-0.0.48.md)，M4–M5 本地收尾完成；真实分配器 16 字节对齐、四 profile 最大 token 与分支 diff 门禁已补齐，普通 CTest 121/121、ASan/UBSan 120/120 通过；G12 已随 v0.0.48 关闭，当前状态见 [G12 记录](../gates/TC-G12门禁报告-0.0.48.md)。测试基建的有界并行、原生进程快照与增量 mutation 不改变本计划契约。
- 交付基线：0.0.47 工具链与工程模型，G0–G11 已通过。
- 工具链版本目标：`0.0.48`；语言版本保持 `0.0.46`；契约版本保持 `1`。
- 验收门禁：G12。
- 本文是开发测试计划，不是详细设计；实现契约以运行时模块化设计文档为准，语言语义仍以
  [TC 语言及编译器标准 0.0.46](../standards/TC语言及编译器标准-0.0.46.md) 为唯一权威。

## 1. 范围、依据与原则

### 1.1 范围

| 范围 | 内容 |
| --- | --- |
| 体积基线 | 最小 trap、整数、I/O、浮点、struct、call-heavy 等固定工作负载；ELF/section/flat/归档依赖/BSS |
| 链接 | 4 KiB 最大页对齐、`--gc-sections`、`--icf=none`、根集合与符号口径 |
| 运行时 | core、memory、io、scalar、float、softfloat64 等模块化；format/input/num/arena 依赖隔离 |
| section | 运行时 C 与手工汇编逐函数 section；TC 函数、描述符、trap/input/frame 数据 section |
| BSS | `D+1` 帧表、按 profile 的 arena、输入状态与十进制缓冲 |
| 验证 | 结构性质测、四 profile 差分、checked、确定性、ABI、平台、调试、对抗与发布审计 |
| 交付 | 0.0.48 版本、G12 记录、文档/测试计数/CHANGELOG 同步 |

不覆盖：语言特性、opcode/诊断码增删、公开 ABI 变化、优化器、标准库、RTOS、C 互操作、
静态 fnptr 初始化、`num32`/`num64` 拆分、packed/sparse flat。

### 1.2 依据

| 依据 | 用途 |
| --- | --- |
| [TC 开发目标规划 0.0.48–0.0.56](TC开发目标规划-0.0.48-0.0.56.md) §3.1 | 0.0.48 目标、M0–M5、退出条件与立即执行清单 |
| [TC 运行时模块化设计 0.0.48](../designs/TC运行时模块化设计-0.0.48.md) | 模块、私有 API、构建/链接、arena 与错误模型 |
| [TC 语言及编译器标准 0.0.46](../standards/TC语言及编译器标准-0.0.46.md) | 语言语义、51 opcode、80 码、I/O、平台与验证要求 |
| [TC 原生编译器设计说明书 0.0.46](../designs/TC原生编译器设计说明书-0.0.46.md) | 运行时、平台、后端、工具链与验证架构 |
| [TC 开发测试计划 0.0.46](TC开发测试计划-0.0.46.md) | 测试层级、判定器、覆盖、门禁与追溯方法 |

禁止以历史实现、旧测试或当前编译器输出反推 0.0.48 的验收期望；除差分对拍外，期望必须
来自标准、设计契约或独立 Oracle。

### 1.3 阶段化原则

1. **计划与设计分离**：本计划规定做什么、怎样算完成；详细设计规定怎样实现。
2. **先基线、后优化**：M0 建立 B0；M1 对齐后保存 B1；最终体积以 B1 为比较基线。
3. **先模块、后函数级回收**：M1 验证归档成员级 GC；M2 完成 section 粒度后再验证函数/
   描述符级 GC。
4. **每阶段可判定**：每阶段有进入条件、开发交付、测试活动和出口准则；未通过不得进入
   下一阶段。
5. **四 profile 同门禁**：AArch64 Linux user、AArch64 baremetal、ARM32、RISC-V32 均须
   通过；不得以部分 profile 冒充全量支持。
6. **失败关闭**：SKIP、未实现、工具缺失、结构解析失败或体积未达标均不得计入 PASS。
7. **语义零回归**：语言、opcode、80 码、公开 ABI、平台映射和可观察语义不变。

### 1.4 术语

| 术语 | 含义 |
| --- | --- |
| B0 | 0.0.47 基线产物，在任何 0.0.48 产品改动前采集 |
| B1 | 4 KiB 对齐生效后、`--gc-sections` 和模块化前采集的产物 |
| 链接闭包 | 从 TC 对象未定义符号出发，经运行时归档成员与重定位可达的最终镜像集合 |
| 归档成员级 GC | 删除完全未被引用的归档成员；不要求成员内部函数级回收 |
| 函数/描述符级 GC | 借助逐函数/逐单元 section 删除未引用函数、描述符和数据 |
| 结构性质测 | 对 ELF、section、符号、link map、归档成员和 BSS 布局的独立断言 |
| 内部违例 | 私有 runtime 契约被破坏；走 `TC-INTERNAL`/71，不产生语言 trap |

## 2. 质量目标与验收维度

### 2.1 正确性与体积目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| Q1 | 语言、51 opcode、80 码、公开 ABI、平台映射与可观察语义不变 | 既有静态/运行时/ABI/平台套件零回归 |
| Q2 | 最小非 I/O、非浮点程序不拉入 format/input/softfloat64/输入 arena | 最终 link map、符号与归档闭包断言 |
| Q3 | 整数 cast/compare 与 float32 算术/比较不拉入 softfloat64 | 类型专用 helper 闭包测试 |
| Q4 | 四 profile ELF `PT_LOAD` 对齐为 4 KiB | 独立 ELF program header 解析 |
| Q5 | 未引用函数、描述符和数据由链接期回收 | M2 函数/描述符级 GC 测试 |
| Q6 | `_start`、向量表、`tc_main`、调用图和 `funcaddr` 目标保留 | 根集合与重定位测试 |
| Q7 | 帧表为 `D+1`，arena 与详细设计一致 | 符号大小、BSS 清单与全路径峰值测试 |
| Q8 | 最终 `min-int`、`struct`、`call-heavy` ELF 不大于 B1 | B1→最终 JSON 比较 |
| Q9 | 最终 `min-int`、`io-read-int` BSS 不大于 B1，且每 profile 至少一个用例严格下降 | B1→最终 JSON 比较 |
| Q10 | 内部违例与 OOM 不混淆，且不产生语言诊断 | `runtime.unit` 与目标负向变异 |

### 2.2 确定性目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| D1 | 同源同 profile 的汇编、ELF、flat 重复构建字节一致 | `determinism.s11`、跨根构建 |
| D2 | 链接成员抽取、section 布局与符号地址稳定 | 重复 link map 归一化比较 |
| D3 | release/checked 分开报告，不互相比较大小 | 基线 schema 与报告路径 |
| D4 | 时间、RSS、磁盘占用不形成未约定阈值 | 时间/RSS 仅观测；磁盘占用同文件系统内比较 |

### 2.3 不得作为通过依据的项

- 仅“文件变小”但未证明 format/input/softfloat64 依赖闭包消失；
- 仅“VM/AOT 一致”但 VM 未经标准 golden 验证；
- 用当前编译器输出回填体积或符号期望；
- 用 SKIP、未实现或缺失工具凑通过；
- 跨 W/ISA 比较产物大小、布局或绝对地址；
- 把 checked build 的 UB 检出算作必选 trap 通过；
- 用全局 `KEEP` 保留全部函数代替正确根集合。

## 3. 测试体系

### 3.1 测试层级

| 层级 | 对象 | 判定 |
| --- | --- | --- |
| L0 | 设计契约、配置常量、状态码、模块依赖 | 静态断言、表驱动校验 |
| L1 | runtime wrapper、allocator、frame、helper 选择 | 宿主 `runtime.unit` |
| L2 | 归档成员、section、链接脚本、驱动参数 | 结构性质测与 link map |
| L3 | 固定 TC fixture 的语义 | stdout、trap、退出状态、TC-EXIT 记录 |
| L4 | 四 profile VM↔AOT | 同档案可观察行为一致 |
| L5 | checked、ABI、平台、调试 | 既有套件与新增结构测试 |
| L6 | 确定性、鲁棒性、对抗、发布 | 重复/变异/审计失败关闭 |

### 3.2 套件布局

| 入口 | 覆盖 | 标签 |
| --- | --- | --- |
| `runtime.unit` | 模块包装、状态码、双 allocator、混合读取、helper 选择 | `unit`, `fast` |
| `toolchain.size_baseline` | B0/B1/最终体积、section、flat、归档依赖、BSS | `toolchain`, `aot`, `slow` |
| `toolchain.runtime_layout` | 4 KiB、GC、根集合、模块闭包、helper/API、`D+1`、arena | `toolchain`, `aot`, `slow` |
| `conformance.s11_artifact` | 四 profile ELF/flat、入口、区符号、ICF、section、静态字节 | `conformance`, `aot`, `slow` |
| `determinism.s11` | 四 profile asm/ELF/flat、跨根、release/checked | `determinism`, `conformance`, `aot`, `slow` |
| `adversarial.runtime_layout` | GC/对齐/根/模块/arena/helper/error 路径负向变异 | `toolchain`, `aot`, `slow` |
| S7/S8/S9/S10 既有套件 | 语义、差分、ABI、checked、平台、调试、长期回归 | 沿用现有标签 |

新增入口必须在 `tests/CMakeLists.txt` 注册并显式更新 AOT/slow predicate；`fast` 与 `slow`
互斥。`runtime.unit` 在 M2 私有 API 落地后注册；M0 不注册依赖不存在 API 的单元目标。

### 3.3 fixture 与 case id

fixture 位于 `tests/fixtures/runtime_size/`，由 `manifest.json` 映射 case id。每个用例包含
`root.tc`、可选 `lib.tc` 和严格侧车 `stdin.bin`、`stdout.bin`、`trap`、`exit`。完整目录与
期望见附录 A；计划文档不重复 fixture 源码。

### 3.4 期望值来源

- 语义期望来自标准 §6/§11/§13 或独立 Oracle；
- 结构期望来自运行时模块化设计 §5–§8；
- 体积期望来自 B0/B1/最终同 profile 报告，不以实现输出回填阈值；
- 差分期望不是 golden，但参与差分程序必须已有语义断言；
- 新增/修改 fixture 必须同步 case id、侧车和 traceability。

### 3.5 结构覆盖清单

- 每个工作负载类别至少一个固定 fixture；
- 每个 profile 至少覆盖 min、I/O、float、struct、call、GC 根与 checked；
- 每条设计契约至少一个测试入口；
- 每个负向变异至少被一个结构性质测杀死；
- 未覆盖项必须显式列出，不得静默填充。

## 4. 阶段划分总览

| 阶段 | 名称 | 主要开发交付 | 主要测试交付 | 门禁 |
| --- | --- | --- | --- | --- |
| M0 | 基线与冻结验证 | B0、fixture、arena 原型测量 | 基线工具、fixture 验证、结构断言骨架 | M0 退出 |
| M1 | ELF 对齐与链接期回收 | 4 KiB、`--gc-sections`、根集合、B1 | 归档成员级 GC、符号/入口/ICF | M1 退出 |
| M2 | 模块与 section 粒度 | 模块拆分、类型专用 helper、C/汇编 section | 函数/描述符级 GC、模块闭包、helper 隔离 | M2 退出 |
| M3 | BSS 与输入缓冲 | `D+1`、双 arena、输入/十进制缓冲 | BSS 符号、全路径峰值、混合读取、栈预算 | M3 退出 |
| M4 | 集成与对抗 | 四 profile 回归与修复 | 差分、checked、确定性、ABI、平台、调试、对抗 | M4 退出 |
| M5 | 发布收尾 | 版本、文档、计数、G12 | 完整 CTest、发布审计、docs.cleanup | G12 |

阶段是依赖顺序，不是日历顺序；前一阶段未通过不得进入下一阶段。

## 5. 各阶段开发与测试

### M0：基线与冻结验证

**进入条件**：本计划与运行时模块化设计已冻结；fixture 目录已登记。

**开发交付**：

- 扩展 `performance_baseline.py`，覆盖附录 A 工作负载；
- 采集四 profile B0；
- 在 `.tmp/` 中构建 arena 几何增长与 allocator 注入原型，测量 16 KiB 浮点 Token、混合
  读取和 restart/replay 峰值；
- 登记 fixture、case id、侧车与 traceability；
- 表达结构断言，允许在旧实现上失败。

**测试活动**：

- 验证全部 fixture 的静态与运行期望；
- 验证 B0 报告同文件系统内可重复；
- 验证 384 KiB 原型容量覆盖四 profile；任一超限即停止并修订设计。

**出口准则**：B0 可复现；fixture 完整；原型容量足够；M0 不修改产品运行时代码，不产生
新的设计选项。

### M1：ELF 对齐与链接期回收

**进入条件**：M0 通过。

**开发交付**：

- 引入 4 KiB 最大页对齐并保存 B1；
- 启用 `--gc-sections`，保留 `--icf=none`；
- 配置 `_start`、向量表、`tc_main` 根；
- 保持固定锚点、reset 语义和既有目标参数。

**测试活动**：

- 四 profile `PT_LOAD.p_align == 4096`；
- 归档成员级 GC、根集合、入口、ICF、RISC-V `--no-relax`；
- 记录派生符号地址变化。

**出口准则**：B1 已保存；归档成员级回收和根集合通过。函数/描述符级 GC 断言留待 M2。

### M2：模块与 section 粒度

**进入条件**：M1 通过。

**开发交付**：

- 按设计拆分 runtime/semantics/format/input/num/arena；
- 实现类型专用私有 helper；
- 启用运行时 C 逐函数/数据 section；
- 改造 TC 函数、描述符和手工汇编 section；
- 注册 `runtime.unit`。

**测试活动**：

- 函数/描述符级 GC；
- 模块闭包、helper 隔离、整数 direct lowering 不被迫拉入 scalar；
- 调试、linemap、stats 与汇编确定性。

**出口准则**：模块图、对象共享矩阵和最终 link map 一致；float32/整数路径不拉入
softfloat64；非 I/O 程序不拉入 format/input。

### M3：BSS 与输入缓冲

**进入条件**：M2 通过。

**开发交付**：

- 按 profile 编译 `D+1` 帧表；
- 落地 64 KiB `rt_alloc_int` 与 384 KiB `rt_alloc_float`；
- 优化 `num.c` 几何增长；
- 绑定显式 allocator 与状态码；
- 保持 format 栈缓冲和 trap record 边界。

**测试活动**：

- 帧表与 arena 符号大小；
- 16 KiB Token、短读、EOF、非法 Token、restart/replay；
- 混合整数/浮点读取、全路径峰值、栈预算；
- 空 allocator 与 OOM 状态码映射。

**出口准则**：BSS 符合设计；容量与状态码不混淆；输入、栈、帧和 checked 语义零回归。

### M4：集成与对抗

**进入条件**：M3 通过。

**开发交付**：修复四 profile 回归，完成对抗变异。

**测试活动**：

- S7/S8/S9/S10 差分、ABI、checked、平台、长期回归；
- `determinism.s11`、调试/GDB/linemap；
- 负向变异：GC、对齐、根、模块合并、错误 `D+1`、write 拉入 input/arena、整数/float32
  拉入 softfloat64、整数 read 拉入 num、Token 扩到 32 KiB、汇编合并 `.text`、num 精确
  容量增长、allocator 返回空；
- 普通构建与 ASan/UBSan 的 `runtime.unit`。

**出口准则**：全部套件通过，无 SKIP；所有变异被杀死；四 profile 无语义回归。

### M5：发布收尾

**进入条件**：M4 通过。

**开发交付**：版本升至 0.0.48，新增 G12 记录，同步文档/计数/CHANGELOG/发布审计。

**测试活动**：完整 CTest、对抗、发布审计、`docs.cleanup`、签名 G11 证据验证。

**出口准则**：第 7 节 G12 条件全部满足；未通过前不得启动 0.0.49。

## 6. 专项测试设计

### 6.1 体积与依赖闭包

- 独立解析 ELF section/program header，不依赖 `tc-aot` 自报大小；
- 记录 ELF 字节、`.text/.rodata/.data/.bss`、flat 逻辑/磁盘占用、文件系统/block size；
- 从 TC 对象未定义符号构建归档依赖图，并用测试专用 `--ld` 包装器注入 `-Map` 复核实际
  抽取成员；
- 对 `min-int`、`struct`、`call-heavy` 执行 B1→最终 ELF 门槛；对 `min-int`、`io-read-int`
  执行 BSS 门槛；每 profile 至少一个用例严格 BSS 下降；
- 时间/RSS 仅观测，磁盘占用只做同文件系统比较。

### 6.2 GC 根与符号

- `_start`、ARM32 `.vectors`、`tc_main` 必须存在；
- `funcaddr` 目标即使无直接调用也保留；
- 未引用函数和描述符在 M2 后消失；
- 相同函数体入口地址不同，`--icf=none` 不回退；
- 固定锚点不变，派生符号只在冻结窗口内移动。

### 6.3 section 粒度

- TC 函数、单元描述符、trap/input/frame/arena 数据使用命名 section；
- `start.S`、`aeabi_glue.S`、`semi.S` 逐函数 section；
- 只引用一个 AEABI 包装时，其他包装及 64 位除法依赖不得进入最终映射；
- `.loc`、DWARF、linemap、stats 与跨根确定性通过。

### 6.4 BSS、arena 与错误模型

- 帧表符号大小等于 `(D+1) * sizeof(TcRtFrame)`；
- `rt_alloc_int` 为 64 KiB，`rt_alloc_float` 为 384 KiB；
- 非 read 程序不含 arena/input state；整数 read 不含 num/frontend_arena/rt_alloc_float；
- 浮点 read 包含 `num → frontend_arena → rt_alloc_float`；
- 全路径峰值不超过冻结容量；
- `TC_RT_INVALID_ARGUMENT` 走内部 71，`TC_RT_OOM` 走既有 OOM/IO 路径，二者不得混淆；
- AArch64 baremetal 以 `TC-INTERNAL` 记录验证内部错误，不要求 PSCI 暴露进程状态。

### 6.5 四 profile 矩阵

| 验证项 | AArch64 Linux user | AArch64 baremetal | ARM32 baremetal | RISC-V32 baremetal |
| --- | --- | --- | --- | --- |
| ELF/flat 结构与 4 KiB | 必做 | 必做 | 必做 | 必做 |
| GC 根与模块闭包 | 必做 | 必做 | 必做 | 必做 |
| `D+1` 帧表 | 513 | 257 | 33 | 65 |
| 双 arena | 64/384 KiB | 64/384 KiB | 64/384 KiB | 64/384 KiB |
| B1→最终体积门槛 | 必做 | 必做 | 必做 | 必做 |
| release/checked 执行 | 必做 | 必做 | 必做 | 必做 |
| VM↔AOT 差分 | 同 profile | 同 profile | 同 profile | 同 profile |
| ABI | AAPCS64 | AAPCS64 | AAPCS32/ILP32 | RISC-V ILP32 |
| 确定性/调试/发布 | 必做 | 必做 | 必做 | 必做 |

### 6.6 确定性与鲁棒性

- 重复 asm/ELF/flat 构建逐字节一致；
- 跨根构建归一化后一致；
- release/checked 分开报告；
- 外部工具缺失、map 缺失、符号歧义、基线缺失均失败关闭；
- `runtime.unit` 在普通构建与 ASan/UBSan 下通过；自定义 freestanding 目标运行时由 QEMU、
  平台和结构测试覆盖，并在 G12 记录中说明 sanitizer 边界。

### 6.7 对抗验证

每个变异必须在 `.tmp/` 私有副本中进行，并由对应结构性质测杀死。禁止用删除测试、放宽
阈值或跳过 profile 的方式让变异通过。

## 7. G12 门禁与出口准则

### 7.1 通用门禁

| 门禁 | 内容 | 判定 |
| --- | --- | --- |
| G12-A 契约 | 语言/opcode/80 码/公开 ABI/平台映射不变 | 既有契约与发布审计 |
| G12-B 体积 | B1→最终 ELF/BSS 门槛 | 基线 JSON 比较 |
| G12-C 依赖 | format/input/softfloat64/arena 闭包 | link map 与符号 |
| G12-D 链接 | 4 KiB、GC、根集合、ICF | 结构性质测 |
| G12-E profile | 四 profile 差分/checked/确定性/ABI/平台/调试 | 完整 CTest |
| G12-F 工程 | 无 SKIP、无未实现冒充、消毒器与对抗通过 | CTest/变异报告 |
| G12-G 文档 | 版本、计数、CHANGELOG、门禁与 docs.cleanup | 发布审计/文档检查 |

### 7.2 退出准则

- M0–M5 全部完成；
- 最小非 I/O、非浮点程序不含 format/input/softfloat64/输入 arena；
- 四 profile ELF `PT_LOAD` 对齐为 4 KiB；
- 未引用函数、描述符和数据由链接期回收，根集合完整；
- 模块闭包、私有 helper/API、profile 对象共享和 `D+1`/arena 符合设计；
- B1→最终体积门槛通过，无例外；
- 四 profile 差分、checked、确定性、ABI、平台、调试和发布审计通过；
- 负向变异全部被杀死；
- G12 一页记录写入 `docs/gates/TC-G12门禁报告-0.0.48.md`。

### 7.3 缺陷等级

| 等级 | 定义 | 处理 |
| --- | --- | --- |
| B1 | 语义/ABI/诊断/接受集/ trap 或差分偏差 | 阻塞 G12，必须修复 |
| B2 | 结构覆盖缺失、profile/平台/错误路径未测 | 阻塞 G12，补齐 |
| B3 | 确定性、资源失败、测试误判、体积门槛未达标 | 阻塞 G12，修复 |
| B4 | 文档、计数、链接或可维护性 | 门禁前修复 |

### 7.4 证据清单

- 四 profile × release/checked 的 B0、B1、最终体积与依赖 JSON；
- fixture 清单、case id、侧车期望与 traceability；
- 4 KiB、GC、根集合、ICF、模块闭包、helper/API、`D+1`、arena 结构报告；
- C/汇编 section 报告与实际 link map 摘要；
- allocator 状态码与 `TC-INTERNAL` 平台证据；
- CTest 标签报告、`runtime.unit` 普通/ASan 结果；
- 四 profile 差分、checked、确定性、ABI、平台、调试结果；
- 对抗变异、发布审计、`docs.cleanup` 与签名 G11 证据。

## 8. 可追溯性

### 8.1 路线图 → 工作包 → 测试

| 路线图要求 | 阶段/工作包 | 主要证据 |
| --- | --- | --- |
| M0 体积基线 | M0 | `toolchain.size_baseline`、fixture |
| M1 4 KiB/GC/根 | M1 | `toolchain.runtime_layout`、`conformance.s11_artifact` |
| M2 运行时拆模块 | M2 | `toolchain.runtime_layout`、`runtime.unit` |
| M3 section 粒度 | M2 | `conformance.s11_artifact`、`determinism.s11` |
| M4 BSS/profile | M3 | `toolchain.runtime_layout`、平台套件 |
| 四 profile 差分/checked/确定性/发布 | M4/M5 | S7–S10、`determinism.s11`、发布审计 |

### 8.2 设计契约 → 测试

| 设计契约 | 测试入口 |
| --- | --- |
| 模块边界、对象共享、helper 隔离 | `toolchain.runtime_layout`、`runtime.unit` |
| 构建、section、链接、GC | `conformance.s11_artifact`、`determinism.s11` |
| 私有 API 与状态码 | `runtime.unit`、`adversarial.runtime_layout` |
| BSS/arena/输入缓冲 | `toolchain.runtime_layout`、平台套件 |
| 体积与依赖闭包 | `toolchain.size_baseline`、link map |
| 语义/ABI/checked/调试 | S7–S10 既有套件 |

### 8.3 fixture 追溯

`tests/fixtures/runtime_size/manifest.json` 将 case id 映射到目录；M0 登记覆盖入口，M4
审计全部 fixture 在四 profile 上的执行与结构断言。删除或修改 fixture 必须同步 manifest、
侧车期望与本计划附录 A。

## 9. 配置与环境矩阵

| 维度 | 取值 | 用途 |
| --- | --- | --- |
| profile | 四 AOT profile | 全量门禁 |
| W | 32/64 | VM 静态/运行时回归；产物分档案 |
| 构建 | release/checked | 分开报告，不互比大小 |
| 优化 | O0/O2 | 零 pass 基线一致性 |
| 消毒器 | host ASan/UBSan | `runtime.unit` 与宿主工具 |
| 执行 | VM/QEMU | 同档案差分与裸机平台 |
| 工具 | clang、llvm-ar、ld.lld、llvm-nm/readelf、QEMU、gdb | 构建、结构解析、平台与调试 |
| 文件系统 | 记录类型/block size | 磁盘占用同文件系统比较 |

环境固定：`LC_ALL=C`、`LANG=C`、`TZ=UTC`、固定 stdin、固定工作目录、禁网络。报告记录
profile、构建模式、checked、优化级别、工具链版本、QEMU 版本、case id 与文件系统信息。

### 9.1 验收命令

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

ctest --test-dir .tmp/build --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
python3 tests/tools/s10_release_audit.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

发布验证还必须执行：

```sh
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
| 运行时模块化设计 | 模块、API、构建/链接、arena、错误模型 |
| fixture 语料 | `tests/fixtures/runtime_size/` 与 manifest |
| 基线与结构报告 | B0/B1/最终 JSON、link map、符号/section 报告 |
| 测试套件 | 新增 CTest 与既有回归 |
| G12 记录 | 一页结论、范围、证据、复现命令、限制 |
| 版本文档 | README/AGENTS/src/tests/docs map/CHANGELOG/发布审计 |

### 10.2 评审

- 计划评审：范围、质量目标、阶段、测试体系、G12 门槛；
- 设计评审：模块边界、私有 API、arena、section、错误模型；
- fixture 评审：期望来源、侧车、case id、traceability；
- 门禁评审：体积、闭包、四 profile 结果、对抗、发布审计。

### 10.3 变更控制

- 计划变更：影响范围、阶段或验收门槛时，先修订计划并重新冻结；
- 设计变更：影响模块/API/arena/section/错误模型时，先修订设计并同步计划测试映射；
- fixture 变更：同步 manifest、侧车、traceability 与附录 A；
- 禁止通过放宽阈值、增加例外、跳过 profile 或修改期望来让门禁通过；
- 0.0.48 不改变标准/设计/测试计划的语义条款。

## 附录 A：fixture 目录与期望

| case id | 目录 | 期望 |
| --- | --- | --- |
| `TC-SIZE-S11-0001` | `min_trap/` | stdout 空；`TC_RE_TRAP`；退出 1 |
| `TC-SIZE-S11-0002` | `min_int/` | 整数运算/cast/trunc/bitcast/compare 自检；正常退出 |
| `TC-SIZE-S11-0003` | `io_write_int/` | stdout `42\n`；正常退出 |
| `TC-SIZE-S11-0004` | `io_read_int/` | stdin `41\n`；自检 42；正常退出 |
| `TC-SIZE-S11-0005` | `float32/` | float32 算术/比较/cast 自检；正常退出 |
| `TC-SIZE-S11-0006` | `float64/` | float64 算术/比较/cast 自检；正常退出 |
| `TC-SIZE-S11-0007` | `struct/` | struct make/copy/字段自检；正常退出 |
| `TC-SIZE-S11-0008` | `call_heavy/` | 三层调用返回 11；正常退出 |
| `TC-SIZE-S11-0009` | `funcaddr/` | 顶层 var 保存 fnptr，间接调用返回 42；正常退出 |
| `TC-SIZE-S11-0010` | `unused/` | 未引用函数与描述符被 GC；正常退出 |
| `TC-SIZE-S11-0011` | `checked/` | `TC_RE_ADDR_UNAVAILABLE`；退出 1；使用 `--checked` |
| `TC-SIZE-S11-0012` | `io_read_float32/` | stdin `1.5\n`；自检；正常退出 |
| `TC-SIZE-S11-0013` | `io_read_float64/` | stdin `1.5\n`；自检；正常退出 |
| `TC-SIZE-S11-0014` | `io_write_float32/` | stdout `1.5\n`；正常退出 |
| `TC-SIZE-S11-0015` | `io_write_float64/` | stdout `1.5\n`；正常退出 |
