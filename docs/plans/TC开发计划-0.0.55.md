# TC 0.0.55 开发测试计划

## 0. 文档定位

- 文档状态：重建版草案；G18 M0 冻结 PhaseSpec、能力矩阵、Region schema、验收命令和回滚点后进入实现。
- 前置条件：0.0.54 工具链与 G17a/G17b/G17c/G17d 通过后，以语言/契约 0.0.54/3 为基线进入 G18；当前 G17 子 gate 尚未通过。
- 工具链版本目标：`0.0.55`；语言版本保持 `0.0.54`；契约版本保持 `3`。
- 验收门禁：G18；发布列车：R2。
- 详细设计以 [TC 帧内 Region 详细设计 0.0.55](../designs/TC帧内Region详细设计-0.0.55.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode 或公共 ABI。

## 1. 范围与产品结果

### 1.1 范围

- 帧内有界 bump Region、固定深度 mark/release 和 generation shadow。
- SLI 模板静态逃逸与 mark 平衡审计。
- Region 容量、mark 栈、shadow 和 metadata 独立预算。
- VM/AOT 一致的 Region 状态机、trap span 和栈预算。
- 最小字节/标量临时缓冲能力。

### 1.2 产品结果

标准库内部可以获得确定性、有界、LIFO 的帧内 scratch，不调用堆 allocator；公共 API 不暴露 Region 指针或区域地址计算。

### 1.3 非目标

- 不引入无界 `alloca`/VLA、全局 Region、动态扩容或单独 free。
- 不引入公共 Region 类型、语法、运算符或 fat pointer ABI。
- 不承诺地址重用后的指针 provenance 检测。
- 不引入 GC、协程或动态任务。

## 2. 能力矩阵

| 能力 | VM W32 | VM W64 | 四 AOT profile | 说明 |
| --- | --- | --- | --- | --- |
| Region SLI | 必选 | 必选 | 必选 | 仅受信任模板 |
| 固定 mark 深度 | 必选 | 必选 | 必选 | 超出即 trap |
| 静态预算 | 必选 | 必选 | 必选 | 容量、mark 栈、shadow 分开记账 |
| checked 悬垂检测 | 必选 | 必选 | 必选 | 仅地址未重用场景 |
| 公共 Region 指针 | 不支持 | 不支持 | 不支持 | 禁止逃逸 |
| 全局 Region | 不支持 | 不支持 | 不支持 | 非目标 |

## 3. 里程碑

### M0：语义与预算冻结

- 冻结 Region schema、容量确定、最大 mark 深度、对齐、清零和耗尽行为。
- 冻结 SLI 逃逸规则、mark 平衡证明和 checked 保证边界。
- 冻结帧预算、metadata 预算和回滚 tag。

### M1：运行时状态机

- 实现 open/alloc/mark/release/close 状态机。
- 实现固定 mark 栈、generation shadow 和非法状态 trap。
- 实现 VM/AOT 一致的状态转换和 trap span。

### M2：帧布局与 SLI

- IRGen 计算 unit Region 最大需求。
- AOT prologue/epilogue 初始化和失效 Region。
- 实现 SLI 模板静态审计和最小临时缓冲包装。

### M3：验证与 gate

- 完成 Region Oracle、逃逸对抗、递归/`D`/栈预算和四 profile 回归。
- 生成 `gate-v0.0.55-g18`，关闭 G18。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| 状态机单元 | 空区域、单次、嵌套 mark、乱序/过期/跨帧 release、重复 close |
| 容量与对齐 | 0/1/边界、清零、耗尽前失败、checked 加法 |
| 固定深度 | mark 栈溢出、metadata 预算、shadow 预算 |
| SLI 静态审计 | mark 不平衡、直接/间接逃逸、fnptr/字段/静态存储 |
| 生命周期 | release 后、返回后、跨帧、递归、深调用、`D` |
| VM/AOT | 四 profile、W32/W64、checked/release、trap span 和确定性 |
| 对抗 | 容量计算、generation、LIFO、预算记账、地址重用语义 |

## 5. 独立 Oracle 与对抗

- Region 状态机 Oracle 独立推导每次 alloc/mark/release 后的 bump、generation 和合法状态。
- SLI 审计器独立解析模板，证明所有路径 mark 平衡且无指针逃逸。
- 负向变异必须覆盖容量漏计、mark 深度漏计、generation 失效遗漏和错误逃逸放行。
- 地址重用测试必须明确：旧指针按新对象处理，不得误报 provenance 保证。

## 6. 验收标准

G18 通过必须同时满足：

1. Region schema、容量、最大 mark 深度、预算和 checked 保证边界已冻结。
2. 公共包装不返回 Region 指针；SLI 模板全部通过逃逸和 mark 平衡审计。
3. Region 容量和元数据独立记账，AOT 继续满足 `frame_total*(D+1) <= stack_size`。
4. 正常临时分配不调用堆 allocator；耗尽在写入前失败关闭。
5. 乱序、过期、跨帧、重复 close 和 mark 深度溢出均按冻结规则 trap。
6. checked 在地址未重用时检测 release 后、返回后和跨帧访问；地址重用按新对象处理。
7. VM/AOT 在四 profile、W32/W64、checked/release 下栈预算、trap 和调试行为一致。
8. 独立 Region Oracle、SLI 审计和负向变异通过。
9. 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
10. 无 SKIP；`gate-v0.0.55-g18`、证据和回滚说明完整。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(runtime\.|vm\.|backend\.|conformance\.|determinism\.|adversarial\.)'
python3 tests/closeout.py --build-dir .tmp/build
```

新增套件在 M0 冻结并完成测试注册后使用本计划 §4 的命名；未实现前不计入当前测试计数。

## 8. 交付

- 0.0.55 工具链版本、Region schema 和 G18 记录。
- `gate-v0.0.55-g18` 与 R2 证据。
- SLI Region 模板、固定 mark 栈、generation shadow 和静态预算工具。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
