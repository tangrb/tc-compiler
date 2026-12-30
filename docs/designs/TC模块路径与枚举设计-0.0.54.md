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

## 3. G17a：点号模块路径

### 3.1 语法与文件映射

```tc
import a.b
import std.mem
```

- 导入路径是一个或多个 `IDENT`，以 `.` 分隔。
- `a.b` 映射为 `a/b.tc`；`std.mem` 映射为私有标准库根下的 `std/mem.tc`。
- 最终文件名必须是合法标识符；中间组件必须是真实目录。
- 路径组件上限为 256；超限按实现资源错误处理。
- 空组件、`.`、`..`、非标识符组件和尾随点均为 `TC_CE_SYNTAX`。

### 3.2 解析顺序

对每个搜索根依次执行：

1. 绑定根目录 fd；
2. 除最终组件外，逐级 `openat` 中间目录，使用 `O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC`；
3. 对最终 `<ident>.tc` 执行现有 nofollow、非阻塞、普通文件和身份复核；
4. 首个存在且可解析的候选胜出；
5. 已观察但缺失、身份变化、目录替换或非法候选失败关闭，不改选后续根。

搜索顺序保持：

```text
导入文件所在目录 → include roots（按序）→ 首个匹配
```

`std.*` 是例外：只搜索工具链私有只读标准库根，用户路径不得覆盖。

### 3.3 模块身份

- 模块实例身份仍由“父目录实际路径 + 最终实际目录项名”确定。
- 点号导入路径不是模块身份；同一文件可被不同导入路径绑定，但仍只有一个模块实例和一份静态存储。
- symlink 别名按现有规则归并；硬链接不同目录项名保持不同实例。
- 模块的显示路径继续使用 canonical/display 分离规则，不直接输出 canonical 路径。

### 3.4 命名空间

- `import a.b` 绑定完整前缀 `a.b`。
- `import a.b` 与 `import a.c` 共享首组件 `a`，合法。
- 首组件 `a` 不得与本地模块成员或局部值名冲突 → `TC_CE_IMPORT_NAME_CONFLICT`。
- 模块前缀本身不是值；`a` 或 `a.b` 不能单独作为值操作数。
- 访问形式为 `a.b.f`、`a.b.K`、`a.b.S`、`a.b.E.V`。
- 传递依赖不会自动可见；客户端必须显式导入所需模块。

### 3.5 标准库保留根

- `std` 是保留顶层命名空间。
- 私有标准库根在用户 include root 之前绑定，但只对 `std.*` 生效。
- 标准库模块身份、内容哈希和 API 版本由 SLI manifest 绑定。
- 用户不能通过当前目录、include root、symlink 或同名模块伪造 `std.*`。
- `std` 本身不要求存在 `std.tc`；它首先是一个命名空间前缀。

### 3.6 前端数据模型

`TcParseImport` 保留：

```text
components[]  导入路径组件
ncomponents   组件数量
span          完整路径跨度
final_span    最终组件跨度，用于 IMPORT 诊断
```

模块图保留：

```text
import_targets[]  每个 import 的模块实例 ID
namespace edges   前缀 → 子前缀/模块实例
```

SEM 使用确定性的前缀树或有序索引解析最长导入前缀；不得依赖哈希遍历顺序。

### 3.7 消费者同步

以下消费者必须理解点号 import：

- `frontend/module.c`：模块发现与 IMPORT；
- `frontend/sem.c`：名称、类型、可见性和冲突；
- `frontend/irgen.c`：函数、静态对象、类型和枚举器 lowering；
- `driver/aot_driver.c`：失败路径 import 预扫描；
- `driver/test_runner.c`：测试入口身份联合检查；
- 诊断 JSON、行表、显示路径和 AOT source-file 表。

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
- 显式值必须是底层整数类型的 `const_expr` 且在范围内。
- 自动递增溢出按 `TC_CE_ENUM_VALUE_RANGE` 处理。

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
| 模块图 | `src/frontend/module.h`、`module.c` | 多组件 fd 解析、前缀命名空间、std 保留根 |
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
