# TC 执行事实层详细设计 0.0.60

## 0. 文档定位

- 文档状态：重建版草案；G23a/G23b M0 分别冻结范围、能力矩阵、schema、验收命令和回滚点后进入实现。
- 共同契约以 [TC 0.0.51–0.0.61 阶段共同契约](TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 定位与拆分

本版拆为两个独立 gate：

- **G23a：执行事实层。** 建设 VM/AOT 共享的 `TcPreparedCore`/`TcPreparedTarget`、稳定 ID、分析事实和缓存身份。
- **G23b：VM 运行态。** 在原型证明收益后产品化帧池、对象索引、call/memmove scratch 和热冷路径。

G23b 不阻塞 G24；G24 只依赖 G23a。G23b 产品化必须生成 `gate-v0.0.60-g23b`；未证明收益时 PhaseSpec 标记 `conditional: true` 且 `tag: null`，release catalog 状态为 `not_applicable`，tag/commit/evidence 均为 `null`，并生成 `docs/gates/TC-0.0.60-G23b-NA.json`。该 N/A record 不生成能力 gate tag，不计入交付，但必须由 Release Evidence 绑定。G23a 未证明收益时不得关闭 G23a，也不得启动 G24。

## 2. 规范管线

```text
frozen TcIR
  -> optional deterministic TAC passes
  -> TcPreparedCore
  -> TcPreparedTarget
  -> VM RunState 或 AOT emitter
```

- G23a 初始 pass 列表为空。
- G24 在最终 prepare 之前插入 TAC passes。
- 任何 IR 变化默认使全部派生执行元数据失效。
- AOT 只共享目标无关事实，不强制消费 VM 紧凑执行表示。

## 3. G23a：目标无关事实层

`TcPreparedCore` 包含：

- 稳定 unit/type/field/call/object/instr/debug ID；
- CFG、可达性、效果摘要和源 IR 映射；
- 类型布局、字段路径、调用签名和对象描述符；
- 帧需求、Region 需求和静态资源记账；
- 可选紧凑执行指令与预解码操作数原型。

稳定 ID 由 `module_order`、源序和冻结 IR 顺序确定，不得使用地址、随机数或哈希遍历序。类型描述符复用 G17 side table，不重建第二套类型事实。

## 4. G23a：目标专属事实层

`TcPreparedTarget` 包含：

- ABI 参数类、返回类、frame/slot 和 saved mask；
- FP/SIMD 状态、符号、section、label 和重定位计划；
- type/field/call/object/frame descriptor cache；
- 目标专属 preflight 和防御性检查。

目标 manifest 必须与 G22 冻结快照一致；不一致时失败关闭。

## 5. G23a：缓存与失效

- PreparedProgram 缓存键包含冻结 IR 身份、profile、checked、工具链、私有 registry revision 和目标 manifest 哈希。
- pass 必须声明保留、产生和失效的分析事实；未声明变化按全部失效处理。
- 失效后的旧对象不得被 VM/AOT 消费。
- AOT emitter writer 的 byte-golden 若未成熟，可后移，但不得改变本阶段产物格式和确定性。

## 6. G23b：VM Run State

`TcVmPreparedProgram` 与 `TcVmRunState` 分离：

- PreparedProgram 跨 run 复用，只读；
- RunState 保存帧、对象索引、shadow、当前调试状态和输入/输出状态；
- reset 只重建 RunState，不重建 PreparedProgram；
- restart 保持既有已提交 I/O 和未消费输入语义。

## 7. G23b：帧池与索引

- 帧描述符按 `D+1` 管理，frame mem/temps/regs 使用惰性 size-class pool。
- 静态对象、帧内对象和全局帧地址建立索引。
- call 参数 scratch 和 memmove scratch 池化，消除每次调用的临时分配。
- 索引查询必须复现 containment、one-past、type match、start 最大和 size 最小 tie-break。
- 内部槽位代际、裸指针无 provenance 的限制和 metadata 区规则不得因索引优化而改变。

## 8. G23b：热冷路径

- 保持一个主执行循环，不维护多套完整 dispatch。
- 快速路径与观测、调试、trap 慢路径外联。
- 每条执行指令预计算 linemap index。
- 明确 `current_instr/current_unit/current_span/current_bb/current_insn` 的保存恢复规则。
- trap、stats、trace、GDB、restart/reset 与当前 VM Oracle 完全一致。

## 9. 性能与预算

- M0 冻结元数据额外内存、setup 分配次数、对象/帧查找操作数和热路径计数门槛。
- 时间/RSS 只作观测；硬门槛使用确定性操作数和分配计数。
- G23a 必须证明事实层自身收益；G23b 必须证明正常执行路径消除每次调用的帧内存和 args 临时分配。
- 原型与产品实现使用同一 workload 和统计口径；未证明收益不得计入交付。

## 10. 验收设计

- G23a：四 profile、checked、W32/W64、ABI fuzz、稳定 ID、schema、缓存身份和零回归。
- G23b：VM Oracle、trace/stats/GDB/reset、深递归、大对象、tie-break 变异、OOM、ASan/LSan 和确定性。
- AOT 验证目标无关事实消费和目标 manifest 一致；不要求 AOT 消费 VM 紧凑执行表示。
- G23b 失败时保留 G23a 成果，G24 可继续推进。
