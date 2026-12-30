# TC 0.0.61 开发测试计划

## 0. 文档定位

- 文档状态：重建版草案；G24 M0 冻结 PhaseSpec、能力矩阵、pass schema、验收命令和回滚点后进入实现。
- 前置条件：0.0.60 工具链与 G23a 通过后进入 G24；G23b 可为通过或不适用，但不阻塞本版。当前 G23a/G23b 尚未通过。
- 工具链版本目标：`0.0.61`；语言版本保持 `0.0.54`；契约版本保持 `3`。
- 验收门禁：G24；发布列车：R4。
- 详细设计以 [TC TAC 优化器详细设计 0.0.61](../designs/TC-TAC优化器详细设计-0.0.61.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode 或公共 ABI。

## 1. 范围与产品结果

### 1.1 范围

- O0/O2 pass 管线骨架、确定性顺序和逐 pass 回滚开关。
- 精确常量合并、整数 add-zero、标量 copy 传播、无 trap/无效果指令消除。
- 分析事实保留/产生/失效、源观察映射和最终 prepare 顺序。
- O0/O2 差分、独立语义 Oracle、负向变异和性能计数。

### 1.2 产品结果

O2 获得首批确定性、可逐项关闭的 TAC 优化，且不改变静态接受集和可观察行为；优化器只消费 G23a 有效事实，不依赖 G23b VM 池化。

### 1.3 非目标

- 不引入 SSA、regalloc、内联、控制流特化或 `@fast` 承诺消费。
- 不改变 CFG 可达性、DI、调用顺序、I/O 提交或浮点异常顺序。
- 不删除 raw asm、volatile、调用或可能 trap 的操作。
- 不把时间/RSS 作为确定性字段或唯一性能证据。

## 2. 能力矩阵

| 能力 | VM W32 | VM W64 | 四 AOT profile | 说明 |
| --- | --- | --- | --- | --- |
| O0 零 pass | 必选 | 必选 | 必选 | 保持基线 |
| O2 pass 骨架 | 必选 | 必选 | 必选 | G24 |
| 常量合并 | 必选 | 必选 | 必选 | 精确、无 trap |
| add-zero | 必选 | 必选 | 必选 | 仅整数 |
| copy propagation | 必选 | 必选 | 必选 | 仅标量 |
| 无效果消除 | 必选 | 必选 | 必选 | 严格证明 |
| SSA/regalloc/inline | 不支持 | 不支持 | 不支持 | 非目标 |
| G23b 依赖 | 无 | 无 | 无 | 不阻塞 G24 |

## 3. 里程碑

### M0：pass 与观察契约冻结

- 冻结 PhaseSpec、pass schema、顺序、回滚开关、源观察映射和回滚 tag。
- 冻结被消除指令的 GDB 步进语义和 O0/O2 trace/stats 报告规则。
- 冻结性能计数和独立 Oracle。

### M1：pass 框架

- 实现 required/produced/invalidated analyses、确定性 worklist 和缓存身份。
- 实现 O0/O2 管线、逐 pass 关闭和最终 prepare 顺序。

### M2：首批 pass

- 实现精确常量合并、整数 add-zero、标量 copy 传播和无 trap/无效果消除。
- 实现源 ID、linemap 和 trace/stats 观察映射。

### M3：验证与对抗

- 完成每 pass 正确性说明、正负向 fixture、回滚开关和至少一个负向变异。
- 完成四 profile、W32/W64、checked、ABI、差分、调试和确定性对拍。

### M4：gate 与 R4 发布

- 完成性能计数、全套对抗、closeout 和发布审计。
- 生成 `gate-v0.0.61-g24`，关闭 G24，执行 R4 正式 Release。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| Pass 框架 | 顺序、worklist、保留/失效、缓存身份、逐 pass 关闭 |
| 常量合并 | 整数、浮点、signed zero、NaN、Inf、异常优先级、profile |
| add-zero | 两个操作数位置、strict/wrap、W32/W64、负向浮点/ptradd |
| copy 传播 | 标量、trap 顺序、volatile/asm/I/O 边界、源映射 |
| 无效果消除 | trap、内存/设备/I/O/平台效果、终止、CFG/DI |
| 观察 | trace/stats 源 IR 语义、linemap、GDB 断点/单步、reset |
| 产物 | O0/O2 分别确定、asm/obj/elf/flat、DWARF |
| 对抗 | 每 pass 至少一个负向变异、地址相关结果、指针身份、raw asm |

## 5. 独立 Oracle 与对抗

- 语义期望来自标准、独立解释器和明确真值表，不由优化后 VM 输出回填。
- O0/O2 对拍覆盖 stdout、首 trap、trap 顺序、终止、提交和已定义值。
- 浮点常量期望由共享语义核独立探针产生，禁止宿主 `fenv`、扩展精度、FMA、FTZ/DAZ。
- 负向变异必须覆盖 add-zero 错误扩展到浮点、copy 传播跨越 trap、死代码消除删除 volatile/asm、分析失效遗漏和源映射丢失。

## 6. 验收标准

G24 通过必须同时满足：

1. pass schema、固定顺序、回滚开关、源观察映射和 GDB 步进语义已冻结。
2. O0 保持零 pass；O2 仅启用首批四个 pass。
3. 每个 pass 有独立正确性说明、正负向 fixture 和至少一个负向变异。
4. 优化不改变静态接受集、首诊、trap 存在性/顺序、stdout、提交、终止和安全代码 UB 性质。
5. 常量合并保持 profile 精度、signed zero、NaN 位模式和浮点异常顺序。
6. add-zero 仅处理整数；copy 传播仅处理标量；无效果消除严格排除 raw asm、volatile、调用和可能 trap 操作。
7. 优化器只消费冻结 IR 和 G23a 有效事实；最终 prepare 在全部 pass 之后。
8. O0/O2 trace/stats 默认报告源 IR 语义；linemap、GDB 和产物确定性通过。
9. 四 profile、W32/W64、checked、ABI、差分、独立语义 Oracle 和对抗通过。
10. 性能使用指令数、产物尺寸和分配次数证明；时间/RSS 只作观测。
11. 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
12. 无 SKIP；`gate-v0.0.61-g24`、证据和回滚说明完整；R4 正式 Release 一致。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(contract\.|ir\.|vm\.|backend\.|conformance\.|determinism\.|adversarial\.)'
python3 tests/closeout.py --build-dir .tmp/build
```

新增套件在 M0 冻结并完成测试注册后使用本计划 §4 的命名；未实现前不计入当前测试计数。

## 8. 交付

- 0.0.61 工具链版本、pass schema 和 G24 记录。
- `gate-v0.0.61-g24` 与 R4 正式 Release。
- O0/O2 pass 管线、首批四个 pass、分析失效和源观察映射。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
