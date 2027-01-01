# TC 模块路径与枚举详细设计 0.0.54

## 0. 文档定位

- 文档状态：已冻结；与语言标准 0.0.54、G17a/G17b PhaseSpec 同步维护。G17a/M1a 与 G17b/M1b 产品行为已实现，annotated gate tag `gate-v0.0.54-g17b-r2` 已创建。
- 语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。
- 本文只规定工程输入绑定、前端数据流、lowering、诊断落地与验收设计；不得新增、放宽或改写标准的语义、诊断、静态接受集或可观察行为。标准与本文冲突时以标准为准。
- 动态内存与标准库基础以 [TC 动态内存与宿主对象详细设计 0.0.54](TC动态内存与宿主对象详细设计-0.0.54.md) 为准。
- 条件编译以 [TC 条件编译详细设计 0.0.54](TC条件编译详细设计-0.0.54.md) 为准。
- 发布身份以 [TC 发布目录与证据模型 0.0.54](TC发布目录与证据模型-0.0.54.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 范围

0.0.54 在既有语言基础上增加两项独立能力：

1. **G17a：点号模块路径**。支持 `import a.b`、`import std.mem` 及 `a.b.f`/`a.b.S`/`a.b.K` 访问。
2. **G17b：最小核心枚举**。支持具名整数枚举、限定枚举器、名义类型检查和底层整数 lowering。

两项能力均不改变：

- 52 个源码 opcode；
- 53 个内部 IR opcode；
- 冻结 `TcBlock` 布局；
- 既有 ABI 分类规则；
- 五区对象模型；
- 零 pass 基线；
- 私有 `tc_core` 边界。

## 2. 非目标

- 不支持 import 别名、选择性导入、通配符、重导出或通配命名空间。
- 不支持枚举关联数据、方法、运算符重载、泛型枚举或隐式整数转换。
- 不开放整数 → 枚举转换、枚举算术、枚举位运算、枚举核心 I/O。
- 不引入公共 C ABI、公共运行时符号或源码级 C FFI。
- 不在 G17a/G17b 中实现 SLI、分配器或 `std.mem` 产品行为；这些属于 G17d。
- 不把 manifest、CLI 或测试 runner 的具体输入封装变成语言语义；它们只负责产生标准 §4.1 要求的有序、已绑定 source/include root 序列。

## 3. G17a：Package 模型与点号导入

### 3.1 设计目标

G17a 采用 source root/package 组织，但不引入类型导入、类路径或包级可见性：

- 源码在 source root 下的相对路径决定规范包名；
- `import a.b` 只从 source roots 解析，不再相对导入文件目录查找；
- 包名、模块实例和文件身份分离但保持确定关系；
- 保留单组件 import 的搜索规则；
- 不引入 `package` 关键字、import 别名、通配符、重导出或包级可见性。

### 3.2 工具链输入绑定层与 `tc.project`

本节规定工具链如何构造标准 §4.1 的已绑定根序列，不是语言语法。manifest、CLI 与测试 runner 的封装可以演进，但进入编译器后只能看到有序、已完成身份固定的 source/include root 序列。

```text
tc-project = 2
source = src
source = generated
include = vendor
```

- `source` 可重复、有序，路径相对工程根；缺省为 `src`。
- `source` 与 `include` 合计仍受 32 个根上限约束；字段解析后、canonical 化前计数。工具链私有标准库 source root 若参与本轮解析，作为一个逻辑 source root 计数，不因 `std` 与 `std.*` 的多次使用重复增加。
- v1 manifest 未书写点号 import 时，不为兼容性补入隐式 source root；一旦使用点号 import，才加入缺省 `src` 并计入共享预算。`tc --test` 的隐式测试 source root 计入共享预算；重复的缺省根按两个逻辑根计数，不做静默去重。
- manifest `source` 按工程根解析；CLI `--source=<dir>` 按调用者 cwd 解析并排在 manifest source 之后。所有相对根路径只在 root 绑定阶段解析；绑定后模块解析只使用已绑定 fd/canonical 路径，不再依赖 cwd。
- 存在的 source root 必须最终为目录；不存在根是合法空候选根，全部无匹配才报告 `TC_CE_IMPORT_NOT_FOUND`。
- source root 的 canonical 化、symlink、权限、`ENAMETOOLONG` 和宿主错误映射复用现有 include root 规则。
- `tc-project = 1` 继续可读；点号 import 使用缺省 `src` source root，单组件 import 使用标准 §4.5 的搜索规则。
- 无 manifest 时，若未提供 CLI `--source`，root 模块父目录作为隐式 source root；若提供 CLI source roots，则只使用这些根。
- `tc --test` 使用工程 source roots，并把当前测试目录作为最后一个隐式 source root，以支持测试私有包。

### 3.3 规范包身份

- 非根模块在某个 source root 下的相对路径产生该 root 的候选规范包路径，例如 `src/a/b.tc` 在 `<source-root>` 为 `src` 时产生候选 `a.b`。
- 根内相对路径的所有组件和去掉 `.tc` 后的最终文件名都必须是合法标识符；否则该 root 不产生候选包路径。根模块不参与包路径分配，文件名可以不是合法标识符。
- 模块实例身份由完成 root 绑定后的 canonical 父目录身份与最终目录项身份共同确定；包路径不是模块实例身份。source root 的 symlink 在 root 绑定阶段 canonical 化；硬链接的不同目录项仍是不同模块实例。
- 同一模块实例在一轮编译中至多拥有一个规范包路径：多个 root 产生相同候选路径时视为同一路径；产生不同候选路径，或同一实例以不同包路径可达，属工程/用法错误，不产生语言诊断。
- 没有任何候选包路径的模块不能作为点号 import 目标，但可以按单组件 import 的搜索规则到达。
- 同一包路径在多个 source roots 出现时，按 source root 顺序首个匹配胜出；后续根不参与该包路径解析。
- 包路径上限为 256 个组件；超限属实现资源错误，不产生语言诊断。

### 3.4 语法与文件映射

```tc
import m
import a.b
import std.mem
```

- 点号导入路径映射为 `<source-root>/a/b.tc`。
- `std.mem` 映射为工具链私有 source root 下的 `std/mem.tc`。
- 空组件、`.`、`..`、非标识符组件和尾随点均为 `TC_CE_SYNTAX`。

### 3.5 解析算法

点号 import 按以下算法解析：

1. 若首组件为 `std`，只绑定工具链私有标准库 source root；
2. 否则消费调用方已绑定的有序 source root 序列；该序列由 §3.2 的工具链输入绑定层构造；
3. 对每个根，除最终组件外逐级 `openat` 中间目录，使用 `O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC`；
4. 对最终 `<ident>.tc` 执行现有 nofollow、非阻塞、普通文件和身份复核；
5. 首个存在且可解析的候选胜出，并记录该 root 产生的候选规范包路径；
6. 已观察但缺失、身份变化、目录替换或非法候选失败关闭，不改选后续根；
7. 若同一模块实例身份已以不同规范包路径登记，或同一实例以不同包路径可达，按工程/用法错误失败关闭，不产生语言诊断。

单组件 `import m` 使用标准 §4.5 的搜索规则：

```text
导入文件所在目录 → include roots（按序）→ 首个匹配
```

单组件 import 与点号 import 可绑定同一模块实例；二者共享静态存储，但模块的规范包路径仍只由 source root 候选路径决定。

### 3.6 命名空间

- `import a.b` 绑定完整前缀 `a.b`。
- `import a.b` 与 `import a.c` 共享首组件 `a`，合法。
- `import a.b` 与 `import a.b.c` 可共存；成员访问按最长已绑定导入前缀解析，模块路径可同时作为包前缀。
- 首组件 `a` 不得与本地模块成员或局部值名冲突 → `TC_CE_IMPORT_NAME_CONFLICT`。
- 模块前缀本身不是值；`a` 或 `a.b` 不能单独作为值操作数。
- 访问形式为 `a.b.f`、`a.b.K`、`a.b.S`、`a.b.E.V`。
- 传递依赖不会自动可见；客户端必须显式导入所需模块。

点号路径按标准 §5.6 解析：

1. `Self.` 只解析本模块成员；首成员为函数或类型时在值位置报告 `TC_CE_TYPE_MISMATCH`，不继续解释为枚举器；
2. 否则取匹配已绑定 import 路径的最长前缀；命中后在导入模块内解析剩余成员和字段；
3. 无导入前缀时，首标识符先解析本地 `var`/`const`/参数，其余组件按结构体字段路径解析；
4. 无本地值时，首标识符为本模块枚举名且恰余一个枚举器名，才解析为枚举器；
5. 其余情况按裸标识符规则报告 `TC_CE_FUNCTION_SCOPE_ACCESS`、`TC_CE_TYPE_MISMATCH` 或 `TC_CE_UNDEFINED_NAME`。

因此 `E.V` 在本地存在名为 `E` 的结构体值时是字段访问；只有本地无该值且 `E` 为枚举类型时才解释为枚举器。`m.E.V`/`a.b.E.V` 先绑定最长导入前缀，再解析枚举器。

### 3.7 标准库保留根

- `std` 是保留顶层包命名空间。
- 私有标准库 source root 只对 `std.*` 生效，用户 source root、include root 和当前目录不得覆盖。
- 标准库模块身份、内容哈希和 API 版本由 SLI manifest 绑定。
- `std` 作为包前缀时不要求存在 `std.tc`；显式 `import std` 则必须解析私有根下的 `std.tc`，缺失时报告 `TC_CE_IMPORT_NOT_FOUND`。
- 单组件 `import std` 同样只搜索私有标准库根；私有根不存在 `std.tc` 时报告 `TC_CE_IMPORT_NOT_FOUND`，不回退用户根。私有根本身缺失、不可读或版本不符按工具链能力/实现错误失败关闭。
- 私有标准库根由工具链清单或可执行文件位置确定，不得依赖调用者 cwd；具体定位记录在目标/工具链 manifest 中。
- `std` 的保留不改变普通标识符的词法资格；本地值或成员可以命名为 `std`，但同模块存在 `std` 或 `std.*` 导入时，导入首组件仍按 `TC_CE_IMPORT_NAME_CONFLICT` 规则检查。

### 3.8 前端数据模型

`TcParseImport` 保留：

```text
components[]  导入路径组件
ncomponents   组件数量
span          完整路径跨度
final_span    最终组件跨度，用于 IMPORT 诊断
```

模块图新增：

```text
source_roots[]          有序 source root fd/canonical/display 绑定
package_path_candidates[] 模块实例 ID → 候选规范包路径集合
package_paths[]         模块实例 ID → 唯一规范包路径或“无”
import_targets[]        每个 import 的模块实例 ID
namespace_edges         前缀 → 子前缀/模块实例
```

SEM 使用确定性的前缀树或有序索引解析最长导入前缀，并按标准 §5.6 处理本地值、枚举器和字段路径遮蔽；不得依赖哈希遍历顺序。包路径候选集在 IMPORT 完成后固定，SEM/CT 只读取唯一路径或“无”。

### 3.9 工程与消费者同步

以下消费者必须使用同一 source root 和包身份模型：

- `project/manifest.*`：`tc-project = 2`、`source` 字段和根预算；
- `driver/cli.*`：`--source` 参数与 include 根顺序；
- `frontend/module.c`：source root 解析、规范包路径和 IMPORT；
- `frontend/sem.c`：名称、类型、可见性和冲突；
- `frontend/irgen.c`：函数、静态对象、类型和枚举器 lowering；
- `driver/aot_driver.c`：失败路径 import 预扫描；
- `driver/test_runner.c`：测试 source root 和身份联合检查；
- 诊断 JSON、行表、显示路径和 AOT source-file 表。

### 3.10 兼容性

- `tc-project = 1` 与单组件 import 继续有效。
- 未使用点号 import 的程序保持原有接受集；source root 规则只改变点号 import 的解析输入。
- 点号 import、source root 和规范包身份仅在语言 0.0.54/契约 3 中生效。
- 不增加源码 opcode、内部 IR opcode、公共 ABI 或运行时符号。

## 4. G17b：最小核心枚举

### 4.1 语法

```tc
public enum Color : uint8 then
    Red = 0
    Green = 1
    Blue = 2
end
```

程序模块可在类型区声明不带可见性的枚举。库模块必须带 `public` 或 `private`。

### 4.2 类型事实

SEM 维护私有枚举事实：

```text
name, module, visibility, underlying TcType*, variants[], named_value→variant index
```

- 枚举是名义类型，与底层整数不同型。
- 枚举表示就是底层整数位模式；所有底层位模式有效，枚举器只是具名常量。
- 枚举名进入模块成员命名空间。
- 枚举器不进入模块成员命名空间，只通过 `E.V` 访问。
- 枚举器是编译期常量，可跨模块 CT。
- `public enum` 公开类型和全部枚举器；`private enum` 全部私有。
- 所有底层整数位模式都是有效枚举值；`named_value→variant index` 只索引具名枚举器，不限制可表示值集合。

### 4.3 校验

- 底层类型只允许 8/16/32/64 位固定宽度有符号/无符号整数。
- 至少一个枚举器。
- 枚举器名唯一。
- 枚举值唯一。
- 首个默认值为 0，后续默认值为前值加 1。
- 显式值使用整数 `const_expr`。整数字面量按枚举底层类型检查类别与符号性，SEM 不检查数值范围。
- 非字面量表达式的结果类型必须严格等于底层类型，否则报告 `TC_CE_TYPE_MISMATCH`；同一枚举中此前已求值枚举器的限定路径是例外，在该上下文中按其底层整数值处理。
- 显式值按枚举器源序在 CT 求值，只能使用导入模块的 `public const` 引用；本模块 `const`/`static var` 位于后续值层，尚未源序可见，`Self.K` 报告 `TC_CE_UNDEFINED_NAME`。
- 枚举器之间只能引用同一枚举中此前已求值的枚举器，自引用或前向引用报告 `TC_CE_UNDEFINED_NAME`；跨模块引用沿导入 DAG 单向求值。
- CT 求值过程中的溢出、除零或 `cast` 失败按标准 §3.10 报告相应 `TC_CE_CONST_*`；求值成功后的越界、重复值或自动递增溢出在 CT 报告 `TC_CE_ENUM_VALUE_RANGE`。

### 4.4  lowering

为保持后端和冻结 IR 稳定，采用“SEM 名义类型、IR 整数表示”：

1. SYN 保留枚举名和枚举器路径；
2. SEM 建立名义枚举类型并完成可见性、常量和类型检查；
3. CT 以底层整数值求值枚举器；
4. IRGen 将枚举变量、字段、参数、返回值和常量降低为底层整数；
5. VM 与三个后端无需新增枚举 opcode 或运行时类型；
6. 私有枚举描述符 side table 保留名称、底层类型和枚举器，供调试、标准库和证据使用；它不是第二套类型事实源，不得改变 SEM 名义类型、可见性、诊断或 CT 结果。

### 4.5 操作规则

允许：

- `copy`；
- `eq`/`ne`/`lt`/`le`/`gt`/`ge`；
- `switch`；
- `sizeof`；
- `ptr<E>`、`addr E`、`load/store E`、`memmove E`；
- 函数参数、返回值、结构体字段；
- `cast` 枚举 → 底层整数。
- 枚举 `switch` 按底层整数值复用整数 `switch` 映射：`0 ≤ v < d` 进入 `Lv`，其它值进入默认标签；不按枚举器序号映射。
- `addr`、`load`/`store`、`memmove` 按标准 §10.2 属于 unsafe 操作；`ptr<E>` 宽度仍为 `usize`。

禁止：

- 整数 → 枚举；
- 算术和位运算；
- `trunc`/`bitcast`；
- 核心 `read`/`write`/`writeln`；
- 隐式转换。
- 枚举器作为赋值或 `read` 目标（`TC_CE_CONST_ASSIGNMENT`）；枚举器取址（`TC_CE_ADDR_OF_CONST`）。

### 4.6 ABI 与调试

- 枚举 ABI 完全复用底层整数分类和宽度。
- `fnptr` 签名中的枚举按底层整数传递。
- 结构体中的枚举字段按底层整数布局。
- 枚举底层类型是固定宽度整数，因此枚举本身不随 W 改变宽度；`ptr<E>`/`fnptr` 的宽度仍随 W 为 32 或 64 位。
- 调试信息可以显示枚举名和枚举器，但不得改变运行时布局。
- 不允许通过调试 side table 重新引入第二套类型事实源。

## 5. 诊断

G17a 不新增诊断码，复用：

- `TC_CE_SYNTAX`；
- `TC_CE_IMPORT_NOT_FOUND`；
- `TC_CE_IMPORT_NOT_LIB`；
- `TC_CE_DUPLICATE_IMPORT`；
- `TC_CE_CIRCULAR_IMPORT`；
- `TC_CE_IMPORT_NAME_CONFLICT`；
- `TC_CE_PRIVATE_ACCESS`/`TC_CE_PRIVATE_TYPE`。

G17b 新增：

- `TC_CE_EMPTY_ENUM`；
- `TC_CE_DUPLICATE_ENUMERATOR`；
- `TC_CE_ENUM_UNDERLYING_TYPE`；
- `TC_CE_ENUM_VALUE_RANGE`。

未知枚举器复用 `TC_CE_UNDEFINED_NAME`，非法操作复用 `TC_CE_TYPE_MISMATCH`，显式值形态错误复用 `TC_CE_CONST_FORM`。

诊断阶段、同位置优先级、主位置与关联位置只引用标准 §13.2/§13.3/§13.5.1，不在本文重复定义。

## 6. 实现模块

| 区域 | 主要文件 | 改动 |
| --- | --- | --- |
| LEX | `src/frontend/lex.h`、`lex.c` | 新增 `enum` 关键字 Token；`.` 复用 |
| SYN | `src/frontend/parse.h`、`parse.c` | 点号 import、枚举声明、枚举器路径 |
| 模块图 | `src/frontend/module.h`、`module.c` | source root 绑定、规范包路径、多组件 fd 解析、前缀命名空间、std 保留根 |
| SEM | `src/frontend/sem.c`、`sem_internal.h` | 导入前缀解析、枚举事实、名义类型、可见性和诊断 |
| CT | `src/frontend/ct.c` | 枚举器常量和跨模块 CT |
| IRGen | `src/frontend/irgen.c` | 枚举 lowering、点号成员解析 |
| IR/类型 | `src/ir/type.*`、`src/ir/structs.h` | 私有枚举描述符；冻结 IR 形状不变 |
| 驱动 | `src/driver/aot_driver.c`、`test_runner.c` | import 预扫描和身份检查 |
| 诊断 | `src/diagnostic/*`、`tests/traceability/codes.json` | 4 个新诊断码和生成表 |
| 标准库 | 私有 stdlib 根与 SLI 工具 | `std.mem` 可解析；SLI 身份不可伪造 |

## 7. 测试与独立 Oracle

### 7.1 G17a

- 单层、两层、多层导入；
- 共享前缀和前缀冲突；
- include root 顺序与首匹配；
- `std.*` 保留根；
- symlink、硬链接、目录替换和 dangling candidate；
- 循环、重复、缺失、非库目标；
- private 类型/函数/常量；
- AOT 预扫描、`tc --test`、诊断 JSON 和显示路径；
- W32/W64 与四 AOT profile。
- 根模块非 `IDENT` 文件名、无候选包路径模块、同一实例多 root 候选路径冲突与相同候选路径归并；
- `import std` 的显式 `std.tc` 缺失、`std.*` 前缀无 `std.tc`、本地 `std` 标识符与导入冲突；
- 32 根共享预算包含私有标准库根、已观察候选失败关闭、绑定后不再依赖 cwd；
- `E.V` 本地结构体字段遮蔽、`m.E.V` 导入枚举器、最长导入前缀与模块前缀非值。

独立 Oracle：

- 路径解析状态机；
- 目录 fd 身份模型；
- 导入 DAG 与 `module_order` 模型；
- 命名空间前缀树。
- 包路径候选集与模块实例身份模型；
- 标准 §5.6 点号路径遮蔽模型。

### 7.2 G17b

- 全部底层整数类型；
- 默认值、显式值、负值和边界值；
- 空枚举、重复枚举器、重复值、越界和非法底层类型；
- public/private、导入枚举、私有类型泄露；
- const/static/CT；
- 参数、返回、结构体字段、指针、load/store/memmove；
- 比较、cast、switch；
- W32/W64、VM/AOT、ABI、确定性；
- 枚举 lowering 漂移和诊断顺序。
- 同一枚举此前枚举器直接引用、导入 `public const`、本模块后续层 `const` 拒绝；
- 全部底层位模式经 unsafe `load`/`store`/`memmove` 保持有效；
- 裸枚举器名未定义、枚举器赋值/取址诊断、`switch` 默认映射与负值/大值；
- 名义枚举与底层整数在 W32/W64 下的类型身份、ABI 与诊断一致性。

独立 Oracle：

- 枚举值计算模型；
- 名义类型与可见性模型；
- ABI 分类模型；
- 枚举 → 整数 IR 降低模型。

### 7.3 对抗变异

至少覆盖：

- 点号 import 被错误映射为平铺文件名；
- source root 顺序错误或点号 import 回退到导入文件目录；
- 同一文件身份经不同包路径可达却漏报；
- 中间目录 symlink 逃逸；
- `std.*` 被用户路径覆盖；
- 共享前缀被误报重复；
- 前缀冲突漏报；
- 枚举被错误降低为底层类型而跳过 SEM 检查；
- 枚举值重复/越界漏报；
- 私有枚举器泄露；
- CT 枚举值漂移；
- 诊断码遗漏或首诊顺序变化。
- 无候选包路径模块被错误用于点号 import；
- `std` 包前缀被误要求必须存在 `std.tc`，或显式 `import std` 被错误回退用户根；
- 本地 `E.V` 字段路径被误解析为枚举器；
- 枚举显式值错误接受本模块后续层 `const`；
- 枚举 lowering 后把全部位模式误判为非法。

## 8. 验收与回滚

- G17a 通过后生成 `gate-v0.0.54-g17a`。
- G17b 通过后生成 `gate-v0.0.54-g17b`。
- G17c 依赖 G17a，完成条件编译后生成 `gate-v0.0.54-g17c`。
- G17d 依赖 G17a/G17c，完成动态内存与 `std.mem` 后生成 `gate-v0.0.54-g17d`。
- 每个 gate 独立 evidence bundle、独立回滚；不得移动旧 tag。
- 0.0.54 只生成 Gate Evidence；Phase Evidence 仅在 schema/verifier 冻结后可选生成。R2 最终候选的 Release Evidence 绑定列车全部 passed gate 与 `not_applicable` gate 的 N/A record，并继续以 `v0.0.56` 发布。
- 标准 §14.4 第 10、11 项是本设计的强制验收基线；Gate/Phase/Release Evidence 的目录与 tag 规则以 [TC 发布目录与证据模型 0.0.54](TC发布目录与证据模型-0.0.54.md) 和 release catalog 为准。
