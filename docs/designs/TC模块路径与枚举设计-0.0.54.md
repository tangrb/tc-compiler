# TC 模块路径与枚举详细设计 0.0.54

## 0. 文档定位

- 文档状态：草案；与语言标准 0.0.54、G17a/G17b PhaseSpec 一起冻结后进入实现。
- 语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。
- 动态内存与标准库基础以 [TC 动态内存与宿主对象详细设计 0.0.54](TC动态内存与宿主对象详细设计-0.0.54.md) 为准。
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
- 不在 G17a/G17b 中实现 SLI、分配器或 `std.mem` 产品行为；这些属于 G17c。

## 3. G17a：Package 模型与点号导入

### 3.1 设计目标

G17a 采用 Java 式 source root/package 组织，但不复制 Java 的类型导入、类路径或包级可见性：

- 源码在 source root 下的相对路径决定规范包名；
- `import a.b` 只从 source roots 解析，不再相对导入文件目录查找；
- 包名、模块实例和文件身份分离但保持确定关系；
- 保留旧单组件 import 的兼容语义；
- 不引入 `package` 关键字、import 别名、通配符、重导出或包级可见性。

### 3.2 Source root 与 `tc.project`

0.0.54 的工程模型增量定义：

```text
tc-project = 2
source = src
source = generated
include = vendor
```

- `source` 可重复、有序，路径相对工程根；缺省为 `src`。
- `source` 与 `include` 合计仍受 32 个根上限约束；字段解析后、canonical 化前计数。
- manifest `source` 按工程根解析；CLI `--source=<dir>` 按调用者 cwd 解析并排在 manifest source 之后。CLI root 绑定后，模块解析只使用已绑定 fd/canonical 路径，不再依赖 cwd。
- 存在的 source root 必须最终为目录；不存在根是合法空候选根，全部无匹配才报告 `TC_CE_IMPORT_NOT_FOUND`。
- source root 的 canonical 化、symlink、权限、`ENAMETOOLONG` 和宿主错误映射复用现有 include root 规则。
- `tc-project = 1` 继续可读；点号 import 使用缺省 `src` source root，单组件 import 保持旧规则。
- 无 manifest 时，若未提供 CLI `--source`，root 模块父目录作为隐式 source root；若提供 CLI source roots，则只使用这些根。
- `tc --test` 使用工程 source roots，并把当前测试目录作为最后一个隐式 source root，以支持测试私有包。

### 3.3 规范包身份

- source root `src` 下的 `a/b.tc` 具有规范包路径 `a.b`。
- 包路径组件必须是 `IDENT`，最终文件名去 `.tc` 后也必须是 `IDENT`。
- 包路径上限为 256 个组件；超限属实现资源错误。
- 包身份由“选中的 source root + 根内相对路径”确定，不由 import 的临时拼写确定。
- 模块实例身份由完成 root 绑定后的 canonical 父目录身份与最终目录项身份共同确定。
- 同一模块实例只能在本轮编译中拥有一个规范包路径；若同一模块实例身份经不同包路径可达，按工程/用法错误退出 2，不产生语言诊断。
- 同一包路径在多个 source roots 出现时，按 source root 顺序首个匹配胜出；后续根不参与该包路径解析。
- source root 的 symlink 在 root 绑定阶段 canonical 化后可归并；硬链接的不同目录项仍是不同模块实例。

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
2. 否则按 manifest source roots、CLI source roots、隐式测试 root 的顺序绑定根目录 fd；
3. 对每个根，除最终组件外逐级 `openat` 中间目录，使用 `O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC`；
4. 对最终 `<ident>.tc` 执行现有 nofollow、非阻塞、普通文件和身份复核；
5. 首个存在且可解析的候选胜出，并记录其规范包路径；
6. 已观察但缺失、身份变化、目录替换或非法候选失败关闭，不改选后续根；
7. 若同一模块实例身份已以不同规范包路径登记，按用法错误退出 2。

单组件 `import m` 保持旧规则：

```text
导入文件所在目录 → include roots（按序）→ 首个匹配
```

旧单组件 import 与点号 import 可绑定同一模块实例；二者共享静态存储，但模块的规范包身份仍只由 source root 路径决定。

### 3.6 命名空间

- `import a.b` 绑定完整前缀 `a.b`。
- `import a.b` 与 `import a.c` 共享首组件 `a`，合法。
+ `import a.b` 与 `import a.b.c` 可共存；成员访问按最长已绑定导入前缀解析，模块路径可同时作为包前缀。
- 首组件 `a` 不得与本地模块成员或局部值名冲突 → `TC_CE_IMPORT_NAME_CONFLICT`。
- 模块前缀本身不是值；`a` 或 `a.b` 不能单独作为值操作数。
- 访问形式为 `a.b.f`、`a.b.K`、`a.b.S`、`a.b.E.V`。
- 传递依赖不会自动可见；客户端必须显式导入所需模块。

### 3.7 标准库保留根

- `std` 是保留顶层包命名空间。
- 私有标准库 source root 只对 `std.*` 生效，用户 source root、include root 和当前目录不得覆盖。
- 标准库模块身份、内容哈希和 API 版本由 SLI manifest 绑定。
- `std` 本身不要求存在 `std.tc`；它首先是一个包前缀。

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
source_roots[]        有序 source root fd/canonical/display 绑定
package_paths[]       模块实例 ID → 规范包路径
import_targets[]      每个 import 的模块实例 ID
namespace edges       前缀 → 子前缀/模块实例
```

SEM 使用确定性的前缀树或有序索引解析最长导入前缀；不得依赖哈希遍历顺序。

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

- 旧 `tc-project = 1` 与单组件 import 继续有效。
- 旧程序不书写点号 import，因此 source root 规则不改变其接受集。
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
name, module, visibility, underlying TcType*, variants[], value→variant index
```

+ 枚举表示就是底层整数位模式；所有底层位模式有效，枚举器只是具名常量。
- 枚举是名义类型，与底层整数不同型。
- 枚举名进入模块成员命名空间。
- 枚举器不进入模块成员命名空间，只通过 `E.V` 访问。
- 枚举器是编译期常量，可跨模块 CT。
- `public enum` 公开类型和全部枚举器；`private enum` 全部私有。

### 4.3 校验

- 底层类型只允许 8/16/32/64 位固定宽度有符号/无符号整数。
- 至少一个枚举器。
- 枚举器名唯一。
- 枚举值唯一。
- 首个默认值为 0，后续默认值为前值加 1。
- 显式值使用整数 `const_expr`。整数字面量按枚举底层类型检查类别与符号性，SEM 不检查数值范围；非字面量表达式的结果类型必须严格等于底层类型，否则报告 `TC_CE_TYPE_MISMATCH`。
- 显式值按枚举器源序在 CT 求值，可使用标准允许的 `const` 引用；枚举器之间只能引用此前已求值的枚举器，自引用或前向引用报告 `TC_CE_UNDEFINED_NAME`。
- CT 求值过程中的溢出、除零或 `cast` 失败按标准 §3.10 报告相应 `TC_CE_CONST_*`；求值成功后的越界、重复值或自动递增溢出在 CT 报告 `TC_CE_ENUM_VALUE_RANGE`。

### 4.4  lowering

为保持后端和冻结 IR 稳定，采用“SEM 名义类型、IR 整数表示”：

1. SYN 保留枚举名和枚举器路径；
2. SEM 建立名义枚举类型并完成可见性、常量和类型检查；
3. CT 以底层整数值求值枚举器；
4. IRGen 将枚举变量、字段、参数、返回值和常量降低为底层整数；
5. VM 与三个后端无需新增枚举 opcode 或运行时类型；
6. 私有枚举描述符 side table 保留名称、底层类型和枚举器，供调试、标准库和证据使用。

### 4.5 操作规则

允许：

- `copy`；
- `eq`/`ne`/`lt`/`le`/`gt`/`ge`；
- `switch`；
- `sizeof`；
- `ptr<E>`、`addr E`、`load/store E`、`memmove E`；
- 函数参数、返回值、结构体字段；
- `cast` 枚举 → 底层整数。

禁止：

- 整数 → 枚举；
- 算术和位运算；
- `trunc`/`bitcast`；
- 核心 `read`/`write`/`writeln`；
- 隐式转换。

### 4.6 ABI 与调试

- 枚举 ABI 完全复用底层整数分类和宽度。
- `fnptr` 签名中的枚举按底层整数传递。
- 结构体中的枚举字段按底层整数布局。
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

独立 Oracle：

- 路径解析状态机；
- 目录 fd 身份模型；
- 导入 DAG 与 `module_order` 模型；
- 命名空间前缀树。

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

## 8. 验收与回滚

- G17a 通过后生成 `gate-v0.0.54-g17a`。
- G17b 通过后生成 `gate-v0.0.54-g17b`。
- G17c 依赖 G17a，完成动态内存与 `std.mem` 后生成 `gate-v0.0.54-g17c`。
- 每个 gate 独立 evidence bundle、独立回滚；不得移动旧 tag。
- 最终候选的 Release Evidence 绑定三个 gate，并继续以 `v0.0.56` 发布。
