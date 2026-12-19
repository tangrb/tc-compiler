# TC 标准库 I/O 详细设计 0.0.55

## 0. 文档定位

- 文档状态：重建版草案；G19a/G19b M0 分别冻结范围、能力矩阵、schema、验收命令和回滚点后进入实现。
- 共同契约以 [TC 0.0.51–0.0.60 阶段共同契约](TC阶段共同契约-0.0.51-0.0.60.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.60](../plans/TC开发目标规划-0.0.51-0.0.60.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 范围与兼容性

- 保留 `read/write/writeln` opcode 和既有格式、Token、trap、提交语义。
- G19a 新增 `std.io` 的标量 I/O、字节缓冲输出和调用方缓冲格式化。
- G19b 新增加基于 Region 的内部 scratch 格式化。
- 不增加 deprecated、legacy 模式、语言开关或公共 C ABI。
- 旧程序零修改通过，新旧路径输出逐字节一致。

## 2. 字节缓冲契约

字节缓冲统一使用：

```text
ptr<uint8> + usize
```

调用方负责：

- 缓冲生命期覆盖整个调用；
- 写入范围位于一个 live 对象内；
- 对齐满足 API 要求；
- 不把只读参数对象作为输出缓冲。

标准库不得隐式持有缓冲指针，不得在调用返回后使用，不得把缓冲当作字符串类型。

## 3. G19a：调用方缓冲 API

首版包括：

- 具体标量类型的 write/read 包装；
- `write_bytes(ptr<uint8>, usize)`；
- 将标量格式化到调用方缓冲的 `format_*` 函数；
- 显式库级结果，用于缓冲不足、无效缓冲和能力不支持。

G19a 不依赖 Region，也不调用堆 allocator。格式化结果在提交前完整生成；缓冲不足不得写入部分输出。

## 4. G19b：Region scratch 格式化

- G19b 复用 G18 的 Region SLI，在内部 scratch 中完成格式化。
- 公共 API 不暴露 Region 指针、mark 或区域地址计算。
- 标准库包装必须在返回前平衡全部 mark。
- 当输出大于 Region 容量时，按冻结结果模型返回显式失败或 trap，不得隐式扩容。
- G19b 不得改变 G19a 的公共签名、输出或提交语义。

## 5. 格式化与提交

- 数值格式复用 0.0.50 的确定性 formatter，不复制第二套实现。
- 格式化先在 scratch 或调用方缓冲完成，再执行一次 all-or-nothing sink 写入。
- 多条标准库写操作保持调用顺序；失败条目不提交，此前已提交字节保留。
- 输入继续使用完整 Token 解析；short-read、EOF、error 不修改目标。
- 核心 opcode 与标准库共用私有 I/O intrinsic 和语义 helper。

## 6. SLI 与能力控制

- `std.io` 函数通过 SLI manifest 绑定既有 I/O intrinsics。
- 每个函数声明缓冲大小、对齐、效果、trap 集合、资源预算和 profile 能力。
- 非标量类型不得通过库 API 绕过核心 I/O 类型限制。
- 标准库版本不匹配、错误签名或跨 profile 调用失败关闭。

## 7. 验收设计

- 新旧标量 I/O 输出逐字节一致，覆盖 bool、整数、W32/W64、F32/F64、NaN、Inf 和负零。
- 覆盖短缓冲、short-read、EOF、error、closed stdout、broken pipe 和提交顺序。
- 覆盖缓冲越界、只读缓冲、悬垂缓冲、对齐错误和 checked/release 差异。
- G19a 验证不依赖 Region 的独立路径；G19b 验证无指针逃逸、无隐式持有和 Region 耗尽行为。
- 四 profile、golden、差分、确定性、trace/stats/GDB 和对抗全覆盖。
