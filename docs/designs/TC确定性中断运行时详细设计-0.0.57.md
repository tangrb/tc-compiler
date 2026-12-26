# TC 确定性中断运行时详细设计 0.0.57

## 0. 文档定位

- 文档状态：重建版草案；G20 M0 冻结范围、能力矩阵、schema、验收命令和回滚点后进入实现。
- 共同契约以 [TC 0.0.51–0.0.61 阶段共同契约](TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 范围与首批目标

- 首批仅支持 `arm32-baremetal`；其它 profile 显式拒绝，不默认降级。
- 只增加 AOT 平台运行时，不增加核心 opcode、源码语法或公共 C ABI。
- VM 不模拟 NVIC、SysTick 或设备寄存器；VM 只保留无中断的普通程序语义。
- 平台能力通过私有 descriptor 绑定，不进入 `tc.project`。
- 首版确定性验证限定 QEMU 事件注入；真实硬件实时模式不进入保证。

## 2. 确定性事件模型

- 运行时维护逻辑 tick；tick 在函数调用/返回、回边和显式平台调度点推进。
- 私有事件 descriptor 给出 `(tick, event_id, irq_id, payload)` 序列。
- 硬件 ISR 只做最小上下文保存、pending 置位和事件入队。
- TC handler 只在安全点分发；同一 tick 多个 pending 事件按优先级、IRQ 编号确定性排序。
- 测试平台按事件 descriptor 注入 NVIC/SysTick 状态；真实设备时间轴不属于确定性保证。
- reset 后 tick、pending 位集、handler 状态和事件游标恢复到初值。

### 2.1 安全点与屏蔽

- M0 冻结完整安全点集合：函数调用、返回、回边和显式平台调度点。
- 正常运行期间通过 `BASEPRI`/`PRIMASK` 或等价机制阻止 handler 在安全点之外抢占。
- 安全点分发必须原子完成 pending 快照、排序、屏蔽恢复和 handler 入口切换。
- 临界区不得调用可能阻塞、分配或触发 trap 的库函数。

## 3. 静态 handler 描述符

```text
HandlerDesc = {
  irq_id, priority, entry_func_id, mode, stack_id,
  event_binding, max_nesting
}
```

- `tc-aot` 提供 AOT-only 的 `--platform-descriptor=<path>` 私有输入；它不进入 `tc.project`。
- descriptor 使用严格版本化 schema，绑定源模块身份、函数名、IRQ、优先级、栈和 profile。
- SEM 之后由编译器把模块/函数名解析为稳定 `entry_func_id`；不得使用宿主指针或哈希序。
- handler 集合、向量表和优先级在构建期固定，不支持运行时注册。
- handler 入口必须是 `@unsafe` 零参函数；unsafe 上下文承担共享状态和设备访问约束。
- 当前 IRQ 上下文通过私有 SLI 查询，不向源码暴露 C 结构或公共符号。
- descriptor 必须经过有界读取、身份、schema、重复项、profile 和函数签名校验；任何失败在发射前关闭。

## 4. 向量表与上下文

- 后端生成固定向量表，按 IRQ 编号确定性排列。
- 每个优先级使用独立静态中断栈；最大嵌套深度在构建期确定。
- 进入时保存 core、FP、状态和返回地址。
- handler 正常 TC 帧位于对应中断栈上，Region 和临时区独立记账。
- 退出时恢复中断栈、被屏蔽状态、FP 状态和原上下文。
- 中断栈溢出在写入前失败关闭，并映射到既定 stack/trap 语义。

## 5. 优先级、屏蔽与嵌套

- 数值越大优先级越高。
- 进入 handler 时屏蔽同级和更低优先级，只允许更高优先级嵌套。
- pending 位集确定；解除屏蔽后选择最高优先级 pending，同优先级取最小 IRQ。
- 最大嵌套深度、每级栈和总 RAM 进入统一 manifest。
- 首版不支持动态优先级、动态向量和运行时中断控制器重编程。

## 6. 能力与失败规则

- handler 可访问设备区、显式拥有的静态缓冲和平台 SLI。
- handler 首版不允许堆分配、动态任务、阻塞 I/O 或隐式共享任务可变状态。
- 不受支持的 handler 能力在生成代码前以能力不可用失败关闭。
- handler 内 trap 终止整个程序；不提供异常恢复或部分提交回滚。

## 7. 事件录制/回放

- 建立版本化事件录制 schema，记录 tick、IRQ、pending、handler 进入/退出、trap 和已提交 I/O。
- 回放输入必须与 profile、descriptor 哈希、源模块身份和工具链版本绑定。
- 回放不得依赖墙钟、随机数或宿主线程调度。
- 实时硬件模式可以记录事件，但不承诺与回放时间线一致。

## 8. 观测与调试

- 新增 `irq` trace 事件族：tick、IRQ、enter/exit、pending mask、nesting depth。
- 事件写入私有 trace sink，不污染程序 stdout。
- debug ELF 保留私有状态符号；GDB Python 命令包提供逻辑 tick、pending IRQ、当前 handler 和向量表查询。
- linemap/DWARF 继续映射 handler TC 指令；向量表和运行时入口使用私有符号。

## 9. 验收设计

- 至少一个真实 QEMU 目标端到端运行。
- 独立平台 Oracle 验证事件时间线、pending 排序、嵌套、屏蔽和上下文恢复。
- 覆盖 FP 状态、每优先级中断栈、Region、trap、I/O 提交、reset 和确定性重复运行。
- 验证安全点之外不会分发 handler，录制/回放逐事件一致。
- 对抗覆盖非法 descriptor、重复 IRQ、越界优先级、向量表损坏、嵌套溢出、栈溢出和 trace 丢失。
