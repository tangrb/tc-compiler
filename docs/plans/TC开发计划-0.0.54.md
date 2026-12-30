# TC 0.0.54 开发测试计划

## 0. 文档定位

- 文档状态：已冻结；G17 M0 的 PhaseSpec、能力矩阵、schema、验收命令和回滚点已冻结，可进入 M1 实现。
- 前置条件：0.0.53 工具链与 G16c 通过后，以语言/契约 0.0.50/2 为基线进入 G17；G16c 已 PASS，rollback tag 为 `gate-v0.0.53-g16c`。
- 工具链版本目标：`0.0.54`；语言版本保持 `0.0.50`；契约版本保持 `2`。
- 验收门禁：G17；发布列车：R2。
- 详细设计以 [TC 动态内存与宿主对象详细设计 0.0.54](../designs/TC动态内存与宿主对象详细设计-0.0.54.md) 为准。
- 机器可读契约见 [TC PhaseSpec 0.0.54](TC-PhaseSpec-0.0.54.json)。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode 或公共 ABI。

## 1. 范围与产品结果

### 1.1 范围

- SLI manifest、标准库保留身份和私有 include root。
- 版本化私有类型描述符 side table。
- 保留 runtime metadata 区及统一资源账单。
- 代际对象句柄、堆对象描述符、checked shadow 和地址有序 free-list allocator。
- typed allocation/free intrinsic 与具体 API 生成器。
- `std.mem` 标量和标准库结构体具体 API。

### 1.2 产品结果

TC 程序可以显式分配、释放具体类型堆对象，并获得确定的对象身份、边界、生命期和 checked 行为；标准库获得后续 Region 和 I/O 可复用的 SLI、类型描述符和 metadata 基础。

### 1.3 非目标

- 不引入 GC、引用计数、finalizer、自动回收或 `realloc`。
- 不引入源码泛型、`void*`、`ptr<void>`、方法或运算符重载。
- 不引入公共 C ABI、公共运行时符号或源码级 C FFI。
- 不在首版开放任意用户结构体分配；具体包装生成器为后续独立门禁预留。

## 2. 能力矩阵

| 能力 | VM W32 | VM W64 | 四 AOT profile | 说明 |
| --- | --- | --- | --- | --- |
| typed alloc/free | 必选 | 必选 | 必选 | 标量和标准库结构体 |
| 代际对象句柄 | 必选 | 必选 | 必选 | 不静默回绕 |
| metadata 区 | 必选 | 必选 | 必选 | 独立于语言堆 |
| checked shadow | 必选 | 必选 | 必选 | checked 只增加 UB 检测 |
| 用户结构体生成 | 不支持 | 不支持 | 不支持 | 后续独立冻结 |
| `realloc` | 不支持 | 不支持 | 不支持 | 首版非目标 |

## 3. 里程碑

### M0：契约与 schema 冻结

- 冻结 SLI、类型描述符 side table、metadata manifest、对象句柄和 allocator schema。
- 冻结具体 API 列表、生成器输入输出、profile 能力和回滚 tag。
- 冻结 OOM、n=0、溢出、double-free、悬垂和 ID 耗尽行为。

### M1：标准库基础与类型描述符

- 实现保留 `std` 身份、私有 include root 和 SLI manifest 校验。
- 实现由冻结 `TcType`/`TcStructDef` 生成 side table。
- 实现具体 API 生成器和身份/签名负向测试。

### M2：metadata 区与对象模型

- 实现 metadata 区初始化、预算、耗尽和重置。
- 实现对象描述符、代际句柄、稳定哈希查找和 checked shadow。
- 实现对象表与字段子对象派生。

### M3：分配器与 intrinsics

- 实现地址有序边界标签 free-list、对齐、拆分、合并和确定性 OOM。
- 追加 typed alloc intrinsic，保留 raw heap ID 为 reserved。
- VM/AOT 接入堆区对象查询，移除“堆区一律拒绝”旧路径。

### M4：标准库与验证

- 发布 `std.mem` 具体 API 和独立 stdlib 版本。
- 完成分配器 Oracle、指针模型、四 profile、差分、确定性和对抗。
- 生成 `gate-v0.0.54-g17`，关闭 G17。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| Schema/身份 | SLI、side table、metadata manifest、生成器伪造、版本不匹配 |
| Allocator 单元 | 对齐、拆分、合并、first-fit、OOM、double-free、耗尽 |
| 对象模型 | 边界、字段子对象、one-past、悬垂、类型不匹配、代际句柄 |
| Checked | defined shadow、freed/undefined、checked/release 差异 |
| VM/AOT | 四 profile、W32/W64、分配序列、trap 和确定性 |
| 前端集成 | 标准库模块增长、G16 预算回归、模块身份和 include root |
| 对抗 | 元数据破坏、伪对象、hash 碰撞、ID 回绕、生成器伪造、预算耗尽 |

## 5. 独立 Oracle 与对抗

- 分配器状态机 Oracle 独立推导块拆分、合并、分配地址顺序和 OOM。
- 指针模型 Oracle 独立推导 live/one-past/dangling、字段边界和类型匹配。
- schema 解码器独立验证 side table 和 metadata manifest，不使用被测生成器作为唯一 oracle。
- 负向变异必须覆盖 ID/generation 回绕、metadata 区借用语言堆、SLI 身份伪造和 checked shadow 遗漏。

## 6. 验收标准

G17 通过必须同时满足：

1. SLI、side table、metadata manifest、对象句柄和 allocator schema 已冻结并版本化。
2. 公共 API 仅为具体函数；无源码泛型、`void*`、公共 C ABI 或公共运行时符号。
3. 分配结果零初始化；n=0、大小溢出、OOM、double-free 和 ID 耗尽行为确定。
4. VM/AOT 在四 profile、W32/W64 上行为一致；地址相关结果按环境定义处理。
5. checked 覆盖悬垂、越界、one-past、类型不匹配和未初始化/已释放 shadow。
6. metadata 区独立记账，不隐式借用语言堆、普通帧或设备区。
7. 独立分配器 Oracle、指针 Oracle、schema 解码和负向变异通过。
8. 0.0.52 前端内存预算能够吸收标准库模块增长。
9. 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
10. 无 SKIP；`gate-v0.0.54-g17`、证据和回滚说明完整。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(runtime\.|vm\.|conformance\.s11_|determinism\.s11|adversarial\.)'
python3 tests/closeout.py --build-dir .tmp/build
```

新增套件在 M0b 注册后使用本计划 §4 的命名；未实现前不计入当前测试计数。

## 8. 交付

- 0.0.54 工具链版本、SLI/stdlib API 版本和 G17 记录。
- `gate-v0.0.54-g17` 与 R2 证据。
- `std.mem`、类型描述符 side table、metadata manifest 和具体 API 生成器。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
