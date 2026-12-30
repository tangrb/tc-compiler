# TC 动态内存与宿主对象详细设计 0.0.54

## 0. 文档定位

- 文档状态：草案；G17c 范围、能力矩阵、schema、验收命令和回滚点将在 0.0.54 M0 重新冻结后进入实现。
- 共同契约以 [TC 0.0.51–0.0.61 阶段共同契约](TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 本文规定设计义务，不构成实现证据；机器可读范围见 [TC PhaseSpec 0.0.54](../plans/TC-PhaseSpec-0.0.54.json)。

## 1. 范围与设计决策

本版实现手动堆分配、宿主对象登记、生命期和 checked 检查，不增加源码 opcode 或公共符号。核心语法和诊断变化由同版 G17a/G17b 负责；G17c 依赖 G17a 提供的 `std.mem` 模块路径。

首版采用以下边界：

- 支持内置标量类型和工具链标准库拥有的具名结构体；任意用户结构体通过构建期具体包装生成器逐步开放，不引入源码泛型。
- 每个支持类型提供具体 `alloc/free` 函数，不使用 `void*`、`ptr<void>` 或公共 C ABI。
- 分配结果零初始化；首版不提供未初始化分配和 `realloc`。
- OOM 返回 `nullptr`；`n == 0`、大小溢出和非法释放触发既定 `TC_RE_TRAP`。
- `free(nullptr)` 为 no-op；double-free 在所有构建中触发 `TC_RE_TRAP`。
- 悬垂指针的 copy/返回/比较仍按标准定义；解引用、指针算术和 `memmove` 的检测规则不变。

## 2. 标准库基础与具体 API 生成器

`std.mem` 为每个支持类型提供同构但具体的 API，例如：

```text
alloc_i32(n: usize) -> ptr<i32>
free_i32(p: ptr<i32>)
alloc_u8(n: usize) -> ptr<u8>
free_u8(p: ptr<u8>)
```

标准库拥有结构体使用稳定具体函数，例如 `alloc_stdlib_node(n)`/`free_stdlib_node(p)`。

工具链私有生成器根据类型描述符 side table 和 SLI manifest 生成具体包装：

1. 公共源码只出现具体函数签名和显式 `call`。
2. 私有层使用 typed intrinsic 接收类型描述符 ID。
3. 生成器不得生成源码泛型、`void*`、方法或运算符重载。
4. 首版生成标量和标准库结构体；用户结构体生成在后续独立能力门禁中开放。

## 3. 私有类型描述符 side table

- IRGen 从冻结 `TcType`、`TcStructDef` 和 profile 布局生成版本化 side table。
- side table 不进入公共 `TcIR` 形状，不建立第二套类型系统。
- 每个描述符包含稳定 `type_id`、类别、宽度、对齐、字段路径和 profile 布局。
- `type_id` 由模块顺序、源序和冻结 IR 顺序确定，不使用地址或哈希遍历序。
- side table schema 版本、工具链版本和私有 registry revision 写入缓存身份。

## 4. 私有 registry 扩展

保留 0.0.50 的 `TC_INTR_RT_HEAP_ALLOC`/`TC_INTR_RT_HEAP_FREE` ID 和签名，不重排、不改义。本版追加私有 ID：

```text
TC_INTR_RT_HEAP_ALLOC_TYPED
  (count: usize, align: usize, type_id: uint32) -> usize
```

- typed intrinsic 原子完成分配、对象登记和 shadow 初始化；失败不产生可观察对象。
- 现有 raw heap ID 保持私有保留状态，标准库 v1 只使用 typed 路径。
- 私有 registry revision 递增；语言/契约版本是否递增由 M0 按源可见性规则冻结。

## 5. Runtime metadata 区

- 每个 profile 保留独立 runtime metadata 区，用于对象表、free-list、checked shadow 和分配器元数据。
- metadata 区不属于语言五区，不得被 TC 源码寻址或通过 raw asm 引用。
- metadata 区容量、对齐、初始化、耗尽和重置进入统一 RAM manifest。
- VM 可用宿主分配实现 metadata 区，但逻辑容量、耗尽行为和确定性计数与 AOT 一致。
- metadata 区不得隐式借用语言堆、普通帧或设备区。

## 6. 对象描述符与代际句柄

每个堆对象记录：

```text
object_id, generation, type_id, region=HEAP,
start, size, element_count, lifetime=HOST,
writable=1, state=LIVE|FREE, shadow_id
```

- `object_id` 在一次运行内稳定单调分配，不在静默回绕后复用。
- `generation` 与 `object_id` 共同构成逻辑句柄；地址复用不等于身份复用。
- ID/generation 耗尽时返回冻结的 trap 或实现级失败。
- 字段子对象按现有结构体布局派生，不建立第二套字段事实源。
- 对象表使用稳定哈希查找；哈希碰撞采用确定性探测，不依赖遍历顺序。
- 0.0.60a/60b 可用静态区间索引替代线性查找，但必须保持相同 containment、one-past、type match、start 最大和 size 最小 tie-break。

## 7. 分配器

首版采用地址有序边界标签 free-list：

1. 语言堆区初始化为一个 free block；metadata 区独立记账。
2. 分配按地址顺序 first-fit，满足对齐后拆分；尾块不足以形成新块时整体分配。
3. 释放校验 magic、地址、generation 和 LIVE 状态，然后与相邻 free block 确定性合并。
4. 分配序列、拆分、合并、OOM 和 double-free 结果在同一 profile 内确定。
5. 分配地址是环境定义值，不进入跨运行、跨优化或跨 profile 的字节比较。

选择正确性优先的 first-fit，而不是无界 size-class 缓存；性能优化在 0.0.60b 或后续版本用真实 workload 证明后引入。

## 8. 指针状态与 checked shadow

- 分配后所有字节零初始化并标记 defined。
- `store`/`memmove` 更新 defined shadow；`load` 在 checked build 检查 defined。
- free 将所有字节标记为 freed/undefined，并使对象状态变为 FREE。
- checked build 对悬垂、越界、one-past 和类型不匹配访问触发 `TC_RE_ADDR_UNAVAILABLE`。
- release build 保持标准 UB 规则；不得把 checked 检测变成所有构建的隐式语言诊断。
- 代际句柄用于运行时身份和释放校验；公共指针仍是标准 `ptr<T>`，不引入 fat pointer ABI。

## 9. VM/AOT 实现边界

- VM 在 `TcVm` 中增加 metadata 区宿主映射、动态对象表和堆 shadow。
- AOT 在目标 runtime 中增加相同对象语义、metadata 区、堆元数据和边界检查。
- `load/store/memmove/ptradd/ptrsub/ptrdiff` 移除“堆区一律拒绝”的旧路径，改为对象表查询。
- 设备区、代码区和堆区的访问策略保持分离；堆区不能借用设备策略。
- VM/AOT 共享分配器状态机和错误分类，不共享宿主指针或目标地址。

## 10. 标准库打包

- `std.mem` 随工具链发布，使用保留模块身份和私有 include root。
- `std.mem` 通过 G17a 的 source root/package 模型解析；用户 source/include 根不得覆盖 `std.*`。
- 标准库 API 版本、支持类型表、SLI manifest、类型描述符 side table 和二进制内容哈希绑定。
- 用户 include 根、同名模块和路径替换不得启用 SLI。
- 版本不匹配、缺失模块或损坏内容在编译前失败关闭。

## 11. 验收设计

- 每个支持类型覆盖分配、释放、零初始化、n=0、大小溢出、OOM 和 double-free。
- 覆盖堆对象边界、字段子对象、one-past、悬垂、类型不匹配和 checked/release 差异。
- 覆盖 side table 稳定性、metadata 区预算、ID/generation 耗尽和具体 API 生成器身份。
- 使用独立分配器 Oracle 对拍分配序列、块拆分、合并和 OOM；不使用 VM/AOT 一致代替 Oracle。
- 四 profile、W32/W64、ABI、差分、确定性和对抗全覆盖。
- 对抗包括元数据破坏、伪对象、跨对象访问、释放后重用、hash 碰撞、对象表预算耗尽和生成器伪造。
