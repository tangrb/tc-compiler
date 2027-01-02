# TC 编译性能架构与算法复杂度设计 0.0.53

## 0. 文档定位

- 文档状态：M0–M4 已完成，G16c PASS；evidence commit 为 `e621cff2`，annotated rollback tag 为 `gate-v0.0.53-g16c`。产品实现仍须遵守本稿契约。
- 交付基线：0.0.52 工具链，语言/契约为 0.0.50/2；进入实现前 G16a/G16b 必须已通过。
- 工具链版本目标：`0.0.53`；语言版本保持 `0.0.50`；契约版本保持 `2`。
- 验收门禁：G16c；发布列车：R2。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 机器可读范围见 [TC PhaseSpec 0.0.53](../plans/TC-PhaseSpec-0.0.53.json)；验收流程见 [G16c 验收方案 0.0.53](../plans/TC-G16c验收方案-0.0.53.md)。
- 本文规定设计义务，不构成实现证据；任何 PASS 结论必须由真实源码、可执行测试、独立探针或产品运行锚定。

### 0.1 规范分层

| 标记 | 含义 | 违背后果 |
| --- | --- | --- |
| `CONTRACT` | 复杂度、身份、顺序、所有权、失败关闭、确定性和兼容性义务 | 阻塞对应里程碑或 G16c |
| `GUIDANCE` | 推荐私有结构名、模块划分、容器布局和工具方案 | 不单独构成失败；替代方案必须证明满足 `CONTRACT` |
| `EVIDENCE` | B0–Bfc 报告、fixture、操作计数、对拍、变异和产物证据 | 缺失阻塞对应门禁 |

除明确标为 `CONTRACT` 外，本文中的私有符号名和文件布局均为 `GUIDANCE`。M0 冻结后，度量口径、fixture 身份、正式阈值和验收命令升级为 `CONTRACT`；变更必须重新冻结。

### 0.2 可复现设计输入

| 输入 | 用途 | 当前证据等级 |
| --- | --- | --- |
| `sem*.c` 的 `find_member`、`find_struct_field`、`lookup_local`、`local_slot`、`value_member_at` | 确认 SEM 线性热路径与既有顺序语义 | E1 源码 |
| `ct.c` 的 `func_member_index`、`value_member`、`ct_find_local_entry`、CT 结果访问器 | 确认 CT 线性热路径与缓存身份 | E1 源码 |
| `irgen*.c` 的 `find_local`、`func_id_for`、`static_object_for`、`label_index_of` | 确认 IRGen 线性热路径与冻结 IR 身份 | E1 源码 |
| 三后端 `a64_source_file_index`/`arm32_source_file_index`/`riscv32_source_file_index` 与 `tc_a64_span_arguments` | 确认 AOT 隐藏容量和线性查找 | E1 源码 |
| 既有 retained member `name_slots` | 作为可复用索引基线，不重建第二套成员事实 | E1 源码 |
| 独立作用域模型、操作计数模型、asm/ELF 解码器 | 提供不依赖被测实现回填的期望 | M0 必须建立 E2/E3 |

本表记录 M0 冻结时的基线源码输入；M3 已将三后端 source-file 查找替换为
`backend/common/source_files.c` 的动态有序表与确定性 hash，当前实现以该共享模块为准。

本稿不把源码存在写成性能结论；所有热路径是否成为主要成本必须由 M0 的 B0 操作计数和阶段分解确认。

## 1. 范围与产品结果

本版优化宿主编译器前端与 AOT 发射边界的算法复杂度，为标准库、类型描述符、metadata、Region 和 I/O 的规模增长建立稳定基础。

产品结果：

1. 语义密集型前端热路径不存在已知的无界线性扫描。
2. 成员、字段、局部变量、CT 声明、函数、标签和静态对象查找具有明确的所有权、生命期和确定性。
3. 规模扩展可以通过操作计数、分配计数和固定 fixture 独立验证。
4. AOT 源文件定位表不再存在与公开模块上限不一致的隐藏固定容量。

范围闭合规则：

1. M0 必须枚举 SEM、CT、IRGen 中成员、字段、局部、函数、声明、标签和源文件查找的线性扫描，并逐项分类为“本版索引化”“有界非热路径”或“阻塞冻结”。
2. 凡在固定 fixture 的操作计数中呈超线性增长且属于上述类别的路径，不得以非目标名义跳过；必须纳入 M1–M3 或证明其不属于语义密集型热路径。
3. 流式 Lexer、Parse 容器和模块图算法不在本版默认范围；只有 B0 证明其主要瓶颈时才进入条件项或后续版本。

本版不改变语言语义、诊断集合、冻结 IR、公共 ABI、目标产物格式或调试可观察性。

## 2. 非目标

- 不引入 SSA、regalloc、内联、JIT、前端并行或优化器 pass。
- 不把墙钟时间作为跨宿主硬门槛，也不以合成负载声明广义生产就绪度。
- 不默认启动流式 Lexer；仅在 M0 证据证明 Lex/Parse 成为主要瓶颈时作为条件项。
- 不引入公共性能 CLI、公共 C ABI 或源码级性能注解。
- 不改变 4 MiB 源码、8192 模块、4096 诊断等既有实现上限。
- 不把索引放入公共 `TcIR`、`TcType`、`TcSpan` 或其他冻结结构。

## 3. 权威输入与当前热路径

### 3.1 权威输入

- 语言语义、诊断顺序和 source span 以 0.0.50 标准为准。
- 冻结 IR、类型身份和对象布局以现有契约为准。
- 当前实现热路径以真实源码和可执行 profile 为输入，不以文档表格或历史实现推断。
- 性能期望来自独立操作计数模型、语义对拍和冻结 fixture，不回填自测输出。

### 3.2 必须覆盖的热路径

| 路径 | 当前风险 | 目标 |
| --- | --- | --- |
| SEM `find_member` | 模块成员线性扫描 | 临时成员索引，期望 O(1) 查询 |
| SEM `find_struct_field` | 结构体字段线性扫描 | 每个 `TcStructDef` 的确定性字段索引 |
| SEM `lookup_local` | 局部变量线性扫描 | 名称索引 + 可见性检查 |
| SEM `local_slot` | 每个声明扫描局部表 | statement → local slot 直接映射 |
| SEM `value_member_at` | 每个模块 const/static 扫描成员表 | decl index → member 直接映射 |
| CT `func_member_index` | 每个函数扫描 retained 表 | parse index → retained index 直接映射 |
| CT `value_member` | 每个模块 const/static 扫描 retained 表 | decl index → retained member 直接映射 |
| CT `ct_find_local_entry` 与 CT 结果访问器 | 局部名、模块声明和 CT slot 线性扫描 | unit 局部索引 + decl/local slot 直接映射 |
| IRGen `find_local` | 每个引用扫描局部表 | 名称索引 + 可见性检查 |
| IRGen `label_index_of` | 每个标签声明/引用扫描标签表 | 名称 → 源序 label index 确定性索引 |
| IRGen `func_id_for` | 每个函数/调用扫描函数表 | module + parse index → function ID 直接映射 |
| IRGen `static_object_for` | 每个静态引用扫描对象表 | module + decl index → object ID 直接映射 |
| AOT source-file lookup | 固定 256 数组 + 线性查找 | 动态有序表 + 确定性 hash 索引 |

`TcModuleSem.name_slots` 已实现 retained member 名称索引。M2 的首要工作是复用、审计和补齐其测试，而不是创建另一套 retained member 事实源。

## 4. 复杂度契约

### 4.1 查询与构建

- `CONTRACT`：索引构建为 O(n)，查询为期望 O(1)；热路径不得保留无界顺序扫描作为常规回退。
- `CONTRACT`：直接映射适用于稠密整数键，如 statement index、parse index、decl index、label index；稀疏键使用确定性 hash。
- `CONTRACT`：名称索引使用确定性开放寻址，容量为 2 的幂，装载率不超过 75%；碰撞继续线性探测，容量不足时确定性扩容，不因碰撞拒绝合法源码。
- `CONTRACT`：本版名称 hash 固定复用现有 `sem_name_hash`（64 位异或/乘法哈希，初始值 `1469598103934665603`，逐字节异或后乘 `1099511628211`），初始 slot 为 `hash & (capacity - 1)`；替代 hash 必须重新冻结操作计数模型。
- `CONTRACT`：名称相等按 NUL 结尾字节串的 `strcmp` 语义判断，不引入 Unicode 归一化、大小写折叠或指针身份等价。
- `CONTRACT`：索引不得改变成员、字段、局部变量、函数、标签或源文件的逻辑顺序；输出顺序继续来自既有有序数组和源序 ID。

直接映射的固定契约：

1. 数组长度由权威 parse/retained 计数决定，零长度时不分配或分配一个不公开的最小占位；
2. 每个槽位在发布前初始化，缺失值使用 `SIZE_MAX` 或 `UINT32_MAX`，不得读取未初始化字节；
3. 查询先检查键域，再读取数组；越界键是内部错误，不得回退为扫描；
4. 构建时校验键唯一性、计数乘法溢出和索引值可表示性；
5. 直接映射只保存权威表的下标或 ID，不复制类型、成员、函数或对象事实。

### 4.2 重复名称与可见性

- 模块成员重复时保留当前首成员解析行为，诊断仍按源序报告。
- 结构体字段重复保留既有首字段解析和字段顺序诊断；字段索引不得改变 `TcStructDef.fields`。
- 局部变量重复时保留首声明和 `visible_from`/`stmt_index` 语义。
- 标签重复保留既有首标签解析和诊断；IRGen 标签索引只映射到源序 label 下标，block ID 仍由控制流建立顺序决定。
- 参数始终可见；变量/常量只在声明点之后可见。
- 当前声明的初始化表达式继续使用既有 `declaring_name` 规则，索引不得提前暴露当前槽位。
- 非法输入和重复名称不得因为索引存在而改变首诊、诊断数量或退出映射。

### 4.3 确定性

- hash 只用于查找，不参与诊断、模块、IR、符号、section 或产物顺序。
- 碰撞探测、扩容和首次观察顺序必须确定。
- 索引不得暴露分配地址、随机数或墙钟。
- 相同源码、模块搜索路径、profile 和工具链下，索引行为不得进入可观察差异。

### 4.4 资源模型

- 名称索引的构建成本按实际插入 probe、字符串比较和重哈希次数计量；查询成本按实际 probe/comparison 计量，不用平均 O(1) 代替固定 fixture 的观测。
- 直接映射的查询成本固定为一次边界检查和一次槽位读取；构建成本为 `O(n)` 清零加 `O(n)` 写入。
- 动态有序表的追加为均摊 O(1)；扩容期间的旧表、新表和复制字节必须同时进入峰值与 copied-byte 账单。
- 名称索引峰值至少包含当前 slot 数组、扩容期新 slot 数组和必要的有序事实数组；直接映射峰值至少包含最终数组和构建期临时数组。
- 索引不得以“查询期望 O(1)”为理由隐藏高装载率、超长碰撞链或重复复制；这些都可能使固定 fixture 的操作计数或内存预算失败。

## 5. 总体架构

```text
ParseArena / ModuleGraph
        |
        v
SEM transient members ---- SemMemberIndex ---- member lookup
        |
        +---- struct fields -------- field index ------- field lookup
        |
        v
retained members --------- retained name_slots -- CT/IR member lookup
        |
        +---- decl_to_member -------- value_member_at / CT value member
        |
        +---- function scratch
        |       locals ---- SemLocalIndex
        |       stmt_to_local ---- declaration slot
        |
        v
CT tables ---------------- parse_to_retained_func -- func_member_index
        |                   decl_to_ct_slot ---------- module value/static queries
        |                   unit local index + stmt map - ct_find_local_entry
        |
        v
IR builder ---------------- module_func_ids ------- func_id_for
        |                     module_static_objects - static_object_for
        |                     unit locals + index -- find_local
        |                     unit label index ------- label_index_of
        v
frozen TcIR
        |
        v
AOT emitter --------------- ordered source_files + source_file_hash
```

索引都是私有投影，不成为第二套类型、成员或对象事实源。

## 6. SEM 成员索引

### 6.1 临时成员索引

`TcModuleSem.members` 在 SEM 阶段保存既有构造顺序的成员：import、struct、const/static、func 依次追加，每个类别内部保持 parse 源序。索引不得重排该数组：

- key：成员名称；
- value：`members` 数组下标；
- slot：`uint32_t`，0 表示空，否则为 index + 1；
- capacity：2 的幂；
- hash：固定复用现有 `sem_name_hash`；
- owner：`sem_scratch` 或同生命周期 arena。

构建规则：

1. 按 `members` 既有构造顺序遍历。
2. 同名成员首次插入生效，后续重复不覆盖首索引。
3. 扩容时按既有 slot 顺序重哈希，不改变 value。
4. 查询只返回 `members[value]`，不复制成员事实。

### 6.2 结构体字段索引

每个已完成布局的 `TcStructDef` 增加私有字段索引：

- key：字段名称；value：`def->fields` 下标；slot：`index + 1`，0 表示空；
- 构建发生在字段解析、重复检查和布局完成后，查询只返回权威 `TcField` 指针；
- 重复字段保留既有首字段解析与诊断顺序，索引不得覆盖首项；
- 索引跟随 `TcStructDef` 的所有权；SEM scratch 释放后，凡 retained struct 仍可被 CT/IRGen 查询，其字段索引也必须保留；
- 字段索引不改变字段偏移、只读属性、构造参数顺序或 `TcStructDef` 冻结形状。

### 6.3 模块 const/static 成员直接映射

每个模块在构建 `members` 时同步建立 `decl_index → member index` 直接数组，长度为 `parse->nconsts`：

- 仅 `TC_MEM_CONST`/`TC_MEM_STATIC` 占用槽位，其他类别保持 `SIZE_MAX`；
- `value_member_at` 通过 `(module, decl_index)` 直接读取，不再扫描 `members`；
- retained publish 时按同一顺序建立 `decl_index → retained index`，供 CT `value_member` 使用；
- 数组只保留下标，名称、类型和静态属性仍以 member 为唯一事实源。

### 6.4 retained 成员索引

retained 阶段继续使用现有 `name_slots`/`name_cap` 或等价结构：

- retained 数组与 `members` 一一对应并保留源序；
- CT/IR 只查询 retained index；
- SEM scratch 释放后，retained 名称和索引必须仍有效；
- 不得让 CT/IR 回退到已释放的 `members`。

### 6.5 失败与边界

- 容量、slot 值和下标乘法必须检查溢出。
- OOM 设置 `TC_IMPL_OOM` 并通过既有 `longjmp`/清理路径失败关闭。
- 索引损坏、空名称或非法模块 ID 属内部错误，不得产生部分 IR。
- 哈希碰撞只能增加探测次数，不得新增源码级碰撞上限。

## 7. 局部变量索引

### 7.1 SEM 局部索引

每个函数 body 构建两类私有结构：

1. `SemLocalIndex`：名称 → 首个局部变量下标。
2. `stmt_to_local`：长度为 `nbody + 1` 的直接数组，非声明项为 `SIZE_MAX`。

`lookup_local(name, stmt_index)`：

1. 通过 `SemLocalIndex` 得到首声明下标。
2. 检查 `visible_from < stmt_index`。
3. 返回局部槽位；不扫描其他同名项。

`local_slot(name, visible_from)`：

1. 用 `visible_from` 直接索引 `stmt_to_local`。
2. 校验名称与槽位身份。
3. 返回局部槽位。

`stmt_to_local` 的声明槽位对应当前语句的实际局部项，而不是同名首声明；名称索引才负责 `lookup_local` 的首声明语义。参数不进入 statement 映射。

### 7.2 IRGen 局部索引

`UnitBuild` 在创建局部表时同步构建：

- 名称 → 首个 `IrLocal` 下标；
- 参数标记为始终可见；
- 变量/常量保留 `stmt_index`；
- 当前语句使用 `cur_stmt` 进行可见性判断。

`find_local` 只执行索引查询和可见性检查，不扫描整个局部表。

### 7.3 IRGen 标签索引

`UnitBuild` 在创建源序标签表时同步建立名称 → label index 的确定性索引：

- 标签声明和分支引用共用同一索引；
- 重复标签保留既有首标签解析与诊断，不用索引覆盖首项；
- `label_block[label_index]` 仍在控制流建立时写入，索引不得提前分配或推断 block ID；
- 索引只存在于 unit builder，不进入冻结 `TcIR`。

### 7.4 生命周期

- 索引与局部表同属 function scratch 或 unit builder。
- 函数完成后随 scratch 释放。
- 不得跨函数、跨 unit 或跨 arena 借用指针。
- 索引中的名称指针必须满足局部表相同生命周期。

## 8. CT/IR 函数、声明、局部与静态对象映射

### 8.1 CT 函数成员映射

每个模块构建 `parse_index → retained_index` 直接数组：

- 数组长度为 `parse->nfuncs`；
- 在 retained publish 后构建；
- `func_member_index` 退化为 O(1) 数组访问；
- `SIZE_MAX` 表示内部不一致，失败关闭。

### 8.2 CT 模块声明与结果访问映射

CT 表按模块顺序、const/static 源序建立 `TcCtDecl`。每个模块增加 `decl_index → ct_decl_slot` 直接数组：

- `tc_ct_module_value`、`tc_ct_decl_is_static` 和按 member 查询统一通过该数组定位；
- 缺失键返回既有 `NULL`/`-1` 语义；越界或槽位名称/模块身份不一致属内部错误；
- 映射不复制 CT 值、诊断或状态，`TcCtDecl` 仍是唯一缓存事实源。

### 8.3 CT 局部索引与结果访问映射

每个 program body 或函数 body 建立与 SEM 同构的局部名称索引和 `stmt_to_ct_local`：

- 名称 → 首个 const 局部 slot，查询时检查 `stmt_index` 可见性；
- `stmt_to_ct_local` 长度为 `nbody + 1`，非 const 声明为 `SIZE_MAX`；
- `ct_find_local_entry` 不再扫描 body 和全局 `TcCtLocal` 数组；
- `tc_ct_local_value` 通过 `(module, func_member, stmt_index)` 直接定位 unit，再读取 statement 映射；
- CT 局部索引只覆盖 const 局部；var/参数的语义仍由 SEM/IRGen 局部表拥有。

### 8.4 IR 函数 ID 映射

函数表创建时建立每个模块的 `parse_index → func_id` 直接数组：

- 函数 ID 继续由模块顺序和源序决定；
- `build_units` 通过 `(module, parse_index)` 直接取得 ID；
- 函数引用 lowering 使用同一映射；
- 不改变 `TcIR.funcs` 顺序或公共 `TcFunc` 形状。

### 8.5 静态对象映射

每个模块构建 `decl_index → object_id` 直接数组或确定性哈希：

- 静态对象创建时记录映射；
- `static_object_for` 不再扫描 `statics` 数组；
- `SIZE_MAX`/`UINT32_MAX` 表示缺失或内部错误；
- 映射只存在于 IR builder，不进入冻结 IR。

## 9. AOT 源文件定位表

### 9.1 数据结构

三个后端共享或等价实现：

- `source_files`：动态有序数组，保存文件身份指针和首次观察顺序；
- `source_file_hash`：文件显示名字节串 → 有序数组下标的确定性索引；
- `source_file_count`：有序数组长度；
- owner：emitter allocator 或私有 arena，在 emitter 销毁时释放。

文件身份继续按既有 `strcmp(span.file, file)` 语义判断，不改为指针身份；`<source>` 继续作为空 span 的稳定显示名。三个后端应共享同一私有实现或由逐字节相同的测试证明等价，避免容量和顺序规则漂移。

### 9.2 插入与查询

1. 查询 hash 索引。
2. 命中时返回已有有序下标。
3. 未命中时先追加到有序数组，再插入 hash。
4. trap/location 使用有序下标生成标签和元数据。
5. 查找失败不得改变已有顺序。
6. 有序数组和 hash 槽位都检查容量、乘法和 `index + 1` 溢出；扩容失败保留旧表并设置 OOM。

### 9.3 边界与失败

- 255/256/257 源文件必须有产品测试。
- 容量耗尽按 `TC_IMPL_OOM`/退出 70 处理。
- 不再使用固定 `TC_*_MAX_SOURCE_FILES=256` 作为能力上限。
- 源文件身份指针必须在 emitter 生命周期内有效。
- 输出失败或内部错误不得发布部分汇编/ELF。
- emitter 的所有成功和失败出口必须释放有序数组与 hash 槽位；重复销毁必须幂等。

## 10. 所有权与生命周期

| 结构 | 所有者 | 创建 | 释放 | 跨阶段有效 |
| --- | --- | --- | --- | --- |
| SEM transient member index | `sem_scratch` | `build_members` 后 | SEM scratch release | 否 |
| SEM field index | struct 所属 arena | 字段布局完成 | 随 struct 销毁 | 与 struct 相同 |
| SEM/retained decl→member | `sem_scratch`/retained arena | member 构建/publish | 随对应表释放 | retained 版跨阶段 |
| retained member index | retained arena | `tc_sem_publish_retained` | analysis destroy | 是 |
| SEM local index | `function_scratch` | `build_locals` | 函数完成 | 否 |
| SEM stmt→local | `function_scratch` | `build_locals` | 函数完成 | 否 |
| IRGen local index | `ir_builder` | `build_unit` | unit 完成/builder release | 否 |
| IRGen label index | `ir_builder` | `build_unit` | unit 完成/builder release | 否 |
| CT parse→retained | `ct_arena` | retained publish 后 | CT release | 否 |
| CT decl→slot | compilation arena，随稳定 CT 结果保留 | `build_tables` | analysis destroy | 是 |
| CT unit local index/stmt map | compilation arena，随稳定 CT 结果保留 | `build_tables` | analysis destroy | 是 |
| IR func ID map | `ir_builder` | 函数表创建 | IR builder release | 否 |
| IR static object map | `ir_builder` | 静态对象创建 | IR builder release | 否 |
| AOT source-file table | emitter allocator | 首次 location/trap | emitter destroy | 是 |

所有索引必须满足：

- 名称/键指针的生命周期不短于索引；
- 扩容复制使用 checked 算术；
- arena release 不留下可查询悬空槽；
- OOM 清理不双重释放；
- 默认产品构建不包含统计字段。

## 11. 遥测与度量

### 11.1 私有统计构建

沿用编译期私有统计开关，不新增产品 CLI：

- `frontend.member_lookup_operations`
- `frontend.field_lookup_operations`
- `frontend.local_lookup_operations`
- `frontend.ct_local_lookup_operations`
- `frontend.function_lookup_operations`
- `frontend.ct_value_lookup_operations`
- `frontend.static_lookup_operations`
- `frontend.label_lookup_operations`
- `frontend.source_file_lookup_operations`
- `frontend.index_build_operations`
- `frontend.index_allocations`
- `frontend.index_copied_bytes`
- `frontend.index_peak_bytes`

每次统计必须绑定 metric ID、fixture ID、profile、构建身份和脚本身份。

### 11.2 操作计数定义

- 成员、字段、局部、CT 局部、标签和 source-file 名称查询分别累计 probe 与 comparison；不得只报告合并总数。
- 一次直接映射查询记录一次边界检查和一个成功/失败读取，不记录为线性比较。
- CT 函数、声明和 IR 函数/静态对象映射分别累计直接访问次数。
- 索引构建记录插入、扩容、重哈希和槽位清零次数；重哈希按每个被重新插入的 occupied slot 计一次 probe。
- source-file 查询记录 hash 探测和有序表追加次数。
- 计数不得改变查询结果、诊断顺序或产物。

计数使用饱和加法，饱和本身必须由独立探针发现并失败关闭；正式 fixture 不得出现饱和。每个计数器的单位、归属阶段和是否进入确定性核心必须在 M0 冻结。

### 11.3 报告分层

- `deterministic_core`：操作计数、分配、复制、arena peak、fixture/构建身份。
- `observational_full`：额外记录 RSS、wall/user/system time。
- 时间和 RSS 不进入确定性哈希。
- Stats OFF 用于时间，Stats ON 用于操作计数和内存。

采样报告必须同时保存原始样本和聚合值：

- 每个样本绑定 `(phase, fixture_id, profile, report_kind, repeat_index)`；
- `deterministic_core` 保存每次重复的操作计数、分配、复制和峰值，并校验重复结果逐字节一致；
- `observational_full` 额外保存 RSS 和 wall/user/system time，报告中位数、CV 和原始样本；
- 时间采样使用 Stats OFF，操作计数和内存采样使用 Stats ON，二者不得混为同一构建身份；
- 正式 measurement 唯一键为 `(phase, fixture_id, profile, report_kind)`；同一键的多份原始样本聚合为一份报告引用。

### 11.4 规模模型

对每个 fixture 类别记录：

- source bytes；
- 成员数、字段数、局部数、CT 局部数、函数数、静态对象数、标签数、源文件数；
- 总操作计数；
- 每单位源码操作计数；
- log-log 斜率，仅作诊断/观测；
- 重复点去重后的拟合样本。

正式复杂度门槛由 M0 冻结；不得用重复规模点或跨宿主墙钟直接排名。

## 12. 失败模型与 OOM

- 索引分配失败设置 `TC_IMPL_OOM`，退出映射保持 70。
- 下标、容量、负载和乘法溢出属内部错误，保持 71。
- 索引缺失、槽位损坏、键指针失效或顺序不一致失败关闭。
- 不得发布部分 IR、部分汇编、部分 ELF 或部分 flat。
- 普通小程序必须保持既有内存和时间审查带；具体阈值由 M0 冻结。
- 所有新增动态结构必须有显式 owner 和销毁路径。
- 分配失败优先级高于索引损坏；只有分配成功后的状态不一致才映射 `TC_IMPL_INTERNAL`。
- 扩容采用“新表完成后再发布指针”，失败不得发布半初始化表。

## 13. 确定性与安全

- hash 不参与输出顺序；有序数组和源序是唯一顺序权威。
- 索引不得引入随机数、地址或墙钟。
- 重复名称、哈希碰撞和扩容必须有确定性 fixture。
- source-file 表只保存工具链内部身份，不暴露公共符号。
- 索引不得绕过现有 public/private、import、类型或安全检查。
- raw asm、intrinsics、诊断和调试映射继续消费既有权威事实。

## 14. 兼容性

- 语言版本保持 0.0.50，契约版本保持 2。
- 87 个诊断码、首诊顺序和 source span 不变。
- 冻结 `TcIR`、`TcType`、`TcSpan`、`TcInstr`、`TcOperand` 形状不变。
- VM/AOT stdout、trap、提交、trace/stats/GDB、linemap 和产物确定性不变。
- 四 profile 与 W32/W64 回归必选。
- 32 位宿主未验证时显式记录，不以 W32 target 回归替代宿主验证。

## 15. 风险与控制

| 风险 | 控制 |
| --- | --- |
| hash 顺序泄漏到诊断或产物 | 所有输出继续使用源序和稳定 ID |
| 可见性索引改变首声明 | 独立语义对拍与重复名称 fixture |
| retained 与临时成员索引漂移 | 单一成员事实源，索引仅作投影 |
| 索引常驻内存抵消 G16a 收益 | 分阶段内存预算与 scratch 释放审计 |
| 操作计数本身改变性能 | 私有统计构建，默认产品路径零成本 |
| AOT 动态表引入非确定性 | 首次观察顺序追加，独立产物确定性测试 |
| 合成负载不能代表标准库 | M0 引入计划标准库/工具链真实模块语料 |
| 直接映射键稀疏导致内存膨胀 | 稠密键用直接数组，稀疏键用确定性 hash |
| 碰撞退化被误判为语义错误 | 确定性扩容，不新增源码级碰撞限制 |
| 字段/CT/标签线性路径被遗漏 | M0 热路径清单逐项分类，固定 fixture 操作计数证明范围闭合 |
| 多模块报告只记录根文件 | fixture manifest 和报告保存完整文件集、总字节和逐文件哈希 |

## 16. M0 冻结输出

1. PhaseSpec、能力矩阵和 `status=frozen` 的 commit 绑定。
2. 源码热点清单、复杂度模型、正式阈值及每个阈值的 metric/fixture/profile/phase/判定方向。
3. 由真实文件生成的 fixture manifest、完整文件集、生成器/文件 SHA-256、工具链身份和采样规则。
4. 操作计数、分配、复制、峰值、原始样本和聚合报告 schema。
5. 独立 Oracle、负向变异 ID/目标源码/测试入口/预期失败、验收命令和 CTest 标签。
6. B0 deterministic_core 与 observational_full 可重复报告，以及普通小程序回退基线。
7. 条件项决策规则、32 位宿主验证状态、`gate-v0.0.53-g16c` 回滚点和 R2 列车关系。

M0 出口还必须证明：

- 每个正式 fixture 已物化，manifest 哈希与 PhaseSpec 一致；
- 每个热路径分类都有 B0 操作计数或明确的非热路径论证；
- schema 能拒绝缺失文件、哈希漂移、重复 measurement、空阈值、弱证据和错误 profile；
- 至少一个负向变异证明每个新增门禁失败关闭；
- 本稿中的 `GUIDANCE` 若被替代，替代方案仍满足全部 `CONTRACT`。

未完成上述冻结不得进入产品实现。
