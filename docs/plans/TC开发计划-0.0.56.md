# TC 0.0.56 开发测试计划

## 0. 文档定位

- 文档状态：重建版草案；G19a/G19b M0 分别冻结 PhaseSpec、能力矩阵、SLI/Region schema、验收命令和回滚点后进入实现。
- 前置条件：G19a 基于 0.0.54 工具链与 G17a/G17b/G17c/G17d 通过；G19b 基于 G18 和 G19a 通过。语言/契约保持 0.0.54/3，当前这些前置门禁尚未通过。
- 工具链版本目标：`0.0.56`；语言版本保持 `0.0.54`；契约版本保持 `3`。
- 验收门禁：G19a（调用方缓冲 I/O）、G19b（Region scratch 格式化）；发布列车：R2。
- 详细设计以 [TC 标准库 I/O 详细设计 0.0.56](../designs/TC标准库IO详细设计-0.0.56.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode 或公共 ABI。

## 1. 范围与产品结果

### 1.1 范围

- G19a：标量 write/read 包装、`write_bytes`、调用方缓冲 `format_*` 和显式结果模型。
- G19b：基于 G18 Region 的内部 scratch 格式化。
- 核心 I/O 与标准库共用私有 I/O intrinsic、formatter、parser 和提交语义。
- 短缓冲、short-read、EOF、error、closed stdout、broken pipe 和只读/悬垂缓冲覆盖。

### 1.2 产品结果

程序可以通过标准库使用标量 I/O、字节缓冲和格式化，并与核心 `read/write/writeln` 逐字节一致；G19b 在不暴露 Region 指针的前提下提供内部 scratch 格式化。

### 1.3 非目标

- 不删除核心 I/O opcode，不新增 deprecated、legacy 模式或语言开关。
- 不引入字符串类型、字符串字面量或字符串运算符。
- 不引入公共 C ABI、阻塞 I/O 或动态缓冲增长。
- 不隐式持有调用方缓冲或区域指针。

## 2. 能力矩阵

| 能力 | VM W32 | VM W64 | 四 AOT profile | 说明 |
| --- | --- | --- | --- | --- |
| 标量 std.io 包装 | 必选 | 必选 | 必选 | G19a |
| `write_bytes` | 必选 | 必选 | 必选 | G19a |
| 调用方缓冲格式化 | 必选 | 必选 | 必选 | G19a |
| Region scratch 格式化 | 必选 | 必选 | 必选 | G19b |
| 动态缓冲增长 | 不支持 | 不支持 | 不支持 | 非目标 |
| 字符串类型 | 不支持 | 不支持 | 不支持 | 非目标 |

## 3. 里程碑

### M0：API 与边界冻结

- 冻结 G19a/G19b API、缓冲契约、结果模型、效果、trap 和 profile 能力。
- 冻结短缓冲、I/O 故障、提交顺序和旧程序兼容策略。
- 冻结 SLI manifest 和回滚 tag。

### M1：G19a 标准库实现

- 实现标量包装、`write_bytes` 和调用方缓冲格式化。
- 复用现有 formatter/parser 和 I/O intrinsic。
- 实现短缓冲和无效缓冲的显式失败。

### M2：G19a 验证

- 完成新旧输出逐字节对拍、I/O 故障注入、四 profile 和确定性回归。
- 生成 G19a gate 证据和 `gate-v0.0.56-g19a`，关闭 G19a。

### M3：G19b Region 格式化

- 实现 Region scratch 模板和 mark 平衡。
- 验证无指针逃逸、无隐式持有和 Region 耗尽行为。
- 确认公共 API 和输出与 G19a 一致。

### M4：G19b 验证与 gate

- 完成 Region/I/O 联合 Oracle、对抗和全量回归。
- 生成 `gate-v0.0.56-g19b`，关闭 G19b；G19a tag 已在 M2 创建，不得移动或重建。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| 格式/Token | bool、整数、W32/W64、F32/F64、NaN、Inf、负零、完整 Token |
| 缓冲 | 短缓冲、越界、只读、悬垂、对齐、零长度 |
| I/O 故障 | short-read、EOF、error、closed stdout、broken pipe、部分提交 |
| 兼容 | 核心 opcode 与 std.io 输出逐字节一致、旧程序零修改 |
| Region | mark 平衡、无逃逸、耗尽、无隐式持有 |
| VM/AOT | 四 profile、checked/release、trace/stats/GDB、确定性 |
| 对抗 | formatter 分叉、缓冲越界、提交顺序、SLI 身份伪造 |

## 5. 独立 Oracle 与对抗

- 格式期望来自标准表和金丝雀输出，不由 std.io 自身生成。
- 输入 Token 期望来自独立解析器，short-read/EOF/error 状态独立建模。
- I/O 故障注入独立记录提交字节，验证 all-or-nothing。
- G19b 使用 Region 状态机 Oracle 验证 scratch 生命周期。
- 负向变异必须覆盖 formatter 复用遗漏、短缓冲部分写入、提交顺序改变和 Region 指针逃逸。

## 6. 验收标准

G19a 通过必须同时满足：

1. API、缓冲契约、结果模型、SLI manifest 和兼容策略已冻结。
2. 标量包装、`write_bytes` 和调用方缓冲格式化完整工作。
3. 新旧输出逐字节一致；短缓冲不写入部分输出。
4. short-read、EOF、error、closed stdout 和 broken pipe 按冻结规则处理。
5. 不依赖 Region 或堆 allocator。
6. 四 profile、W32/W64、checked/release、差分和确定性通过。
7. 独立格式/Token/I/O Oracle 和负向变异通过。
8. `gate-v0.0.56-g19a`、证据和回滚说明完整。

G19b 通过必须同时满足：

1. Region scratch 模板通过 mark 平衡和逃逸审计。
2. 公共 API 不暴露 Region 指针，不隐式持有调用方缓冲。
3. Region 耗尽在写入前失败关闭。
4. G19b 与 G19a 公共签名、输出、trap 和提交语义一致。
5. Region/I/O 联合 Oracle、对抗和四 profile 回归通过。
6. 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
7. 无 SKIP；`gate-v0.0.56-g19a`、`gate-v0.0.56-g19b`、证据和回滚说明完整。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(runtime\.|conformance\.|determinism\.|adversarial\.)'
python3 tests/closeout.py --build-dir .tmp/build
```

新增套件在 M0 冻结并完成测试注册后使用本计划 §4 的命名；未实现前不计入当前测试计数。

## 8. 交付

- 0.0.56 工具链版本、stdlib API 版本和 G19a/G19b 记录。
- `gate-v0.0.56-g19a`、`gate-v0.0.56-g19b` 与 R2 证据。
- `std.io` G19a/G19b API、SLI manifest 和 Region scratch 模板。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
