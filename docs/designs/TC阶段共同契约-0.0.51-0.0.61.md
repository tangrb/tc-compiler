# TC 0.0.51–0.0.61 阶段共同契约

## 0. 文档定位与权威层级

- 文档状态：基础契约、0.0.54 证据模型、G17c 条件编译与 G17d 动态内存增量已冻结。
- 当前已发布基线：0.0.52 工具链，语言/契约为 0.0.50/2，G0–G16c 已通过，v0.0.52 已发布。
- 当前已发布语言语义、诊断、opcode、ABI 和可观察行为以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准；0.0.54 目标契约以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。
- 目标架构以 [TC 原生编译器设计说明书 0.0.46](TC原生编译器设计说明书-0.0.46.md) 为准。
- 版本顺序、子阶段、gate 和发布列车以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 各阶段独立详细设计见 §15；本文只规定共同契约和跨版本验收。
- 本文规定设计义务，不构成实现证据。任何 PASS 结论必须由真实源码、可执行测试、独立探针或产品运行锚定。

## 1. 共同设计基线

### 1.1 长期目标

1. 保持核心语言最小，只增加可由现有类型、存储、显式控制流和私有 lowering 表达的能力。
2. 保持同一源码、模块搜索路径、profile 和工具链下的诊断、trap、stdout、提交语义、trace/stats/GDB 和产物确定。
3. 保持五区对象模型、指针状态、生命期、别名、必选 trap 和 checked 检查的单一事实源。
4. 保持 W32/W64、四个 AOT profile、软浮点、对齐、ABI 和地址空间差异显式可分档案。
5. 保持私有 `tc_core`、三入口 CLI 和私有目标运行时边界，不引入公共 C ABI、宿主嵌入 API 或源码级 C FFI。
6. 每项能力必须具备独立 Oracle、负向用例、失败关闭路径和可回滚边界。
7. 每个 gate 声明产品结果；纯基础设施 gate 必须说明解锁的后续结果。

### 1.2 非目标

- 不引入核心数组、字符串、切片、泛型、方法、运算符重载或隐式转换。
- 不引入 GC、引用计数、finalizer、自动回收、无界 `alloca`/VLA 或隐式堆分配。
- 不引入通用共享内存并发、动态任务、异步/协程、阻塞 I/O 或未定义竞态语义。
- 不引入 SSA、regalloc、内联或 `@fast` 承诺消费；0.0.61 只做受限 TAC 变换。
- 不把标准库 API、私有 helper 签名或目标运行时 C 符号变成公共 ABI。

### 1.3 统一不变量

| 编号 | 不变量 |
| --- | --- |
| I1 | 前端冻结 IR 是 VM/AOT 的共同输入；后端不得重新解析源码或重建第二套类型事实。 |
| I2 | 所有语言存储归入帧、静态、设备、代码或宿主区；runtime metadata 区是工具链内部资源，不进入语言对象模型。 |
| I3 | 地址 0 保留给 `nullptr`；分配地址是环境定义值，不进入跨优化确定性比较。 |
| I4 | 必选 trap 在所有构建执行；checked 只增加 UB 访问检测，不改变合法程序集合。 |
| I5 | 哈希只用于查找；诊断、模块、IR、符号、section、调试和产物顺序不得依赖哈希遍历序。 |
| I6 | 私有 ID 由模块顺序、源序和冻结 IR 顺序确定；地址、随机数和墙钟不得进入 ID。 |
| I7 | 任何 IR 变换都使派生执行元数据失效；不得消费过期元数据。 |
| I8 | 资源分配、失败、释放和重置必须确定；OOM 不得产生部分对象、部分 IR 或部分产物。 |
| I9 | 旧程序在未使用新能力时保持编译、运行、诊断和产物行为不变。 |
| I10 | 新能力必须显式声明 profile 支持；未支持 profile 失败关闭，不得静默降级。 |
| I11 | 类型、对象、任务、目标边界和阶段门禁各自只有一份权威数据；文档、生成器和检查器消费同一来源。 |
| I12 | 子阶段失败不得阻塞无依赖阶段；G23b 不阻塞 G24，G19a 不依赖 G18。 |

### 1.4 错误与资源模型

- 源级错误使用按版本冻结的封闭诊断码：0.0.50 为 87 码；0.0.54 表为 95 码（C/harness/traceability 已迁移，产品当前发射 91 码，条件编译四码待 G17c 交付）。后续版本新增诊断必须先修订对应标准与 PhaseSpec。
- 库级可预期失败使用显式结果值或既有 `TC_RE_TRAP`，具体 API 在对应版本 M0 冻结。
- 实际 OOM 保持实现级 `TC_IMPL_OOM`（0.0.54 诊断打印 `TC_ERR_OUT_OF_MEMORY`）/退出 70；非法 ID、签名、状态或分发保持 `TC_IMPL_INTERNAL`/退出 71。
- 源/输出 I/O、工具不可用和能力不支持保持退出 70；用法错误保持退出 2。
- 资源上限必须静态或显式有界；动态结构不得通过隐式堆分配绕过上限。
- RSS 和墙钟时间默认只作观测；0.0.52 采用双阈值性能规则，时间不进入确定性字段。
- 0.0.53/G16c 冻结编译期操作计数、索引所有权和算法复杂度预算；墙钟只作观测或冻结双阈值输入。
- metadata、shadow、mark 栈、事件队列和任务通道必须进入统一资源账单。

### 1.5 编译性能架构

- SEM、CT 和 IRGen 热路径不得保留已知无界线性扫描；范围覆盖成员、字段、局部变量、CT 声明/局部、函数、标签和静态对象，替代算法必须保持源序、首声明、可见性和诊断优先级。
- 名称索引与 statement/parse/decl/label 等稠密键直接映射必须声明所有者、生命期、扩容、查询、OOM 和销毁契约。
- hash 只用于查找；碰撞确定性探测，扩容不改变逻辑顺序。
- AOT 源文件定位表按首次观察顺序确定性追加，不得存在与公开模块上限不一致的隐藏固定容量。
- fixture manifest 保存完整文件集、逐文件哈希和拓扑；报告保存原始样本与聚合值，measurement 唯一键为 `(phase, fixture_id, profile, report_kind)`。
- 操作计数、分配计数、arena peak 和墙钟分层报告；Stats OFF 测时间，Stats ON 测操作计数、内存与复制。

## 2. 版本化工件与阶段 schema

### 2.1 私有工件

| 工件 | 拥有者 | 版本规则 |
| --- | --- | --- |
| SLI manifest | 标准库/IRGen | API 版本 + 内容哈希；签名变化必须升版本 |
| 私有类型描述符 side table | IRGen/执行事实层 | schema 版本；由冻结 `TcType` 生成 |
| runtime metadata manifest | runtime/backend | profile + 工具链 + registry revision |
| 对象句柄规则 | runtime/VM/AOT | ID 宽度、generation 宽度、耗尽行为显式冻结 |
| Region schema | runtime/SLI | 容量、mark 深度、对齐、shadow 和逃逸规则显式冻结 |
| 平台事件 descriptor | platform | schema + profile + 源模块/函数身份 |
| TaskDesc | platform/scheduler | schema + profile + 源模块/函数身份 |
| 目标 manifest | backend/driver | profile + 运行时归档 + linker script + 工具链身份 |
| 执行事实 schema | VM/AOT | IR 身份 + profile + checked + registry revision |
| 阶段 schema | 工具链/文档 | gate + 里程碑 + 出口 + 证据类型 |

### 2.2 阶段 schema

每版 M0 使用机器可读 schema 描述：

```text
PhaseSpec {
  gate, version, product_outcome,
  scope, non_goals,
  capability_matrix,
  inputs, outputs,
  milestones[],
  acceptance_criteria[],
  oracles[],
  adversarial_mutations[],
  compatibility, rollback,
  conditional_items[]
}
```

路线图、详细设计、开发测试计划和门禁记录均从同一 PhaseSpec 生成或由其校验。自然语言文档不得与 schema 冲突；在标准未规定的实现/过程事项上以冻结 schema 为准，语言语义始终以对应版本标准为准。任何冲突都必须先修正文档或 schema，不得据冲突产物执行。

### 2.3 Gate tag 与 Release 列车

- R0/G15 的历史单 gate 使用 `gate-vX.Y.Z`；0.0.54 起所有 gate（包括单 gate）统一使用 `gate-vX.Y.Z-g<gate>`，例如 `gate-v0.0.55-g18`。
- R0/G15 reopen 使用 `gate-vX.Y.Z-r<N>`；现代 gate reopen 使用 `gate-vX.Y.Z-g<gate>-r<N>`；历史 `-corrective-<N>` 只用于旧证据迁移。
- gate tag 绑定该 gate 的通过提交；同版子 gate 共享版本号，但 tag 必须唯一。
- G16 passing evidence 的 annotated rollback tag 必须精确指向 evidence commit；仅祖先关系不足，旧 tag 不得移动或重写以适配新候选。
- 条件子 gate 在 PhaseSpec 中标记 `conditional: true`；未启动时 `tag: null`，catalog 状态为 `not_applicable`，且 `tag`、`commit`、`evidence` 均为 `null`。此时只生成 `docs/gates/TC-<version>-<gate>-NA.json`，schema 为 `tc-gate-na-v1`，不生成能力 gate tag。
- 条件子 gate 完成并产品化时使用正常 gate tag 和 Gate Evidence；普通 `conditional_items[]` 完成时生成 `TC-<version>-<item>-COMPLETED.json`，schema 为 `tc-gate-conditional-v1`，evidence 项必须绑定路径与 SHA-256。
- 正式 Release 在列车终点生成 `vX.Y.Z` tag。
- Release gate 验证列车内所有必需 passed gate tag 均为最终候选提交的祖先且证据链完整；`not_applicable` gate 以显式 N/A 决策记录替代，并作为 Release Evidence artifact 绑定。R0 单 gate 可与 Release tag 同提交。
- gate tag 用于回滚；Release tag 用于正式发布。

### 2.4 Gate、Phase 与 Release Evidence

- Gate Evidence 在单个 gate 通过提交上生成，只绑定该 gate 的测试、Oracle、mutation、profile、closeout 与 artifact。
- Phase Evidence 只在 schema 和 verifier 冻结后生成，只绑定该 phase 的 gate evidence，不用于正式发布；当前 0.0.54–0.0.61 未冻结 Phase Evidence 机器契约，因此为可选保留项，不得声称已生成或已验证。
- Release Evidence 在列车最终候选上生成，绑定列车全部必需 passed gate、`not_applicable` gate 的 N/A record、candidate CI/ASan/G11、host matrix 与 artifact，是正式 Release 的唯一总证据。
- release catalog 的 passed gate 记录不可变 evidence 引用：workflow、run、event、ref、artifact、path 与预期 SHA-256；新 gate 不得用候选 CI run 重新生成的 evidence 替代。
- host matrix 必须从实际测量 host 生成的 `tc-measurement-host-v1` 报告派生；组装端不得推断或改写测量 OS、arch、runner 和工具链身份。报告中的 `test_ids` 必须从该 host 的 acceptance state 派生，并与 candidate bundle 的 host 记录集合完全一致。
- 0.0.54 M2 生成 G17c Gate Evidence，M5 生成 G17d Gate Evidence；Phase Evidence 仅在 schema 和 verifier 冻结后可选生成。R2 正式 Release Evidence 在 G19b 通过后生成。

## 3. 标准库私有 lowering 契约（SLI）

TC 标准库源码不获得 `intrinsic` 语法，用户模块也不能发射私有 intrinsic。工具链通过私有 SLI 契约把受信任标准库函数绑定到 IR 模板：

1. 工具链发布时绑定标准库根模块身份、API 版本和内容哈希；用户 include 根不得覆盖它。
2. SLI manifest 声明稳定函数 ID、TC 源码签名、可用 profile、效果、trap 集合、结果模型、资源预算和 IR 模板。
3. SEM 仍按普通 TC 函数检查签名和类型；IRgen 只对受信任模块的绑定函数发射私有 IR。
4. SLI 函数保留普通 TC 函数身份，可直接调用；是否允许取地址由各版 M0 明确。
5. 用户模块不能通过同名函数、同路径伪造或重定义启用 SLI；身份不匹配是用法或能力错误。
6. SLI 只使用 TC 核心类型和现有私有 runtime helper，不建立第二套类型或对象事实源。
7. 每个 SLI 函数必须具备版本不匹配、错误签名、跨 profile、资源耗尽和负向状态测试。
8. 具体 API 生成器只能生成公共具体函数；不得把私有泛型或 `void*` 泄漏到源码。

SLI manifest 是私有实现契约，不进入语言标准，也不构成公共 ABI。

### 3.1 标准库模块与打包

- 标准库根模块使用保留身份 `std`，子模块按 `std.mem`、`std.io`、`std.platform` 组织。
- 0.0.54/G17a 交付 source root/规范包身份、`import a.b` 与 `std.*` 私有只读 source root；点号 import 只从 source roots 解析，旧单组件 import 保持兼容。
- G17b 交付最小核心枚举，G17c 交付条件编译，G17d 的 `std.mem` 依赖 G17a/G17c。
- 标准库由工具链一起发布，使用私有只读 source root；用户 source/include root 不得覆盖。
- 标准库 API 版本与工具链版本分开记录；不匹配时失败关闭。
- 标准库源码必须是普通 TC 模块；私有能力来自 SLI manifest，而不是源码注解或公共语法。

## 4. 私有类型描述符与 metadata 区

### 4.1 类型描述符 side table

- 0.0.54 建立版本化私有类型描述符 side table。
- side table 由冻结 `TcType`、`TcStructDef` 和 profile 布局生成，不进入公共 `TcIR` 形状。
- side table 使用稳定 ID；ID 由模块顺序、源序和冻结 IR 顺序确定。
- side table 是类型事实的投影，不是第二套类型系统；VM/AOT 不得通过它重新解析或改写类型。
- 0.0.60a 复用该 side table 作为 `TcPreparedCore` 类型元数据输入。

### 4.2 Runtime metadata 区

- 每个 profile 保留独立 runtime metadata 区，用于对象表、free-list、checked shadow、Region 元数据和平台事件队列。
- metadata 区不属于语言五区，不得被 TC 源码寻址或通过 raw asm 引用。
- metadata 区容量、对齐、初始化、耗尽和重置必须进入统一 RAM manifest。
- VM 可以使用宿主分配实现 metadata 区，但逻辑容量、耗尽行为和确定性计数必须与 AOT 一致。
- metadata 区不得隐式借用语言堆、普通帧或设备区。

## 5. 对象身份与槽位代际

- 堆对象记录稳定 `object_id`、对象表 `slot_id`/`generation`、类型描述符 ID、区间、生命期和状态。
- `object_id` 不在一次运行内静默回绕；槽位复用时 `generation` 递增，用于运行时元数据完整性。
- 公共指针仍是裸 `ptr<T>`；地址复用后旧指针与新指针不可区分，checked 不承诺 provenance，释放按当前地址 occupant 处理。
- 0.0.54 的 object_id/slot_id/generation 耗尽触发库级 `TC_RE_TRAP`；其它版本未冻结前不得猜测结果，且任何版本都不得继续产生可能混淆的对象。
- checked 访问使用地址、对象状态、类型和 shadow；release build 保持标准 UB 规则。
- 0.0.60a/60b 的索引必须复现现有 containment、one-past、type match、start 最大和 size 最小 tie-break。

## 6. 帧内 Region 契约

- Region 是帧内有界 bump 区域，支持固定深度 mark/release，不是无界 `alloca`/VLA。
- Region 容量、最大 mark 深度、mark 栈、generation shadow 和运行时元数据分别静态记账。
- 公共标准库包装不得返回 Region 指针、暴露区域地址计算或在返回后持有区域指针。
- raw Region handle、mark 和指针运算只允许受信任 SLI 模板使用；模板必须证明 mark 平衡且无逃逸。
- checked 只保证地址未被重用时的 release 后访问检测；地址重用后按新对象处理，不承诺指针 provenance。
- 函数返回自动 close；残留 mark 属运行时内部错误。
- Region 分配不调用堆 allocator，不新增目标 section，不改变静态区布局。

## 7. 标准库 I/O 契约

- 字节缓冲统一使用 `ptr<uint8> + usize`；调用方负责生命期、范围、对齐和只读约束。
- 标准库不得隐式持有缓冲指针，不得在调用返回后使用缓冲。
- G19a 提供标量包装、`write_bytes` 和调用方缓冲格式化，不依赖 Region。
- G19b 提供 Region scratch 格式化，不暴露区域指针。
- 数值格式复用 0.0.50 formatter；输入继续使用完整 Token 解析。
- 格式化结果在提交前完整生成；缓冲不足不得写入部分输出。
- 核心 opcode 与标准库共用私有 I/O intrinsic 和语义 helper。

## 8. 确定性事件与中断契约

### 8.1 事件模型

- 裸机平台首版使用逻辑 tick，而不是墙钟。
- 运行时维护理论 tick；tick 只在冻结的调度点集合推进。
- 外部事件由私有 descriptor 给出 `(tick, event_id, irq_id, payload)` 序列。
- 硬件 ISR 只做最小上下文保存、pending 置位和事件入队；TC handler 在安全点确定性分发。
- 同一 tick 多个 pending 事件按优先级、IRQ 编号确定性排序。
- 非确定性外部输入不属于确定性保证，必须显式标记、录制或拒绝。

### 8.2 首批目标与录制/回放

- 0.0.57 首批仅 `arm32-baremetal` 与 QEMU 确定性事件注入。
- 真实硬件实时模式不进入首版确定性保证。
- 建立版本化事件录制/回放 schema；回放必须复现 tick、pending、handler 顺序和已提交 I/O。
- 真实设备映射由平台 Oracle 验证；QEMU 通过不等于真实硬件已验证。

### 8.3 栈、嵌套与调试

- 每个优先级使用独立静态中断栈；最大嵌套深度和总 RAM 静态可算。
- 栈溢出在写入前失败关闭。
- GDB 通过 debug ELF 私有符号和命令包查询 tick、pending、当前 handler 和向量表。
- 私有符号只出现在调试产物，不构成公共运行时 ABI。

## 9. 静态任务与资源账单

- TaskDesc 是机器可读、版本化私有输入，绑定源模块身份、函数名、task ID、优先级、栈、Region、周期、offset 和通道。
- 任务数量、入口、优先级、栈、Region、周期、offset 和通道均在构建期确定。
- 调度采用离线 schedule table；同 tick 按 task_id 排序，同优先级按冻结 round-robin 规则执行。
- descriptor 必须通过静态可调度性检查和统一 RAM manifest 检查。
- 统一 RAM manifest 覆盖普通栈、中断栈、任务栈、Region、通道、metadata 区和语言堆。
- linker section 断言验证最终产物不超过 manifest。
- 任务内 trap 终止整个程序；不引入动态任务、共享可变内存、阻塞 I/O 或动态锁。

## 10. 目标边界与持续 manifest

- G20 前建立四 profile 目标 manifest 基线；G20/G21 持续追加增量 ABI；G22 冻结最终快照。
- manifest 至少包括工具链、运行时归档、linker script、复位入口、BSS、区基址、栈/帧、Region、中断/任务上下文、私有符号、section、GC 根和 raw asm 隔离规则。
- manifest 由源码、链接脚本和运行时资源持续生成，并由独立 ELF/归档解码器验证。
- 未定义、重复、错版本、跨 profile 和 raw asm 隔离违规均在发布产物前失败关闭。
- manifest 是私有实现契约，不构成 TC 源码可调用的公共 ABI。

## 11. 执行事实层与优化器

### 11.1 G23a：执行事实层

- `TcPreparedCore` 在冻结 IR 和可选 TAC passes 之后按需构建。
- `TcPreparedTarget` 包含目标专属 ABI、frame/slot、saved mask、FP 状态、符号/section/label 计划。
- 稳定 ID 由模块顺序、源序和冻结 IR 顺序确定。
- AOT 只共享目标无关事实，不强制消费 VM 紧凑执行表示。
- 元数据缓存键包含冻结 IR 身份、profile、checked、工具链和私有 registry revision。

### 11.2 G23b：VM 运行态

- `TcVmPreparedProgram` 与 `TcVmRunState` 分离。
- 帧描述符按 `D+1` 管理；frame mem/temps/regs、call args 和 memmove scratch 使用惰性池。
- 静态对象、帧内对象和全局帧地址建立索引。
- 保持一个主执行循环；观测、调试和 trap 慢路径外联。
- G23b 未证明收益时不进入产品路径，且不阻塞 G24。

### 11.3 G24：TAC 优化器

- 管线固定为 `frozen TcIR -> O2 passes -> invalidate -> TcPreparedCore -> TcPreparedTarget -> VM/AOT`。
- O0 保持零 pass；O2 首批顺序固定为精确常量合并、整数 add-zero、标量 copy 传播、无 trap/无效果指令消除。
- 每个 pass 声明 required/produced/invalidated analyses；未声明保留默认全部失效。
- 优化器只消费冻结 IR 和 G23a 有效目标无关事实，不消费 VM 紧凑执行表示。
- 优化不得改变静态接受集、首诊、trap 顺序、stdout、提交、终止、安全代码 UB 性质或调试确定性。

## 12. 可观测性契约

- trace/stats/GDB 是工具链可观察接口；新能力必须定义事件族、字段、顺序、上限和重置语义。
- 优化可以改变物理指令布局，但必须保留源级观察映射；O0/O2 的 trace/stats 默认仍以源 IR 语义报告。
- 新平台事件使用独立事件族，不污染既有 IR/call/mem/io/trap 字段。
- 所有观察输出继续遵守 stdout/stderr 身份、原子提交和失败关闭规则。
- 0.0.52 时间性能采用审查带/失败带；时间和 RSS 不进入确定性字段。

## 13. 能力矩阵

每版 M0 必须冻结以下矩阵，未列出即不支持：

| 能力 | VM W32 | VM W64 | AArch64 user | AArch64 bare-metal | ARM32 bare-metal | RISC-V32 bare-metal |
| --- | --- | --- | --- | --- | --- | --- |
| 静态/运行时语义 | 必选 | 必选 | 必选 | 必选 | 必选 | 必选 |
| 新标准库 API | 按版本 | 按版本 | 按版本 | 按版本 | 按版本 | 按版本 |
| 新私有 intrinsic | 按版本 | 按版本 | 按版本 | 按版本 | 按版本 | 按版本 |
| 新平台能力 | 默认无 | 默认无 | 默认无 | 显式声明 | 显式声明 | 显式声明 |
| checked 附加检测 | 必选 | 必选 | 必选 | 必选 | 必选 | 必选 |
| 调试/观测 | 按能力 | 按能力 | 按能力 | 按能力 | 按能力 | 按能力 |

## 14. 跨版本验收矩阵

| Gate | 核心契约 | 主要独立 Oracle | 硬门槛 | 回滚边界 |
| --- | --- | --- | --- | --- |
| G15 | 发布身份 | 发布审计、工作流变异 | CI/ASan、签名证据、重复保护 | 候选提交与工作流 |
| G16a | frontend lifecycle、DI、IR 所有权 | API 探针、诊断对拍、OOM | arena/copied/分配/尺寸 | 前端与 IR 冻结边界 |
| G16b | 规模扩展 | 固定 fixture、跨工具链基线 | 1 MiB/4 MiB 预算 | fixture 与测量 schema |
| G16c | 编译性能架构、算法复杂度、AOT source-file 边界 | 操作计数、查找对拍、规模拟合、变异 | 热路径复杂度、内存/分配、255/256/257 | 前端索引与 AOT 定位表 |
| G17 | 类型描述符、metadata、内部槽位代际、typed API | 分配器状态机、指针模型 | 四 profile、OOM、checked | registry、stdlib、side table |
| G18 | Region、LIFO、固定 mark、SLI 逃逸 | Region 状态机、模板审计 | 栈/metadata、耗尽、递归 | 帧布局与 SLI |
| G19a | 缓冲 I/O、格式化、提交 | 标准表、I/O 故障注入 | 输出、短缓冲、提交 | stdlib API 与 SLI |
| G19b | Region 格式化 | Region/I/O 联合 Oracle | 无逃逸、无隐式持有 | SLI 与 Region schema |
| G20 | 事件队列、安全点、handler ABI | 平台 Oracle、QEMU、录制/回放 | 时间线、嵌套、栈、reset | descriptor 与私有 ABI |
| G21 | TaskDesc、schedule table、通道 | 调度穷举、通道 Oracle | 可调度性、RAM、上下文 | TaskDesc 与切换 ABI |
| G22 | 目标 manifest、链接边界 | ELF/归档独立解码 | 四 profile、失败关闭 | manifest 与运行时归档 |
| G23a | PreparedCore/Target、稳定 ID | schema、查找对拍、V0/A0 | 内存、setup、零回归 | 元数据 schema |
| G23b | VM 池化、索引、热冷路径 | VM Oracle、tie-break | 逐调用分配、查找、零回归 | RunState schema |
| G24 | pass、失效、源映射 | O0/O2、语义 Oracle、变异 | trap/I/O/终止/调试 | pass 列表与优化契约 |

## 15. 阶段文档索引

| 版本 | 详细设计 | 开发测试计划 |
| --- | --- | --- |
| 0.0.51 | [TC 发布编排详细设计 0.0.51](TC发布编排详细设计-0.0.51.md) | [TC 开发计划 0.0.51](../plans/TC开发计划-0.0.51.md) |
| 0.0.52 | [TC 前端内存优化设计 0.0.52](TC前端内存优化设计-0.0.52.md) | [TC 开发计划 0.0.52](../plans/TC开发计划-0.0.52.md) |
| 0.0.53 | [TC 编译性能架构与算法复杂度设计 0.0.53](TC编译性能架构与算法复杂度设计-0.0.53.md) | [TC 开发计划 0.0.53](../plans/TC开发计划-0.0.53.md) |
| 0.0.54 | [TC 动态内存与宿主对象详细设计 0.0.54](TC动态内存与宿主对象详细设计-0.0.54.md) | [TC 开发计划 0.0.54](../plans/TC开发计划-0.0.54.md) |
| 0.0.55 | [TC 帧内 Region 详细设计 0.0.55](TC帧内Region详细设计-0.0.55.md) | [TC 开发计划 0.0.55](../plans/TC开发计划-0.0.55.md) |
| 0.0.56 | [TC 标准库 I/O 详细设计 0.0.56](TC标准库IO详细设计-0.0.56.md) | [TC 开发计划 0.0.56](../plans/TC开发计划-0.0.56.md) |
| 0.0.57 | [TC 确定性中断运行时详细设计 0.0.57](TC确定性中断运行时详细设计-0.0.57.md) | [TC 开发计划 0.0.57](../plans/TC开发计划-0.0.57.md) |
| 0.0.58 | [TC 静态任务与调度详细设计 0.0.58](TC静态任务与调度详细设计-0.0.58.md) | [TC 开发计划 0.0.58](../plans/TC开发计划-0.0.58.md) |
| 0.0.59 | [TC AOT 目标边界详细设计 0.0.59](TC-AOT目标边界详细设计-0.0.59.md) | [TC 开发计划 0.0.59](../plans/TC开发计划-0.0.59.md) |
| 0.0.60 | [TC 执行事实层详细设计 0.0.60](TC执行事实层详细设计-0.0.60.md) | [TC 开发计划 0.0.60](../plans/TC开发计划-0.0.60.md) |
| 0.0.61 | [TC TAC 优化器详细设计 0.0.61](TC-TAC优化器详细设计-0.0.61.md) | [TC 开发计划 0.0.61](../plans/TC开发计划-0.0.61.md) |

## 16. M0 冻结清单

每版实现开始前必须冻结：

1. PhaseSpec：范围、非目标、产品结果和最小垂直切片。
2. VM/AOT 与四 profile 能力矩阵。
3. 公共 API、SLI manifest、私有 registry 和 side table schema。
4. 类型、对象、metadata、存储、生命期和资源上界。
5. 错误结果、trap、OOM、提交和重置语义。
6. trace/stats/GDB/linemap、事件录制和产物观察契约。
7. 独立 Oracle、fixture、负向变异和验收命令。
8. 兼容性、gate tag、Release 列车和条件项规则。

未完成上述冻结不得进入产品实现。

## 17. 非规范设计参考

- [SLSA Provenance](https://slsa.dev/provenance)：构建来源和工件身份绑定。
- C++ `monotonic_buffer_resource`：区域生命周期与批量释放。
- [LLVM New Pass Manager](https://releases.llvm.org/15.0.0/docs/WritingAnLLVMNewPMPass.html)：分析管理、pass 结果和失效声明。
- [FreeRTOS Static vs Dynamic Allocation](https://www.freertos.org/zh-cn-cmn-s/Documentation/02-Kernel/02-Kernel-features/09-Memory-management/03-Static-vs-Dynamic-allocation)：静态任务资源。
- [AUTOSAR Classic Platform](https://www.autosar.org/standards/classic-platform)：静态 OS 配置和确定性实时模型。

以上链接只记录设计灵感，不作为 TC 语义、实现或验收证据。
