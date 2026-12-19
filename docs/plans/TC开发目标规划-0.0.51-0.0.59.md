# TC 开发目标规划 0.0.51–0.0.59

## 0. 文档定位

本文规定 TC 编译器从 0.0.51 到 0.0.59 的目标、顺序、里程碑与验收门槛。它是开发规划，
不改变当前语言契约；任一版本涉及语法、opcode、诊断、ABI 或可观察语义变化时，必须先冻结
对应版本的标准与设计，再进入实现。

当前已交付基线为 0.0.50 工具链，语言与契约为 0.0.50/2，G0–G14 全部通过；v0.0.50 已正式发布。
0.0.51 开发分支已建立，当前主题为发布编排与发布安全加固。0.0.48、0.0.49、0.0.50
已交付范围、标准、设计与门禁结论不变。

目标架构以 [TC 原生编译器设计说明书 0.0.46](../designs/TC原生编译器设计说明书-0.0.46.md) 为准，
验证要求以 [TC 开发测试计划 0.0.46](TC开发测试计划-0.0.46.md) 为准。

## 1. 规划原则

1. **先发布安全，再大规模改造**：发布编排、证据绑定和失败关闭必须先稳定。
2. **先前端瘦身，再扩展标准库**：避免模块和源码规模增长继续放大编译期内存。
3. **语言语义版本保持单一主题**：动态内存、I/O、中断、并发和 C 互操作不混入大规模性能重构。
4. **先稳定 ABI/FFI，再建设执行核心**：VM prepared program、帧池、对象索引和 AOT 元数据
   必须在语言、RTOS 与公开 ABI 稳定后集中实施。
5. **优化器最后消费成熟基础设施**：不在引入 SSA/regalloc 的同时建设执行表示和元数据。
6. **每版独立冻结、独立验收、独立回滚**：未达到当前版本退出条件前，不提前合入下一版本的大范围变化。
7. **语义、诊断、IR、ABI、调试和确定性优先于性能收益**：任何可观察回归都失败关闭。

## 2. 版本治理

- 工具链版本每次发布递增。
- 语言/契约版本只在源可见契约变化时递增。
- 标准库 API 使用独立版本，不与语言版本强行绑定。
- 每版开始前冻结：范围、兼容性、VM/AOT 能力矩阵、诊断策略、验收命令和回滚点。
- 禁止把规范变化隐藏在实现补丁中。
- 门禁编号按本路线顺延；已发布的 G0–G14 结论不变。

| 版本 | 主题 | 语言/契约变化 | 建议门禁 |
| ---- | ---- | -------------- | -------- |
| 0.0.51 | 发布编排与发布安全加固 | 无 | G15 |
| 0.0.52 | 编译器前端内存与编译性能优化 | 无 | G16 |
| 0.0.53 | 动态内存标准库（手动管理） | 是否升级核心语言由 API 冻结决定；stdlib 版本递增 | G17 |
| 0.0.54 | I/O 标准库迁移 | 语言/兼容性契约 | G18 |
| 0.0.55 | 裸机平台与中断语义 | 平台契约；语言版本由 M0 决定 | G19 |
| 0.0.56 | 并发与调度 | 有 | G20 |
| 0.0.57 | C 互操作 | 有，公开 ABI/FFI | G21 |
| 0.0.58 | VM/AOT Prepared Core 与执行基础设施 | 无公开语言/ABI 变化 | G22 |
| 0.0.59 | 完整优化管线 | 工具链为主，O0/O2 契约 | G23 |

关键路径：

```text
0.0.51 → 0.0.52 → 0.0.53 → 0.0.54 → 0.0.55
       → 0.0.56 → 0.0.57 → 0.0.58 → 0.0.59
```

### 2.1 术语约定

- “三种 AOT 架构”指 AArch64、ARM32 与 RISC-V32；AArch64 包含 `aarch64-linux-user` 与
  `aarch64-baremetal` 两个 profile，因此当前共有四个 AOT profile。
- “前端内存优化”指宿主编译器的 LEX/SYN/IMPORT/SEM/CT/IRGen 内存与编译时间优化，不改变目标运行时。
- “Prepared Core”指 VM/AOT 在冻结 IR 之后按需构建的私有执行元数据，不属于前端分析生命周期。
- `alloc<T>`、`free<T>` 等记号只表达类型语义，不代表 TC 引入泛型语法；具体 API 语法在 0.0.53 冻结。
- “选定目标”必须在对应版本的 M0 中明确列出 profile；未列出的 profile 应显式拒绝，不得默认支持。

## 3. 逐版本开发目标

### 3.1 0.0.51：发布编排与发布安全加固

#### 目标

完成当前 `tc-0.0.51` 分支范围，保证后续版本通过唯一候选提交、签名证据、tag 与 Release 一致发布。
本版本不改变语言、opcode、诊断码、ABI、IR 或程序语义。

#### 里程碑

**M0：发布边界冻结**

- 固定候选提交、master 快进、签名 G11 证据、tag 和 Release 的绑定规则；
- 固定 CI、ASan、candidate bundle 和 Release-only 验证边界；
- 明确失败关闭、重复发布保护和已发布 tag 不可移动规则。

**M1：Release 依赖与等待**

- candidate bundle 依赖 macOS `test-host`；
- Release gate 有界等待 tag CI 与 tag ASan 均成功；
- 失败、取消或超时不得发布。

**M2：身份与证据校验**

- commit/tag/evidence 查询绑定最终候选提交；
- candidate/ASan bundle 内容与身份校验；
- action SHA 固定、默认只读权限、禁止 `pull_request_target` 和失败开放步骤。

**M3：重复发布与清理保护**

- 拒绝覆盖已正式发布的 Release；
- 候选目录清理限定在专用临时目录；
- 外部工具失败不得发布部分产物。

**M4：验证与发布**

- 完整 CTest、对抗、ASan/UBSan、closeout、release audit 与工作流负向变异；
- G15 通过后按 [TC 发布流程](../process/TC发布流程.md) 正式发布。

#### 退出条件

- 自动/手动 tag 发布使用同一套候选与证据校验；
- Release gate 完整等待 tag CI/ASan；
- 重复发布被拒绝；
- 语言、IR、ABI、诊断和产物格式不变。

### 3.2 0.0.52：编译器前端内存与编译性能优化

#### 目标

在不改变语言语义、诊断顺序、冻结 IR 形状、VM/AOT 产物和 32/64 profile 隔离的前提下，降低宿主
编译期峰值内存与数据搬运成本，为后续标准库和优化器建立稳定、可观测的前端基础。

详细设计见 [TC 前端内存优化设计 0.0.52](../designs/TC前端内存优化设计-0.0.52.md)，
开发测试计划见 [TC 开发计划 0.0.52](TC开发计划-0.0.52.md)。

#### 里程碑

**M0：基线与遥测**

- 固定 stdin/stdout/stderr 矩阵，区分直接前端 API、CLI 与驱动输出身份预检；
- 建立 LEX、SYN、SEM、CT、IRGen 的 requested/live/peak/copied bytes 基线；
- 固定 512 KiB、1 MiB、4 MiB 压力 fixture、哈希和工具链身份；
- 冻结前端 API 与 CLI 的内存、编译时间门槛；
- 建立 IR 字符串所有权清单。

**M1：Parse 热点瘦身**

- 修复 IRGen consts 精确预分配后未同步 `capconsts` 的容量状态；
- 实现 `TcSmallVec`，消除每指令 args 固定容量 8；
- token 使用 chunk，直接迭代，不引入紧凑化复制峰值；
- `TcParseStmt`、`TcParseArg`、`TcParseConstInit`、`TcMember` 使用 tagged union；
- parse body/fields 使用独立 builder scratch，精确冻结后立即释放；
- 重复标识符按重复率惰性 intern。

**M2：SEM DI 稀疏化**

- DI 只跟踪可能读取、赋值或作为 `read` 目标的必要局部变量；
- 参数按入口已初始化处理，不占用 DI 位；
- 线性 CFG 使用一次扫描快速路径；
- 一般 CFG 使用分块 in/out 位集；
- 明确 4095/4096/4097 条诊断的失败时机、虚拟 sequence 和首诊断顺序恢复；
- 分块 DI 与稠密 DI 的诊断码、位置和首诊断完全一致。

**M3：生命周期与 retained index**

- 显式区分 Compilation、Token、Parse、SemScratch、SemRetained、CT、IrBuilder 与 Ir；
- 按模块或函数释放已消费的 parse/SEM/CT scratch；
- 建立 retained symbol/member index，保持现有 lookup API；
- 冻结 IR 不借用前端 scratch；
- IR 字符串、span 文件路径、raw asm 文本和 const init image 的所有权闭合。

**M4：流式 Lexer（条件项）**

- 仅在 M1–M3 后仍无法达到冻结预算时启动；
- 与正式 lexer 共享空白、注释、行继续、UTF-8、CRLF 和 raw asm 规则；
- 错误路径扫描与 diagnostic anchor 逐字节一致。

**M5：验证与发布**

- 全量 static/runtime conformance、VM↔AOT differential、checked、W32/W64；
- diagnostics golden/JSON、IR dump、determinism、linemap/GDB、release audit；
- OOM fault injection、提前释放、hash 碰撞、DI 候选遗漏和分块顺序对抗；
- G16 通过后发布。

#### 退出条件

- M0 冻结的内存与编译时间门槛全部达到；
- 语义、诊断、IR、VM/AOT 产物和调试信息零回归；
- 普通小程序内存与中位编译时间不明显回退；
- 不引入 VM/AOT Prepared Core；
- 流式 Lexer 未达标时不启动，不以部分完成冒充全量支持。

### 3.3 0.0.53：动态内存标准库

#### 目标

建立 typed 手动堆分配与完整对象生命期语义。TC 程序显式调用 `alloc/free`，运行时只负责
分配、对象登记、边界与生命期检查，不自动回收内存。核心语言是否升级由 M1 API 冻结决定，
标准库 API 版本独立递增。

#### 里程碑

**M1：API 与语义冻结**

- typed allocation/free API；
- 手动管理，不提供 GC、引用计数、finalizer 或自动回收；
- `n >= 1`、大小乘法溢出和对齐规则；
- 冻结零初始化或未初始化语义；
- 明确 OOM、double-free 与悬垂指针行为；
- 首版不实现 `realloc`。

**M2：堆对象模型**

- 堆对象描述符；
- 生命期与指针状态；
- checked shadow；
- 对象查找与边界检查。

**M3：分配器**

- 按 profile 实现支持显式 `free` 的 heap allocator；
- 可采用 free-list；不能使用不可释放的 bump arena 代替；
- OOM trap 或返回模型按 M1 冻结执行；
- VM/AOT 一致。

**M4：标准库打包**

- TC 标准库模块；
- 模块身份与 include 路径；
- 与工具链一起发布；
- 独立 stdlib 版本。

**M5：验证与发布**

- VM/AOT 分配、释放、OOM、double-free、悬垂指针和 checked 覆盖；
- 32/64、ABI、差分、确定性与对抗；
- G17 通过后发布。

#### 退出条件

- VM/AOT 行为一致；
- 32/64 与 checked 覆盖完整；
- 不新增公共 C ABI；
- 0.0.52 的前端内存优化能够吸收标准库模块增长。

### 3.4 0.0.54：I/O 标准库迁移

#### 目标

把 `read/write/writeln` 的推荐入口迁移到标准库，核心 opcode 保留为 deprecated 兼容层，
不立即破坏旧程序。本版本需要新的语言/兼容性契约。

#### 里程碑

**M1：API 冻结**

- 类型专用 I/O API；
- 精确格式化与完整 Token 解析；
- all-or-nothing 输出；
- 失败 trap 与提交语义。

**M2：标准库实现**

- 基于 0.0.50 的隐藏 intrinsics；
- 不依赖公开 C FFI；
- VM/AOT 共用语义 helper。

**M3：兼容策略**

- 核心 `read/write/writeln` 标记 deprecated；
- 旧程序继续编译运行；
- 提供 legacy 与标准库模式的明确选择；
- 本版本不删除 opcode。

**M4：迁移验证**

- 新旧输出逐字节一致；
- short-read、EOF、error、closed stdout 与 broken pipe；
- 32/64、golden、差分、确定性与对抗；
- G18 通过后发布。

#### 退出条件

- 新标准库完整工作；
- 旧程序零修改通过；
- opcode 集合不删除；
- 输出、trap 和提交语义零回归。

### 3.5 0.0.55：裸机平台与中断语义

#### 目标

完成 RTOS 方向的第一层：单线程平台能力与中断语义。本版本需要新的平台契约；是否升级
语言版本由中断暴露方式在 M0 冻结。

#### 里程碑

**M0：范围冻结**

- 选定首批目标；
- board/device 配置不进入 `tc.project`；
- 中断确定性模型、内存模型、诊断策略；
- VM/AOT 能力边界。

**M1：平台能力**

- 向量表；
- 中断控制器；
- 启动与复位；
- 上下文保存与恢复；
- board/device 描述。

**M2：中断语义**

- 进入与返回；
- 优先级与屏蔽；
- 嵌套；
- 与 trap、I/O 的交互；
- 中断时间线。

**M3：工具链**

- trace 新事件族；
- GDB monitor 增量命令；
- linemap 与调试信息；
- 不破坏 0.0.47 已冻结的输出契约。

**M4：验证与发布**

- 至少一个目标端到端中断运行；
- 时间线确定；
- 上下文保存恢复正确；
- VM/AOT 或独立平台 Oracle、差分、确定性与对抗；
- G19 通过后发布。

#### 退出条件

- 至少一个目标端到端中断运行；
- 时间线确定；
- 上下文保存恢复正确；
- 尚不引入任务调度。

### 3.6 0.0.56：并发与调度

#### 目标

在中断平台之上增加任务、调度、同步和上下文切换。本版本需要新的语言/运行时语义。

#### 里程碑

**M1：语义冻结**

- 任务模型；
- 调度策略与 tick；
- 同步原语；
- 竞态与内存模型；
- 阻塞 I/O；
- 任务内 trap；
- 确定性调度规则。

**M2：运行时**

- 任务控制块；
- 独立栈；
- scheduler；
- context switch；
- 首版最小同步原语集合。

**M3：后端**

- 上下文切换 ABI；
- FP 状态保存；
- 栈切换；
- 中断与任务边界。

**M4：工具与验证**

- task-aware trace 与 GDB；
- 确定性调度测试；
- 同步与竞态对抗；
- VM/AOT 一致性；
- G20 通过后发布。

#### 退出条件

- 多任务确定性执行；
- 上下文切换与同步正确；
- 已定义程序无数据竞争；
- RTOS 基础闭环完成。

### 3.7 0.0.57：C 互操作

#### 目标

在 ABI、链接模型与 RTOS 上下文切换稳定后，开放 source-level TC↔C。本版本冻结公开符号与
FFI/ABI 契约，是语言/互操作主线的最后阶段。

#### 里程碑

**M1：公开契约冻结**

- `extern "C"` 语法；
- 符号命名；
- C/TC 类型映射；
- 布局与对齐；
- 调用约定；
- 回调；
- VM 静态检查与 AOT 执行边界。

**M2：前端与 IR**

- extern 声明；
- SEM 签名与布局检查；
- 外部调用表示；
- 诊断规则。

**M3：驱动与链接**

- C 对象与归档输入；
- 目标 flags；
- 资源身份与输出保护；
- 符号解析与失败关闭。

**M4：验证**

- TC→C 与 C→TC；
- 标量、指针与 packed composite；
- 回调；
- RTOS 上下文切换下 C ABI 保持；
- 全部已支持 AOT profile；
- G21 通过后发布。

#### 退出条件

- 端到端 C 互操作；
- 明确不支持 variadic、vector、bit-field 与 over-aligned；
- 公开 ABI 文档冻结；
- 不把“语法可解析”当作完成。

### 3.8 0.0.58：VM/AOT Prepared Core 与执行基础设施

#### 目标

在语言、RTOS、C 互操作和公开 ABI 稳定后，建设 VM/AOT 共享的执行事实层和私有适配层，
降低 VM 调度、对象查找、帧管理和 AOT 元数据重复计算成本。本阶段不改变语言语义、trap 顺序、
stats/trace/GDB 输出和目标产物格式。

#### 里程碑

**M0：基线与原型**

- 完成 V0/A0 workload、输出 Oracle 和热路径计数；
- 分离 setup/run/reset、emitter、外部工具和产物 I/O 成本；
- 原型测量紧凑执行流、对象索引、帧池和 ABI/frame/object cache 的内存与时间收益；
- 冻结元数据预算、数据布局和失败关闭边界；
- 原型未证明收益时不进入产品实现。

**M1：Prepared Program 与 Run State**

- `TcPreparedCore` 在冻结 IR 之后按需构建；
- `TcVmPreparedProgram` 与 `TcVmRunState` 分离；
- unit/type/field/call/object/instr/debug 元数据使用稳定 id 和偏移；
- 紧凑执行指令与预解码操作数先以 VM 私有原型验证；
- AOT 只共享事实，不强制消费 VM 执行表示。

**M2：运行状态池与索引**

- 帧描述符数组可按 `D+1` 管理，frame mem/temps/regs 使用惰性 size-class pool；
- 静态对象区间索引和帧内对象索引；
- 全局帧地址索引；
- call 参数 scratch；
- memmove scratch；
- 索引查询复现 containment、one-past、type match、start 最大和 size 最小的 tie-break。

**M3：热冷路径分离**

- 保持一个主执行循环；
- 快速路径与观测/调试慢路径外联，不维护三套完整 dispatch；
- 每条执行指令预计算 linemap index；
- 明确 `current_instr/current_unit/current_span/current_bb/current_insn` 的保存恢复规则；
- trap、stats、trace、GDB、restart/reset 与当前 VM Oracle 完全一致。

**M4：AOT 元数据与缓存**

- 目标无关共享事实层；
- AOT 目标专属 ABI、frame/slot、saved mask、float state、符号/section/label 计划；
- type id、字段路径、调用签名、对象描述符和 frame descriptor cache；
- 保留目标专属 preflight 和防御性检查；
- emitter writer 若 byte-golden 尚未成熟，可后移到 0.0.59。

**M5：验证与发布**

- 四 profile、checked、W32/W64、ABI fuzz、TC↔C 双向互操作；
- VM Oracle、trace/stats/GDB/reset、asm/obj/elf/flat 与调试产物；
- OOM、ASan/LSan、深递归、大对象、tie-break 变异和确定性；
- G22 通过后发布。

#### 退出条件

- 元数据额外内存不超过 M0 冻结预算；
- setup 分配次数与对象/帧查找成本达到 M0 门槛；
- 正常执行路径消除每次调用的帧内存和 args 临时分配；
- 语义、trap、stats、trace、GDB、reset 和产物零回归；
- 不引入 JIT、SSA、regalloc 或内联。

### 3.9 0.0.59：完整优化管线

#### 目标

在语义、ABI、RTOS、FFI 和执行基础设施稳定后，引入完整优化器。本版本以工具链实现为主。

#### 里程碑

1. pass 管线与 O0/O2 契约；
2. CFG、liveness 与 SSA；
3. linear-scan regalloc；
4. 内联与 `@fast` 消费；
5. emitter writer、输出路径和 AOT 元数据消费；
6. 调试、linemap、确定性与性能适配；
7. 差分、ABI、checked、对抗与发布验证。

#### 退出条件

- 性能有可观测提升；
- 语义、诊断、ABI、调试和确定性零回归；
- O0/O2 行为明确；
- 优化器直接消费 0.0.58 的成熟执行元数据；
- G23 通过后发布。

## 4. 依赖与并行工作

### 4.1 必须串行

```text
发布编排加固 → 前端内存优化 → 动态内存标准库 → I/O 标准库
  → 中断平台 → 并发调度 → C 互操作 → Prepared Core → 完整优化器
```

- 前端内存优化必须在标准库大规模扩展前完成；
- 中断平台必须先于并发调度；
- RTOS 稳定必须先于 C 互操作冻结公开 ABI；
- C 互操作稳定必须先于 Prepared Core 产品实现；
- Prepared Core 稳定必须先于完整优化器消费执行元数据。

### 4.2 可并行

- 0.0.53–0.0.57 期间可并行开展 V0/A0 基线，只观测，不改变产品路径；
- 0.0.56 后可起草 Prepared Core RFC，0.0.57 ABI 冻结后完成详细设计；
- 0.0.58 原型通过后可冻结优化器 RFC；
- 前端内存 fixture 可随标准库模块增加持续扩展，但验收门槛属于 0.0.52；
- AOT emitter writer 的 byte-golden 和输出失败映射研究可提前开展。

## 5. 风险与控制

| 风险 | 控制 |
| --- | --- |
| 发布编排未稳定即开始大范围改造 | 0.0.51 未发布前不启动 0.0.52 产品实现 |
| 前端紧凑化把成本转移给 VM/AOT | 冻结 IR 自包含，VM/AOT 不重新复制或扫描重型前端数据 |
| DI 稀疏化漏诊或改变首诊断 | 候选规则单测、虚拟 sequence、4096 上限闭合、稠密/分块/线性三路对拍 |
| 提前释放导致悬垂指针 | 所有权清单、retained index、ASan/LSan、提前释放对抗 |
| 标准库放大编译内存 | 0.0.52 门槛先冻结，0.0.53/0.0.54 用真实模块回归 |
| 中断/并发语义不稳定 | 0.0.55 与 0.0.56 分版冻结、分版验收 |
| C ABI 冻结过早 | 放在 RTOS 之后，Prepared Core 之前 |
| Prepared Core 内存预算不现实 | M0 原型测量，未证明收益不进入产品实现 |
| 对象索引改变 tie-break | 独立 Oracle、边界对拍、源码变异 |
| GDB/trap 状态迁移回归 | 单主循环、慢路径外联、完整 GDB/trace/stats/reset 差分 |
| 优化器与执行基础设施互相拖累 | 0.0.58 先稳定，0.0.59 只消费不重建 |
| 任何优化改变产物顺序 | hash 只用于查找，asm/ELF/flat/DWARF 字节与确定性门禁 |

## 6. 统一发布门槛

每版必须满足：

1. 规范或设计先冻结；
2. 兼容性声明明确；
3. 新增测试注册到 CTest；
4. 完整 CTest、确定性、发布审计与 `docs.cleanup` 通过；
5. 无 SKIP，无未实现项冒充完成；
6. CHANGELOG、README、文档地图、测试计数同步；
7. 新门禁只记录当前结论、证据入口与复现命令；
8. 候选与分支收尾执行全套对抗和自审；
9. 未完成当前版本退出条件前，不启动下一版本的大范围实现。

## 7. 立即执行清单

### 7.1 0.0.51

1. 完成当前发布编排分支的完整验证；
2. 运行全套对抗、自审和 closeout；
3. 按发布流程生成候选、签名证据、tag 与 Release；
4. G15 通过并正式发布后再创建 0.0.52 分支。

### 7.2 0.0.52

1. 冻结前端内存设计、测试计划和 M0 测量口径；
2. 建立 stdout/stderr/stdin 完整矩阵和分阶段遥测；
3. 先修复 IRGen consts 容量状态；
4. 实施 args 精确化、token chunk、parse union/body scratch；
5. 实施 DI 候选过滤和线性 CFG；
6. 闭合 4096 诊断上限后实施分块 DI；
7. 建立 retained index 和前端生命周期分层；
8. 完成 OOM、提前释放、DI 遗漏和顺序变异对抗；
9. G16 通过后发布，不提前合入 VM/AOT Prepared Core。

## 8. 非目标

- 0.0.51 不引入语言、IR、ABI 或性能改造。
- 0.0.52 不引入 VM/AOT Prepared Core、JIT、SSA、regalloc 或内联。
- 0.0.53 不引入 GC、引用计数、finalizer、自动回收或 `realloc`。
- 0.0.54 不删除核心 I/O opcode。
- 0.0.55 不引入任务调度。
- 0.0.56 不冻结公开 C ABI。
- 0.0.57 不把“语法可解析”当作互操作完成。
- 0.0.58 不改变语言语义、trap 顺序、stats/trace/GDB 输出或目标产物格式。
- 0.0.59 不在执行元数据未稳定时同时重建 Prepared Core。
