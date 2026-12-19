# TC AOT 目标边界详细设计 0.0.58

## 0. 文档定位

- 文档状态：重建版草案；G22 M0 冻结范围、能力矩阵、manifest schema、验收命令和回滚点后进入实现。
- 共同契约以 [TC 0.0.51–0.0.60 阶段共同契约](TC阶段共同契约-0.0.51-0.0.60.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.60](../plans/TC开发目标规划-0.0.51-0.0.60.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 定位

本版是 0.0.56–0.0.57 增量平台 ABI 的收敛、审计和统一冻结，不是第一次定义目标边界。

四 profile 的既有 ABI、section、复位入口和链接规则继续有效；新增内容只能追加或明确版本化。G20 前建立基线 manifest，G20/G21 持续追加，G22 冻结最终快照。

## 2. 目标边界 manifest

每个 profile 冻结一份私有 manifest，至少包括：

- 工具链、运行时归档和 linker script 身份；
- 复位入口、BSS 清零顺序、区基址和栈布局；
- 帧、参数、临时区、Region、中断栈和任务栈 ABI；
- 上下文切换 saved mask、FP 状态和私有 handler ABI；
- runtime metadata 区容量、对齐和重置规则；
- 允许的运行时符号、section、可见性和 GC 根；
- raw asm 与编译器符号的隔离规则；
- asm/obj/elf/flat 的格式、对齐和失败关闭边界。

manifest 是私有实现契约，不构成 TC 源码可调用的公共 ABI。

## 3. 持续生成与独立验证

- manifest 由源码、链接脚本、运行时资源和目标描述符持续生成。
- 生成器输出确定性文本和哈希，绑定 profile、工具链和 registry revision。
- 独立 ELF/归档解码器验证符号、section、入口、栈、ABI 和 manifest 一致。
- 生成器报告不能作为自身唯一 oracle。

## 4. 符号与 section

- 私有运行时符号使用保留命名空间，不安装、不导出、不允许源码直接引用。
- section 名称、对齐、属性和 GC 根集合确定；新增 section 必须进入规模和依赖审计。
- 符号解析区分编译器生成、raw asm、汇编器和运行时来源。
- 未定义、重复、版本不匹配和跨 profile 误用均在发布产物前失败关闭。
- debug ELF 可保留私有符号供 GDB 使用，但不得改变正式运行时可见性。

## 5. 链接与驱动

- 目标 flags、归档成员、对象身份和输出保护继续由 AOT driver 统一管理。
- 链接器失败、缺失运行时、损坏归档和不兼容 linker script 不得发布部分产物。
- ELF/flat 继续禁用 ICF，保持确定符号和 section 顺序。
- raw asm 不得引用私有运行时符号；私有测试接口不得进入正式 profile。

## 6. 能力矩阵

- 四 profile 均验证 asm/obj/elf/flat、复位入口、BSS、section GC 和失败路径。
- 中断/任务 ABI 只在声明支持的 profile 验证；未支持 profile 显式拒绝。
- 32/64、软浮点、对齐和地址空间差异独立验证，不跨 profile 比较绝对地址。

## 7. 验收设计

- 对每 profile 的 symbol/section/entry/stack/ABI/metadata manifest 做独立解码和哈希验证。
- 覆盖缺失、重复、错版本、跨 profile、raw asm 隔离和 section GC 负向用例。
- RTOS 上下文切换下验证 saved mask、FP、栈和私有 ABI。
- 确定性、产物审计、对抗和发布审计全部通过后关闭 G22。
