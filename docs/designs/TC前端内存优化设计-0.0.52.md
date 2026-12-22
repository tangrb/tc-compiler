# TC 前端内存优化设计 0.0.52

本文规定 0.0.52 宿主编译器前端的内存所有权、容器、parse 布局、SEM DI、生命周期和遥测契约。
开发阶段、测试体系和 G16a/G16b 验收流程见 [TC 开发计划 0.0.52](../plans/TC开发计划-0.0.52.md)。
本文不改变语言标准、诊断集合、冻结 IR 形状、公开 ABI 或目标产物格式。

## 0. 文档定位与输入

- 文档状态：已冻结；机器可读 [PhaseSpec](../plans/TC-PhaseSpec-0.0.52.json) 为 `frozen`，G16a/G16b 测量口径、fixture、正式门槛和证据 schema 已冻结。
- 交付基线：0.0.51 工具链，语言/契约为 0.0.50/2，G0–G15 已通过，v0.0.51 已发布。
- 工具链版本目标：`0.0.52`；语言版本保持 `0.0.50`；契约版本保持 `2`。
- 验收门禁：G16a（核心前端内存）、G16b（规模扩展）。
- 跨阶段共同契约以 [TC 0.0.51–0.0.60 阶段共同契约](TC阶段共同契约-0.0.51-0.0.60.md) 为准。
- 内存报告与 gate 证据分别遵循 [前端内存报告 schema](../gates/schemas/frontend-memory-report.schema.json) 与 [G16 证据 schema](../gates/schemas/g16-evidence.schema.json)。
- PhaseSpec 与 fixture manifest 分别遵循 [PhaseSpec schema](../gates/schemas/frontend-memory-phase-spec.schema.json) 与 [fixture manifest schema](../gates/schemas/frontend-memory-fixture-manifest.schema.json)。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为唯一权威；
  0.0.46 标准为 clean-sheet 基线。
- 本文优化宿主 LEX/SYN/IMPORT/SEM/CT/IRGen，并单列驱动输出身份预检；不改变 VM、AOT、linemap、GDB 或目标运行时。

### 0.1 可复现设计输入

本设计不依赖仓库外文档。设计输入由以下可复现证据构成：

| 输入 | 用途 |
| --- | --- |
| 固定 fixture 与 SHA-256 | 峰值、copied bytes、分配次数和结构体尺寸基线 |
| 直接前端 API 探针 | 分离 LEX、SYN、SEM、CT、IRGen 成本 |
| CLI/驱动 stdio 矩阵 | 识别输出身份预检和导入扫描的独立内存路径 |
| 源码热点与所有权清单 | 定位固定容量、倍增数组、稠密 DI 和借用字符串 |
| 独立诊断与 OOM Oracle | 证明优化不改变首诊、失败时机和退出映射 |
| 机器可读 PhaseSpec | 绑定范围、指标、fixture、验收命令、条件项和回滚点 |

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
- 不新增依赖 hash 碰撞、探测次数或唯一名称数量的源码级实现限制；碰撞退化必须确定性回退。

## 3. 当前基线与证据

### 3.1 结构体尺寸

64 位宿主基线尺寸：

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

G16a 的机器可读结构体硬门槛为 `TcParseArg`、`TcParseConstInit` 和 `TcParseStmt`；`TcMember` 的约 104 B 目标保留为 M3 retained index 的设计指导。

### 3.2 固定 fixture

512 KiB fixture：

- 文件大小：524,288 B；
- 顶层变量数：14,979；
- SHA-256：`62efd8d7d6feac83f2889eee2c977f7355620d6f35b938b17e49c07c865be93b`。
- 生成器与 manifest：`tests/tools/frontend_memory_fixtures.py`、`tests/fixtures/frontend_memory/manifest.json`。

FM-14/FM-15 分别为 1 MiB/4 MiB，哈希和拓扑计数以 manifest 为准。M0 的直接 API 与 CLI 数值只允许来自绑定 commit、工具链、脚本和 fixture manifest 的 B0 报告。
FM-SMALL 是普通小程序内存回退基线，G16a 最终报告不得高于其 B0 CLI arena peak。

M0 B0（aarch64-linux-user、Release、私有统计构建）：

| fixture | parse peak | SEM peak | driver preflight peak | CLI arena peak | builder copied |
| --- | ---: | ---: | ---: | ---: | ---: |
| FM-00 | 75,819,008 B | 59,815,104 B | 245,497,856 B | 245,497,856 B | 45,695,967 B |
| FM-14 | 151,054,336 B | 231,671,136 B | 490,864,640 B | 508,144,240 B | 91,413,876 B |
| FM-15 | 602,335,232 B | 3,617,781,696 B | 1,963,458,560 B | 4,719,572,112 B | 365,721,358 B |

原始 deterministic_core 与 observational_full 报告位于 `tests/fixtures/frontend_memory/b0/`，由 PhaseSpec 绑定 SHA-256。

### 3.3 CLI 预检事实

源码确认 `scan_imports()` 的显式调用由 stderr 打开触发。M0 必须用 stdin/stdout/stderr、普通文件、pipe、`/dev/null`、关闭和终端矩阵分离计量驱动预检与前端 arena peak；RSS 仅进入 `observational_full`，不能解释或替代确定性 arena 指标。

125 组 stdin/stdout/stderr 组合的确定性结果位于 `tests/fixtures/frontend_memory/b0/preflight-matrix.json`，覆盖普通文件、pipe、`/dev/null`、关闭和终端；`/dev/null` 同源别名按既有身份规则返回用法错误，其余组合必须完成静态检查。

### 3.4 已确认热点

- `parse.c` 的 `vec_push()` 初始容量为 8，常见 1–3 参数指令按 8 项分配；
- lexer 和 parser 的倍增数组把新数组分配在 arena，旧数组保留到 arena 销毁；
- `TcParseStmt` 把 instr、var、cnst、label 全部内联；
- SEM DI 为所有参数和局部变量分配稠密 in/out 矩阵；
- IRGen consts 精确预分配后未同步 `capconsts`，随后 `add_const()` 再次扩容。

上述热点结论为 E1 源码证据；§3.2 的 B0 表由绑定 base commit、源码树哈希、工具链、测量脚本和 fixture manifest 的 E3 探针报告产生，原始报告与 SHA-256 由 PhaseSpec 绑定。

## 4. 内存架构与生命周期

### 4.1 生命周期层

```text
SourceBytes
   caller-owned source image；当前 loader 在 parse 返回后立即释放，token/AST 不得隐式借用其地址

CompilationArena / StringPool
  canonical path、identity、display path、长期 interned 字符串、retained index
  所有可能跨 parse 存活的 token 文本；每个唯一名称一份字节副本和一条索引项

DriverPreflightScratch
  输出身份预检的逐行 token 与 import 候选；预检结束即释放

TokenArena / TokenChunks
   token 数组与 chunk 元数据；对应模块 parse 消费完成后释放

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
- parse AST 不得指向 TokenArena 拥有的字符串；可能跨 parse 存活的标识符、注解名、字段名和 clobber 名必须复制到 CompilationArena/StringPool。
- `SourceBytes` 的所有者、最后使用点和释放点必须显式记录；不得让 token 文本隐式借用已释放的 source image。
- `TcIR` 引用的字符串必须位于 CompilationArena/IrArena，或由类型表/retained index 长期持有。
- 诊断 buffer 继续拥有字符串副本；借用式接口必须显式命名并保证池生命周期覆盖 buffer。
- arena mark 只能释放同一 arena、同一 generation 的有效 mark。
- 所有释放路径必须可重复调用，失败不得改变已有状态。
- builder 与冻结结果不得共用 arena 后声称降低峰值。
- retained name 在 StringPool 中只允许存在一份字节副本；不得先从 TokenArena 复制到临时 token 文本，再复制到 StringPool。
- raw asm text、line spans、标识符、字段名、注解名和 clobber 名必须按 §4.3 的消费者矩阵保留，不能仅按“是否 intern”决定生命周期。

### 4.3 生命周期与消费者矩阵

下表是 `CONTRACT`。M3 实现必须逐项满足；M0 的所有权清单以当前源码消费者逐项确认，不以结构体字段名推断。

| 数据 | owner | 必要消费者 | 最后使用点 | 正常释放点 | 失败路径 |
| --- | --- | --- | --- | --- | --- |
| `SourceBytes` | driver/loader | LEX、root-mode 检测 | `tc_parse_source` 返回 | loader 立即释放 | 读取/解析失败后释放 |
| token 数组 | TokenArena | SYN | parse 完成 | parse 完成后销毁 | parse 失败后销毁 |
| retained name | CompilationArena/StringPool | SYN、SEM、CT、IRGen、诊断、最终 IR | IR 冻结及诊断复制完成 | compilation 结束 | 所有失败路径随 compilation 释放 |
| raw asm text/line spans | ParseArena 或 StringPool | SYN、SEM、IRGen | 对应 IR 冻结 | 最后前端消费者完成后 | 随 parse/compilation 释放 |
| parse AST | ParseArena | SEM、CT、IRGen | 对应模块/函数 IR 冻结 | 最后 IR 消费者完成后 | 诊断复制完成或 compilation 销毁 |
| SEM CFG/DI/flow | SemScratchArena | SEM | 函数 DI 检查完成 | 函数检查完成立即释放 | SEM 失败后释放 |
| member retained index | SemRetained | IMPORT、SEM、CT、IRGen、lookup API | IR 冻结及 lookup 结束 | compilation 结束 | 诊断复制完成后释放 |
| CT value tree/cache | CtArena | CT、IRGen | 最后一个 IR 消费者 | 对应值无消费者后或 compilation 结束 | compilation 销毁 |
| const init image | IrArena | 最终 IR、VM/AOT | IR 销毁 | 随 IR 销毁 | 冻结失败不发布部分 IR |
| IR builder 数组 | IrBuilderScratch | IRGen | 精确冻结完成 | 冻结后立即释放 | 构建失败后释放 |
| driver preflight token | DriverPreflightScratch | import 候选扫描 | 当前逻辑行处理完成 | 行结束即释放 | 预检失败后释放 |

## 5. Arena 增强

### 5.1 Mark/release

`CONTRACT`：

- mark 必须携带 arena 唯一 cookie；cookie 必须在 arena 销毁后重新初始化时仍不与旧 mark 冲突，不能只使用可复用地址；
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

当前 `TcArena.total` 是累计保留 payload，并参与溢出检查。0.0.52 采用以下固定规则：

- `total` 保持“arena 生命周期内累计申请的 block payload”语义，release 不递减；
- 新增分配的溢出检查继续使用 `total`，不得在 release 后静默改变既有累计语义；
- `live` 与 `peak` 是遥测值，由 block/mark 状态或宿主统计 sidecar 计算，不替代 `total`；
- 短生命周期 scratch 通过销毁 arena 回收；同一 arena 上的 mark/release 只用于有界局部构造，不得依赖递减 `total` 来绕过累计预算；
- freestanding 构建保持当前 `TcArena` 布局和失败语义；宿主统计字段不得泄漏到目标运行时 ABI。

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

M0 的确定性口径固定为：

- `requested`：测量阶段内 `tc_arena_alloc` 请求的未对齐字节之和；
- `reserved`/`live`：当前尚未销毁的 arena block payload；M0 不尝试按对象可达性拆分 block 内字节；
- `peak`：每次 block 分配/销毁事件后的最大 `live`，不是仅在阶段边界采样；
- `nallocations`：arena 向底层 allocator 申请的 block 次数；arena 子分配次数单独报告；
- `copied`：lexer token 增长、parser vector 增长、字符串复制、raw asm 文本复制和 IR freeze 的目标写入字节；每次目标写入只计一次。

## 6. 小型构造向量

### 6.1 `TcSmallVec`

`CONTRACT`：

- 提供实际内联存储、element size、对齐和 typed wrapper；
- 前 4 项写入栈上或 parser 固定缓冲；
- 超过 4 项才进入独立 ConstructScratchArena；
- finalize 只按精确 count 分配一次；
- finalize 失败不修改原 vec；
- 所有权转移和嵌套 scratch mark 规则明确。

`TcSmallVec` 是构造期临时容器，不嵌入最终 `TcParseInstr`、`TcParseArg`、`TcParseValue` 或 `TcParseStmt`。finalize 后，parse 结构只保存精确数组指针、count 和必要的容量侧信息；否则 §3.1 的结构体尺寸目标无法同时成立。

`GUIDANCE`：使用 typed macro 或具体带缓冲区的实现，不使用仅含 `void *inline_items` 的概念接口。内联缓冲区只能位于栈上或 parser 的固定临时存储，不得进入 retained parse/IR 结构。

适用范围：

- `TcParseInstr.args`；
- `TcParseInstr.dst_fields` 与 `dst_field_spans`；
- `TcParseValue.fields` 与 `field_spans`；
- `TcParseType.params`；
- `TcParseAnnotation.args`；
- raw asm header 的 clause、effect、operand、clobber 数组。

以下 retained 数组也必须进入容器清单；M1 可选择 ChunkVec、独立 builder 精确冻结或在 M0 报告中证明现有倍增布局已满足门槛，但不得遗漏：

- `TcParseModule.imports/structs/consts/funcs`；
- `TcParseFunc.params/annotations`；
- `TcParseParam.annotations`；
- `TcParseStruct.fields`。

### 6.2 `TcChunkVec`

`CONTRACT`：

- chunk 数据地址稳定；
- chunk 指针表可移动但不暴露给调用方；
- 支持顺序迭代和随机访问；
- push 失败不增加 count；
- compact 失败不修改原 vec；
- compact 只复制精确 count；
- index 和字节乘法检查溢出。

`GUIDANCE`：单 chunk 目标为 16–64 KiB；元素本身超过 64 KiB 时允许单元素 chunk：

```text
chunk_shift = clamp(floor(log2(64 KiB / element_size)), 0, 16)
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
- token 数组在 parse 使用期间有效；token 字符串按 §7.4 进入长期字符串池或保持 source-owned；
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

`TC_STMT_UNSAFE_BEGIN` 与 `TC_STMT_UNSAFE_END` 是 kind-only 语句，不关联 union payload。访问器只对 `TC_STMT_INSTR/VAR/CONST/LABEL` 断言 active member；unsafe 语句使用专用访问器，不读取未激活 union。结构体赋值复制 kind、span、end_span、unsafe_depth 和当前 active payload，不得依赖 union 的未激活字节。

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

- 所有可能跨 parse 存活的标识符、字段名、注解名和 clobber 名都必须直接分配或转移到 CompilationArena/StringPool；每个唯一名称只保留一份字节副本和一条索引项。
- “惰性”仅指重复 token 不产生第二份字符串副本，不表示唯一名称没有索引；否则第二次出现无法在有限复杂度内识别为重复。
- hash 只用于查找，不参与输出顺序；碰撞时继续探测，达到表容量上限时确定性扩容或回退到有界顺序查找，不得因碰撞本身拒绝合法源码。
- 模块 path/display path 与 retained name 共用同一字符串所有权规则；是否进入 intern 表只影响查找成本，不影响生命周期。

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

- 同一时刻最多驻留一个候选局部变量 block 的 in/out pool；`pool_bytes` 是单 block 峰值，不是所有 block 的总和；
- CFG、可达性、前驱/后继和局部 bit 映射可复用，但每个 block 独立求固定点；block 按候选局部变量源序处理；
- 分块不改变数据流结果；
- 分块不改变诊断码、位置和首诊断；
- 必须保留原始虚拟 sequence；
- 每个诊断在产生时获得与原节点检查顺序一致的 virtual sequence；当前 block 结束后按 sequence 与已有 buffer 合并；
- 4095/4096/4097 条诊断的规则固定为：合并后最多保留 4096 条；若第 4097 条按 virtual sequence 应进入 buffer，则设置 `TC_IMPL_INTERNAL` 并停止，不继续后续 block；
- 分配失败始终优先映射 `TC_IMPL_OOM`；诊断上限只在对应诊断按 sequence 应被接受时映射 `TC_IMPL_INTERNAL`；
- 排序后插入 buffer 不得改变首诊断比较键，也不得把上限错误延迟到下一阶段。

`GUIDANCE`：每块 256 个候选局部变量，block size 通过 256/512/1024 benchmark 冻结。

```text
pool_bytes = 2 × (nnodes + 1) × ceil(block_locals / 64) × sizeof(uint64_t)
```

若所有 block 同时驻留，则总 pool 为各 block 公式之和，通常大于稠密 pool，不属于本设计的优化路径。

### 8.5 诊断上限闭合

当前 `sem_push_diag()` 达到 `TC_FRONTEND_MAX_DIAGNOSTICS` 时设置 `TC_IMPL_INTERNAL` 并 `longjmp`。
分块实现必须采用与现有行为一致的失败点，不得简单忽略第 4097 条诊断。M2 实现必须遵循 §8.4 已冻结的规则：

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
- CT value tree/cache 在最后一个 IR 消费者完成后释放；跨模块或跨函数共享的值必须显式保留到 compilation 级，或以引用计数/所有者清单证明释放安全；
- const init image 最终字节复制到 IrArena；
- 不等待整个 analysis 结束。

### 9.3 API 兼容

- `tc_analysis_find_struct/func/member_module` 改为查询 retained index；
- 失败路径仍保留诊断所需数据；
- scratch 释放后 lookup API 继续正确；
- 多模块同名成员行为不变。

CT/IRGen 不得通过已释放的 `TcMemberScratch` 指针访问 parse 数据。它们只能使用 ParseArena 中仍存活的 `TcParseModule`/`TcParseFunc`/`TcParseConstDecl`，或使用 retained index 暴露的稳定 API；具体调用链必须在 M3 前完成所有权审计。

### 9.4 M3 具体内存分区

M3 将 `TcAnalysis` 的宿主内存分为五个具名 arena，全部使用同一 `TcAllocator`，但独立销毁：

| arena | 内容 | 释放点 |
| --- | --- | --- |
| `compilation` | profile、result diagnostic、`TcModuleSem`/`TcStructSlot`、retained member、名称索引、长期字符串 | `tc_analysis_destroy` |
| `sem_scratch` | SEM member 构建、重复检查、签名解析临时数据 | retained 发布后立即销毁 |
| `function_scratch` | 单函数/程序体的 locals、labels、CFG、DI、flow 与指令临时数组 | 对应 `check_body` 返回时销毁 |
| `ct_arena` | CT 表、value tree、cache 与临时 image | IR 精确冻结完成后销毁 |
| `ir_builder` | IR 增长数组、lowering 临时数据与未发布对象图 | IR 精确冻结完成后销毁 |
| `ir_arena` | 最终 `TcIR` 及全部长期数组、字符串、aux 和 const init image | `tc_analysis_destroy` |

`SourceBytes` 继续在 parse 返回后释放；`TokenArena` 继续在 parse 完成时销毁。M3 不改变 parse AST 的保留周期，但 SEM 成功或诊断复制完成后释放其不再需要的 scratch。完整分析在 IR 冻结后释放各模块 ParseArena；SEM-only 在 retained 发布后释放各模块 ParseArena。模块路径、identity 与 display path 继续由 `TcModuleGraph` 持有，直至 analysis 销毁。

### 9.5 Retained member 模型

`TcMember` 保留为 SEM scratch 类型。M3 新增 `TcMemberRetained`，只包含稳定事实：

```text
name, span, is_public, kind, decl_index, import_target,
result.structure.sdef / result.value_type, sig, parse_index
```

`parse_index` 是对应 `TcParseModule` 中 struct/const/func/import 数组的源序下标；retained member 不保存 parse 指针。每个 `TcModuleSem` 在 compilation arena 中保存：

```text
TcMemberRetained *retained; size_t nretained;
uint32_t *name_slots; size_t name_cap; /* member index + 1，0 表示空 */
```

名称索引使用确定性的开放寻址；hash 只用于查表，不参与成员顺序、诊断或产物顺序。碰撞继续探测，容量不足时确定性扩容。索引建立在 SEM 成功之后，CT、IRGen 和公开 lookup API 只读取 retained member。多模块同名成员仍按 `(module instance, name)` 隔离。

### 9.6 发布与释放协议

1. SEM 使用 scratch member 完成名称、类型、签名、注解、CFG/DI 与安全检查。
2. 首个结果诊断复制到 compilation-owned `result_diag` 后，或 SEM 成功且类型表冻结后，调用 `tc_sem_publish_retained()`。
3. 发布函数按源序复制稳定字段、构建名称索引，并使 `TcModuleSem.members/nmembers` 失效。
4. 发布成功后立即销毁 `sem_scratch`；任何 OOM 保持原 scratch 不变并由 analysis 统一销毁。
5. `check_body` 为每个函数创建独立 `function_scratch`，返回或 longjmp 前销毁；CFG/DI pool 不得进入 compilation arena。
6. CT/IRGen 通过 retained API 取 member；需要 parse 数据时按 `parse_index` 访问仍存活的 `TcParseModule`。

### 9.7 IR 精确冻结

IRGen 的一个 `IrBuild` 会话只写 `ir_builder`。冻结时在 `ir_arena` 按精确 count 复制并重接以下对象图：

- `TcIR.modules/structs/funcs/consts/objects/units`；
- `TcStructDef.fields`、`TcFuncSig.params`、`TcFunc.body`；
- `TcUnit.blocks/vreg_types/vreg_objects`；
- `TcBlock.instrs/succs/preds`；
- `TcInstr.args/switch_targets/aux`，包括 raw asm text、operands、output objects、clobbers、labels 与 line spans；
- `TcObject.init` 与 `TcConst.init` 的字节 image。

所有字符串和 image 必须复制到 `ir_arena` 或 compilation arena。冻结验证通过后才发布 `an->ir`，随后销毁 `ir_builder` 与 `ct_arena`。失败时不发布部分 IR，也不提前销毁 builder/CT。

### 9.8 CT image 所有权

CT value tree 与缓存 image 在求值期间属于 `ct_arena`。IRGen 通过深度冻结将最终字节复制到 `ir_arena`，`TcIR` 不保留 CT arena 指针。为保持既有私有 CT 查询 API 在 analysis 返回后仍可读取，冻结完成后将 CT 结果表与 value tree 复制到 compilation arena，再销毁 `ct_arena`；复制使用指针 memoization 保留共享 DAG，避免跨模块/跨函数共享值被指数复制。后续按需 image 也在 compilation arena 物化。跨模块共享的 CT value 无需引用计数：求值 arena 在全部 IR 消费者完成后统一销毁，稳定结果随 compilation 生命周期保留。

### 9.9 生命周期遥测与证据

统计构建在现有 stage 统计之外记录 `sem_scratch_released_bytes`、`function_scratch_released_bytes`、`ct_released_bytes`、`ir_builder_released_bytes` 与 `parse_released_modules`。这些字段只进入私有探针报告，不改变产品 CLI、目标运行时或冻结 IR。`frontend.memory_lifecycle` 必须证明：

- retained lookup 在 sem scratch 与 ParseArena 释放后仍返回稳定指针；
- IR 冻结后 builder/CT 的 live bytes 为零，最终 IR 仍可打印、执行并生成 AOT；
- 每个释放点的 OOM、longjmp、重复销毁与部分冻结失败均失败关闭；
- W32/W64 与四 profile 的语义、诊断、IR、产物和确定性不变。

### 9.10 失败原子性

arena 创建、retained 发布、名称索引扩容、CT image 复制和 IR 冻结任一分配失败都映射 `TC_IMPL_OOM`。非法 `parse_index`、悬垂指针、重复释放、冻结图不一致或部分发布映射 `TC_IMPL_INTERNAL`。所有失败路径保持已发布对象不变，并由 `tc_analysis_destroy` 幂等清理。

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

M0 使用直接 API 探针和编译期私有统计构建，不修改产品 CLI 行为，也不交付 `--mem-stats`。统计构建通过 `TC_FRONTEND_MEMORY_STATS=1` 启用；默认构建不包含统计字段、更新分支或输出路径。驱动预检由同一统计构建的私有探针入口测量，不新增公开 CLI 选项。

统计构建可用私有环境变量 `TC_FRONTEND_MEMORY_STATS_OUT` 指定退出时快照路径；该变量不属于产品 CLI 契约，默认构建不读取。

约束：

- 统计只链接到宿主探针/私有构建，不进入 freestanding 目标运行时；
- 默认关闭时正常产品零统计更新开销；
- 探针输出由 Python 基线工具写入 `.tmp/`，报告路径必须为归一化相对路径；
- RSS 只作观测，不作为确定性字段或本版产品 CLI 输出。

报告分为两类：

- `deterministic_core`：只包含可重复的 requested/reserved/live/peak/copied bytes、分配次数和结构体尺寸，可进入逐字节确定性比较；
- `observational_full`：可额外包含 `process_peak_rss_bytes`，不得进入确定性比较或 gate 的确定性哈希。

推荐 schema（完整定义见 [前端内存报告 schema](../gates/schemas/frontend-memory-report.schema.json)）：

```json
{
  "schema": "tc-frontend-memory-v1",
  "report_kind": "deterministic_core",
  "phase": "B0",
  "fixture_id": "FM-00",
  "source": {"display_path": "program.tc", "bytes": 0, "sha256": "0000000000000000000000000000000000000000000000000000000000000000"},
  "build": {
    "commit": "0000000000000000000000000000000000000000",
    "build_type": "Release",
    "clang_version": "clang version 0.0.0",
    "host_arch": "aarch64",
    "os": "macOS",
    "profile": "aarch64-linux-user",
    "checked": false,
    "optimization_level": "O0",
    "toolchain_manifest_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    "measurement_script_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    "binary_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    "source_tree_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
    "worktree_dirty": false,
    "stats_build": true
  },
  "fixture_manifest_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "driver_preflight": {"requested": 0, "peak": 0, "lines_scanned": 0, "nallocations": 0},
  "stages": {
    "lex": {"requested": 0, "reserved": 0, "live": 0, "peak": 0, "copied": 0, "nallocations": 0},
    "parse": {"requested": 0, "reserved": 0, "live": 0, "peak": 0, "copied": 0, "nallocations": 0},
    "sem": {"requested": 0, "reserved": 0, "live": 0, "peak": 0, "copied": 0, "nallocations": 0},
    "ct": {"requested": 0, "reserved": 0, "live": 0, "peak": 0, "copied": 0, "nallocations": 0},
    "ir_build": {"requested": 0, "reserved": 0, "live": 0, "peak": 0, "copied": 0, "nallocations": 0},
    "ir_frozen": {"requested": 0, "reserved": 0, "live": 0, "peak": 0, "copied": 0, "nallocations": 0}
  },
  "vectors": {
    "tokens": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
    "parse_body": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
    "parse_other": {"count": 0, "chunks": 0, "growths": 0, "copied_bytes": 0},
    "parse_args": {"count": 0, "inline_hits": 0, "spills": 0, "copied_bytes": 0}
  },
  "sem_di": {"candidate_locals": 0, "blocks": 0, "pool_bytes": 0, "linear_fast_path": false},
  "struct_sizes": {
     "TcToken": 104, "TcSpan": 24, "TcParseValue": 144, "TcParseType": 104,
     "TcParseArg": 288, "TcParseInstr": 192, "TcParseConstInit": 368,
     "TcParseStmt": 1120, "TcParseFunc": 264, "TcType": 32,
     "TcInstr": 112, "TcDiagnostic": 88
   },
  "cli_arena_peak_bytes": 0,
  "builder_copied_bytes": 0
}
```

`observational_full` 才可添加 `process_peak_rss_bytes`。schema、字段顺序、单位和缺失字段规则属于 `CONTRACT`；具体探针实现属于 `GUIDANCE`。

## 13. 错误、确定性与平台约束

- 所有新增分配失败映射为 `TC_IMPL_OOM`，退出 70。
- 非法 mark、容器契约违例和部分冻结失败映射为 `TC_IMPL_INTERNAL`，退出 71。
- hash 碰撞、表扩容和顺序回退不得产生新的语言诊断或源码级实现限制。
- OOM 后不得继续生成部分 IR 或部分输出。
- hash 不参与诊断、模块、IR 或产物顺序。
- 相同输入必须产生相同 asm、ELF、flat、IR dump 和诊断。
- W32/W64 目标回归为必选；32 位宿主构建仅在 M0 记录工具链可用性后作为条件验证项。若未提供 32 位宿主工具链，必须用静态断言、W32 target 回归和显式 N/A 记录覆盖，不得静默跳过。
- freestanding 构建保持严格 C11，不引入 libc、POSIX、TLS 或动态内存依赖。

## 14. 验证映射

| 设计契约 | 主要验证 |
| --- | --- |
| arena mark/release | 单元、OOM、过期/跨 arena/乱序负向 |
| SmallVec/ChunkVec | 0/1/4/5/255/256/257、跨 chunk、compact 原子性 |
| parse union | 每种 kind、错误 kind 断言、尺寸静态断言 |
| token/body 峰值 | 固定 fixture、copied bytes、RSS、阶段遥测 |
| DI 候选/线性/分块 | 独立数据流参考模型、稠密/稀疏/线性/分块对拍、诊断上限、顺序变异 |
| retained index | scratch 释放后 lookup、多模块同名、失败路径 |
| IR 所有权 | 字符串清单、提前释放、ASan/LSan |
| 驱动预检 | stdio 矩阵、文件身份、符号/硬链接、OOM |
| 确定性 | 重复构建、跨根、hash 扰动、产物字节 |
| 兼容性 | static/runtime conformance、VM↔AOT、checked、W32/W64、linemap/GDB |
| PhaseSpec/报告/证据 | JSON schema、fixture 哈希、验收命令和 gate 身份校验 |

具体套件、fixture、阶段和 G16a/G16b 出口由 [TC 开发计划 0.0.52](../plans/TC开发计划-0.0.52.md) 维护。

## 15. 风险与回滚

| 风险 | 控制 |
| --- | --- |
| 紧凑化复制峰值未下降 | builder 独立 scratch，复制后立即释放 |
| chunk 拖慢解析 | 当前 chunk 缓存、typed inline wrapper、benchmark |
| SmallVec 生命周期错误 | 具体缓冲区、嵌套 mark、OOM 对抗 |
| union 错误访问 | active-member 断言、变体单测、源码变异 |
| DI 候选遗漏 | 读取/赋值/read/addr/字段基址单测、源码变异 |
| DI 分块改变顺序 | 虚拟 sequence、4096 上限闭合、独立参考模型与四路对拍 |
| 提前释放悬垂 | 所有权清单、retained index、ASan/LSan |
| token 文本随 TokenArena 提前释放 | 长期字符串池、source 生命周期清单、唯一名称直接分配 |
| hash 碰撞退化 | 确定性扩容/顺序回退、碰撞 fixture，不新增源码限制 |
| 统计影响运行时 | 编译期开关或 sidecar，freestanding 零成本 |
| RSS 混入确定性报告 | deterministic_core 与 observational_full 分型，schema 禁止 core 报告包含 RSS |
| 唯一名称无索引导致 O(N²) | StringPool 每个唯一名称一条索引，重复 token 只复用字节副本 |
| DI 分块只增加 padding | 单 block 峰值驻留、CFG 复用、虚拟 sequence 合并 |
| 提前释放破坏 CT/IR 消费者 | §4.3 生命周期矩阵与 M3 所有权审计 |
| G16b 规模门槛仍过大 | 固定良性 fixture、明确 CI 内存限制、独立 G16b 目标 |

M0–M3 以独立提交落地，可逐项回退；G16a/G16b 分别生成 `gate-v0.0.52-g16a` 和 `gate-v0.0.52-g16b`，不为 union、slab、chunk 增加长期双路径开关。
流式 Lexer 如确需灰度，使用私有编译期开关，并确保两条路径都进入测试。
