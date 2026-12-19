# TC TAC 优化器详细设计 0.0.60

## 0. 文档定位

- 文档状态：重建版草案；G24 M0 冻结范围、能力矩阵、pass schema、验收命令和回滚点后进入实现。
- 共同契约以 [TC 0.0.51–0.0.60 阶段共同契约](TC阶段共同契约-0.0.51-0.0.60.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.60](../plans/TC开发目标规划-0.0.51-0.0.60.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 范围与前置条件

- 只引入语义保持的 TAC pass；不引入 SSA、regalloc、inline、控制流特化或 `@fast` 承诺消费。
- G24 只依赖 G23a 执行事实层，不依赖 G23b VM 运行态池化。
- O0 保持零 pass；O2 使用固定、确定性 pass 顺序。
- 每个 pass 独立提交允许变换、反例、保留/失效事实和回滚开关。
- 优化不得改变静态接受集、首诊、trap 存在性/顺序、stdout、提交、终止、安全代码 UB 性质或调试确定性。

## 2. Pass 框架

```text
TcPass
  - required_analyses
  - produced_analyses
  - invalidated_analyses
  - run(TcIR, TcAnalysisManager) -> TcPreservedAnalyses
```

- 分析结果按 IR 身份缓存；变换后按声明失效。
- 未声明保留的分析默认失效。
- pass 顺序、worklist 和扫描顺序由源序/IR 顺序决定，不使用哈希遍历序。
- 每个 pass 必须可单独关闭；关闭后 O2 回到确定的前置 pass 列表。
- O2 首批顺序固定为：精确常量合并 → 整数 add-zero 恒等消除 → 标量 copy 传播 → 无 trap/无效果指令消除。

## 3. 首批 pass 合法性

### 3.1 标量 copy 传播

- 首版只传播整数、bool 和浮点；`ptr`、`fnptr` 不参与。
- 不改变对象身份、字段路径、volatile/asm/I/O 边界或源观察映射。
- 不跨越可能 trap 的求值点改变执行顺序。
- 不删除调试、trace 或 stats 所需的最小源映射。

### 3.2 无 trap、无效果指令消除

- 必须证明指令无 trap、无内存/设备/I/O/平台效果、无终止影响。
- 不删除 raw asm、volatile 访问、调用、可能 trap 的算术/转换/内存操作。
- 不改变 CFG 可达性、DI 结果或调用顺序。

### 3.3 精确常量合并

- 只合并可证明无 trap 的常量运算。
- 必须按 profile 使用共享语义核的精度、舍入和异常规则。
- 不得把运行时 trap 变成编译期诊断，不得改变 signed zero、NaN 位模式或浮点异常顺序。
- 不得依赖宿主 `fenv`、扩展精度、FMA、FTZ 或 DAZ。

### 3.4 整数 add-zero 恒等消除

- 将 `add T, x, 0` 和 `add T, 0, x` 替换为 `x` 的值传递，其中 `T` 仅限整数类型。
- 覆盖 strict/wrap、W32/W64 以及所有固定宽度整数、`isize`/`usize`。
- 不处理浮点、`ptr` 或 `fnptr`。
- 保留原 `add` 的源 ID、linemap 和 trace/stats 观察映射。
- 在常量合并后运行，使新产生的恒等表达式继续接受 copy 传播和死代码消除。

## 4. 观察与调试映射

- 优化前后保留稳定源 ID；trace/stats 默认仍报告源 IR 语义，不直接报告物理优化指令数。
- linemap 保留源位置；被消除指令的调试步进语义在 M0 冻结。
- GDB 断点和单步必须映射到确定的源级位置。
- AOT 产物按 O0/O2 分别确定；不要求 O0/O2 字节相同，但同一级别必须逐字节确定。

## 5. 优化与 prepare 的顺序

```text
frozen TcIR -> O2 passes -> invalidate -> TcPreparedCore -> TcPreparedTarget -> VM/AOT
```

- 优化器不得消费 `TcPreparedCore` 的紧凑执行表示作为输入。
- 优化器只消费冻结 IR 和 G23a 有效的目标无关分析事实。
- 每个 pass 后按声明失效；最终 prepare 必须发生在全部 pass 之后。
- G23b 的 VM 池化和索引不参与优化器输入。

## 6. 验收设计

- 每个 pass 具备独立正确性说明、正负向 fixture、回滚开关和至少一个负向变异。
- O0/O2 在四 profile、W32/W64、checked、ABI、差分和独立语义 Oracle 下对拍。
- 覆盖 trap 顺序、stdout、提交、终止、signed zero、NaN、Inf、指针身份、volatile、raw asm 和调试。
- add-zero 专项覆盖两个操作数位置、strict/wrap、W32/W64、源观察映射，以及浮点 `-0`、`ptradd` 等不得变换的负向用例。
- 性能使用指令数、产物尺寸和分配次数证明；时间/RSS 只作观测。
- 语义、诊断、ABI、调试和确定性零回归后关闭 G24。
