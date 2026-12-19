# TC 前端内存优化设计 0.0.52

本文规定 0.0.52 宿主编译器前端的内存所有权、容器、parse 布局、SEM DI、生命周期和遥测契约。
开发阶段、测试体系和 G16a/G16b 验收流程见 [TC 开发计划 0.0.52](../plans/TC开发计划-0.0.52.md)。
本文不改变语言标准、诊断集合、冻结 IR 形状、公开 ABI 或目标产物格式。

## 0. 文档定位与输入

- 文档状态：重建版草案；G16a/G16b M0 分别冻结测量口径、fixture、PhaseSpec 和正式门槛后进入实现。
- 交付基线：0.0.51 工具链，语言/契约为 0.0.50/2，G0–G15 已通过，v0.0.51 已发布。
- 工具链版本目标：`0.0.52`；语言版本保持 `0.0.50`；契约版本保持 `2`。
- 验收门禁：G16a（核心前端内存）、G16b（规模扩展）。
- 跨阶段共同契约以 [TC 0.0.51–0.0.60 阶段共同契约](TC阶段共同契约-0.0.51-0.0.60.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为唯一权威；
  0.0.46 标准为 clean-sheet 基线。
- 本文只优化宿主 LEX/SYN/IMPORT/SEM/CT/IRGen，不改变 VM、AOT、linemap、GDB 或目标运行时。

### 0.1 可复现设计输入

本设计不依赖仓库外文档。设计输入由以下可复现证据构成：

| 输入 | 用途 |
| --- | --- |
| 固定 fixture 与 SHA-256 | 峰值、copied bytes、分配次数和结构体尺寸基线 |
| 直接前端 API 探针 | 分离 LEX、SYN、SEM、CT、IRGen 成本 |
| CLI/驱动 stdio 矩阵 | 识别输出身份预检和导入扫描的独立内存路径 |
| 源码热点与所有权清单 | 定位固定容量、倍增数组、稠密 DI 和借用字符串 |
| 独立诊断与 OOM Oracle | 证明优化不改变首诊、失败时机和退出映射 |

主观评分、未复现结论和过程性描述不作为设计事实。当前可复现证据以 §3 为准。

### 0.2 规范分层

| 标记 | 含义 | 违背后果 |
| --- | --- | --- |
| `CONTRACT` | 语义、诊断、IR、所有权、OOM、确定性、退出码和 G16a/G16b 必须满足的契约 | 阻塞对应里程碑或 gate |
| `GUIDANCE` | 推荐模块、容器布局、算法、私有符号和工具方案 | 不单独构成失败；替代方案必须证明满足 `CONTRACT` |
| `EVIDENCE` | fixture、探针、报告、计数和复现要求 | 缺失阻塞对应门禁 |

除明确标为 `CONTRACT` 外，本文中的模块名、文件名、私有布局和算法均为 `GUIDANCE`。

## 1. 目标与约束

0.0.52 必须满足：

1. **语义不变**：语法、类型、const_expr、诊断码、诊断顺序、source span、错误退出映射不变。
2. **冻结 IR 不变**：`TcIR`、`TcSpan`、`TcType`、`TcInstr`、`TcOperand`、`TcArg` 的形状和语义不变。
3. **产物不变**：VM/AOT stdout、trap、stats、trace、IR dump、linemap、GDB、asm/obj/elf/flat 不变。
4. **profile 隔离**：不得跨 W32/W64 共享类型节点、struct layout、CT image 或执行元数据。
5. **峰值模型正确**：紧凑化必须伴随 builder scratch 释放；没有释放的精确复制不算峰值优化。
6. **成本不转移**：VM/AOT 不得重新复制或扫描已释放的前端数据。
7. **失败关闭**：OOM、非法 mark、容器契约违例和部分冻结失败不得产生部分 IR 或部分产物。
8. **确定可测**：hash 只用于查找，不参与诊断、模块、IR 或产物顺序；分配地址不得进入可观察结果。
9. **普通程序不回退**：小程序内存不得回退；编译时间采用审查带/失败带双阈值，超过失败带才阻塞，尾部回退单独说明。

## 2. 非目标

- 不引入冻结 IR 执行事实层、紧凑执行流、帧池或对象索引。
- 不引入 JIT、SSA、regalloc、内联、协程、GC 或前端并行。
- 不改变 4 MiB 源码、16 KiB Token、64 MiB CT image、256 层嵌套、8192 模块、4096 诊断等限制。
- 不在第一阶段修改公开 `TcSpan` 或引入 compact span。
- 不把宿主编译器内存策略直接搬到目标运行时。
- 不为普通内部重构增加长期双路径开关。

## 3. 当前基线与证据

### 3.1 结构体尺寸

64 位宿主当前实测：

| 结构体 | 当前大小 | 目标大小 |
| --- | ---: | ---: |
| `TcToken` | 104 B | 保持 |
| `TcSpan` | 24 B | 保持 |
| `TcParseValue` | 144 B | 保持 |
| `TcParseType` | 104 B | 保持 |
| `TcParseArg` | 288 B | 184 B |
| `TcParseInstr` | 192 B | 保持 |
| `TcParseConstInit` | 368 B | 224 B |
| `TcParseStmt` | 1120 B | 568 B |
| `TcParseFunc` | 264 B | 保持 |
| `TcMember` | 120 B | 约 104 B |
| `TcType` | 32 B | 保持 |
| `TcInstr` | 112 B | 保持 |
| `TcDiagnostic` | 88 B | 保持 |

### 3.2 固定 fixture

512 KiB fixture：

- 文件大小：524,288 B；
- 顶层变量数：15,459；
- SHA-256：`ccc7debe1cc30ea8d78a05d17514726fc6e5bec971e776352ab5d4267852d16f`。

直接前端 API 实测：

| 指标 | 数值 |
| --- | ---: |
| lex arena payload | 55,271,424 B |
| parse arena payload | 132,073,472 B |
| SEM analysis arena | 63,412,864 B |
| full analysis arena | 71,911,936 B |

### 3.3 CLI 预检事实

当前 Release 构建下，512 KiB fixture 的峰值 RSS：

| stdin/stdout/stderr 配置 | 峰值 RSS |
| --- | ---: |
| stdout 打开、stderr 关闭 | 约 335.8 MB |
| stdout 关闭、stderr 打开 | 约 335.8 MB |
| stdout、stderr 均打开 | 约 335.8 MB |
| stdout、stderr 均关闭 | 约 125.4 MB |

源码确认 `scan_imports()` 的显式调用由 stderr 打开触发；stdout 打开、stderr 关闭时完整 CLI 仍出现高峰值，说明 `tc_aot_outputs_preflight()` 整体还有未隔离路径。M0 必须增加分阶段遥测，不能只用单一 stderr 开关解释 CLI 基线。

### 3.4 已确认热点

- `parse.c` 的 `vec_push()` 初始容量为 8，常见 1–3 参数指令按 8 项分配；
- lexer 和 parser 的倍增数组把新数组分配在 arena，旧数组保留到 arena 销毁；
- `TcParseStmt` 把 instr、var、cnst、label 全部内联；
- SEM DI 为所有参数和局部变量分配稠密 in/out 矩阵；
- IRGen consts 精确预分配后未同步 `capconsts`，随后 `add_const()` 再次扩容。

上述结论均为 E1 源码证据或 E3 探针证据；正式门槛由 M0 冻结。

## 4. 内存架构与生命周期

### 4.1 生命周期层

```text
CompilationArena / StringPool
  canonical path、identity、display path、长期 interned 字符串、retained index

DriverPreflightScratch
  输出身份预检的逐行 token 与 import 候选；预检结束即释放

TokenArena / TokenChunks
  token 数组与 token 字符串；对应模块 parse 消费完成后释放

ConstructScratchArena
  args、字段路径、注解、raw asm header 等构造临时数组；构造结束即释放

ParseArena
  parse type/value/stmt/func/struct 与最终连续 body/fields 数组

SemScratchArena
  member 构建、CFG、DI、flow 临时数据；按模块或函数释放

SemRetained
  模块路径、struct 定义、函数签名、member 查询索引、类型表引用

CtArena
  CT value tree 与 cache；对应 IR 消费后释放

IrBuilderScratch
  objects/units/vregs/blocks/instructions builder 与 capacity sidecar

IrArena
  冻结 TcIR、const init image、IR 长期字符串
```

### 4.2 所有权不变量

- 冻结 IR 不得指向 TokenArena、ParseArena、SemScratchArena 或 CtArena。
- `TcIR` 引用的字符串必须位于 CompilationArena/IrArena，或由类型表/retained index 长期持有。
- 诊断 buffer 继续拥有字符串副本；借用式接口必须显式命名并保证池生命周期覆盖 buffer。
- arena mark 只能释放同一 arena、同一 generation 的有效 mark。
- 所有释放路径必须可重复调用，失败不得改变已有状态。
- builder 与冻结结果不得共用 arena 后声称降低峰值。

## 5. Arena 增强

### 5.1 Mark/release

`CONTRACT`：

- mark 必须携带 owner 或 arena 唯一 cookie；
- 拒绝跨 arena、过期、乱序和非法 mark；
- release 失败不得改变 arena 状态；
- 所有加减乘检查溢出；
- release 后新建 block 必须可回收。

`GUIDANCE`：

```c
typedef struct TcArenaMark {
    TcArena *owner;
    TcArenaBlock *block;
    size_t used;
    uint64_t generation;
} TcArenaMark;
```

当前 `TcArena.total` 是累计保留 payload，并参与溢出检查。引入 mark/release 前必须明确：

- 将 `total` 改为 live bytes；或
- 保留累计 counter，另设 live/peak 统计。

不得让 `total` 在 release 后静默改变既有累计语义。

### 5.2 独立 scratch arena

以下 builder 必须使用独立 scratch：

- parse body/fields；
- IR objects/units/vregs/blocks/instructions；
- 驱动 import 预检的逐行 token 缓冲。

精确复制完成后立即销毁 scratch。复制峰值必须按“builder live + 精确结果 + 其他阶段 live”计算。

### 5.3 遥测

宿主统计构建可记录：

```text
bytes_requested, bytes_reserved, bytes_live, bytes_peak,
nblocks, nallocations, copied_bytes
```

统计字段和更新逻辑必须由编译期开关控制，或使用外部 sidecar。freestanding 构建保持当前
`TcArena` 布局、对齐、栈使用和失败语义，不引入 libc、POSIX、线程局部状态或动态内存依赖。

## 6. 小型构造向量

### 6.1 `TcSmallVec`

`CONTRACT`：

- 提供实际内联存储、element size、对齐和 typed wrapper；
- 前 4 项写入栈上或 parser 固定缓冲；
- 超过 4 项才进入独立 ConstructScratchArena；
- finalize 只按精确 count 分配一次；
- finalize 失败不修改原 vec；
- 所有权转移和嵌套 scratch mark 规则明确。

`GUIDANCE`：使用 typed macro 或具体带缓冲区的实现，不使用仅含 `void *inline_items` 的概念接口。

适用范围：

- `TcParseInstr.args`；
- `TcParseValue.fields` 与 `field_spans`；
- `TcParseType.params`；
- `TcParseAnnotation.args`；
- raw asm header 的 clause、effect、operand、clobber 数组。

### 6.2 `TcChunkVec`

`CONTRACT`：

- chunk 数据地址稳定；
- chunk 指针表可移动但不暴露给调用方；
- 支持顺序迭代和随机访问；
- push 失败不增加 count；
- compact 失败不修改原 vec；
- compact 只复制精确 count；
- index 和字节乘法检查溢出。

`GUIDANCE`：单 chunk 目标约 64 KiB：

```text
chunk_shift = clamp(floor(log2(64 KiB / element_size)), 0, 8)
```

| 数据 | 策略 | 是否紧凑化 |
| --- | --- | --- |
| token | chunk，直接迭代 | 否 |
| parse body/fields | 独立 builder chunk | 是，复制到 ParseArena |
| IR builder 数组 | 独立 builder chunk | 是，复制到 IrArena |
| 小数组 ≤32 | 内联或常规倍增 | 否 |

parser 缓存当前 chunk 指针，`peek/peek2` 使用 typed inline wrapper。若 chunk 间接寻址导致
时间回退超过 M0 门槛，优先调整 chunk 大小或只对最大数组启用。

## 7. Token 与 Parse 布局

### 7.1 Token

- token 使用 chunk，不做冻结紧凑化；
- token 字符串在 parse 使用期间有效；
- 对应模块 parse 完成后释放 TokenArena；
- parser 不再通过单一连续数组计算 token index。

### 7.2 Tagged union

`CONTRACT`：

- `TcParseStmt`、`TcParseConstInit`、`TcParseArg`、`TcMember` 使用 tagged union；
- 保持零初始化语义和结构体赋值规则；
- 所有访问通过统一访问器；
- debug 构建断言 active member；
- 达到 §3.1 目标尺寸；
- 不改变 span 复制和诊断顺序。

`GUIDANCE`：

```c
typedef struct TcParseStmt {
    TcStmtKind kind;
    TcSpan span;
    TcSpan end_span;
    unsigned unsafe_depth;
    union {
        TcParseInstr instr;
        struct {
            const char *name;
            TcSpan name_span;
            TcParseType type;
            TcParseInstr init;
        } var;
        struct {
            const char *name;
            TcSpan name_span;
            TcParseType type;
            TcParseConstInit init;
        } cnst;
        struct {
            const char *name;
            TcSpan name_span;
        } label;
    } as;
} TcParseStmt;
```

### 7.3 Parse body/fields

- body/fields builder 使用独立 scratch chunk；
- 解析完成后按精确 count 在 ParseArena 分配一次并复制；
- 复制后立即释放 builder scratch；
- 旧倍增数组不得长期保留。

### 7.4 字符串 intern

- 只 intern 重复出现的标识符、字段名、注解名和 clobber 名；
- 唯一标识符采用惰性策略，第二次出现时创建 intern 条目；
- hash 只用于查找，不参与输出顺序；
- 探测长度和碰撞行为有上限，失败关闭；
- 模块 path/display path 是否 intern 由重复率决定。

## 8. SEM DI 稀疏化

### 8.1 候选集

DI 只对可能触发 `TC_CE_UNINITIALIZED` 的对象保留位：

- 作为值读取的局部变量；
- 声明后作为赋值目标的局部变量；
- 作为 `read` 目标的局部变量；
- 字段路径基址局部变量；
- 可能间接读取或写入的逃逸局部变量。

不进入候选集：

- 从未读取、从不重新赋值、也从不作为 `read` 目标的局部变量；
- 入口已初始化的参数；
- `const`；
- 模块 `static var`。

参数按“始终已初始化”处理，不占用 DI 位。

### 8.2 语义保持

- 声明初始化器本身不要求目标已初始化；
- 已有变量的赋值目标和 `read` 目标仍要求已初始化；
- `addr` 不要求已初始化；
- 不可达代码仍按既有规则排除；
- 字段路径基址必须正确进入候选集。

### 8.3 线性 CFG 快速路径

无分支、汇合和循环时按源序一次计算：

- 维护当前已初始化集合；
- 声明初始化器执行后加入集合；
- 读取、赋值目标和 `read` 目标检查集合；
- 结果必须与通用固定点路径一致。

### 8.4 分块 DI

`CONTRACT`：

- 分块不改变数据流结果；
- 分块不改变诊断码、位置和首诊断；
- 必须保留原始虚拟 sequence；
- 必须明确 4095/4096/4097 条诊断的失败时机；
- 排序后插入 buffer 不得改变内部错误时机。

`GUIDANCE`：每块 256 个候选局部变量，block size 通过 256/512/1024 benchmark 冻结。

```text
pool_bytes = 2 × (nnodes + 1) × ceil(block_locals / 64) × sizeof(uint64_t)
```

### 8.5 诊断上限闭合

当前 `sem_push_diag()` 达到 `TC_FRONTEND_MAX_DIAGNOSTICS` 时设置 `TC_IMPL_INTERNAL` 并 `longjmp`。
分块实现必须采用与现有行为一致的失败点，不得简单忽略第 4097 条诊断。M2 前必须冻结：

- 虚拟 sequence 的生成规则；
- 有界收集策略；
- 排序和插入时机；
- OOM 与诊断上限的优先级。

## 9. Retained index 与早期释放

### 9.1 Retained/scratch 分离

`TcMember` 拆为：

```text
TcMemberRetained
  name, module, kind, type/sig/sdef

TcMemberScratch
  parse pointers, decl_index, resolution state
```

retained 内容：

- 模块路径和 input path；
- struct 定义；
- 函数签名；
- member 名称到模块的映射；
- 类型表引用；
- lookup API 返回的稳定字符串和指针。

### 9.2 释放时机

- 模块 SEM 检查完成后释放该模块 scratch；
- 函数 CFG/DI/flow 检查完成后释放该函数 scratch；
- CT value tree/cache 在对应 IR 消费后释放；
- const init image 最终字节复制到 IrArena；
- 不等待整个 analysis 结束。

### 9.3 API 兼容

- `tc_analysis_find_struct/func/member_module` 改为查询 retained index；
- 失败路径仍保留诊断所需数据；
- scratch 释放后 lookup API 继续正确；
- 多模块同名成员行为不变。

## 10. IR 最终化与所有权

### 10.1 Builder 分离

- objects、units、vregs、blocks、instructions 使用独立 IrBuilderScratch；
- 冻结时按精确 count 在 IrArena 分配并复制；
- 冻结后立即释放 builder scratch；
- 冻结 `TcIR` 不保留 capacity sidecar。

### 10.2 consts 容量修复

`build_consts()` 精确预分配后必须同步 `capconsts`，避免 `add_const()` 再次分配新数组。
该修复可独立提交，不改变 const 顺序或值。

### 10.3 字符串所有权清单

必须逐项确认：

- `TcModule.path`；
- `TcFunc.name`、`TcConst.name`、`TcStructDef.name`、`TcField.name`；
- `TcFuncSig.params[].name`；
- `TcArg.name`；
- `TcInstr.span.file` 和 aux span；
- raw asm text、clobber、label；
- const init image 字节。

当前 raw asm text 和 clobber 名已在 IRGen 复制到 analysis arena；其他借用 parse/graph 的字符串必须
复制或 intern 到长期池后才能释放前端 scratch。

## 11. 驱动输出身份预检

`scan_imports()` 逐行调用 lexer，所有行的 token 数组共用一个 arena，内存随行数累积。
该路径是安全边界，不能删除，也不能只看文件前缀后漏掉合法 import。

`GUIDANCE`：

- 每行使用独立临时 arena，行处理结束后销毁；或
- 使用 arena mark/release 回收到行首 mark；或
- 后续实现不物化 token 的 import 候选扫描器，不确定行回退正式 lexer。

M0 必须固定 stdin/stdout/stderr、普通文件、pipe、`/dev/null`、关闭和终端矩阵，并单独计量
驱动预检。该子项不替代 args、token、parse body 和 DI 优化。

## 12. 可观测性

建议增加宿主私有选项：

```text
tc-vm --mem-stats[=<path>] program.tc
tc-aot --mem-stats[=<path>] --emit=... program.tc
```

约束：

- 仅宿主工具可用；
- 默认关闭，正常构建零统计开销；
- 输出路径经过现有身份、别名和原子提交检查；
- 与 stderr/stdout 观察选项的组合规则显式定义；
- RSS 只作观测，不作为确定性字段。

推荐 schema：

```json
{
  "schema": "tc-frontend-memory-v1",
  "source_bytes": 0,
  "driver_preflight": {"arena_requested": 0, "arena_peak": 0, "lines_scanned": 0},
  "stages": {
    "lex": {"requested": 0, "live": 0, "peak": 0},
    "parse": {"requested": 0, "live": 0, "peak": 0},
    "sem": {"requested": 0, "live": 0, "peak": 0},
    "ct": {"requested": 0, "live": 0, "peak": 0},
    "ir_build": {"requested": 0, "live": 0, "peak": 0},
    "ir_frozen": {"requested": 0, "live": 0, "peak": 0}
  },
  "vectors": {
    "tokens": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
    "parse_body": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
    "parse_args": {"count": 0, "inline_hits": 0, "spills": 0, "copied_bytes": 0}
  },
  "sem_di": {"candidate_locals": 0, "blocks": 0, "pool_bytes": 0, "linear_fast_path": false},
  "process_peak_rss_bytes": 0
}
```

## 13. 错误、确定性与平台约束

- 所有新增分配失败映射为 `TC_IMPL_OOM`，退出 70。
- 非法 mark、容器契约违例和部分冻结失败映射为 `TC_IMPL_INTERNAL`，退出 71。
- OOM 后不得继续生成部分 IR 或部分输出。
- hash 不参与诊断、模块、IR 或产物顺序。
- 相同输入必须产生相同 asm、ELF、flat、IR dump 和诊断。
- 32 位宿主构建单独验证 chunk index、字节乘法和统计字段宽度。
- freestanding 构建保持严格 C11，不引入 libc、POSIX、TLS 或动态内存依赖。

## 14. 验证映射

| 设计契约 | 主要验证 |
| --- | --- |
| arena mark/release | 单元、OOM、过期/跨 arena/乱序负向 |
| SmallVec/ChunkVec | 0/1/4/5/255/256/257、跨 chunk、compact 原子性 |
| parse union | 每种 kind、错误 kind 断言、尺寸静态断言 |
| token/body 峰值 | 固定 fixture、copied bytes、RSS、阶段遥测 |
| DI 候选/线性/分块 | 稠密/稀疏/线性三路对拍、诊断上限、顺序变异 |
| retained index | scratch 释放后 lookup、多模块同名、失败路径 |
| IR 所有权 | 字符串清单、提前释放、ASan/LSan |
| 驱动预检 | stdio 矩阵、文件身份、符号/硬链接、OOM |
| 确定性 | 重复构建、跨根、hash 扰动、产物字节 |
| 兼容性 | static/runtime conformance、VM↔AOT、checked、W32/W64、linemap/GDB |

具体套件、fixture、阶段和 G16a/G16b 出口由 [TC 开发计划 0.0.52](../plans/TC开发计划-0.0.52.md) 维护。

## 15. 风险与回滚

| 风险 | 控制 |
| --- | --- |
| 紧凑化复制峰值未下降 | builder 独立 scratch，复制后立即释放 |
| chunk 拖慢解析 | 当前 chunk 缓存、typed inline wrapper、benchmark |
| SmallVec 生命周期错误 | 具体缓冲区、嵌套 mark、OOM 对抗 |
| union 错误访问 | active-member 断言、变体单测、源码变异 |
| DI 候选遗漏 | 读取/赋值/read/addr/字段基址单测、源码变异 |
| DI 分块改变顺序 | 虚拟 sequence、4096 上限闭合、三路对拍 |
| 提前释放悬垂 | 所有权清单、retained index、ASan/LSan |
| hash 碰撞退化 | 负载/探测上限、碰撞 fixture、失败关闭 |
| 统计影响运行时 | 编译期开关或 sidecar，freestanding 零成本 |
| G16b 规模门槛仍过大 | 固定良性 fixture、明确 CI 内存限制、独立 G16b 目标 |

M0–M3 以独立提交落地，可逐项回退；G16a/G16b 分别生成 `gate-v0.0.52-g16a` 和 `gate-v0.0.52-g16b`，不为 union、slab、chunk 增加长期双路径开关。
流式 Lexer 如确需灰度，使用私有编译期开关，并确保两条路径都进入测试。
