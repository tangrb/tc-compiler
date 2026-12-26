# TC 0.0.52 开发测试计划

本文规定 0.0.52 前端内存与编译性能优化的开发范围、质量目标、测试体系、阶段计划和 G16a/G16b 验收。
详细设计见 [TC 前端内存优化设计 0.0.52](../designs/TC前端内存优化设计-0.0.52.md)。本文不改变语言标准、
诊断集合、冻结 IR、公开 ABI 或目标产物格式。

## 0. 文档定位

- 基线分支：`tc-0.0.52`（0.0.51 正式发布后创建）。
- 文档状态：已冻结；机器可读 [PhaseSpec](TC-PhaseSpec-0.0.52.json) 为 `frozen`，G16a/G16b 测量口径、fixture、正式门槛和证据 schema 已冻结。
- 交付基线：0.0.51 工具链，语言/契约为 0.0.50/2，G0–G15 已通过，v0.0.51 已发布。
- 工具链版本目标：`0.0.52`；语言版本保持 `0.0.50`；契约版本保持 `2`。
- 验收门禁：G16a（核心前端内存）、G16b（规模扩展）。
- 本文是开发测试计划，不是详细设计；实现契约以 [前端内存优化设计](../designs/TC前端内存优化设计-0.0.52.md) 为准。
- 内存报告与 gate 证据分别遵循 [前端内存报告 schema](../gates/schemas/frontend-memory-report.schema.json) 与 [G16 证据 schema](../gates/schemas/g16-evidence.schema.json)。
- PhaseSpec 与 fixture manifest 分别遵循 [PhaseSpec schema](../gates/schemas/frontend-memory-phase-spec.schema.json) 与 [fixture manifest schema](../gates/schemas/frontend-memory-fixture-manifest.schema.json)。
- 语言语义仍以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为唯一权威。

### 0.1 规范分层

- 出口准则、G16a/G16b、语义/IR/诊断/退出码和失败关闭是 `CONTRACT`；
- 测试入口、workload、fixture、原始计数日志和报告是 `EVIDENCE`；
- 模块名、容器布局、分析算法和工具方案是 `GUIDANCE`；
- M0 只冻结和验证测量方案，不修改产品行为；M0 后修改门槛、fixture 或测量方法必须重新冻结。

## 1. 范围、依据与原则

### 1.1 范围

| 范围 | 内容 |
| --- | --- |
| 基线 | 直接前端 API、CLI、驱动预检、LEX/SYN/SEM/CT/IRGen 分阶段内存与分配计数 |
| Parse | args 精确化、token chunk、parse tagged union、body/fields 精确冻结、consts 容量修复 |
| SEM | DI 候选过滤、线性 CFG、分块 DI、诊断上限与顺序 |
| 生命周期 | Compilation/Token/Parse/SemScratch/SemRetained/CT/IrBuilder/Ir 分层与早期释放 |
| 所有权 | IR 字符串、span 文件路径、raw asm 文本、const init image |
| 遥测 | 编译期私有统计构建、直接 API/驱动探针、schema、确定性与输出身份 |
| 验证 | 单元、差分、内存压力、OOM、对抗、确定性、调试与发布 |

不覆盖：冻结 IR 执行事实层、JIT、SSA、regalloc、内联、语言特性、opcode/诊断码增删、公开 ABI、
目标运行时、compact span、前端并行、GC、协程。

### 1.1.1 产品结果

0.0.52 的产品结果是：编译器能够在冻结预算内处理更大的标准库和工具链源码，同时不把额外复制、扫描或常驻成本转移给 VM/AOT。该结果由 G16a 的核心前端预算和 G16b 的 1 MiB/4 MiB 固定良性 fixture 共同证明；任何内存收益都不得以语义、诊断、IR、产物、调试或确定性回归为代价。

### 1.1.2 能力矩阵

| 能力 | G16a | G16b | 说明 |
| --- | --- | --- | --- |
| 直接前端 API 与 CLI 基线 | 必选 | 必选 | 分阶段 requested/live/peak/copied bytes 和分配次数 |
| Parse/DI/生命周期优化 | 必选 | 必选 | 语义、诊断、IR、产物和调试零回归 |
| 512 KiB 核心预算 | 必选 | 不适用 | 内存、copied bytes、分配次数和结构体尺寸硬门槛 |
| 1 MiB/4 MiB 固定良性 fixture | 不适用 | 必选 | 独立规模预算 |
| 流式 Lexer | 不适用 | 条件项 | 仅在 G16b 需要时启动 |
| 编译时间双阈值 | 必选 | 必选 | 审查带/失败带，不进入确定性字段 |
| VM/AOT 执行事实层 | 不支持 | 不支持 | 非目标 |

### 1.1.3 profile 与宿主矩阵

| 维度 | G16a | G16b | 说明 |
| --- | --- | --- | --- |
| VM W32/W64 | 必选回归 | 必选回归 | 静态与运行时语义、checked、诊断 |
| AArch64 user/bare-metal | 必选回归 | 必选回归 | 产物、linemap、调试与确定性 |
| ARM32/RISC-V32 bare-metal | 必选回归 | 必选回归 | 产物、linemap、调试与确定性 |
| 宿主内存遥测 | 必选 | 必选 | 仅私有探针/统计构建，不新增产品 CLI，不进入目标运行时 |
| 32 位宿主构建 | 条件项 | 条件项 | M0 记录工具链可用性；缺失时记录 `not_verified`，仅以静态断言和 W32 target 回归补充，不表述为宿主已验证 |
| 流式 Lexer | 不适用 | 条件项 | 只在 G16b 冻结预算需要时启动 |

### 1.2 依据

| 依据 | 用途 |
| --- | --- |
| [TC 开发目标规划 0.0.51–0.0.61](TC开发目标规划-0.0.51-0.0.61.md) | 版本顺序、0.0.52 范围、G16a/G16b 和 R1 发布列车 |
| [TC 前端内存优化设计 0.0.52](../designs/TC前端内存优化设计-0.0.52.md) | 所有权、容器、DI、生命周期、遥测和错误模型 |
| [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) | 语义、诊断、IR、trap、ABI 与平台要求 |
| [TC 原生编译器设计说明书 0.0.46](../designs/TC原生编译器设计说明书-0.0.46.md) | IR、运行时、后端与验证架构 |
| [TC 开发调试工具链 0.0.47](../designs/TC开发调试工具链-0.0.47.md) | CLI、输出安全、调试、确定性与退出码基线 |
| [TC 工程模型 0.0.47](../designs/TC工程模型-0.0.47.md) | 工程根、路径、测试布局与文件身份基线 |
| [src/CONTRACTS.md](../../src/CONTRACTS.md) | 冻结结构、私有实现约定和当前限制 |

禁止以历史实现、旧测试或当前编译器输出反推验收期望；除差分对拍外，期望必须来自标准、设计契约或
独立 Oracle。被测模块生成的报告不得作为自身的唯一 oracle。

### 1.3 阶段化原则

1. **先基线、后优化**：M0 建立 B0，M1–M3 每阶段保存 B1/B2/B3，M5 保存 Bf。
2. **先局部、后生命周期**：先消除固定容量、旧副本和稠密矩阵，再引入 retained index 和早期释放。
3. **峰值与常驻分开**：arena payload、进程 RSS、builder copied bytes 分别报告。
4. **紧凑化必须伴随释放**：没有 scratch 释放的精确复制不作为峰值优化。
5. **语义优先**：诊断、IR、产物、调试或确定性回归优先于内存收益。
6. **失败关闭**：OOM、非法 mark、诊断上限、部分冻结和输出身份失败不得产生部分结果。
7. **条件项不自动启用**：流式 Lexer 仅在 G16b 规模门槛需要时启动。
8. **零 pass 不变**：不引入 IR pass，不改变 O0/O2 的已定义行为。
9. **时间双阈值**：编译时间设审查带和失败带；时间/RSS 不进入确定性字段。

### 1.4 术语

| 术语 | 含义 |
| --- | --- |
| B0 | 0.0.52 产品改动前的直接 API 与 CLI 基线 |
| B1 | M1 parse 热点完成后的阶段报告 |
| B2 | M2 DI 稀疏化完成后的阶段报告 |
| B3 | M3 生命周期与 retained index 完成后的阶段报告 |
| Bfa | M5 核心报告，用于 G16a |
| Bfb | M5 规模报告，用于 G16b |
| arena payload | arena block 向底层 allocator 申请的 payload 字节，不含 allocator 元数据 |
| copied bytes | 倍增、compact、freeze 等路径复制的数据字节 |
| direct API | 绕过 CLI 驱动预检，直接调用 `tc_lex`/`tc_parse_source`/`tc_analyze*` |
| CLI baseline | 固定 stdin/stdout/stderr 与输出配置下的端到端测量 |
| diagnostic virtual sequence | 分块 DI 为保持原发射顺序而分配的虚拟序号 |
| deterministic_core | 不含 RSS、墙钟和地址的可重复内存报告，可进入逐字节比较 |
| observational_full | 可包含 RSS 的完整观测报告，不进入确定性哈希 |

## 2. 质量目标与验收维度

### 2.1 正确性目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| C1 | 语法、类型、const_expr、诊断码和诊断顺序不变 | 全量 static/runtime conformance、diagnostics golden/JSON |
| C2 | source span、错误退出映射和实现限制不变 | 诊断与 CLI 契约测试 |
| C3 | `TcIR`/`TcSpan`/`TcType`/`TcInstr`/`TcOperand`/`TcArg` 形状不变 | 结构体静态断言、IR dump、发布审计 |
| C4 | VM/AOT stdout、trap、stats、trace 不变 | VM↔AOT differential、golden |
| C5 | linemap、GDB、asm/obj/elf/flat、DWARF 不变 | 既有调试、产物和确定性套件 |
| C6 | W32/W64 profile 隔离不变 | 双档案静态/运行时回归 |
| C7 | OOM 与内部错误映射不变 | OOM fault injection、CLI 退出码 |
| C8 | 普通小程序行为不变 | fast 套件与代表性 workload |

### 2.2 内存与性能目标

正式数值、fixture 和统计口径由 [PhaseSpec](TC-PhaseSpec-0.0.52.json) 的 `frozen_thresholds` 冻结；下表为当前门槛摘要。

| 指标 | 冻结目标 |
| --- | --- |
| 512 KiB parse arena peak | G16a：M1 后 ≤40 MiB |
| 无读取 fixture SEM arena peak | G16a：M2 后 ≤10 MiB |
| 512 KiB `--static-only` CLI arena peak | G16a：M1 后 ≤110 MiB，M2 后 ≤80 MiB，M3 后 ≤60 MiB |
| token/parse builder copied bytes | G16a：相对 B0 下降 ≥50% |
| 结构体尺寸 | G16a：`TcParseArg` ≤184 B、`TcParseConstInit` ≤224 B、`TcParseStmt` ≤568 B |
| 分配次数 | G16a：前端总计 ≤576；驱动预检 ≤16384；分阶段上限见 PhaseSpec |
| G16b 分配次数 | 1 MiB 前端 ≤1024、预检 ≤32768；4 MiB 前端 ≤4096、预检 ≤131072 |
| CI 内存限制 | 统计构建 CLI arena peak ≤6 GiB |
| 普通小程序 | G16a：内存不得回退；时间按审查带/失败带判定 |
| 1 MiB `--static-only` CLI arena peak | G16b：M1–M3 后或条件 M4 完成后 ≤120 MiB |
| 4 MiB 固定良性 fixture CLI arena peak | G16b：≤1 GiB |

判定规则：

- 直接 API 的 arena payload、copied bytes 和分配次数是硬门禁；
- CLI 必须固定 stdin/stdout/stderr、输出路径、profile、构建模式和工具链；
- RSS 只作观测；墙钟时间采用审查带/失败带，跨 OS 不直接比较；
- 每个 fixture 独立判定，不得用平均值掩盖失败；
- 阶段报告相对 B0，增量视图只作观测；
- G16b 的 1 MiB/4 MiB 只针对固定良性压力 fixture，不表示任意大小源码都在同一限制内完成。
- 所有 `*_bytes` 门槛必须绑定唯一 metric ID；`cli_arena_peak_bytes` 是统计构建中所有宿主 arena block 的同步峰值，不是 process RSS。

### 2.2.1 指标定义

| 指标 | 冻结定义 |
| --- | --- |
| arena payload | arena block 向底层 allocator 申请的 payload，不含 allocator 元数据 |
| requested bytes | 测量范围内各次分配请求大小之和 |
| reserved bytes | 当前已保留且未释放的 arena block payload |
| live bytes | 当前尚未销毁的 arena block payload；M0 不按 block 内对象可达性拆分 |
| peak bytes | 每次 arena block 分配/销毁事件后同步观测到的最大 live bytes |
| copied bytes | growth、compact、finalize 等路径写入目标缓冲的字节数；每次目标写入只计一次 |
| allocation count | arena 向底层 allocator 申请 block 的次数；arena 子分配次数单独报告 |
| process peak RSS | 进程高水位，仅用于 observational_full，不进入确定性比较 |

`TcArena.total` 保持累计 payload 语义，release 不递减；live/peak 是独立遥测值。所有字节乘法、加法和 chunk index 计算必须在 32/64 位宿主上显式检查溢出。

### 2.2.2 时间双阈值

时间门禁采用同一冻结迭代数比较 B0 与 Bf，并固定 warmup、重复次数、后台负载和工具链：

- 审查带：`Bf` 的中位数或冻结尾统计量超过 `max(B0 × (1 + review_pct), B0 + absolute_floor)` 时记录并评审，不单独阻塞；
- 失败带：`Bf` 的中位数或冻结尾统计量超过 `max(B0 × (1 + fail_pct), B0 + absolute_floor)` 时阻塞对应 gate；
- `review_pct`、`fail_pct`、`absolute_floor`、尾统计量和采样次数由 M0 冻结；
- 时间和 RSS 不进入确定性字段；现有 `toolchain.performance_baseline` 的“时间不作阈值”模式不得原样充当 0.0.52 双阈值门禁。
- B0 与 Bf 必须绑定同一工具链 manifest、测量脚本和 fixture manifest；B0 二进制/源码身份进入报告，禁止复用不同环境的历史 B0。

### 2.3 确定性目标

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| D1 | 相同输入产生相同诊断、IR dump、asm、ELF、flat | 重复构建逐字节比较 |
| D2 | 跨根构建归一化后一致 | 既有确定性套件 |
| D3 | hash 迭代顺序不影响输出 | hash 种子/顺序扰动 |
| D4 | 分配地址不进入可观察结果 | 诊断、IR、trace、产物审计 |
| D5 | 内存统计可重复 | requested/live/peak/copied bytes 重复一致 |
| D6 | release/checked 分开报告 | 标签与报告契约 |

### 2.4 不得作为通过依据

- 单次 RSS 或墙钟时间；
- 只看 capacity 余量，不看 copied bytes 和峰值；
- 用当前编译器输出回填期望；
- 用 SKIP、放宽门槛或更换基线维持通过；
- 只验证 AArch64 推断 W32；
- 用 VM 通过替代 AOT 产物或调试验证；
- 把未实现的流式 Lexer 或执行事实层计入 0.0.52 能力。

## 3. 测试体系

### 3.1 层级

测试分为宿主单元、直接 API 基线、CLI/驱动、SEM DI、生命周期、差分/产物、OOM/对抗和发布八层。

### 3.2 计划套件

下列名称为 `GUIDANCE`，M0 注册到 CMake/CTest；未实现前不计入当前测试计数。

| 套件 | 覆盖 | 建议标签 |
| --- | --- | --- |
| `toolchain.frontend_memory_contract` | PhaseSpec、报告/证据 schema、fixture 哈希、条件项 N/A 记录 | `toolchain`, `fast` |
| `frontend.memory_unit` | arena mark、SmallVec、ChunkVec、parse union、尺寸 | `unit`, `fast` |
| `frontend.memory_baseline` | 直接 API 与 CLI 分阶段 B0/B1/B2/B3/Bfa/Bfb、正式门槛 | `toolchain`, `slow` |
| `frontend.memory_di` | DI 候选、线性、分块、4096 上限、顺序 | `unit`, `fast` |
| `frontend.memory_di_w32` | W32 DI 候选、线性、分块、4096 上限与顺序 | `unit`, `fast` |
| `frontend.memory_time` | 非 sanitizer Release 时间双阈值、冻结 5 次迭代与 B0 工具链身份 | `toolchain`, `slow` |
| `frontend.memory_reproducible` | CMake 实际编译器/参数绑定的候选与独立构建探针/报告一致性 | `toolchain`, `slow` |
| `frontend.memory_lifecycle` | retained index、早期释放、IR 字符串所有权 | `unit`, `fast` |
| `frontend.memory_preflight` | stdio 矩阵、import 预检、文件身份 | `toolchain`, `slow` |
| `frontend.memory_stress` | 512 KiB/1 MiB/4 MiB 压力 fixture | `toolchain`, `slow` |
| `adversarial.frontend_memory` | OOM、悬垂、hash 碰撞、DI 遗漏、顺序变异 | `toolchain`；部分 `slow` |
| 既有 `frontend.unit`、`sem.unit`、`ct.unit`、`ir.unit`、`oom.unit` | 既有行为回归 | 沿用现有标签 |
| 既有 S7/S8/S9/S10、`determinism.*`、`t2.*`、`vm.gdb.*` | 语义、产物、调试、确定性 | 沿用现有标签 |

新增测试必须使用现有 preset 白名单，`fast` 与 `slow` 互斥，并同步 CI/ASan/Release 配置。硬内存门槛和时间双阈值只能进入 `slow`/gate 套件，不得放入 PR `fast` 套件。

### 3.3 fixture 与 case id

- fixture 根目录为 `tests/fixtures/frontend_memory/`；生成器为 `tests/tools/frontend_memory_fixtures.py`，manifest 为 `tests/fixtures/frontend_memory/manifest.json`。
- 大 fixture 由 tracked 生成器在 `.tmp/` 物化；manifest 固定生成器哈希、源码哈希、字节数和拓扑计数，避免把 1 MiB/4 MiB 源文件直接作为版本控制产物。
- case id 使用 `TC-FM-0001` 起，子用例 `.01`、`.02` 等。
- 每个 fixture 记录 source hash、source bytes、profile、构建模式、checked、optimization level、
  stdin/stdout/stderr 配置、预期退出码、诊断、IR/产物 hash 和具体测试 id。
- 随机 fuzz 记录 seed、最小化源码、profile 和输出。
- manifest 必须由真实文件生成或逐项绑定；删除/修改生成器或 fixture 必须同步 manifest、侧车、traceability 和附录。

### 3.4 固定压力 fixture

| 编号 | 场景 | 目的 |
| --- | --- | --- |
| FM-00 | 512 KiB 核心基准 | G16a parse/args/DI 主热点 |
| FM-01 | 大量顶层变量，无局部读取 | parse/args/DI 主热点 |
| FM-02 | 大量函数 | func/body/member 索引 |
| FM-03 | 大量 struct/field | parse type/field 与 retained index |
| FM-04 | 大量 import | 模块图与预检 |
| FM-05 | 唯一标识符 | intern 不退化 |
| FM-06 | 重复标识符 | intern 收益 |
| FM-07 | 所有变量都被读取 | DI 最坏情况 |
| FM-08 | args-heavy 与大 call/make | SmallVec spill |
| FM-09 | 超长标识符 | 字符串与 token 边界 |
| FM-10 | 大量诊断 | 4096 上限与顺序 |
| FM-11 | 大 raw asm | header/文本所有权 |
| FM-12 | 大 const aggregate | CT/IR image |
| FM-13 | 深层嵌套 | 栈与 arena |
| FM-14 | 1 MiB 固定良性源码 | G16b 独立规模预算 |
| FM-15 | 4 MiB 边界良性源码 | G16b 源码上限规模压力 |
| FM-16 | 4 MiB+1 源码 | 保持退出 71 的既有实现限制 |
| FM-17 | 多模块长路径 | graph/display/canonical |
| FM-SMALL | 普通小程序 | G16a 内存不得回退基线 |

512 KiB 基准 fixture 的 SHA-256 固定为 `62efd8d7d6feac83f2889eee2c977f7355620d6f35b938b17e49c07c865be93b`。1 MiB/4 MiB 与普通小程序 fixture 的 SHA-256、生成器哈希和拓扑计数以 manifest 与 PhaseSpec 为准；四个 fixture 均为 `materialized: true`。

## 4. 阶段计划

### M0：基线与遥测

交付：

- 固定 Release 构建、Clang、OS、arch、profile 和 fixture hash；
- 固定 stdin/stdout/stderr、普通文件、pipe、`/dev/null`、关闭和终端矩阵；
- 直接 API 探针覆盖 `tc_lex`、`tc_parse_source`、`tc_analyze_sem_only`、`tc_analyze`；
- 分阶段记录 requested/reserved/live/peak/copied bytes、allocation count；
- 隔离驱动输出身份预检；
- 建立 IR 字符串所有权清单；
- 建立 `tests/tools/frontend_memory_fixtures.py` 与 fixture manifest，物化并校验 FM-00/FM-14/FM-15/FM-SMALL；
- 实现 `TC_FRONTEND_MEMORY_STATS` 私有统计构建与直接 API/驱动预检测探针；默认产品构建不包含统计字段或更新分支；
- 分别冻结 G16a/G16b 内存、copied bytes、分配次数、结构体尺寸、时间双阈值和 CI 内存限制；
- 为 G16a/G16b 分别冻结 PhaseSpec、profile 矩阵、验收命令、报告/证据 schema、条件项 N/A 规则和回滚点。

出口：

- B0 可重复；
- B0 报告中 driver preflight 与前端 arena peak 的完整触发路径有分阶段证据（FM-00 为 245,497,856 B）；
- PhaseSpec 的 `status` 已冻结并绑定 commit，`frozen_thresholds` 不再为 `null`；
- fixture manifest、报告 schema 和 G16 证据 schema 通过 `toolchain.frontend_memory_contract`；
- 不修改产品行为；
- 全量既有测试和文件身份对抗通过。

M0 进入 M1 前还必须满足：

1. 每个正式门槛在 PhaseSpec 中绑定 metric ID、fixture ID、profile、构建身份和判定方向；
2. `frontend.memory_baseline` 能用同一命令重复生成逐字节一致的 deterministic_core；
3. fixture manifest 由真实生成文件计算，不以文档字段反推；
4. 契约检查器能拒绝缺失 fixture、哈希漂移、未知字段、弱证据、路径逃逸、错误 profile 和条件项缺失；
5. 至少一个负向变异证明每个新增门禁失败关闭；
6. 32 位宿主未验证时明确记录 `not_verified`，不得表述为已覆盖。

### M1：Parse 热点瘦身

交付：

- 修复 IRGen consts `capconsts`；
- `TcSmallVec` 与 args 精确化；
- token chunk；
- parse tagged union；
- body/fields 独立 builder + 精确冻结；
- 唯一标识符复制到长期字符串池，重复标识符惰性 intern；
- `SourceBytes` 与 token 文本生命周期清单；
- 结构体尺寸静态断言和变体单测。

出口：

- 达到 M0 冻结的 parse arena 与 copied bytes 门槛；
- 每种 stmt/arg/const init/member kind 行为不变；
- unsafe begin/end 的 kind-only 表示和访问器规则覆盖；
- 错误 kind 访问断言和源码变异被杀死；
- 语义、诊断、IR、产物零回归。

### M2：SEM DI 稀疏化

交付：

- DI 候选局部变量过滤；
- 参数不占 DI 位；
- 线性 CFG 快速路径；
- 分块 in/out 位集；
- 虚拟 sequence、4096 上限和排序插入规则；
- candidate/block/pool bytes 遥测。

出口：

- 无读取 fixture 达到 SEM arena 门槛；
- 独立数据流参考模型与稠密、候选过滤、线性、分块结果完全一致；
- 4095/4096/4097 条诊断失败时机一致；
- 候选遗漏、分块顺序和快速路径变异全部杀死；
- OOM 与提前释放对抗通过。

### M3：生命周期与 retained index

交付：

- Compilation/Token/Parse/SemScratch/SemRetained/CT/IrBuilder/Ir 分层；
- 按模块/函数释放 scratch；
- retained symbol/member index；
- IR builder 独立 scratch 和精确冻结；
- IR 字符串、span、raw asm、const image 所有权闭合；
- token 文本、source image 和共享 CT value 的最后消费者释放规则；
- driver、test runner 和直接 analysis 消费者接入。

出口：

- 已消费模块 scratch 在 IR 构建期间释放；
- 冻结 IR 不借用前端 scratch；
- lookup API 回归通过；
- ASan/LSan、悬垂指针和重复释放对抗通过；
- 达到 M0 冻结的最终 arena 门槛。

M3 的详细实现契约见设计 §9.4–§9.10。测试与验收按下列矩阵执行，不改变 PhaseSpec 已冻结的 B3 门槛：

| 维度 | 必需覆盖 | 入口 |
| --- | --- | --- |
| arena 分层 | compilation/function/sem/CT/IR builder/IR 独立创建与销毁；stage 恢复 | `frontend.memory_lifecycle` |
| retained index | struct/func/member lookup、多模块同名、源序稳定、碰撞/扩容、scratch 释放后有效 | `frontend.memory_lifecycle`、`sem.unit` |
| 函数 scratch | locals/labels/CFG/DI/flow 在函数返回时释放；OOM/longjmp 清理 | `frontend.memory_lifecycle`、`oom.unit` |
| CT 所有权 | value tree/cache/image 在 IR 冻结后释放；跨模块共享值不悬垂 | `frontend.memory_lifecycle`、`ct.unit`、`ir.unit` |
| IR 精确冻结 | 顶层数组与全部间接数组/字符串/aux/image 深度复制；builder 释放后 IR 可用 | `frontend.memory_lifecycle`、`ir.unit` |
| ParseArena 释放 | SEM-only 与完整分析在最后消费者后释放；lookup/诊断/产物不受影响 | `frontend.memory_lifecycle`、`project.*` |
| 内存安全 | ASan/LSan、悬垂、重复释放、提前释放、部分冻结、分配失败原子性 | `oom.unit`、`adversarial.frontend_memory`、ASan 工作流 |
| 语义回归 | static/runtime、W32/W64、四 profile、VM↔AOT、诊断/IR/产物/调试/确定性 | 完整 CTest 与 closeout |
| 负向变异 | retained 索引遗漏、scratch 提前/延迟释放、CT image 借用、IR 浅冻结、ParseArena 提前释放 | `adversarial.mutation` |
| 50 轮独立审查 | 10 类生命周期攻击 × 5 种 profile/模式变体；每轮独立临时目录、hash seed 与确定性复跑 | `adversarial.frontend_memory_lifecycle` |

`frontend.memory_lifecycle` 仅在 `TC_FRONTEND_MEMORY_STATS=ON` 构建中注册，输出确定性 `tc-frontend-memory-lifecycle-v1` 报告。报告记录每个 arena 的 requested/live/peak/released bytes、retained lookup 结果、IR 冻结前后身份与 ParseArena 释放计数；RSS 与墙钟不进入确定性字段。

M3 聚焦验收命令：

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52 -j 4
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(frontend\.memory_lifecycle|frontend\.memory_unit|frontend\.memory_di|frontend\.memory_di_w32|oom\.unit|ct\.unit|ir\.unit|sem\.unit)$'
python3 tests/tools/frontend_memory_baseline.py --build-dir .tmp/build-0.0.52 \
  --phase B3 --fixture FM-00 --output .tmp/frontend_memory/B3-FM-00.json \
  --repeat 2 --verify-repeat --check-thresholds
ctest --test-dir .tmp/build-0.0.52 --output-on-failure -R '^adversarial\.'
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^adversarial\.frontend_memory_lifecycle$'
```

M3 完成后进入 `M3-G16a`，执行 §10 全套 G16a 验收并生成 Bfa、证据 bundle 与 `gate-v0.0.52-g16a`。M3 本身不生成 G16a tag。

### M3-G16a：G16a 验证与回滚点

- 执行本计划 §10 的 G16a 全套验收，生成 Bfa、证据 bundle 和 `gate-v0.0.52-g16a`；
- G16a tag 必须为 annotated tag 并精确指向 evidence commit，作为后续 G16b 工作的回滚点；
- 未通过时不得进入 M4 或 G16b 规模验收。

### M4：流式 Lexer（G16b 条件项）

仅在 G16a 已通过且 G16b 冻结规模预算需要时启动。

交付：

- 流式 token 化和 lookahead ring buffer；
- 与正式 lexer 共享的错误扫描核心；
- raw asm、行继续、UTF-8、CRLF 差分；
- 私有编译期开关和双路径测试。

出口：

- 达到 M0 冻结的 1 MiB/4 MiB 门槛；
- 诊断、IR、产物零回归；
- 未启动时明确记录不适用，不计入能力。

### M5：验证、gate tag 与发布列车

交付：

- 全量 CTest、对抗、ASan/UBSan、closeout；
- 生成 `gate-v0.0.52-g16b` 回滚证据，并验证 `gate-v0.0.52-g16a` 是其祖先；
- R1 列车终点生成正式 `v0.0.52` Release；
- 文档、CHANGELOG、测试计数；
- 内存报告与当前实现一致；
- R1 列车终点执行正式 Release。

出口：

- 本计划 §10 的 G16a/G16b 条件全部满足；
- 无 SKIP，无未实现项冒充完成；
- 发布审计和 `docs.cleanup` 通过。

## 5. 专项测试设计

### 5.1 Arena

- 空 arena、单 block、跨 block、连续多个 mark；
- 过期 mark、跨 arena mark、乱序 release；
- 地址复用、大小加法溢出、release 失败状态不变；
- `total` 保持累计 payload 语义，release 不递减；live/peak 独立统计；
- freestanding 布局、对齐、栈和失败语义不变。

### 5.2 SmallVec/ChunkVec

- 0/1/4/5 项边界；
- 内联不触发 arena，spill 后精确 finalize；
- SmallVec 不嵌入最终 parse 结构，finalize 后只保留精确数组；
- finalize 失败不修改原 vec；
- 0/1/255/256/257 跨 chunk；
- chunk 指针稳定、指针表扩容、随机访问；
- compact 只复制 count、失败原子性；
- 大元素和小元素 chunk 大小；
- chunk 目标 16–64 KiB，单元素超过 64 KiB 时允许单元素 chunk；
- 嵌套 scratch mark/release。

### 5.3 Parse union 与 token/body

- 每种 stmt、arg、const init、member kind；
- 错误 kind 访问断言；
- 结构体尺寸静态断言；
- 零初始化和结构体赋值；
- unsafe begin/end kind-only 语句不读取 union payload；
- token chunk 直接迭代与 peek/peek2；
- body/fields compact 后 scratch 立即释放；
- copied bytes 和峰值达到门槛；
- raw asm header、字段路径、注解数组覆盖。

### 5.3.1 Token 与 SourceBytes 所有权

- 唯一标识符、字段名、注解名和 clobber 名在 TokenArena 释放后仍可读取；
- 重复名称建立 intern 项不改变唯一名称的保留语义；
- source image 释放后 parse/IR 不借用其地址；
- raw asm 文本和行跨度在最后一个前端消费者完成前保持有效；
- 提前释放、重复释放和跨模块字符串共享均由 ASan/LSan 与源码变异覆盖。

### 5.4 DI

- 无读取局部变量不产生 DI 位；
- 参数始终已初始化；
- 声明初始化器不要求自身已初始化；
- 赋值目标和 `read` 目标检查 DI；
- `addr` 不要求已初始化；
- 字段路径基址进入候选集；
- 分支、汇合、循环、不可达代码；
- 独立数据流参考模型计算期望 DI，不作为被测实现的一部分；
- 稠密/候选/线性/分块四路对拍；
- 4095/4096/4097 条诊断；
- block size 256/512/1024 仅改变性能，不改变语义。

### 5.5 Retained index 与生命周期

- scratch 释放后 struct/func/member lookup 正确；
- 多模块同名成员；
- 失败路径诊断数据仍可访问；
- IR 字符串、span 文件路径、raw asm 文本、const image 不悬垂；
- token 文本、source image 和共享 CT value 的最后消费者释放正确；
- 按模块/函数释放时机；
- IR builder 冻结后立即释放；
- 驱动、test runner、直接 analysis 消费者全部覆盖。

### 5.6 驱动预检

- stdin/stdout/stderr 全矩阵；
- 普通文件、pipe、`/dev/null`、关闭、终端；
- 输出与输入别名；
- import 闭包；
- 符号链接、硬链接；
- 预检 OOM 与身份检查失败；
- 逐行 token 回收前后内存对比；
- 不物化 token 扫描器如实现，必须与正式 lexer 规则一致。

### 5.7 遥测

- schema 字段、类型、单位和顺序；
- 默认关闭时零统计更新开销，选项解析成本不计入该承诺；
- 输出路径身份、别名和原子提交；
- 与 stats/trace/dump/opt-report 的组合规则；
- `deterministic_core` 的 requested/reserved/live/peak/copied bytes 和分配次数重复一致；
- `observational_full` 才可包含 RSS，RSS 不进入确定性字段或 gate 确定性哈希。

## 6. 差分与回归

必须保持通过：

- 全量 static/runtime conformance；
- VM↔AOT differential；
- checked、W32/W64；
- diagnostics golden/JSON；
- IR dump；
- determinism；
- linemap/GDB；
- release audit；
- 输出身份与文件别名对抗。

规范化比较只允许路径前缀和地址表示差异，不允许语义字段变化。

## 7. OOM 与内存安全对抗

- allocator fault injection 覆盖每个新增分配边界；
- 小 fixture 全分配索引穷举；
- 大 fixture 按阶段和容器类型采样；
- 确认只返回 `TC_IMPL_OOM` 或规定的内部错误；
- 不产生部分输出文件；
- ASan/LSan 检查释放路径；
- token 文本、source image、CT value、IR builder 的提前释放、悬垂指针和重复释放；
- hash 碰撞探测退化；
- DI 候选遗漏、分块顺序、线性快速路径源码变异；
- 驱动预检文件身份与符号链接对抗。

所有变异必须由 `adversarial.frontend_memory` 或对应既有对抗套件杀死；仅增加正常路径测试不构成负向覆盖。

## 8. 性能与内存测量

### 8.1 测量方法

- Release 构建，固定 Clang、OS、arch、profile 和 fixture hash；
- 直接 API 与 CLI 分开；
- stdin/stdout/stderr 配置显式记录；
- arena payload、RSS、copied bytes、allocation count 分开；
- 时间按 §2.2.2 取中位数和冻结尾统计量，B0/Bf 使用相同迭代数；
- macOS 使用 `/usr/bin/time -l`，Linux 使用 `/usr/bin/time -v` 或 `resource.getrusage()`；
- 分配次数固定为 arena 向底层 allocator 申请 block 的次数，arena 子分配次数单独报告。

### 8.2 M0 注册后的验收命令

```sh
cmake -S . -B .tmp/build-0.0.52 \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang \
  -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52 -j 4

python3 tests/tools/frontend_memory_fixtures.py \
  --output-dir .tmp/frontend_memory --check
python3 tests/tools/frontend_memory_contract.py --check

python3 tests/run.py --build-dir .tmp/build-0.0.52 --exec -- \
  python3 tests/tools/frontend_memory_baseline.py \
  --build-dir .tmp/build-0.0.52 --phase B0 --fixture FM-00 \
  --output .tmp/frontend_memory/B0.json --verify-repeat --check-thresholds

ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(toolchain\.frontend_memory_.*|frontend\.memory_.*|adversarial\.frontend_memory)$'
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^adversarial\.frontend_memory$'
```

M0 交付上述生成器、契约检查器和 baseline 工具后，以工具输出为准，避免手工命令口径漂移。`Bfa`/`Bfb` 分别使用 `--phase Bfa`/`--phase Bfb`，并绑定相同冻结迭代数和 fixture manifest。

## 9. 追溯与证据

### 9.1 证据等级

| 等级 | 证据 | 用途 |
| --- | --- | --- |
| E0 | 文档、manifest 元数据 | 范围、字段约定 |
| E1 | 真实源码、descriptor、sidecar | 文件存在、形状可判定 |
| E2 | 可执行 harness + 负向变异 | 缺失、损坏、错配失败关闭 |
| E3 | 独立工具链探针或产品测试 | 特定工具链或产品行为 |
| E4 | 跨 profile/确定性/对抗/发布证据 | 系统级回归与发布准入 |

### 9.2 追溯要求

- 每个 `CONTRACT` 映射具体测试 id 和 fixture；
- 每个 fixture 记录期望来源和证据等级；
- 每个阶段报告绑定 commit、构建身份、工具链和 fixture hash；
- 至少一个负向变异证明对应门禁有效；
- 内存报告符合 [前端内存报告 schema](../gates/schemas/frontend-memory-report.schema.json)，gate bundle 符合 [G16 证据 schema](../gates/schemas/g16-evidence.schema.json)；
- 不得用文档→生成器→门禁→文档闭环替代独立观察；
- 静态形状检查不得升级为行为证明。

## 10. G16a/G16b 门禁

G16a 通过必须同时满足：

1. G16a PhaseSpec、fixture、测量口径、profile 矩阵和正式门槛已冻结并绑定 commit；
2. M1–M3 达到各自内存、copied bytes、分配次数和结构体尺寸目标；
3. 语义、诊断、IR、VM/AOT 产物、调试和确定性零回归；
4. DI 独立参考模型、候选、线性、分块和 4096 上限对拍通过；
5. retained index、早期释放、token/source/CT/IR 所有权对抗通过；
6. OOM、ASan/LSan、hash 碰撞、悬垂指针和文件身份对抗通过；
7. 全量 CTest、全套对抗、closeout、release audit 和 `docs.cleanup` 通过；`conformance.s10_long_branch` 的隔离日志/JUnit 纳入签名 G16a/G16b bundle；
8. 无 SKIP，无未实现项冒充完成；
9. 文档、CHANGELOG、测试计数和当前限制同步。
10. `gate-v0.0.52-g16a` 为 annotated tag 且精确指向 evidence commit；符合 schema 的证据 bundle 和回滚说明完整。

G16b 通过必须同时满足：

1. G16a tag 已通过并为祖先；1 MiB/4 MiB 固定良性 fixture、测量口径和独立预算已冻结；
2. M1–M3 后达到规模预算，或按冻结规则启动并完成流式 Lexer；
3. 流式 Lexer 未启动时明确记录不适用，不计入交付能力；
4. 规模路径的语义、诊断、IR、产物、调试和确定性零回归；
5. 规模 fixture 的 OOM、提前释放、hash 碰撞和顺序对抗通过；
6. `gate-v0.0.52-g16b`、符合 schema 的证据 bundle 和回滚说明完整。

### 10.1 gate 顺序

1. M0 分别冻结 G16a/G16b PhaseSpec、fixture、指标和验收命令；
2. M1–M3 完成核心前端改造；
3. 执行 G16a 全套验收并生成 `gate-v0.0.52-g16a`；
4. 只有 G16a 通过后，才可启动 M4 或 G16b 规模验收；
5. 执行 G16b 验收并生成 `gate-v0.0.52-g16b`；
6. R1 列车终点验证两个 gate tag 均为最终候选提交的祖先，再执行正式 Release。

### 10.2 验收命令

```sh
# 契约、fixture 与内存套件
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(toolchain\.frontend_memory_contract|frontend\.memory_.*|adversarial\.frontend_memory)$'

# 每个 gate 的完整回归与收尾
ctest --test-dir .tmp/build-0.0.52 --output-on-failure
ctest --test-dir .tmp/build-0.0.52 --output-on-failure -R '^adversarial\.'
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^conformance\.s10_long_branch$' \
  --output-log .tmp/g16a-long-branch.log \
  --output-junit .tmp/g16a-long-branch.xml
python3 tests/closeout.py --build-dir .tmp/build-0.0.52
python3 tests/tools/docs_cleanup_check.py
```

`frontend.memory_baseline` 必须分别生成 Bfa/Bfb 报告，并由 `toolchain.frontend_memory_contract` 校验 PhaseSpec 哈希、fixture 哈希、schema、条件项、gate tag 命名与精确提交绑定。G16a bundle 生成必须消费上面的长分支日志/JUnit。

### 10.3 证据 bundle 与回滚

- G16 证据 bundle 至少包含 PhaseSpec SHA-256、commit、fixture 清单、B0/B1/B2/B3/Bfa/Bfb 产物、CTest 结果、对抗变异结果、条件项决策、产物哈希和回滚 tag；G16a 还必须包含隔离长分支日志/JUnit；
- measurement 以 `(kind, fixture_id)` 为唯一键；G16b 必须为 FM-14 与 FM-15 分别提供 B0/Bfa/Bfb，不得用另一 fixture 的报告代替；
- test、adversarial mutation 与 conditional item 的证据文件必须同时记录 SHA-256；验证器在提供 evidence root 时逐文件复核，时间戳必须是合法 RFC3339；
- JSON schema 只验证形状；`toolchain.frontend_memory_contract` 必须另行验证完整 fixture/measurement/test 集合、唯一 ID、profile、工具链与脚本身份、归一化相对路径、条件项和 gate tag 语义；passing evidence 的 annotated rollback tag 必须精确指向 evidence commit；
- 证据 bundle 是 gate 提交生成的外部产物，不把自身提交 SHA 写入版本控制文件后再修改该文件；`commit` 字段绑定被验证的候选提交；
- 条件项未启动时写入 `not_applicable` 决策记录，绑定 Bfb 测量和冻结预算比较，不计入交付能力；
- G16a 失败回滚到 M0/0.0.51 发布基线，不生成能力 gate tag；G16b 失败只回滚规模与可选流式 Lexer 改动，不撤销已通过的 G16a；失败证据的 `rollback_tag` 为 `null`，通过证据才填写对应 gate tag；
- 证据缺失、schema 不匹配、fixture 哈希漂移、长分支证据缺失或 gate tag 未精确绑定 evidence commit 均失败关闭。
- 既有 gate tag 已指向旧候选时不可移动或重写；新候选使用 `gate-v0.0.52-g<gate>-corrective-<N>` 的新 annotated tag（`N` 为无前导零的正十进制整数），当前 active tag 记录在 PhaseSpec `gates[].tag`，证据 schema、生成器、校验器和发布审计必须一致消费。

## 11. 环境与复现

- 宿主：Linux/macOS，Clang，严格 C11；
- 构建：Release 为主，checked/ASan/UBSan 分开；
- profile：`aarch64-linux-user`、`aarch64-baremetal`、`arm32-baremetal`、`riscv32-baremetal`；
- W32/W64 VM 静态与运行时回归保留；
- 32 位宿主工具链可用性由 M0 记录；缺失时按 §1.1.3 的显式 N/A 规则处理；
- 固定 `LC_ALL=C`、`LANG=C`、`TZ=UTC`、工作目录和 stdin；
- 禁网络；
- 临时脚本、fixture 和编译产物置于 `.tmp/`；
- 版本控制生成器与 manifest 位于 `tests/fixtures/frontend_memory/` 和 `tests/tools/`，大 fixture 在 `.tmp/` 物化。

## 12. 交付

- 0.0.52 工具链版本；
- 前端内存优化设计和本开发测试计划；
- G16a/G16b PhaseSpec、内存报告 schema、G16 证据 schema；
- 新增 CTest、fixture 生成器、manifest、traceability 和 baseline 工具；
- G16a/G16b 记录与 gate tag；
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步；
- R1 列车终点正式发布。

## 13. 非目标

- 不在 0.0.52 引入冻结 IR 执行事实层；
- 不引入 JIT、SSA、regalloc、内联、协程、GC 或前端并行；
- 不改变语言、opcode、诊断码、公开 ABI、平台区映射或目标运行时；
- 不修改公开 `TcSpan`；
- 不把 4 MiB 任意源码作为固定内存门槛；
- 不在收益未证明前启用流式 Lexer；
- 不交付 `--mem-stats` 产品 CLI；M0 只使用编译期私有统计构建和探针；
- 不把 RSS 或墙钟时间作为确定性字段。
