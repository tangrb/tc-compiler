# TC 0.0.60 开发测试计划

## 0. 文档定位

- 文档状态：重建版草案；G23a/G23b M0 分别冻结 PhaseSpec、能力矩阵、元数据 schema、验收命令和回滚点后进入实现。
- 前置条件：0.0.59 工具链与 G22 通过后，以语言/契约 0.0.54/3 为基线进入 G23；当前 G22 尚未通过。
- 工具链版本目标：`0.0.60`；语言版本保持 `0.0.54`；契约版本保持 `3`。
- 验收门禁：G23a（执行事实层）、G23b（VM 运行态）；发布列车：R4。
- 详细设计以 [TC 执行事实层详细设计 0.0.60](../designs/TC执行事实层详细设计-0.0.60.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode 或公共 ABI。

## 1. 范围与产品结果

### 1.1 G23a 范围

- `TcPreparedCore`/`TcPreparedTarget`、稳定 ID、目标无关分析事实和缓存身份。
- 复用 G17 类型描述符 side table 和 G22 目标 manifest。
- V0/A0 workload、setup/run/reset 成本分离和元数据预算。
- AOT 目标专属事实缓存，不强制消费 VM 紧凑执行表示。

### 1.2 G23b 范围

- `TcVmPreparedProgram` 与 `TcVmRunState` 分离。
- `D+1` 帧描述符、frame mem/temps/regs 惰性池、call args 和 memmove scratch 池。
- 静态对象、帧内对象和全局帧地址索引。
- 单主执行循环、观测/调试/trap 慢路径外联。

### 1.3 产品结果

G23a 让 VM/AOT 和优化器共享稳定执行事实；G23b 在证明收益后消除 VM 逐调用临时分配并降低查找成本。G23b 失败不阻塞 G24。

### 1.4 非目标

- 不引入 JIT、SSA、regalloc、内联或控制流特化。
- 不改变语言语义、trap 顺序、stats/trace/GDB、reset 或目标产物格式。
- 不强制 AOT 消费 VM 紧凑执行表示。
- 不在收益未证明时产品化 G23b。

## 2. 能力矩阵

| 能力 | VM W32 | VM W64 | 四 AOT profile | 说明 |
| --- | --- | --- | --- | --- |
| PreparedCore/Target | 必选 | 必选 | 必选 | G23a |
| 稳定 ID/schema | 必选 | 必选 | 必选 | G23a |
| AOT 事实缓存 | 不适用 | 不适用 | 必选 | G23a |
| VM RunState 分离 | 必选 | 必选 | 不适用 | G23b |
| VM 帧/scratch 池 | 必选 | 必选 | 不适用 | G23b |
| 对象/帧索引 | 必选 | 必选 | 不适用 | G23b |
| G23b 产品化 | 条件项 | 条件项 | 不适用 | 原型证明收益后进入 |

## 3. 里程碑

### M0：V0/A0 与 schema 冻结

- 冻结 workload、输出 Oracle、热路径计数、元数据预算和回滚 tag。
- 冻结稳定 ID、PreparedCore/Target、缓存身份和失效 schema。
- 冻结 G23a/G23b 独立 go/no-go 条件。

### M1：G23a 事实层

- 实现稳定 unit/type/field/call/object/instr/debug ID。
- 实现目标无关事实和目标专属事实。
- 实现缓存身份、默认全失效和防御性检查。

### M2：G23a 验证

- 完成 schema、查找对拍、四 profile、ABI fuzz、确定性和零回归。
- 生成 G23a gate 证据和 `gate-v0.0.60-g23a`；G24 可据此启动。

### M3：G23b 原型与产品化

- 实现 VM RunState、帧/scratch 池和对象/帧索引原型。
- 对拍现有 VM Oracle、tie-break、trace/stats/GDB/reset。
- 原型未证明收益时记录不适用，不进入产品路径。

### M4：G23b 验证与 gate

- 完成深递归、大对象、OOM、ASan/LSan、性能和确定性对抗。
- G23b 产品化时生成 `gate-v0.0.60-g23b`；未证明收益时 catalog 记为 `not_applicable`，tag/commit/evidence 为 `null`，并生成 `docs/gates/TC-0.0.60-G23b-NA.json`。G23a tag 已在 M2 创建，不得移动或重建。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| Schema/ID | 稳定顺序、模块/源/IR 顺序、版本、缓存身份 |
| 事实层 | 类型、字段、调用、对象、帧、Region、效果摘要 |
| AOT | ABI/frame/slot/saved mask/FP、符号/section/label、manifest 一致 |
| 失效 | IR 变换、默认全失效、过期缓存拒绝 |
| VM 池 | `D+1`、size-class、惰性分配、call args/memmove scratch |
| 索引 | containment、one-past、type match、start 最大、size 最小 |
| 观测 | 单主循环、慢路径、linemap、trace/stats/GDB/restart/reset |
| 对抗 | OOM、ASan/LSan、深递归、大对象、tie-break、缓存错配 |

## 5. 独立 Oracle 与对抗

- V0/A0 输出期望来自现有 VM Oracle 和标准，不来自新事实层自身。
- 查找 Oracle 独立实现现有线性查找和 tie-break，与索引结果对拍。
- 缓存身份 Oracle 独立验证 IR、profile、checked、工具链、registry 和 manifest 哈希。
- 负向变异必须覆盖稳定 ID 顺序、失效遗漏、tie-break 改变、帧池地址越界和观测状态保存恢复遗漏。

## 6. 验收标准

G23a 通过必须同时满足：

1. PreparedCore/Target、稳定 ID、缓存身份和失效 schema 已冻结。
2. 类型事实复用 G17 side table，目标事实与 G22 manifest 一致。
3. AOT 只共享目标无关事实，不强制消费 VM 执行表示。
4. 元数据额外内存、setup 分配和查找操作数达到 M0 门槛。
5. 四 profile、checked、W32/W64、ABI fuzz、确定性和零回归通过。
6. 独立 schema、查找和缓存身份 Oracle 及负向变异通过。
7. `gate-v0.0.60-g23a`、证据和回滚说明完整。

G23b 通过必须同时满足：

1. VM PreparedProgram 与 RunState 分离，reset/restart 语义保持一致。
2. 正常执行路径消除每次调用的帧内存和 args 临时分配。
3. 索引复现 containment、one-past、type match、start 最大和 size 最小 tie-break。
4. 单主执行循环和慢路径外联不改变 trap、stats、trace、GDB 和 reset。
5. 深递归、大对象、OOM、ASan/LSan、性能和确定性对抗通过。
6. 原型未证明收益时明确不适用，不计入交付。
7. 产品化时 `gate-v0.0.60-g23b`、证据和回滚说明完整；未产品化时 catalog 状态为 `not_applicable`，tag/commit/evidence 为 `null`，`TC-0.0.60-G23b-NA.json` 决策记录完整且不计入交付能力。

共同出口：

1. 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
2. 无 SKIP；`gate-v0.0.60-g23a`、证据和回滚说明完整；G23b 具有 gate tag，或 catalog `not_applicable` 状态与显式 N/A 决策记录。
3. G23b 失败不阻塞 G24。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(vm\.|backend\.|conformance\.|determinism\.|adversarial\.)'
python3 tests/closeout.py --build-dir .tmp/build
```

新增套件在 M0 冻结并完成测试注册后使用本计划 §4 的命名；未实现前不计入当前测试计数。

## 8. 交付

- 0.0.60 工具链版本、执行事实 schema 和 G23a/G23b 记录。
- `gate-v0.0.60-g23a` 与 R4 证据；G23b 附 gate tag 或显式 N/A 决策记录。
- PreparedCore/Target、稳定 ID、缓存身份、VM RunState、池和索引。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
