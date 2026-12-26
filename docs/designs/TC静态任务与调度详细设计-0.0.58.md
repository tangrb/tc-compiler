# TC 静态任务与调度详细设计 0.0.58

## 0. 文档定位

- 文档状态：重建版草案；G21 M0 冻结范围、能力矩阵、schema、验收命令和回滚点后进入实现。
- 共同契约以 [TC 0.0.51–0.0.61 阶段共同契约](TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 范围与首批目标

- 首批与 0.0.57 同为 `arm32-baremetal`。
- 任务数量、入口、优先级、栈、Region、周期、offset 和通道在构建期固定。
- 不引入动态任务、通用共享内存、异步/协程、阻塞 I/O 或动态锁。
- VM 提供任务/通道的逻辑模型，但不模拟硬件中断控制器和设备寄存器。
- 平台 descriptor 是机器可读、版本化私有输入，不进入 `tc.project`。

## 2. 静态任务描述符

```text
TaskDesc = {
  task_id, entry_func_id, priority,
  stack_bytes, region_bytes, max_call_depth,
  autostart, period_ticks, offset_ticks,
  wcet_ticks, channel_bindings[]
}
```

- descriptor 绑定源模块身份、函数名、任务 ID、优先级、栈、Region、周期、offset、WCET 预算和通道。
- `tc-aot` 消费硬件字段；VM 只消费逻辑任务/通道字段。
- task entry 必须是 `@unsafe` 零参函数；并发安全边界由 unsafe 契约承担。
- 任务 ID、栈和 Region 静态分配；不得调用堆 allocator。
- descriptor 必须通过 schema、身份、签名、静态可调度性和统一 RAM manifest 检查。

## 3. 调度规则

- 固定优先级抢占式调度；同优先级任务在 tick 边界 round-robin。
- 周期任务按 schedule table 在精确 tick 激活；同 tick 按 task_id 排序。
- 状态机：`Inactive -> Ready -> Running -> Ready|Blocked|Terminated`。
- 只有显式 yield、更高优先级就绪、周期激活或通道阻塞触发调度。
- 首版不支持运行时限迁移、优先级继承或动态调度策略。

### 3.1 静态可调度性

- 首版使用离线 schedule table 作为权威接受/拒绝依据。
- schedule table 必须覆盖完整 hyperperiod，或使用可证明的周期压缩规则。
- 同 tick 冲突、offset 重叠、WCET 超预算和通道死锁候选必须失败关闭。
- 固定优先级响应时间分析可作为补充证明，但不替代 schedule table 校验。
- 调度表生成器输出确定性文本和哈希，进入 gate 证据。

## 4. 上下文切换

- 上下文切换 ABI 保存 core、FP、SP、Region base、task ID、抽象调用深度和必要的 checked shadow 状态。
- 每个任务拥有独立栈和 Region；切换时原子替换当前任务上下文。
- 上下文切换 ABI 属于 0.0.58 冻结的私有目标边界增量，0.0.59 汇总审计。
- 栈溢出、非法 task ID 和损坏上下文必须失败关闭。

## 5. 通道与同步

- 只提供静态、有界、单生产者单消费者通道。
- 通道容量、消息类型和绑定在构建期确定；发送/接收使用非阻塞结果或显式等待。
- 等待使任务进入 `Blocked`；发送/接收按确定顺序唤醒。
- 不提供共享可变内存、锁、信号量动态创建或优先级继承。
- 通道溢出、非法绑定和死锁候选在构建期或运行时按冻结规则失败关闭。

## 6. 统一 RAM manifest 与 linker 断言

统一 manifest 覆盖：

- 普通帧区与 `D+1` 栈预算；
- 每优先级中断栈；
- 每任务栈和 Region；
- 通道缓冲；
- runtime metadata 区；
- 语言堆和静态区。

linker section 断言验证最终产物不超过 manifest；任何隐式借用或重复计数均失败关闭。

## 7. trap 与 I/O

- 任务内 trap 终止整个程序，保持首诊和已提交 I/O。
- 任务可调用非阻塞标准库 I/O；阻塞 I/O 不在范围。
- 输出顺序由调度时间线确定；同 tick 的 I/O 顺序由 task_id 和通道顺序决定。

## 8. VM/AOT 能力矩阵

| 能力 | VM | AOT |
| --- | --- | --- |
| 静态任务状态机 | 支持 | 支持 |
| 逻辑 tick 调度 | 支持 | 支持 |
| 通道与唤醒 | 支持 | 支持 |
| NVIC/SysTick/设备寄存器 | 不模拟 | 平台实例支持 |
| 上下文切换物理 ABI | 不适用 | 支持 |
| 平台 Oracle | 逻辑模型 | 真实目标验证 |

## 9. 验收设计

- 小规模任务集合穷举调度序列，验证确定性、优先级、round-robin 和周期激活。
- 独立通道 Oracle 对拍发送、接收、阻塞、唤醒和溢出行为。
- 验证 schedule table 接受/拒绝、hyperperiod、offset、WCET 和死锁候选。
- 覆盖上下文切换 ABI、FP 状态、独立栈、Region、trap、reset 和 trace/GDB。
- 对抗覆盖描述符不一致、周期公因数错误、通道越界、任务栈溢出、总 RAM 超限和竞态构造。
