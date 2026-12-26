# TC 帧内 Region 详细设计 0.0.55

## 0. 文档定位

- 文档状态：重建版草案；G18 M0 冻结范围、能力矩阵、schema、验收命令和回滚点后进入实现。
- 共同契约以 [TC 0.0.51–0.0.61 阶段共同契约](TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 范围与公共边界

本版增加帧内有界 bump Region、固定深度 mark/release 和标准库内部临时缓冲区。raw Region handle、mark 和指针运算不进入公共源码 API；它们只由受信任 SLI 模板使用。

公共标准库包装函数必须满足：

- 不返回逃逸区域指针；
- 不暴露区域内部地址计算；
- 在返回前释放本函数创建的全部 mark；
- 需要调用方缓冲时显式使用 `ptr<uint8> + usize`，不隐式借用区域；
- 不通过 `fnptr`、结构体字段或静态存储间接泄露区域指针。

## 2. 帧布局与资源预算

每个可能直接使用 Region SLI 的 TC unit 具有可选帧区域：

```text
frame = ordinary objects | arguments | temporaries | optional stack region
region metadata = fixed mark stack | generation shadow | state
```

- Region 容量在编译期确定，并计入 `frame_total`。
- 最大 mark 深度在编译期确定；超出即 trap。
- mark 栈和 generation shadow 作为独立预算项审计，不隐式借用普通帧或 metadata 区。
- AOT 继续验证 `frame_total*(D+1) <= stack_size`。
- VM 使用宿主支持的帧存储，但目标地址偏移、容量和预算规则与 AOT 一致。
- 未使用 Region 的程序保持原帧布局和栈行为不变。

## 3. 容量确定

- 每个 Region SLI 模板声明固定 `region_bytes` 和最大 mark 深度。
- IRGen 对直接调用 Region SLI 的 unit 取最大需求作为该 unit 的 Region 容量。
- 被调函数使用自己的帧区域；调用者不继承被调函数容量。
- SLI 模板必须在返回前平衡所有 mark；顺序调用共享同一帧区域。
- 首版不提供运行时任意容量、动态扩容或全局区域。

## 4. 运行时状态机

```text
Closed -> Open -> Allocating -> Open -> Closed
                      | mark/release
                      v
                   Exhausted / Invalid -> trap
```

区域状态包括 base、capacity、bump offset、generation 和固定深度 mark 栈。

- `open` 初始化 generation 和空 mark 栈；同一帧只允许一个 active scope。
- `alloc(size, align)` 执行 checked 对齐和加法，在写入前检查剩余容量。
- `mark` 保存 bump offset 和 generation。
- `release(mark)` 只接受栈顶 mark；乱序、过期或跨帧 mark 触发 `TC_RE_TRAP`。
- `close` 使 generation 失效并清空 mark 栈。
- 函数返回自动 close；残留 mark 是运行时内部错误。

## 5. 生命期、逃逸与 checked 语义

- 区域指针只在对应 frame/scope 生命期内有效。
- copy、返回、存入字段和比较仍按标准指针规则定义；解引用、指针算术和 `memmove` 属于 unsafe。
- 公共 API 不返回区域指针；SLI 模板通过静态审计证明无逃逸和 mark 平衡。
- checked build 记录 generation 和地址 shadow，对 release 后、返回后和跨帧访问触发 `TC_RE_ADDR_UNAVAILABLE`。
- 当地址在 release 后被重新分配时，旧指针与新指针在地址层不可区分；checked 不承诺 provenance 检测，按新对象处理。
- release build 保持标准 UB 规则。
- 递归单元每个帧独立拥有 Region；深调用计入既有 `D` 和栈预算。

## 6. VM/AOT 实现

- VM 帧描述符增加 Region 元数据、固定 mark 栈和 generation shadow。
- AOT 后端在帧 prologue/epilogue 中初始化和失效 Region；私有 helper 执行 alloc/mark/release。
- Region 分配不调用堆 allocator，不新增目标 section，不改变静态区布局。
- trap span 指向发起操作的 TC 指令或 SLI 调用点，VM/AOT 保持一致。

## 7. 验收设计

- 空区域、单次分配、对齐、零初始化、容量边界和耗尽前失败关闭。
- 嵌套 mark、正常 release、乱序 release、过期 mark、跨帧 mark、重复 close 和固定深度溢出。
- SLI 模板逃逸、mark 不平衡、`fnptr`/字段/静态存储间接逃逸对抗。
- 明确区分“地址未重用时的 release 后访问”和“地址重用后的新对象访问”。
- 递归、`D` 边界、深调用、mark 栈/shadow 预算和四 profile、W32/W64、VM/AOT、checked/release。
- 独立状态机 Oracle 对拍 mark/release 序列；变异覆盖容量计算、generation、LIFO 和预算记账。
