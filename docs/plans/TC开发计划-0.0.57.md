# TC 0.0.57 开发测试计划

## 0. 文档定位

- 文档状态：重建版草案；G20 M0 冻结 PhaseSpec、能力矩阵、事件/handler schema、验收命令和回滚点后进入实现。
- 前置条件：0.0.56 工具链与 G19a/G19b 通过后，以语言/契约 0.0.54/3 为基线进入 G20；当前 G19a/G19b 尚未通过。
- 工具链版本目标：`0.0.57`；语言版本保持 `0.0.54`；契约版本保持 `3`。
- 验收门禁：G20；发布列车：R3。
- 详细设计以 [TC 确定性中断运行时详细设计 0.0.57](../designs/TC确定性中断运行时详细设计-0.0.57.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode 或公共 ABI。

## 1. 范围与产品结果

### 1.1 范围

- 首批仅 `arm32-baremetal` 与 QEMU 确定性事件注入。
- 硬件 ISR 最小上下文保存、pending 置位和事件入队。
- TC handler 安全点确定性分发、优先级、屏蔽和嵌套。
- 每优先级独立静态中断栈和统一 RAM manifest。
- 事件录制/回放 schema、`irq` trace 和 GDB 私有符号命令包。

### 1.2 产品结果

在首个裸机目标上运行确定性中断事件流，并建立可扩展到真实硬件的录制/回放架构；VM 不模拟硬件中断。

### 1.3 非目标

- 不引入任务调度、动态中断注册、动态优先级或运行时向量表修改。
- 不引入核心 opcode、源码语法或公共 C ABI。
- 不保证真实硬件实时时间线；首版确定性验证限定 QEMU 事件注入。
- 不允许 handler 堆分配、阻塞 I/O 或隐式共享任务可变状态。

## 2. 能力矩阵

| 能力 | VM | AArch64 | ARM32 bare-metal | RISC-V32 bare-metal |
| --- | --- | --- | --- | --- |
| 普通无中断语义 | 必选 | 必选 | 必选 | 必选 |
| NVIC/SysTick | 不支持 | 不支持 | 首版支持 | 不支持 |
| 确定性 handler | 不支持 | 不支持 | 首版支持 | 不支持 |
| 每优先级中断栈 | 不适用 | 不适用 | 必选 | 不适用 |
| 事件录制/回放 | 不适用 | 不适用 | 必选 | 不适用 |
| `irq` trace/GDB | 不适用 | 不适用 | 必选 | 不适用 |

## 3. 里程碑

### M0：范围与事件模型冻结

- 冻结安全点集合、屏蔽/临界区、事件 schema、handler ABI 和回滚 tag。
- 冻结每优先级栈、最大嵌套、RAM manifest 和 QEMU/真实硬件边界。
- 冻结录制/回放和 GDB 观测契约。

### M1：平台与 ISR 队列

- 实现固定向量表、NVIC/SysTick 平台缝、复位和启动。
- 实现硬件 ISR 最小上下文保存、pending 置位和事件入队。
- 实现安全点之外禁止 handler 抢占的屏蔽机制。

### M2：handler 语义

- 实现优先级、屏蔽、嵌套、pending 排序和上下文恢复。
- 实现每优先级静态中断栈和栈溢出失败关闭。
- 实现 handler trap、I/O 提交和 reset 语义。

### M3：工具链与录制/回放

- 实现 `irq` trace、linemap/DWARF 和 GDB 私有符号命令包。
- 实现事件录制/回放 schema 和逐事件对拍。

### M4：验证与 gate

- 完成平台 Oracle、QEMU 端到端、确定性、对抗和全量回归。
- 生成 `gate-v0.0.57-g20`，关闭 G20。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| Descriptor | schema、身份、签名、重复 IRQ、优先级、栈和 profile |
| 事件模型 | tick、pending、排序、安全点、屏蔽、嵌套、reset |
| 上下文 | core/FP/状态保存恢复、栈切换、返回地址 |
| 栈资源 | 每优先级栈、最大嵌套、溢出前失败、总 RAM |
| 录制/回放 | 逐事件一致、descriptor 哈希、I/O 提交、trap |
| 观测 | `irq` trace、GDB 查询、linemap/DWARF、私有符号 |
| 对抗 | 非法 descriptor、向量损坏、嵌套/栈溢出、trace 丢失、异步越界分发 |

## 5. 独立 Oracle 与对抗

- 平台事件 Oracle 独立推导 tick、pending、优先级和 handler 顺序。
- QEMU 运行记录与回放逐事件对拍，不只比较最终 stdout。
- 上下文 Oracle 验证 core/FP/状态和栈恢复。
- 负向变异必须覆盖安全点屏蔽遗漏、pending 排序错误、嵌套栈漏计和录制/回放身份错配。

## 6. 验收标准

G20 通过必须同时满足：

1. 事件/handler schema、安全点、屏蔽、嵌套、栈和 RAM manifest 已冻结。
2. 首批仅 `arm32-baremetal`；其它 profile 显式拒绝。
3. 硬件 ISR 只入队，TC handler 只在安全点分发；安全点之外不得抢占。
4. 同 tick pending 按优先级和 IRQ 确定性排序；上下文和 FP 状态正确恢复。
5. 每优先级独立静态栈，最大嵌套和总 RAM 静态可算，溢出在写入前失败关闭。
6. 事件录制/回放逐事件一致，reset 恢复全部运行时状态。
7. `irq` trace、GDB 私有符号查询、linemap/DWARF 不破坏既有输出契约。
8. 独立平台 Oracle、QEMU 端到端、对抗和四 profile 显式拒绝测试通过。
9. 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
10. 无 SKIP；`gate-v0.0.57-g20`、证据和回滚说明完整。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(conformance\.s9_|toolchain\.|determinism\.s9|adversarial\.)'
python3 tests/closeout.py --build-dir .tmp/build
```

新增套件在 M0 冻结并完成测试注册后使用本计划 §4 的命名；未实现前不计入当前测试计数。

## 8. 交付

- 0.0.57 工具链版本、事件/handler schema 和 G20 记录。
- `gate-v0.0.57-g20` 与 R3 证据。
- 确定性 ISR 队列、安全点分发、每优先级栈、录制/回放和 GDB 命令包。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
