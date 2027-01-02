# TC 0.0.54 开发测试计划

## 0. 文档定位

- 文档状态：M0 v2 已冻结，M0 v3 已增补条件编译并重新冻结；M1a/G17a、M1b/G17b 与 M2/G17c 已通过签名 evidence 并在 catalog 中记为 passed。原 G17c 动态内存与 `std.mem` 顺延为 G17d。
- 源码模块化已完成：SEM、IRGen、工程测试 runner、AOT 驱动、三后端 emitter 与 GDBstub 按职责拆分，`toolchain.source_size` 已纳入默认 CTest。
- 前置条件：0.0.53 工具链与 G16c 已通过，rollback tag 为 `gate-v0.0.53-g16c-corrective-4`。
- 工具链版本目标：`0.0.54`；语言版本目标：`0.0.54`；契约版本目标：`3`。
- 验收门禁：G17a（Package 模型与模块路径）、G17b（枚举）、G17c（条件编译）、G17d（动态内存与 `std.mem`）；发布列车：R2，正式 Release 仍为 `v0.0.56`。
- 语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。
- 模块路径与枚举设计以 [TC 模块路径与枚举详细设计 0.0.54](../designs/TC模块路径与枚举设计-0.0.54.md) 为准。
- 条件编译设计以 [TC 条件编译详细设计 0.0.54](../designs/TC条件编译详细设计-0.0.54.md) 为准。
- 动态内存设计以 [TC 动态内存与宿主对象详细设计 0.0.54](../designs/TC动态内存与宿主对象详细设计-0.0.54.md) 为准。
- 机器可读契约见 [TC PhaseSpec 0.0.54](TC-PhaseSpec-0.0.54.json)。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。

## 1. 范围与产品结果

### 1.1 范围

- G17a：source root、规范包身份、`import a.b`、共享前缀、旧单组件 import 兼容、v1 manifest 条件默认 `src`、`std.*` 保留根和驱动预扫描。
- G17b：最小核心枚举、名义类型、限定枚举器、CT、诊断和底层整数 lowering。
- G17c：封闭条件环境、`cond_expr`、`#if`/`#else-if`/`#else`/`#end`、LEX/SYN 内 Token 选择、条件导入、调用入口条件输入、诊断与确定性。
- G17d：SLI manifest、per-profile 类型描述符 side table、metadata 区、内部槽位代际、checked shadow、typed allocator 和 `std.mem`；v1 标准库结构体固定为 `stdlib_node`。

### 1.2 产品结果

TC 程序可以按档案与显式条件选择源码，例如：

```tc
#program

#if TC_AARCH64 then
var p: ptr<int32> = call std.mem.alloc_i32, 4
#else
var p: ptr<int32> = nullptr
#end
```

并在 VM/AOT 上获得一致的零初始化、store/load、free、当前 LIVE 对象身份和 checked 行为；裸指针不承诺地址复用后的 provenance。条件编译不改变核心指令集、IR、ABI 或运行时语义，只改变进入后续阶段的 Token 流。

### 1.3 非目标

- import 别名、选择性导入、通配符导入、重导出和传递依赖自动可见；
- `package` 关键字、包级可见性和 Java 式类型导入；
- 枚举关联数据、方法、运算符重载、泛型枚举和隐式整数转换；
- 整数 → 枚举、枚举算术/位运算/`trunc`/`bitcast`/核心 I/O；
- 宏、`#define`、`#undef`、`#include`、文本替换、源码泛型、`void*`、`ptr<void>`；
- 基于源码 `const`、任意 CT、调用、`sizeof`、宿主环境、时间或路径的条件；
- per-module 条件环境、条件性模式声明、条件性 raw asm 片段；
- GC、引用计数、finalizer、自动回收和 `realloc`；
- 首版开放任意用户结构体分配；
- 公共 C ABI、公共运行时符号和源码级 C FFI。

## 2. Gate 结构

| Gate | 能力 | 依赖 | Tag |
| --- | --- | --- | --- |
| G17a | Package 模型、点号模块路径与命名空间 | G16c | `gate-v0.0.54-g17a-r2` |
| G17b | 最小核心枚举 | G16c | `gate-v0.0.54-g17b-r2` |
| G17c | 条件编译 | G17a | `gate-v0.0.54-g17c` |
| G17d | 动态内存与 `std.mem` | G17a、G17c | `gate-v0.0.54-g17d` |

G17a 与 G17b 可在 M0 后并行；G17c 必须等 G17a，因为条件导入必须与既有模块发现闭包共用选择结果。G17d 必须等 G17a 与 G17c：`std.mem` 必须先成为可解析模块，并且标准库源码需要条件编译基础。四个 gate 全部通过，0.0.54 阶段才能关闭。

## 3. 能力矩阵

| 能力 | VM W32 | VM W64 | 四 AOT profile | 说明 |
| --- | --- | --- | --- | --- |
| Package 模型与点号模块路径 | 必选 | 必选 | 必选 | source root、规范包身份、旧 import 兼容、`std.*` 和驱动预扫描 |
| 枚举 | 必选 | 必选 | 必选 | SEM 名义类型，IR 底层整数 |
| 条件编译 | 必选 | 必选 | 必选 | 封闭条件环境、Token 选择、条件导入、原始行列保持 |
| typed alloc/free | 必选 | 必选 | 必选 | 标量和标准库结构体 |
| 内部槽位代际 | 必选 | 必选 | 必选 | 槽位 generation 不静默回绕；不构成裸指针 provenance |
| metadata 区 | 必选 | 必选 | 必选 | 独立于语言堆 |
| checked shadow | 必选 | 必选 | 必选 | checked 只增加 UB 检测 |
| 用户结构体生成 | 不支持 | 不支持 | 不支持 | 后续独立冻结 |
| `realloc` | 不支持 | 不支持 | 不支持 | 首版非目标 |

## 4. 里程碑

### M0：重新冻结完整契约

- 冻结语言 0.0.54/契约 3；
- 冻结 source root/package 模型、点号模块路径、枚举、条件编译、95 诊断码和 EBNF；
- 冻结 G17a/G17b/G17c/G17d PhaseSpec、schema、验收命令和回滚计划；
- 更新 release catalog、版本断言、traceability 和文档地图；
- 保留旧 M0 提交与 G17a/G17b evidence 在 git 历史中，不创建或移动 gate tag；
- Gate Evidence 验证必须绑定 evidence 提交中的 PhaseSpec 字节，不得用后续工作树版本反向改写历史 evidence。

出口：`toolchain.g17_contract`、`toolchain.release_catalog`、`docs.cleanup` 通过；PhaseSpec 状态变为 `frozen` 并绑定新的 M0 提交。

### M1a：实现 G17a

#### 范围与交付

- `tc-project = 2`、`source` 字段和 CLI `--source`；
- SYN 保留点号 import 路径；
- 模块加载器从 source roots 逐级目录 fd 解析，并记录规范包路径；
- 同一文件多包路径失败关闭，同包路径多根首匹配；
- SEM/IRGen 支持共享前缀和完整命名空间；
- 旧单组件 import 保持 importer directory → include roots；
- `std.*` 私有只读 source root；
- AOT driver、`tc --test`、诊断 JSON 和显示路径同步；
- 生成 G17a evidence 和 `gate-v0.0.54-g17a-r2`。

当前状态：四项 G17a 产品 CTest、独立 Oracle 与七项正式变异通过；扩展对抗覆盖 source root 顺序/预算、硬链接/symlink 身份、静态存储共享、首匹配、v1 隐式 source root 延迟绑定、AOT 嵌套输入别名和 `tc --test` 每测试隔离。annotated gate tag `gate-v0.0.54-g17a-r2` 已创建；本地全量 CTest/closeout 已通过；签名 CI evidence 已通过，catalog 中 G17a 为 passed。

### M1b：实现 G17b

- SYN 解析枚举声明和枚举器；
- SEM 建立名义枚举事实、可见性和诊断；
- CT 求值枚举器；
- IRGen 降低为底层整数；
- 增加 4 个诊断码并更新生成表；
- 生成 G17b evidence 和 `gate-v0.0.54-g17b-r2`。

当前状态：枚举 SYN/SEM/CT/IR lowering、四个诊断和六项聚焦 CTest 已实现；W32/W64、四 AOT profile、ABI、确定性、独立 Oracle、`G17-MUT-14`–`G17-MUT-18` 正式变异、本地全量 CTest、closeout 与全套对抗验证通过。扩展对抗覆盖全部底层类型、符号/后缀/范围、const_expr、哈希碰撞、跨模块 CT 启动顺序、精确诊断位置、比较/switch/sizeof 与四 profile AOT ABI 边界。annotated gate tag `gate-v0.0.54-g17b-r2` 已创建；签名 CI evidence 已通过，catalog 中 G17b 为 passed。

### M2：实现 G17c 条件编译（依赖 M1a）

- 按标准 §2.8 实现封闭条件环境和 `cond_expr`；
- 在 LEX/SYN 闭包内实现 directive 扫描、嵌套、分支选择和 Token 屏蔽；
- 保留原始文件身份、物理行列、linemap、DWARF 与 AOT source-file 表；
- 仅让选中分支的 `import` 进入模块发现；AOT driver、`tc --test` 与前端共用选择结果；
- 增加 `tc.project` v2 的可重复 `condition = "NAME"` 与 CLI `--condition=NAME`；名称无序、重复幂等，`TC_` 前缀保留；
- 新增 `TC_CE_COND_DIRECTIVE`、`TC_CE_COND_EXPRESSION`、`TC_CE_COND_UNKNOWN_NAME`、`TC_CE_COND_DEPTH`；
- 完成条件环境、选择、模块图、诊断顺序与确定性 Oracle；
- 生成 G17c evidence 和 `gate-v0.0.54-g17c`。

#### M2 前置条件

| 前置项 | 当前状态 | 证据或后续消费者 |
|---|---|---|
| G17a 模块路径与 source root | 已满足 | release catalog 为 passed，tag `gate-v0.0.54-g17a-r2` |
| 标准 §2.8、95 码诊断与 PhaseSpec v3 | 已冻结 | 语言标准、PhaseSpec、schema 与 `toolchain.g17_contract` |
| 条件输入语法与资源边界 | 已明确 | 条件编译设计 §2.2：`condition`、`--condition=NAME`、256 名称与 16384 字节单名上限 |
| 调用入口模式位与预扫描一致性 | 已明确 | 条件编译设计 §2.4、§4.1 |
| 测试矩阵、Oracle 与正式变异 | 已明确 | 条件编译设计 §8；`G17-OR-13`–`G17-OR-16`、`G17-MUT-19`–`G17-MUT-24` |
| 产品测试与 Oracle 实现 | 已完成 | M2 四个计划 CTest 与独立 Oracle |
| Gate Evidence 与 annotated tag | 已生成 | 签名 G17c Gate Evidence 与 annotated tag `gate-v0.0.54-g17c` |

当前状态为 E4：条件编译产品行为、独立 Oracle、正式变异、全量 CTest、全套对抗、ASan/UBSan、closeout、release audit 与签名 Gate Evidence 均已通过，G17c 已关闭。

#### M2 实施顺序

1. 先绑定 `X`、profile、模式与 checked 状态，完成 manifest/CLI 用法错误和确定性身份测试；
2. 实现私有条件选择器、`cond_expr`、directive 状态机、Token mask 与四个诊断；
3. 接入 LEX/SYN、模块发现、AOT driver、`tc --test` 与 `tc-reduce`，验证预扫描一致；
4. 验证原始行列、linemap、DWARF、source-file 表和诊断 JSON；
5. 完成独立 Oracle、正式变异、四 profile/双字长/checked 矩阵与 Gate Evidence。

### M3：G17d 动态内存基础（依赖 M2）

- 实现保留 `std` 身份、私有只读 source root 和 SLI manifest 校验；
- 实现由冻结 `TcType`/`TcStructDef` 和当前 profile 生成 per-profile side table；
- 实现 metadata 区初始化、预算、耗尽和重置；
- 实现对象描述符、内部槽位代际、对象表和 checked shadow；
- 实现字段子对象派生；
- SLI 同时绑定原始源文件哈希与当前 profile 选择后源码哈希。

### M4：G17d 分配器与 intrinsics（依赖 M3）

- 实现地址有序边界标签 first-fit allocator；
- 实现对齐、拆分、合并；普通 allocator OOM 返回 `nullptr`，资源耗尽触发 `TC_RE_TRAP`；
- 追加 typed alloc intrinsic，保留 raw heap ID；
- VM/AOT 接入堆区对象查询，移除“堆区一律拒绝”旧路径；
- 保持设备区、代码区和堆区策略分离。

### M5：G17d 标准库与验证（依赖 M4）

- 发布 `std.mem` 具体 API 和独立 stdlib 版本；
- 完成分配器、指针、schema、枚举、模块路径、条件编译和诊断顺序 Oracle；
- 完成四 profile、W32/W64、差分、确定性和对抗；
- 生成 G17d evidence 和 `gate-v0.0.54-g17d`；
- Phase Evidence 仅在 schema/verifier 冻结后可选生成；
- 不生成正式 Release Evidence；R2 正式 Release Evidence 在 G19b 通过后绑定列车全部 passed gate 与 `not_applicable` gate 的 N/A record。

## 5. 测试体系

| 层级 | 覆盖 | 计划入口 |
| --- | --- | --- |
| Package 单元 | source root、规范包路径、目录 fd、身份、前缀树 | `frontend.module_path` |
| Package 项目 | `tc.project` v2、`--source`、`tc --test`、AOT 预扫描 | `project.module_path` |
| Package 一致性 | 正负向、首匹配、旧 import、循环/重复、std 根 | `conformance.module_path` |
| Package 对抗 | source root 顺序/预算、symlink/硬链接身份、静态存储共享、std 伪造、同文件多包、前缀冲突、v1 延迟绑定、AOT 嵌套别名与 tc --test 每测试隔离 | `adversarial.module_path` |
| 枚举前端 | SYN/SEM/CT/IR、诊断、可见性 | `frontend.enum`、`ct.enum`、`ir.enum` |
| 枚举运行时 | VM/AOT、ABI、W32/W64 | `vm.enum`、`conformance.enum` |
| 枚举对抗 | 全部底层类型、const_expr、哈希碰撞、CT 顺序、精确诊断、名义/可见性、switch/ABI 边界 | `adversarial.enum` |
| 条件编译前端 | directive、`cond_expr`、嵌套、Token 选择、raw asm/注释边界、诊断 | `frontend.conditional` |
| 条件编译项目 | `conditions`、`--condition`、AOT/`tc --test` 预扫描、确定性 | `project.conditional` |
| 条件编译一致性 | 分支、条件导入、层序、W32/W64、四 profile、linemap/DWARF | `conformance.conditional` |
| 条件编译对抗 | 指令伪装、未选中分支泄漏、宿主环境漂移、预扫描漂移、深度/名称/首诊 | `adversarial.conditional` |
| G17d 运行时 | allocator、对象、metadata、shadow | `runtime.heap`、`vm.heap` |
| G17d 标准库 | `std.mem` API、四 profile、差分 | `conformance.std_mem` |
| G17d 对抗 | 元数据、伪对象、ID 回绕、SLI 伪造、profile 源码哈希 | `adversarial.g17` |
| 契约 | PhaseSpec/schema/catalog/evidence | `toolchain.g17_contract`、`toolchain.release_catalog`、`toolchain.release_evidence` |

新入口在 M0 冻结后注册；未实现前不计入当前 CTest 计数。

### 5.1 M2/G17c 测试与验收矩阵

| 验收面 | 计划入口 | 必需证据 |
|---|---|---|
| 条件环境与输入 | `frontend.conditional`、`project.conditional` | 内建真值表、`X` 并集/去重/规范序、manifest v1/v2、CLI 用法错误、256/257 与单名长度边界 |
| Token 选择与诊断 | `frontend.conditional` | directive 状态机、`cond_expr` 优先级、未选中分支抑制、raw asm/注释边界、四码精确位置与首诊 |
| 条件导入与调用入口 | `project.conditional`、`conformance.conditional` | 选中 import 闭包、未选中缺失/循环/重复抑制、AOT/`tc --test` 预扫描一致、模块实例只选择一次 |
| 调试信息与确定性 | `conformance.conditional` | 原文件身份、物理行列、linemap/DWARF/source-file 表、相同 `E` 的 Token/IR/产物确定 |
| 独立 Oracle | 计划 `tests/tools/conditional_oracle.py` | `G17-OR-13`–`G17-OR-16` 独立推导，不调用产品选择器 |
| 正式对抗 | `adversarial.conditional` | `G17-MUT-19`–`G17-MUT-24` 全部杀死，另覆盖宿主环境、预扫描漂移和首诊攻击 |
| Gate 出口 | 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit | 签名 G17c Gate Evidence 与 annotated tag `gate-v0.0.54-g17c` |

计划产物已创建、注册并由实际消费者执行；各产物的消费者与失败信号见条件编译设计 §8.1。

## 6. 独立 Oracle 与对抗

- source root/package 解析状态机、规范包身份和目录 fd 模型；
- 导入 DAG、`module_order` 和命名空间前缀树；
- `std.*` 保留根与 SLI 身份模型；
- 枚举值、名义类型、可见性和 ABI 模型；
- 枚举 → 整数 IR 降低模型；
- 条件环境集合模型、`cond_expr` 真值表与 directive 配对状态机；
- 条件选择后的 Token/import 序列和原始行列映射；
- 分配器状态机；
- 指针 live/one-past/dangling 模型；
- SLI/side table/metadata/对象句柄 schema 解码器；
- VM/AOT 同 profile 确定性差分；
- 诊断首诊顺序和位置模型。

正式变异至少覆盖 PhaseSpec 的 24 项。G17c 必须覆盖：注释/raw asm 中的 directive 伪装、未选中分支被 Token 化、宿主环境进入条件、条件导入预扫描漂移、未求值条件名称解析错误、64/65 深度边界。G17d 必须覆盖：ID/slot generation 回绕、metadata 借用语言堆、SLI 伪造、checked shadow 遗漏、allocator 拆分/合并漂移、double-free、类型描述符漂移和 profile 选择后源码哈希漂移。

## 7. 验收标准

0.0.54 通过必须同时满足：

1. 语言 0.0.54、契约 3、95 诊断码和 EBNF 已冻结；
2. G17a/G17b/G17c/G17d 的 PhaseSpec、schema、验收命令和回滚点完整；
3. source root、规范包身份、点号 import、旧单组件 import、共享前缀、std 保留根和模块身份在 VM/AOT/项目工具中一致；
4. 枚举名义类型、可见性、CT、ABI 和 lowering 在 W32/W64 与四 AOT profile 一致；
5. 条件环境只由封闭内建事实与显式调用方名称组成，不读取宿主状态；相同输入重复编译的 Token 流和首诊完全一致；
6. directive 结构、`cond_expr`、64 层深度、未选中分支诊断抑制、raw asm/注释边界和原始行列保持符合标准 §2.8；
7. 条件导入只影响选中分支；模块发现、IMPORT、AOT driver、`tc --test` 和诊断 JSON 使用同一选择结果；
8. `std.mem` 仅使用具体函数，无源码泛型、`void*`、公共 C ABI 或公共运行时符号；
9. 分配零初始化；普通 allocator OOM 返回 `nullptr`，`n=0`、大小溢出、资源耗尽、double-free 和 ID/generation 耗尽按库契约触发 `TC_RE_TRAP`；
10. checked 覆盖悬垂、越界、one-past、类型不匹配和未初始化/已释放 shadow；
11. metadata 区独立记账，不借用语言堆、帧或设备区；SLI 同时绑定原始源码与 profile 选择后源码哈希；
12. 独立 Oracle、正式变异、完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过；
13. 四个 annotated gate tag 精确指向各自 evidence commit，并均为最终候选祖先；历史 G17a/G17b evidence 必须按各自提交中的 PhaseSpec 验证；
14. 0.0.54 只生成 Gate Evidence；R2 最终 Release Evidence 绑定列车全部 passed gate、`not_applicable` gate 的 N/A record、CI/ASan/G11、host matrix 和 artifact 哈希；
15. 无 SKIP；R2/`v0.0.56` 目录和发布流程保持一致。

## 8. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^toolchain\.g17_contract$'
ctest --test-dir .tmp/build --output-on-failure -R '^(frontend\.module_path|project\.module_path|conformance\.module_path|adversarial\.module_path)$'
ctest --test-dir .tmp/build --output-on-failure -R '^(frontend\.enum|ct\.enum|ir\.enum|vm\.enum|conformance\.enum|adversarial\.enum)$'
ctest --test-dir .tmp/build --output-on-failure -R '^(frontend\.conditional|project\.conditional|conformance\.conditional|adversarial\.conditional)$'
ctest --test-dir .tmp/build --output-on-failure -R '^(runtime\.heap|vm\.heap|conformance\.std_mem|adversarial\.g17)$'
ctest --test-dir .tmp/build --output-on-failure
ctest --test-dir .tmp/build --output-on-failure -R '^adversarial\.'
python3 tests/closeout.py --build-dir .tmp/build
python3 tests/tools/docs_cleanup_check.py
```

## 9. 交付

- 语言标准 0.0.54、Package 模型、枚举与条件编译详细设计；
- G17a/G17b/G17c/G17d PhaseSpec、schema、evidence 和 gate tag；
- 条件环境、Token 选择、条件导入与调用入口同步；
- `std.mem`、SLI、类型描述符、metadata manifest、对象模型和 allocator；
- 95 诊断码、版本常量、traceability 和测试入口；
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步；
- R2 最终候选的签名 Release Evidence 与 `v0.0.56` 发布。
