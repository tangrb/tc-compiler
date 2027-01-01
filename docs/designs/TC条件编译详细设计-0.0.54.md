# TC 条件编译详细设计 0.0.54

## 0. 文档定位

- 文档状态：已冻结；G17c 范围、条件环境、选择算法、诊断和验收契约已冻结。M2 产品实现、测试矩阵与证据边界已补齐；本文定义义务，不构成 gate 通过证据。
- 语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) §2.8 为准；本文不得新增、放宽或改写标准语义。
- 模块路径与发现契约以 [TC 模块路径与枚举详细设计 0.0.54](TC模块路径与枚举设计-0.0.54.md) 为准。
- 动态内存与 `std.mem` 以 [TC 动态内存与宿主对象详细设计 0.0.54](TC动态内存与宿主对象详细设计-0.0.54.md) 为准。
- 机器可读范围见 [TC PhaseSpec 0.0.54](../plans/TC-PhaseSpec-0.0.54.json)。
- 本文规定设计义务，不构成实现证据。
- 当前产品测试、独立 Oracle 与正式变异已建立本地 E2–E3 证据；签名 Gate Evidence 与 annotated tag 尚未生成。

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

- `tc.project` v2 使用可重复的 `condition = "NAME"` 行加入 `X`；PhaseSpec 中的 `conditions` 是去重后的集合视图，不是 JSON 字段。`tc-project = 1` 出现该键时按用法错误退出 2；
- `tc-vm` 与 `tc-aot` 使用可重复的 `--condition=NAME`；`tc --test` 使用 `tc --test --condition=NAME`。选项沿用现有 `--key=value` 形式，不接受分离式参数或空值；
- 名称必须满足 `IDENT` 的词法形状：ASCII only、不得为 `_`、长度不得超过 16384 字节，且不得以 `TC_` 开头；关键字与条件上下文关键字在源码中的含义仍按标准 §2.3/§2.8 处理，manifest/CLI 不额外创建语言诊断；
- manifest 与 CLI 提供的名称取并集；重复名称幂等，输入顺序不影响结果。合并后最多 256 个名称，规范表示按 ASCII 字节序排序；
- `tc --test` 将同一 `X` 传给 import 预扫描和每个测试 worker；测试侧车不得单独改变同一编译的环境；
- 非法名称、保留前缀、数量超限或冲突输入属工程/用法错误，退出码为 2，不产生语言诊断。

条件环境在 root 绑定阶段一次性计算，并作为不可变前端输入传遍模块图。模块不得声明、修改或覆盖 `X`。

### 2.3 身份与确定性

条件环境是编译身份的一部分。证据、缓存和确定性报告必须记录：

- 内建真值名称集合 `B`；
- 调用方名称集合 `X` 的规范排序副本；
- 当前 profile、字长、执行模式和 checked 状态。

相同源文件、根集合、档案/模式与 `X` 必须产生相同 Token 流、模块图和首诊。

### 2.4 调用入口与条件环境绑定

条件环境必须从本次调用实际选择的档案、执行模式和 checked 配置计算，不得从可执行文件名或宿主构建类型推断。

| 调用入口 | 模式位 | 字长/架构/平台位 | checked 位 | 选择范围 |
|---|---|---|---|---|
| `tc-vm --syntax-only` | `TC_STATIC` | `TC_W32`/`TC_W64` 按档案；架构与平台位均为假 | 按本次 `--checked` | 仅根模块 |
| `tc-vm --sem-only`/`--static-only` | `TC_STATIC` | 同上 | 按本次 `--checked` | 根模块及选中 import 闭包 |
| `tc-vm` 普通执行、trace、GDB | `TC_VM` | `TC_W32`/`TC_W64` 按档案；架构与平台位均为假 | 按本次 `--checked` | 根模块及选中 import 闭包 |
| `tc-aot --syntax-only`/`--sem-only`/`--static-only` | `TC_STATIC` | `TC_W32`/`TC_W64` 按所选档案；架构与平台位均为假 | 按本次 `--checked` | 根模块及选中 import 闭包（`--syntax-only` 仅根模块） |
| `tc-aot` 普通发射与 `--emit=asm|obj|elf|flat` | `TC_AOT` | 按所选 AOT profile 设置 W、架构与平台位 | 按本次 `--checked` | 根模块及选中 import 闭包 |
| `tc --test` 预扫描与 worker | `TC_VM` | W 按工程 profile；架构与平台位均为假 | 按 worker 实际 `profile.checked_build` | 每个测试各自选中 import 闭包 |

`TC_STATIC`/`TC_VM`/`TC_AOT` 与 `TC_CHECKED`/`TC_UNCHECKED` 必须各自恰有一个为真。AOT driver 的失败路径预扫描必须复用正常 AOT 调用的模式位；不得因为预扫描本身只读源码而改设 `TC_STATIC`。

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
4. 对每个 directive 头解析 `cond_expr` 语法；只有当前分支有效且需要选择时解析名称并求值。对已进入求值的表达式，先完成整棵表达式的裸名称解析，再按真值表求值；`and`/`or` 不得因短路隐藏未知名称诊断；
5. 选中分支的普通内容交给现有 LEX；未选中分支只保留 directive/raw asm 边界扫描；
6. 完成本模块 LEX/SYN 后，按选中 `import` 列表继续模块发现。

扫描必须保留原字节偏移、物理行列和 Token span。不得通过拼接新字符串再二次 Lex 来实现选择。

整个 directive 条件未求值时，只保留语法诊断，不解析其中任何裸名称。因此 `false and MISSING` 与 `true or MISSING` 在表达式被求值时报告 `TC_CE_COND_UNKNOWN_NAME`；已被前一分支跳过的 `#else-if MISSING` 或未选中外层分支中的 `#if MISSING` 不报告该码。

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

### 3.5 实现落点与产物契约

| 区域 | 计划落点 | 必须消费/产出的契约 |
|---|---|---|
| 条件输入 | `src/project/manifest.*`、`src/driver/cli.*`、`src/driver/test_runner.c` | 解析并校验 `condition`/`--condition=NAME`，形成不可变 `X` |
| 条件选择 | 建议新增 `src/frontend/conditional.*` | 输入原始字节与完整 `E`，输出选中 Token mask、选中 import 序列、条件诊断和规范 Token 流摘要 |
| LEX/SYN | `src/frontend/lex.*`、`parse.*` | 保留原始 span；未选中分支不进入普通 Token/SYN |
| 模块发现 | `src/frontend/module.*` | 只消费选中 import；同一模块实例按同一 `E` 选择一次 |
| AOT 预扫描 | `src/driver/aot_driver.c` | 与正常 AOT 前端共用选择入口和模式位 |
| 工程测试 | `src/driver/test_runner.c` | 预扫描与 worker 共用 `X`、`TC_VM` 模式和选中 import 序列 |
| 归约工具 | `tests/tools/tc_reduce.py` | 转发原调用的条件环境与模式，不重新推断 |
| 诊断与调试 | `src/diagnostic/*`、`src/ir/linemap.*`、`src/backend/common/source_files.*` | 原始文件身份、物理行列、诊断 JSON、DWARF 与 source-file 表一致 |

规范 Token 流摘要只由 Token 种类、Token 拼写和原始 span 决定；模块身份单独记录，不混入内容摘要。摘要不得包含绝对路径、地址、时间或哈希遍历序。该摘要供确定性测试和后续 G17d 的 `selected_source_sha256` 复用。

## 4. 模块发现与调用入口

- 模块加载器只消费选中 Token 流中的 `import`。
- `module_order`、IMPORT 错误缓冲、规范包身份和目录 fd 锚定规则不变。
- AOT driver 的输入预扫描、`tc --test` 的测试发现、诊断 JSON 的源位置和 `tc-reduce` 的模块遍历必须调用同一条件选择入口。
- 任何预扫描与前端选择不一致均属实现错误，失败关闭，不得回退到未选择源码。
- 条件组不引入名字作用域；活动分支中的声明/语句按原有作用域规则处理。

### 4.1 预扫描一致性

- AOT driver、`tc --test` 与 `tc-reduce` 必须调用同一条件选择入口，不得各自实现 directive 子集；
- 预扫描与前端必须使用相同的已绑定源字节、根集合、profile、模式、checked 状态和 `X`；
- 选择结果至少包含 `E` 的规范身份、每个模块的选中 Token 流摘要和选中 import 序列；消费者只比较或消费该结果，不重新选择；
- 任一消费者发现选择结果不一致时按实现错误退出 71，不得回退到未选择源码或忽略条件 directive；
- 条件选择先于 import 预扫描；未选中 import 不参与文件身份联合检查、模块发现循环检测或缺失目标诊断。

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

| 计划入口 | 计划产物 | 实际消费者 | 最低覆盖 |
|---|---|---|---|
| `frontend.conditional` | `tests/unit/conditional_test.c` | CTest 直接链接私有 `tc_core` | directive 词法、`cond_expr`、嵌套、Token mask、raw asm、注释、诊断和原始 span |
| `project.conditional` | `tests/project/conditional_test.py` | CTest 调用 `tc`/`tc-vm`/`tc-aot` | manifest/CLI 条件输入、`tc --test`、AOT 预扫描、用法错误和退出码 |
| `conformance.conditional` | `tests/conformance/tools/conditional_cases.py` | 现有 conformance harness | 模块项/语句选择、条件导入、层序、W32/W64、四 profile、linemap/DWARF |
| `adversarial.conditional` | `tests/adversarial/conditional_adversary.py` | CTest 对抗入口 | directive 伪装、未选中分支泄漏、宿主环境漂移、预扫描漂移、深度和首诊攻击 |

上述产物均已创建并由所列消费者实际执行；仅生成 manifest、报告或计数不算覆盖。

### 8.2 测试矩阵

| 测试族 | 必须覆盖的场景 | 主要入口 |
|---|---|---|
| `G17C-ENV` | W32/W64、`TC_STATIC`/`TC_VM`/`TC_AOT`、四 AOT profile、checked/unchecked、`X` 的 manifest/CLI 并集、重复幂等、顺序无关、256/257 数量边界 | `frontend.conditional`、`project.conditional` |
| `G17C-EXPR` | `not`/`and`/`or` 优先级、括号、`true`/`false`、`defined`、未知名称、已求值表达式内 `false and MISSING`/`true or MISSING`、表达式 64/65 层 | `frontend.conditional` |
| `G17C-DIR` | 行首位置、LF/CRLF/CR、行尾注释、空分支、缺 `then`、多余 Token、重复 `#else`、`#else` 后 `#else-if`、无开启 `#else`/`#end`、EOF 缺 `#end`、directive 行尾反斜线 | `frontend.conditional` |
| `G17C-INACTIVE` | 未选中分支仍检查 directive 配对与 `cond_expr` 语法；不解析名称、不求值、不 Token 化、不产生 SYN/SEM 诊断；全文件 UTF-8/BOM/NUL 与普通 Token 区域字符集检查不抑制 | `frontend.conditional`、`adversarial.conditional` |
| `G17C-ASM` | 活动分支 raw body opaque；未选中分支仅识别词法合法 asm 头以跳过 body；malformed header 不进入 raw 模式；body 内 `#end` 不关闭条件组 | `frontend.conditional`、`adversarial.conditional` |
| `G17C-IMPORT` | 仅选中 import 进入发现；未选中缺失、循环、重复和名称冲突被抑制；同一模块实例只选择一次；AOT/`tc --test` 预扫描与前端一致 | `project.conditional`、`conformance.conditional` |
| `G17C-SPAN` | 诊断 JSON、linemap、DWARF、AOT `.loc`/source-file 表保留原文件身份和物理行列；未选中分支不产生可执行位置 | `conformance.conditional` |
| `G17C-DET` | 相同 `E` 的 Token 流、模块序、IR 和产物确定；宿主环境变量、时间、随机数、cwd 和优化级别不进入 `E`；预扫描漂移失败关闭 | `project.conditional`、`adversarial.conditional` |
| `G17C-COMPAT` | 不含条件 directive 的既有程序保持接受集、首诊、IR 与运行行为不变 | 完整 CTest 与全套对抗 |

### 8.3 Oracle 与正式变异

独立 Oracle 必须覆盖 `G17-OR-13`–`G17-OR-16`：条件集合与内建真值、`cond_expr` 真值表、directive 状态机、选择后 import/模块图、原始行列映射、诊断位置与首诊顺序。Oracle 不得调用产品选择器，也不得以产品输出填充期望。

正式变异至少覆盖 `G17-MUT-19`–`G17-MUT-24`：注释/raw asm 中的 directive 伪装、未选中分支被 Token 化、宿主环境泄漏、条件导入预扫描漂移、未求值名称解析错误、64/65 深度边界。每个变异必须使对应测试失败；仅编译成功或仅检查报告字段不算杀死。

### 8.4 M2 实现前准入

M2 编码开始前必须满足：

1. G17a 已通过且 release catalog 保持 passed；
2. 标准 §2.8、本设计、PhaseSpec v3 与 95 码诊断表一致；
3. `condition` manifest 语法、`--condition=NAME`、模式位绑定和资源上限已明确；
4. 四个产品测试、Oracle 和正式变异都有计划产物、实际消费者与失败信号；
5. 实现 diff 中同步更新 `src/CONTRACTS.md` 的条件输入预算、选择结果身份和预扫描失败映射。

当前 1–5 项均已满足；产品测试、独立 Oracle 与正式变异已建立本地证据，但未生成签名 Gate Evidence 或 annotated tag，不得宣告 G17c 通过。

### 8.5 Gate 出口与证据等级

G17c 出口必须依次建立：

1. E1：真实源码、fixture、descriptor 和严格 loader；
2. E2：可执行 harness 与 `G17-MUT-19`–`G17-MUT-24` 负向变异；
3. E3：四个产品 CTest、W32/W64、`TC_STATIC`/`TC_VM`、四 AOT profile、checked/unchecked 与确定性产品测试；
4. E4：完整 CTest、全套对抗、ASan/UBSan、closeout、release audit、`docs.cleanup`、签名 Gate Evidence 和 annotated tag `gate-v0.0.54-g17c`。

任一等级缺失时不得把较低等级结果升级为 Gate 结论。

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
