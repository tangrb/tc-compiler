# TC 0.0.58 开发测试计划

## 0. 文档定位

- 文档状态：重建版草案；G21 M0 冻结 PhaseSpec、能力矩阵、TaskDesc/schedule schema、验收命令和回滚点后进入实现。
- 前置条件：0.0.57 工具链与 G20 通过后，以语言/契约 0.0.54/3 为基线进入 G21；当前 G20 尚未通过。
- 工具链版本目标：`0.0.58`；语言版本保持 `0.0.54`；契约版本保持 `3`。
- 验收门禁：G21；发布列车：R3。
- 详细设计以 [TC 静态任务与调度详细设计 0.0.58](../designs/TC静态任务与调度详细设计-0.0.58.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode 或公共 ABI。

## 1. 范围与产品结果

### 1.1 范围

- 首批仅 `arm32-baremetal`。
- 机器可读 TaskDesc、静态任务表、离线 schedule table 和确定性调度。
- 独立任务栈/Region、上下文切换 ABI、FP 状态和 checked shadow 切换。
- 静态有界 SPSC 通道、显式等待和确定性唤醒。
- 统一 RAM manifest 与 linker section 断言。

### 1.2 产品结果

在 ARM32 裸机上运行构建期确定的静态任务、调度表和有界通道；任务资源在编译期可证明，调度和输出顺序确定。

### 1.3 非目标

- 不引入动态任务、通用共享内存、异步/协程、阻塞 I/O 或动态锁。
- 不引入优先级继承、运行时限迁移或动态调度策略。
- 不引入公共 C ABI 或源码级并发语法。
- 不允许任务调用堆 allocator。

## 2. 能力矩阵

| 能力 | VM | ARM32 bare-metal | 其它 AOT profile |
| --- | --- | --- | --- |
| 静态任务状态机 | 支持 | 支持 | 不支持 |
| 逻辑 tick 调度 | 支持 | 支持 | 不支持 |
| 通道与唤醒 | 支持 | 支持 | 不支持 |
| 物理上下文切换 | 不适用 | 支持 | 不支持 |
| NVIC/SysTick | 不模拟 | 支持 | 不支持 |
| 总 RAM manifest | 逻辑模型 | 必选 | 不适用 |

## 3. 里程碑

### M0：TaskDesc 与调度契约冻结

- 冻结 TaskDesc/schedule schema、源身份、函数签名、WCET 和回滚 tag。
- 冻结 hyperperiod、offset、同 tick 顺序、round-robin 和可调度性判据。
- 冻结统一 RAM manifest、通道语义和 trap/I/O 规则。

### M1：调度表与逻辑运行时

- 实现确定性 schedule table 生成和静态接受/拒绝检查。
- 实现 VM 任务状态机、逻辑 tick、通道和唤醒。
- 实现独立调度穷举 Oracle。

### M2：AOT 上下文切换

- 实现 TCB、独立栈/Region、core/FP/SP/shadow 保存恢复。
- 实现任务边界、抽象调用深度和栈溢出失败关闭。
- 实现 linker section 和 RAM manifest 断言。

### M3：工具与验证

- 实现 task-aware trace/GDB、通道 Oracle 和竞态对抗。
- 完成 VM/AOT 时间线对拍、QEMU 和全量回归。
- 生成 `gate-v0.0.58-g21`，关闭 G21。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| Descriptor | schema、身份、签名、重复 ID、优先级、栈、Region、WCET |
| 可调度性 | hyperperiod、offset、同 tick 冲突、WCET 超预算、死锁候选 |
| 调度 | 固定优先级、round-robin、周期激活、yield、阻塞/唤醒 |
| 通道 | SPSC、容量、溢出、非阻塞结果、显式等待、确定性顺序 |
| 上下文 | core/FP/SP/Region/task ID/shadow、独立栈、调用深度 |
| 资源 | 普通栈、中断栈、任务栈、Region、通道、metadata、堆总 RAM |
| 观测 | task-aware trace/GDB、trap、I/O 提交、reset |
| 对抗 | 周期公因数、通道越界、栈溢出、RAM 超限、竞态构造 |

## 5. 独立 Oracle 与对抗

- 调度 Oracle 对小任务集合穷举所有合法调度序列，验证确定性和优先级规则。
- 通道 Oracle 独立推导发送、接收、阻塞、唤醒和溢出。
- RAM manifest 独立汇总各资源，linker 解码器验证最终 section 不超过预算。
- 负向变异必须覆盖 schedule table 排序、offset 冲突漏检、WCET 漏检、通道唤醒顺序和上下文 saved mask 遗漏。

## 6. 验收标准

G21 通过必须同时满足：

1. TaskDesc/schedule schema、可调度性判据、RAM manifest 和回滚 tag 已冻结。
2. 首批仅 `arm32-baremetal`；VM 支持逻辑模型，其它 profile 显式拒绝。
3. 任务数量、栈、Region、周期、offset、WCET 和通道均构建期确定。
4. schedule table 接受/拒绝客观可复现；同 tick 按 task_id， 同优先级按冻结 round-robin 规则。
5. 上下文切换正确保存恢复 core、FP、SP、Region、task ID、调用深度和 checked shadow。
6. 通道有界、SPSC、确定性；溢出、非法绑定和死锁候选失败关闭。
7. 统一 RAM manifest 与 linker section 断言覆盖全部资源，无隐式借用。
8. 任务内 trap 终止整个程序；输出顺序由调度时间线确定。
9. 独立调度/通道/RAM Oracle、QEMU、对抗和全量回归通过。
10. 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
11. 无 SKIP；`gate-v0.0.58-g21`、证据和回滚说明完整。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(conformance\.s9_|toolchain\.|determinism\.s9|adversarial\.)'
python3 tests/closeout.py --build-dir .tmp/build
```

新增套件在 M0 冻结并完成测试注册后使用本计划 §4 的命名；未实现前不计入当前测试计数。

## 8. 交付

- 0.0.58 工具链版本、TaskDesc/schedule schema 和 G21 记录。
- `gate-v0.0.58-g21` 与 R3 证据。
- 静态调度器、上下文切换、通道、RAM manifest 和 linker 断言。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
