# TC 条件编译详细设计 0.0.54

## 0. 文档定位

- 文档状态：已冻结；G17c 范围、条件环境、选择算法、诊断和验收契约已冻结，产品实现尚未开始。
- 语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) §2.8 为准；本文不得新增、放宽或改写标准语义。
- 模块路径与发现契约以 [TC 模块路径与枚举详细设计 0.0.54](TC模块路径与枚举设计-0.0.54.md) 为准。
- 动态内存与 `std.mem` 以 [TC 动态内存与宿主对象详细设计 0.0.54](TC动态内存与宿主对象详细设计-0.0.54.md) 为准。
- 机器可读范围见 [TC PhaseSpec 0.0.54](../plans/TC-PhaseSpec-0.0.54.json)。
- 本文规定设计义务，不构成实现证据。

## 1. 范围与设计决策

G17c 在 LEX/SYN 闭包内实现源码条件选择，为 G17d 的 `std.mem` 与后续标准库提供按 profile 组织源码的能力。首版采用以下边界：

1. 条件环境是封闭的布尔名称集合，只由内建档案事实与显式调用方名称组成；
2. `cond_expr` 是独立布尔文法，不复用 `const_expr`，不引入源码常量求值循环；
3. 选择作用于 Token 流，不改写源文件，不产生文本预处理产物；
4. 条件选择先于模块发现，条件导入只看见选中分支；
5. 未选中分支仍检查 directive 结构和条件表达式语法，但不进行名称解析、求值或普通 Token/SEM 检查；
6. raw asm body 对条件 directive 保持 opaque；
7. 所有调用入口共享同一条件环境和选择结果；
8. 不引入宏、`#include`、文本替换、源码泛型或宿主环境条件。

## 2. 条件环境

### 2.1 内建名称

内建名称与真值条件完全由标准 §2.8.2 定义。实现必须从已绑定的 profile、字长、执行模式和 checked 配置计算 `B`，不得从宿主系统属性猜测。

### 2.2 调用方名称 `X`

`X` 是编译请求中的无序标识符集合：

- `tc.project` v2 增加可选 `conditions` 数组；数组元素必须是合法 `IDENT`，不得以 `TC_` 开头；
- `tc`、`tc-vm`、`tc-aot` 增加可重复 `--condition NAME`；名称规则与 manifest 相同；
- manifest 与 CLI 提供的名称取并集；重复名称幂等，顺序不影响结果；
- `tc --test` 将当前工程条件环境传给每个测试 worker；测试侧车不得单独改变同一编译的环境；
- 非法名称、保留前缀或冲突输入属工程/用法错误，退出码为 2，不产生语言诊断。

条件环境在 root 绑定阶段一次性计算，并作为不可变前端输入传遍模块图。模块不得声明、修改或覆盖 `X`。

### 2.3 身份与确定性

条件环境是编译身份的一部分。证据、缓存和确定性报告必须记录：

- 内建真值名称集合 `B`；
- 调用方名称集合 `X` 的规范排序副本；
- 当前 profile、字长、执行模式和 checked 状态。

相同源文件、根集合、档案/模式与 `X` 必须产生相同 Token 流、模块图和首诊。

## 3. 前端选择算法

### 3.1 数据契约

建议新增私有前端模块 `frontend/conditional.h`/`conditional.c`，职责限于：

- 保存不可变条件环境；
- 扫描条件 directive 与 raw asm 边界；
- 解析 `cond_expr`；
- 为普通 LEX 提供选中/未选中区间或等价 Token mask；
- 产生四个条件诊断。

不得把条件选择塞进 SEM、CT、VM 或后端，也不得生成新的冻结 IR 形状。

### 3.2 扫描顺序

每个模块按以下顺序处理：

1. 读取并解码源字节，执行标准 §2.1 的全文件 UTF-8、BOM、NUL 与字符集检查；
2. 识别 `#program`/`#lib` 模式行；模式必须为首个非空、非注释物理行；
3. 逐逻辑行扫描条件 directive，维护条件组栈、当前分支状态和 raw asm 状态；
4. 对每个 directive 头解析 `cond_expr` 语法；只有当前分支有效且需要选择时解析名称并求值；
5. 选中分支的普通内容交给现有 LEX；未选中分支只保留 directive/raw asm 边界扫描；
6. 完成本模块 LEX/SYN 后，按选中 `import` 列表继续模块发现。

扫描必须保留原字节偏移、物理行列和 Token span。不得通过拼接新字符串再二次 Lex 来实现选择。

### 3.3 directive 状态机

条件组栈每层保存：

- 开启 `#if` 位置；
- 是否已选中分支；
- 是否已出现 `#else`；
- 当前是否处于活动分支。

`#else-if` 只在本层尚未选中分支时求值；`#else` 只在本层尚未选中分支时生效；重复 `#else`、`#else` 后 `#else-if`、无开启的 `#else`/`#end`、EOF 缺 `#end` 均报告 `TC_CE_COND_DIRECTIVE`。

嵌套未选中分支仍推进状态机以验证配对，但不求值其条件。

### 3.4 raw asm

- 活动分支使用现有 asm 词法识别 header 与 body；body 行不进入条件 scanner。
- 未选中分支只识别词法合法的 asm header 以跳过 body，不报告 asm 语义错误。
- 未选中分支中的 malformed asm header 不切换到 raw 模式；其后续行按未选中普通内容处理，但 directive 配对仍必须闭合。
- raw body 中独立 `#end` 行不得关闭 TC 条件组。

## 4. 模块发现与调用入口

- 模块加载器只消费选中 Token 流中的 `import`。
- `module_order`、IMPORT 错误缓冲、规范包身份和目录 fd 锚定规则不变。
- AOT driver 的输入预扫描、`tc --test` 的测试发现、诊断 JSON 的源位置和 `tc-reduce` 的模块遍历必须调用同一条件选择入口。
- 任何预扫描与前端选择不一致均属实现错误，失败关闭，不得回退到未选择源码。
- 条件组不引入名字作用域；活动分支中的声明/语句按原有作用域规则处理。

## 5. 调试信息与确定性

- 原始源文件身份不变；条件分支不生成合成文件。
- linemap、DWARF、AOT `.loc`、source-file 表和诊断 JSON 使用原始物理行列。
- 未选中分支不产生可执行位置；选中分支的地址范围必须映射回原文件。
- 确定性测试比较相同 `E` 下的选中 Token 序列、IR、模块顺序和产物；不同 `E` 只比较标准允许的 profile 差异，不比较绝对地址。

## 6. SLI 与标准库源码哈希

G17d 的 SLI manifest 必须同时记录：

- `source_sha256`：工具链发布的原始 `std.mem` 源文件字节哈希；
- `selected_source_sha256`：当前 profile 与条件环境选择后的规范 Token 流哈希。

身份校验先验证原始文件属于私有只读标准库根，再验证当前 profile 的选择结果与 manifest 一致。用户源码即使文本相同或同名，也不得启用 SLI。

## 7. 诊断

| 码 | 阶段 | 主位置 | 触发 |
|---|---|---|---|
| `TC_CE_COND_DIRECTIVE` | SYN | directive Token；缺失 `#end` 时定位开启 `#if` | 位置、顺序、重复、缺失或行尾形态非法 |
| `TC_CE_COND_DEPTH` | SYN | 第 65 层 `#if` 或表达式嵌套 Token | 条件组或表达式超过 64 层 |
| `TC_CE_COND_EXPRESSION` | SYN | 首个非法条件 Token | 文法非法、禁止 Token、空条件或缺少 `then` |
| `TC_CE_COND_UNKNOWN_NAME` | SYN | 未知裸名称 | 已求值条件名称不属于 `E` |

同一构造内的首诊顺序按标准 §13.2 第 12 项；未求值条件不产生未知名称诊断。

## 8. 测试与验收

### 8.1 产品测试

- `frontend.conditional`：directive 词法、`cond_expr`、嵌套、raw asm、注释、诊断和 Token mask；
- `project.conditional`：manifest/CLI 条件输入、`tc --test`、AOT 预扫描和用法错误；
- `conformance.conditional`：模块项/语句选择、条件导入、层序、W32/W64、四 profile、linemap/DWARF；
- `adversarial.conditional`：注释/raw asm 伪装、未选中分支泄漏、宿主环境漂移、预扫描漂移、深度和首诊攻击。

### 8.2 Oracle

- 条件集合与内建真值模型；
- `cond_expr` 独立真值表；
- directive 配对/分支选择状态机；
- 选择后 import 序列与模块图；
- 原始行列到选中 Token 的映射；
- 诊断位置与首诊顺序。

### 8.3 正式变异

至少覆盖 `G17-MUT-19`–`G17-MUT-24`：directive 伪装、未选中分支 Token 化、宿主环境泄漏、条件导入预扫描漂移、未求值名称解析错误、64/65 深度边界。

### 8.4 Gate 出口

G17c 必须完成四个产品 CTest、独立 Oracle、正式变异、W32/W64、`TC_STATIC`/`TC_VM` 与四 AOT profile 各自模式内的确定性、完整 CTest、全套对抗、ASan/UBSan、closeout、release audit、`docs.cleanup`、签名 Gate Evidence 和 annotated tag `gate-v0.0.54-g17c`。

## 9. 非目标

- 宏与文本替换；
- `#define`、`#undef`、`#include`；
- 源码 `const`、任意 CT、调用或 `sizeof` 条件；
- 比较、算术、字符串或整数条件；
- per-module 条件环境；
- 条件性 `#program`/`#lib`；
- 条件性 raw asm 片段；
- 基于宿主环境、时间、随机数或未绑定路径的条件；
- 公共 C ABI、公共运行时符号或源码级 C FFI。
