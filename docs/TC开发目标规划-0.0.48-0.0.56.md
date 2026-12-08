# TC 开发目标规划 0.0.48–0.0.56

## 0. 文档定位

本文规定 TC 编译器从 0.0.48 到 0.0.56 的目标、顺序、里程碑与验收门槛。它是开发规划，
不改变当前语言契约；任一版本涉及语法、opcode、诊断、ABI 或可观察语义变化时，必须先冻结
对应版本的标准与设计，再进入实现。

当前已交付基线为 0.0.49 工具链，语言与契约保持 0.0.46/1，G0–G13 全部通过；[v0.0.49](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) 已正式发布。
0.0.48 开发测试计划与运行时模块化设计已冻结，M0 基线、fixture 验证与 arena 原型测量
已通过；M1 的 4 KiB/GC/根集合与 B1 已通过，测试基建优化已落地，M2 的运行时模块与函数 section、M3 的 `D+1` 帧表/双 arena/输入缓冲已通过，M4 的 S11 门禁、真实分配器对齐与四 profile 最大 token 回归、M5 本地收尾已完成；普通 CTest 121/121、ASan/UBSan 120/120 通过，[v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) 已正式发布。后续发布按 [TC 发布流程](TC发布流程.md) 执行。
语言语义仍以 [TC 语言及编译器标准 0.0.46](TC语言及编译器标准-0.0.46.md) 为唯一权威，
目标架构以 [TC 原生编译器设计说明书 0.0.46](TC原生编译器设计说明书-0.0.46.md) 为准，
验证要求以 [TC 开发测试计划 0.0.46](TC开发测试计划-0.0.46.md) 为准。

本规划替代 0.0.47 文档中“RTOS、中断与并发移交 0.0.48”的排期描述；0.0.47 已交付范围与
契约不变。

## 1. 规划原则

1. **先瘦身与模块化，再扩展语言和标准库**：避免后续功能继续放大裸机产物。
2. **先局部后端优化，再完整优化器**：结构体、栈帧、调用和浮点快速路径优先于 regalloc。
3. **先内联汇编，再 C 互操作**：C 互操作冻结公开符号与 ABI，必须放在语言、运行时和 RTOS
   路径稳定之后。
4. **先平台与中断，再并发与调度**：RTOS 方向拆成两个独立版本，控制语义与验证风险。
5. **标准库使用隐藏 runtime intrinsics**：动态内存与 I/O 标准库不依赖公开 C FFI。
6. **兼容优先**：I/O 核心指令先弃用并保留兼容层，不在标准库验证前删除。
7. **每版单一主题**：未达到当前版本退出条件前，不提前合入下一版本的大范围语义变化。

## 2. 版本治理

- 工具链版本每次发布递增。
- 语言/契约版本只在源可见契约变化时递增。
- 标准库 API 使用独立版本，不与语言版本强行绑定。
- 每版开始前冻结：范围、兼容性、VM/AOT 能力矩阵、诊断策略、验收命令。
- 禁止把规范变化隐藏在实现补丁中。

| 版本 | 主题 | 语言/契约变化 | 建议门禁 |
| ---- | ---- | -------------- | -------- |
| 0.0.48 | 裸机瘦身与运行时模块化 | 无 | G12 |
| 0.0.49 | 后端执行效率 | 无 | G13 |
| 0.0.50 | 内联汇编与运行时 intrinsics | 有 | G14 |
| 0.0.51 | 动态内存标准库（手动管理） | 是否升级核心语言由 API 冻结决定；stdlib 版本递增 | G15 |
| 0.0.52 | I/O 标准库迁移 | 语言/兼容性契约 | G16 |
| 0.0.53 | 裸机平台与中断语义 | 平台契约；语言版本由 M0 决定 | G17 |
| 0.0.54 | 并发与调度 | 有 | G18 |
| 0.0.55 | C 互操作 | 有，公开 ABI/FFI | G19 |
| 0.0.56 | 优化管线 | 工具链为主 | G20 |

### 2.1 术语约定

- 本文“三种 AOT 架构”指 AArch64、ARM32 与 RISC-V32；AArch64 包含
  `aarch64-linux-user` 与 `aarch64-baremetal` 两个 profile，因此当前共有四个 AOT profile。
- `--gc-sections` 只表示链接期删除未引用 section，不表示运行时垃圾回收。
- `alloc<T>`、`free<T>` 等记号只表达类型语义，不代表 TC 引入泛型语法；具体 API 语法在
  0.0.51 冻结。
- “选定目标”必须在对应版本的 M0 中明确列出 profile；未列出的 profile 应显式拒绝，不得默认支持。

关键路径：

```text
0.0.48 → 0.0.49 → 0.0.50 → 0.0.51 → 0.0.52
      → 0.0.53 → 0.0.54 → 0.0.55 → 0.0.56
```

## 3. 逐版本开发目标

### 3.1 0.0.48：裸机瘦身与运行时模块化

#### 目标

解决“最小程序也拉入整个运行时”的问题，为后续标准库和 RTOS 控制 ELF/flat 文件体积与 BSS 内存占用。
本版本不改变语言、opcode、诊断码、ABI 与程序语义。开发阶段、测试体系与 G12 验收见
[TC 0.0.48 开发测试计划](TC开发计划-0.0.48.md)；模块、私有 API、构建/链接与 arena 等
实现契约见 [TC 运行时模块化设计 0.0.48](TC运行时模块化设计-0.0.48.md)。

#### 里程碑

**M0：基线与冻结验证**

- 扩展 [performance_baseline.py](../tests/tools/performance_baseline.py)，覆盖最小 trap、纯整数、
  I/O、浮点、struct 访问与 call-heavy 程序，采集四 profile B0；
- 登记固定 fixture、case id、侧车与 traceability；
- 在 `.tmp/` 中验证 384 KiB 浮点转换 arena 原型，任一 profile 超限即停止并修订设计。

**M1：ELF 对齐与归档成员级回收**

- baremetal 链接使用 4 KiB 最大页对齐，并在 GC、模块化前保存 B1；
- 启用 `--gc-sections`，保留 `--icf=none`；
- 链接脚本保留 `_start`、向量表、`tc_main` 与被 `funcaddr` 引用的函数；
- 本阶段只验收归档成员级回收，函数/描述符级回收留待 M2。

**M2：运行时模块与 section 粒度**

- 拆分 [runtime 模块](../src/backend/common/runtime_core.c)、[semantics.c](../src/runtime/semantics.c)、
  format/input/num/arena，形成 core、memory、io、scalar、float32 与 softfloat64 等独立对象；
- 实现类型专用私有 helper，隔离整数、float32 与 softfloat64 依赖；
- 运行时 C 与手工汇编启用逐函数/数据 section，TC 函数、描述符和 trap/input/frame 数据按引用保留；
- 验收函数/描述符级 GC、模块闭包与 helper 隔离。

**M3：BSS 与输入缓冲**

- 帧表按 profile 配置为 `D+1`；
- 落地 64 KiB `rt_alloc_int` 与 384 KiB `rt_alloc_float`；
- 缩减输入状态与十进制缓冲，不改变平台区基址与内存映射。

**M4：集成与对抗**

- 完成四 profile 差分、checked、确定性、调试、ABI、平台与对抗验证；
- 全部既有与新增套件通过，无 SKIP。

**M5：发布收尾**

- 版本升至 0.0.48，同步文档、测试计数、CHANGELOG 与 G12 记录；
- 完整 CTest、发布审计与 `docs.cleanup` 通过后再启动 0.0.49。

#### 退出条件

- 最小非 I/O、非浮点程序不再因运行时依赖闭包而链接 format、input、softfloat64；
- ELF 段对齐为 4 KiB；
- 未引用函数和数据由链接期回收；
- 三种 AOT 架构、四个 profile 的差分、checked、确定性与发布审计通过；
- 语言、opcode、ABI 不变。

### 3.2 0.0.49：后端执行效率

#### 目标

在不引入完整 regalloc 的前提下，降低访存和调用固定开销。本版本不改变语言与 ABI。
详细实现契约见 [TC 后端执行效率设计 0.0.49](TC后端执行效率设计-0.0.49.md)，阶段、测试体系
与 G13 验收见 [TC 开发计划 0.0.49](TC开发计划-0.0.49.md)。

#### 里程碑

**M0：范围冻结**

- 明确 AArch64 浮点快速路径必做、RISC-V32 是否纳入本版，以及各 profile 的验收范围；
- ARM32 `float64` 继续保持软件实现。

**M1：结构体访问优化**

- 1/2/4/8 字节字段尽量使用单次宽度访问；
- AArch64、ARM32 在目标与访问类型支持范围内使用未对齐访问；
- RISC-V 使用“对齐快速路径 + 未对齐回退”；
- 小结构体复制内联；
- 保持 packed 布局、bool 规范化、端序与 checked `define_range`。

**M2：栈帧与调用快速路径**

- 分析帧对象地址是否逃逸；
- 经保守分析确认运行时不需要查询该帧时，省略 `tc_rt_frame_enter/leave`；
- 必须登记时内联帧栈 push/pop；
- 叶函数不保存 `lr/ra`；
- 只保存实际使用的 callee-saved 寄存器；
- 未使用 static base 或 frame pointer 时省略；
- outgoing 参数区按需分配。

**M3：浮点硬件快速路径**

- AArch64 为首批必做，支持 `float32/float64` 原生指令；
- RISC-V32 是否纳入 0.0.49 由范围冻结决定；纳入后在内部使用 F/D，同时保持 ILP32 soft-float ABI，
  未纳入时记录为后续独立里程碑，不自动并入 0.0.50；
- ARM32 `float64` 保持软件实现；
- 保留运行时 fallback；
- 保持 canonical NaN、strict trap、精确 underflow，禁止 FMA、FTZ 与 DAZ。

**M4：验证**

- 汇编形态与未对齐访问测试；
- 浮点边界 fuzz；
- `D` 边界、递归与 callee-saved；
- 既有 C/TC ABI 测试；
- checked、VM/AOT 差分与确定性。

#### 退出条件

- 无语义变化；
- 结构体、调用与浮点工作负载有可观测改善；
- M0 冻结的范围内全部完成；未纳入项明确后移，不以部分完成宣称全量支持；
- 既有 ABI、checked、调试与确定性测试通过。

### 3.3 0.0.50：内联汇编与运行时 intrinsics

#### 目标

提供 AOT 系统编程逃逸口，同时为标准库建立隐藏运行时接口。本版本需要新的语言/契约版本。

#### 里程碑

**M0：规范冻结**

明确：

- 仅 AOT；
- 仅 `unsafe`；
- 按目标架构选择；
- 禁止 CT；
- raw block 语法；
- operand、clobber、volatile 与 memory effect；
- VM 明确拒绝；
- 诊断与行表规则。

**M1：前端**

- LEX/SYN 支持多行 raw asm；
- SEM 检查安全上下文、目标匹配与 clobber 合法性；
- 不允许出现在 `const_expr`。

**M2：IR**

- 增加显式 opaque asm 指令表示；
- 明确 opcode 表示、诊断策略与版本变化；
- 保持可打印、可定位、可确定性发射。

**M3：后端**

- operand 替换；
- clobber 保存与恢复；
- 栈对齐；
- 目标指令校验；
- 标签唯一化；
- 行表与 DWARF 映射。

**M4：隐藏 runtime intrinsics**

- 堆、I/O 与平台操作使用私有 intrinsics；
- 不暴露公共 C ABI；
- VM 与 AOT 共用语义。

#### 退出条件

- asm 在 M0 明确列出的首批 AOT profile 上汇编、链接并运行；未列出的 profile 显式拒绝；
- safe、CT 与 VM 路径明确拒绝；
- 非 asm 程序零回归；
- 确定性汇编与调试信息通过。

### 3.4 0.0.51：动态内存标准库

#### 目标

建立 typed 手动堆分配与完整对象生命期语义。TC 程序显式调用 `alloc/free`，运行时只负责
分配、对象登记、边界与生命期检查，不自动回收内存。核心语言是否升级由 M1 API 冻结决定，
标准库 API 版本独立递增。

#### 里程碑

**M1：API 与语义冻结**

- typed allocation/free API（暂定名 `alloc`/`free`，具体语法与类型参数表达待冻结；
  `<T>` 仅表示类型语义，不代表引入泛型语法）；
- 手动管理：分配与释放均由 TC 程序显式触发，不提供自动回收；
- `n >= 1`；
- 大小乘法溢出；
- 对齐规则；
- 冻结零初始化或未初始化语义（二选一），不得留到实现阶段决定；
- 明确 OOM、double-free 与悬垂指针行为；
- 首版不实现 `realloc`。

**M2：堆对象模型**

- 堆对象描述符；
- 生命期与指针状态；
- checked shadow；
- 对象查找与边界检查。

**M3：分配器**

- 按 profile 的 heap allocator，必须支持显式 `free`；
- 可采用 free-list；若使用 arena，必须支持释放/复用，不能用不可释放的 bump arena 代替；
- 采用 M1 冻结的 OOM trap 或返回模型，不在实现阶段二选一；
- VM/AOT 一致。

**M4：标准库打包**

- TC 标准库模块；
- 模块身份与 include 路径；
- 与工具链一起发布；
- 独立 stdlib 版本。

#### 退出条件

- VM/AOT 分配、释放、OOM、double-free 与悬垂指针行为一致；
- 32/64 与 checked 覆盖；
- 不新增公共 C ABI。

### 3.5 0.0.52：I/O 标准库迁移

#### 目标

把 `read/write/writeln` 的推荐入口迁移到标准库，核心 opcode 保留为 deprecated 兼容层，
不立即破坏旧程序。本版本需要新的语言/兼容性契约。

#### 里程碑

**M1：API 冻结**

- 类型专用 I/O API（暂定名 `io.read_i32`、`io.write_f64` 等，最终命名在 M1 冻结）；
- 精确格式化与完整 Token 解析；
- all-or-nothing 输出；
- 失败 trap 与提交语义。

**M2：标准库实现**

- 基于 0.0.50 的隐藏 intrinsics；
- 不依赖公开 C FFI；
- VM/AOT 共用。

**M3：兼容策略**

- 核心 `read/write/writeln` 标记 deprecated；
- 旧程序继续编译运行；
- 提供 legacy 与标准库模式的明确选择；
- 本版本不删除 opcode。

**M4：迁移验证**

- 新旧输出逐字节一致；
- short-read、EOF 与 error；
- closed stdout 与 broken pipe；
- 32/64、golden、差分与确定性；
- 输出迁移指南。

#### 退出条件

- 新标准库完整工作；
- 旧程序零修改通过；
- opcode 集合不删除；
- 后续版本再评估物理移除。

### 3.6 0.0.53：裸机平台与中断语义

#### 目标

完成 RTOS 方向的第一层：单线程平台能力与中断语义。本版本需要新的平台契约；是否升级
语言版本由中断暴露方式在 M0 冻结。

#### 里程碑

**M0：范围冻结**

- 选定首批目标；
- board/device 配置不进入 `tc.project`；
- 中断确定性模型；
- 内存模型；
- 诊断策略；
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

#### 退出条件

- 至少一个目标端到端中断运行；
- 时间线确定；
- 上下文保存恢复正确；
- VM/AOT 或独立平台 Oracle 验证通过；
- 尚不引入任务调度。

### 3.7 0.0.54：并发与调度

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
- 同步与竞态对抗测试；
- VM/AOT 一致性。

#### 退出条件

- 多任务确定性执行；
- 上下文切换与同步正确；
- 已定义程序无数据竞争；
- RTOS 基础闭环完成。

### 3.8 0.0.55：C 互操作

#### 目标

在 ABI、链接模型与 RTOS 上下文切换稳定后，开放 source-level TC↔C。本版本冻结公开符号与
FFI/ABI 契约，是语言/互操作主线的最后阶段；0.0.56 优化管线是可选后续，不作为 C 互操作的
前置条件。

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
- 全部已支持 AOT profile（AArch64 两档、ARM32 与 RISC-V32）。

#### 退出条件

- 端到端 C 互操作；
- 明确不支持 variadic、vector、bit-field 与 over-aligned；
- 公开 ABI 文档冻结；
- 不把“语法可解析”当作完成。

### 3.9 0.0.56：优化管线

#### 目标

在语义、ABI、RTOS 与 FFI 稳定后，引入完整优化器。本版本以工具链实现为主。

#### 里程碑

1. pass 管线与 O0/O2 契约；
2. CFG、liveness 与 SSA；
3. linear-scan regalloc；
4. 内联与 `@fast` 消费；
5. 调试、linemap 与确定性适配；
6. 性能、差分、ABI、checked 与对抗验证。

#### 退出条件

- 性能可观测提升；
- 语义零回归；
- O0/O2 行为明确；
- ABI、调试与发布审计通过。

## 4. 依赖与并行工作

### 4.1 必须串行

- 运行时模块化 → 标准库 → RTOS；
- 内联汇编 → 隐藏 intrinsics → 堆/I/O 标准库；
- 中断平台 → 并发调度；
- RTOS 稳定 → C 互操作冻结公开 ABI。

### 4.2 可并行

- 0.0.49 的 struct、frame/call 与 float 子线可并行；
- 0.0.50 规范冻结后，可并行起草 0.0.51 堆 API 与 0.0.52 I/O API；
- 0.0.50 后可起草 C 互操作规范，但不得冻结公开 ABI；
- regalloc 原型可在 0.0.49 后研究，但合入晚于 RTOS；
- RTOS 范围文档可提前编写，语义必须等标准库稳定后冻结。

## 5. 风险与控制

| 风险 | 控制措施 |
| ---- | -------- |
| 运行时拆分导致链接或确定性回归 | 结构性质测、完整差分、发布审计 |
| 内联汇编破坏编译器假设 | AOT-only、unsafe、保守 clobber、禁 CT |
| 堆对象模型复杂 | 首版只做手动 typed alloc/free；不实现 realloc、GC、引用计数、finalizer 或自动回收 |
| I/O 迁移破坏旧程序 | deprecated + 兼容层，不在同版删除 opcode |
| RTOS 范围失控 | 拆成平台/中断与并发/调度两版 |
| C ABI 冻结过早 | 放到 RTOS 之后 |
| regalloc 与 RTOS 相互拖累 | regalloc 独立后期版本 |
| 体积优化误删必要符号 | `KEEP` 根、保留 `funcaddr` 引用、`--icf=none` |

## 6. 统一发布门槛

每版必须满足：

1. 规范或设计先冻结；
2. 兼容性声明明确；
3. 新增测试注册到 CTest；
4. 完整 CTest、确定性、发布审计与 `docs.cleanup` 通过；
5. 无 SKIP，无未实现项冒充完成；
6. CHANGELOG、README、文档地图、测试计数同步；
7. 新门禁只记录当前结论、证据入口与复现命令。

## 7. 0.0.48 立即执行清单

1. 冻结开发测试计划、运行时模块化设计与 fixture，明确“不改语言/ABI/opcode”。
2. M0 扩展体积基线，覆盖最小、I/O、float、struct 与 call-heavy，采集四 profile B0。
3. M0 在 `.tmp/` 验证 384 KiB arena 原型；任一 profile 超限即停止并修订设计。
4. M1 引入 4 KiB ELF 对齐，在 GC、模块化前保存 B1，并记录相对 B0 的变化。
5. M1 启用链接期 `--gc-sections`、配置 `KEEP` 根，只验收归档成员级回收。
6. M2 拆分 runtime 模块与 `semantics.c`，隔离软件 binary64 并实现类型专用 helper。
7. M2 启用 `-ffunction-sections -fdata-sections`，生成汇编按函数分 section。
8. M2 验收函数/描述符级 GC、模块闭包与 helper 隔离。
9. M3 按 profile 配置 `TC_RT_MAX_FRAMES = D + 1`、双 arena 与输入/十进制缓冲。
10. M4 增加结构性质测与对抗变异：非 I/O 程序不得因运行时依赖闭包链接 format/input，非浮点程序
    不得链接 softfloat64，整数 read 不得链接 num/frontend_arena/rt_alloc_float。
11. M5 通过完整 G12 门禁后再启动 0.0.49。

## 8. 非目标

- 0.0.48 不引入完整 regalloc、SSA 或内联。
- 不在标准库验证前删除核心 I/O opcode。
- 动态内存不引入 GC、引用计数、finalizer 或任何自动回收机制。
- 不把 ARM32 `float64` 硬件化作为目标。
- 不启用 ICF。
- 不为缩小 flat 随意改变平台内存映射；packed/sparse flat 单独设计。
- 不允许内联汇编进入 safe 代码或 CT。
- 不把 C 互操作提前到 RTOS 之前。
- 不把“语法可解析”当作 C 互操作已完成。
