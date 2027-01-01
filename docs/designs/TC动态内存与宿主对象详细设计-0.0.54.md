# TC 动态内存与宿主对象详细设计 0.0.54

## 0. 文档定位

- 文档状态：已冻结；G17d 范围、能力矩阵、schema、验收命令和回滚点已由 0.0.54 M0 冻结，产品实现尚未开始。
- 共同契约以 [TC 0.0.51–0.0.61 阶段共同契约](TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。
- `std.mem` 及其 alloc/free API 属于标准 §12.4 的非核心运行时库；本文规定库与私有实现契约，不新增源码 opcode、公共 C ABI 或核心语言语义。标准与本文冲突时以标准为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 本文规定设计义务，不构成实现证据；机器可读范围见 [TC PhaseSpec 0.0.54](../plans/TC-PhaseSpec-0.0.54.json)。

## 1. 范围与设计决策

本版实现手动堆分配、宿主对象登记、生命期和 checked 检查，不增加源码 opcode 或公共符号。核心语法和诊断变化由同版 G17a/G17b/G17c 负责；G17d 依赖 G17a 提供的 `std.mem` 模块路径和 G17c 提供的条件编译基础。宿主对象仍位于标准 §1.2/§3.12 的宿主（堆）区，遵循相同的对象、边界、生命期和指针状态规则。

首版采用以下边界：

- 支持内置标量类型和工具链标准库拥有的具名结构体；v1 的标准库结构体集合固定为 `stdlib_node`，任意用户结构体通过构建期具体包装生成器逐步开放，不引入源码泛型。
- 每个支持类型提供具体 `alloc/free` 函数，不使用 `void*`、`ptr<void>` 或公共 C ABI。
- 分配结果零初始化；首版不提供未初始化分配和 `realloc`。
- allocator 无连续块时返回 `nullptr`；`n == 0`、大小算术溢出、对象槽/metadata/ID/generation 耗尽和非法释放触发库级 `TC_RE_TRAP`。
- 标准库 `TC_RE_TRAP` 的源码位置定位到库调用点，库内实际 `trap` 指令作为关联位置。
- `free(nullptr)` 为 no-op；地址未复用时 immediate double-free 在所有构建中触发 `TC_RE_TRAP`。地址复用后，旧指针与新指针不可区分，`free` 按当前地址 occupant 处理，不承诺检测 stale-free。
- 悬垂指针的 copy/返回/比较仍按标准定义。checked 只保证地址未复用时的悬垂/已释放访问检测；地址复用后按当前 LIVE 对象处理，不承诺 provenance。

失败边界统一如下：

| 情形 | 结果 |
| --- | --- |
| allocator 无连续块 | 返回 `nullptr`，不 trap |
| `n == 0`、大小算术溢出 | `TC_RE_TRAP` |
| 对象槽、metadata、object_id、slot_id、generation 耗尽 | `TC_RE_TRAP` |
| 非法释放、地址未复用的 immediate double-free | `TC_RE_TRAP` |
| `free(nullptr)` | no-op |
| 运行时自身实际分配失败 | 实现级资源错误（退出 70），不得映射为 `TC_RE_IO` 或语言 trap |
| 私有 ID、签名、参数、描述符或分发违约 | `INTERNAL`（退出 71） |

## 2. 标准库基础与具体 API 生成器

`std.mem` 为每个支持类型提供同构但具体的 API，例如：

```text
alloc_i32(n: usize) -> ptr<int32>
free_i32(p: ptr<int32>)
alloc_u8(n: usize) -> ptr<uint8>
free_u8(p: ptr<uint8>)
```

标准库拥有结构体使用稳定具体函数，例如 `alloc_stdlib_node(n)`/`free_stdlib_node(p)`。

v1 的标准库结构体 API 集合固定为 `stdlib_node`，对应 `alloc_stdlib_node`/`free_stdlib_node`；PhaseSpec 的 `api.stdlib_structs` 是唯一机器可读清单，SLI manifest 的 `supported_types` 必须列出该类型。

v1 支持标量类型固定为 `bool`、`int8`/`uint8`、`int16`/`uint16`、`int32`/`uint32`、`int64`/`uint64`、`isize`/`usize`、`float32`/`float64`；具体后缀与唯一清单由 PhaseSpec `api.supported_scalar_types`/`api.api_suffixes` 绑定。API 版本为 1，SLI manifest 必须同时绑定 API 版本、支持类型、具体函数名、模块身份和内容哈希。任何生成器、源码或用户 include 根都不得扩展该集合。

工具链私有生成器根据类型描述符 side table 和 SLI manifest 生成具体包装：

1. 公共源码只出现具体函数签名和显式 `call`。
2. 私有层使用 typed intrinsic 接收类型描述符 ID。
3. 生成器不得生成源码泛型、`void*`、方法或运算符重载。
4. 首版生成标量和标准库结构体；用户结构体生成在后续独立能力门禁中开放。

## 3. 私有类型描述符 side table

- IRGen 从冻结 `TcType`、`TcStructDef` 和当前 profile 布局生成版本化 per-profile side table。
- side table 不进入公共 `TcIR` 形状，不建立第二套类型系统。
- 每个描述符包含稳定 `type_id`、类别、可选规范位宽、字段路径和当前 profile 的唯一布局 `{size, alignment}`。
- `type_id` 由模块顺序、源序和冻结 IR 顺序确定，不使用地址或哈希遍历序。
- `type_id` 全表唯一，字段 `type_id` 必须引用已存在类型；`usize/isize/ptr/fnptr` 的宽度只从当前 profile 布局读取。
- side table schema 版本、工具链版本和私有 registry revision 写入缓存身份。

## 4. 私有 registry 扩展

保留 0.0.50 的 `TC_INTR_RT_HEAP_ALLOC`/`TC_INTR_RT_HEAP_FREE` ID 和签名，不重排、不改义。本版追加私有 ID：

```text
TC_INTR_RT_HEAP_ALLOC_TYPED
  (count: usize, align: usize, type_id: uint32) -> usize
```

- typed intrinsic 原子完成分配、对象登记和 shadow 初始化；失败不产生可观察对象。
- 普通 allocator OOM 返回 0，由具体包装函数转换为 `nullptr`；资源耗尽和非法参数触发 `TC_RE_TRAP`，不返回。
- v1 的 `align` 参数必须为 16；其它值属于私有调用方违约，映射为实现级内部错误 71，不是库级 `TC_RE_TRAP`。
- 现有 raw heap ID 保持私有保留状态，标准库 v1 只使用 typed 路径。
- 私有 registry revision 为 1；语言/契约版本固定为 0.0.54/3，不因私有 ID 追加而改变。

## 5. Runtime metadata 区

- 每个 profile 保留独立 runtime metadata 存储，用于对象表、free-list、checked shadow 和分配器元数据；语言堆容量和 metadata 容量分别显式冻结。
- metadata 是实现私有存储，不是第六语言区；标准 §1.2 的五区模型不变。它可以由宿主私有分配实现，也可以在目标地址空间中保留为实现保留子区，但不得成为 TC 语言对象，不得被 TC 源码寻址或通过 raw asm 引用。
- metadata 区容量、对齐、初始化、耗尽和重置进入统一 RAM manifest。
- VM 可用宿主分配实现 metadata 区，但逻辑容量、耗尽行为和确定性计数与 AOT 一致。
- metadata 不得占用语言堆 payload、普通帧或设备区，也不得改变语言堆容量、对象边界或五区地址规则。
- metadata 预算必须覆盖对象表、free-list、`ceil(heap_capacity_bytes / 4)` 字节 shadow、哈希表和 allocator 控制区；生成的 runtime metadata manifest 记录各项字节数并由独立解码器复核。

PhaseSpec 冻结的 per-profile 预算如下；manifest 必须逐项复算并拒绝溢出或不一致：

| profile | heap bytes | metadata bytes | max objects | max free blocks | hash slots | shadow bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `aarch64-linux-user` | 16777216 | 8388608 | 4096 | 8193 | 8192 | 4194304 |
| `aarch64-baremetal` | 16777216 | 8388608 | 4096 | 8193 | 8192 | 4194304 |
| `arm32-baremetal` | 131072 | 524288 | 1024 | 2049 | 2048 | 32768 |
| `riscv32-baremetal` | 131072 | 524288 | 1024 | 2049 | 2048 | 32768 |
| `vm-w32` | 131072 | 524288 | 1024 | 2049 | 2048 | 32768 |
| `vm-w64` | 16777216 | 8388608 | 4096 | 8193 | 8192 | 4194304 |

`shadow_bits_per_byte = 2`，因此 shadow 字节数为 `ceil(heap_capacity_bytes / 4)`。W32/W64 只改变 `usize`、指针和布局宽度，不改变上述状态机、错误分类或确定性规则。

## 6. 对象描述符与槽位代际

每个堆对象记录：

```text
object_id, slot_id, generation, type_id, region=HEAP,
start, size, element_count, lifetime=HOST,
writable=1, state=LIVE|FREE, shadow_id
```

- `object_id` 为 32 位，在一次运行内稳定单调分配，不在静默回绕后复用，耗尽 `TC_RE_TRAP`。
- 对象表槽位使用 `(slot_id, generation)` 标识槽位代际；槽复用时 generation 递增，耗尽 `TC_RE_TRAP`。该代际只用于运行时元数据完整性，不从裸 `ptr<T>` 推断 provenance。
- `slot_id` 与 `generation` 各为 16 位；新对象从最小的空闲 `slot_id` 开始分配。reset 时 `object_id`、`slot_id` 和 `generation` 都从 1 重新开始，不得静默回绕。
- 字段子对象按现有结构体布局派生，不建立第二套字段事实源。
- 对象表使用稳定哈希查找；哈希碰撞采用确定性探测，不依赖遍历顺序。
- 0.0.60a/60b 可用静态区间索引替代线性查找，但必须保持相同 containment、one-past、type match、start 最大和 size 最小 tie-break。

## 7. 分配器

首版采用地址有序、边界标签外置的 free-list：

1. 语言堆区初始化为一个 free block；块描述符和边界标签存放在 metadata 区，语言堆只保存 payload。
2. 堆基址 16 对齐，块偏移和块大小均为 16 的倍数，最小块大小为 16 字节。
3. 分配按地址顺序 first-fit；请求字节向上取整到 16，余块至少 16 字节时拆分，否则整块分配。
4. 释放校验当前地址对象、类型和 LIVE/FREE 状态，然后与相邻 free block 确定性合并；不从指针推断旧 generation。
5. 分配序列、拆分、合并、OOM 和 double-free 结果在同一 profile 内确定。
6. 分配地址是环境定义值，不进入跨运行、跨优化或跨 profile 的字节比较。

普通无连续块返回 `nullptr`；`n == 0`、大小算术溢出、对象槽/metadata/ID/generation 耗尽和非法释放触发 `TC_RE_TRAP`。首版不提供并发分配，不承诺线程安全。

选择正确性优先的 first-fit，而不是无界 size-class 缓存；性能优化在 0.0.60b 或后续版本用真实 workload 证明后引入。

## 8. 指针状态与 checked shadow

- 分配后所有字节零初始化并标记 defined。
- `store`/`memmove` 更新 defined shadow；`load` 在 checked build 检查 defined。
- free 将所有字节标记为 freed/undefined，并使对象状态变为 FREE。
- checked build 对地址未复用时的悬垂/已释放访问，以及越界、对 one-past 的 `load`/`store`/`memmove`、类型不匹配和未初始化/已释放读取触发 `TC_RE_ADDR_UNAVAILABLE`；类型匹配检查覆盖 `load/store/memmove/ptradd/ptrsub`，`ptrdiff` 保持 safe 地址差语义，不做类型匹配检查。
- release build 保持标准 UB 规则；不得把 checked 检测变成所有构建的隐式语言诊断。
- 代际槽位用于运行时元数据完整性；公共指针仍是标准 `ptr<T>`，不引入 fat pointer ABI。地址复用后旧指针与新指针不可区分，checked 按当前对象处理。

## 9. VM/AOT 实现边界

- VM 在 `TcVm` 中增加 metadata 区宿主映射、动态对象表和堆 shadow。
- AOT 在目标 runtime 中增加相同对象语义、metadata 区、堆元数据和边界检查。
- `load/store/memmove/ptradd/ptrsub/ptrdiff` 移除“堆区一律拒绝”的旧路径，改为对象表查询。
- 设备区、代码区和堆区的访问策略保持分离；堆区不能借用设备策略。
- VM/AOT 共享分配器状态机和错误分类，不共享宿主指针或目标地址。
- VM/AOT 必须区分普通 allocator OOM（`nullptr`）、库级资源耗尽（`TC_RE_TRAP`）、运行时实际分配失败（70）和私有契约违约（71），不得把非零 helper 状态统一映射为 `TC_RE_IO`。

## 10. 标准库打包

- `std.mem` 随工具链发布，使用保留模块身份和私有只读 source root。
- `std.mem` 通过 G17a 的 source root/package 模型解析；用户 source/include 根不得覆盖 `std.*`。
- 标准库 API 版本、支持类型表、SLI manifest、类型描述符 side table、原始源文件哈希 `source_sha256` 和当前 profile 选择后源码哈希 `selected_source_sha256` 绑定。
- 用户 include 根、同名模块和路径替换不得启用 SLI。
- 版本不匹配、缺失模块或损坏内容在编译前失败关闭。

## 11. 验收设计

- 每个支持类型覆盖分配、释放、零初始化、n=0、大小溢出、OOM 和 double-free。
- 覆盖堆对象边界、字段子对象、one-past、地址未复用悬垂、地址复用后旧指针、类型不匹配和 checked/release 差异。
- 覆盖 side table 稳定性、metadata 区预算、ID/generation 耗尽和具体 API 生成器身份。
- 使用独立分配器 Oracle 对拍分配序列、块拆分、合并和 OOM；不使用 VM/AOT 一致代替 Oracle。
- 四 profile、W32/W64、ABI、差分、确定性和对抗全覆盖。
- 对抗包括元数据破坏、伪对象、跨对象访问、释放后重用、hash 碰撞、对象表预算耗尽和生成器伪造。
- 覆盖 OOM 返回 `nullptr` 与资源耗尽 `TC_RE_TRAP` 的区别、`free(nullptr)` no-op、非法 align/描述符/ID 映射 71、运行时实际分配失败映射 70。
- 验证 metadata 不是第六语言区、五区边界不变、raw asm 无法引用 metadata，且 per-profile 字节账单与 PhaseSpec 逐项一致。
- 覆盖 32/16/16 位 ID/generation 边界、reset 从 1 开始、最低空闲槽位、确定性哈希探测和地址复用后的 current-occupant 语义。
- 库级 trap 的主位置必须为源码调用点，库内实际 `trap` 指令仅作为关联位置；不得改写标准 §13.5.1。
