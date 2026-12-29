# TC 0.0.53 开发测试计划

## 0. 文档定位

- 文档状态：M0–M4 已完成，G16c PASS；evidence commit 为 `e621cff2`，annotated rollback tag 为 `gate-v0.0.53-g16c`。
- 交付基线：0.0.52 工具链，语言/契约为 0.0.50/2；进入实现前 G16a/G16b 必须已通过。
- 工具链版本目标：`0.0.53`；语言版本保持 `0.0.50`；契约版本保持 `2`。
- 验收门禁：G16c；发布列车：R2。
- 详细设计以 [TC 编译性能架构与算法复杂度设计 0.0.53](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md) 为准。
- 机器可读范围见 [TC PhaseSpec 0.0.53](TC-PhaseSpec-0.0.53.json)。
- 验收流程见 [G16c 验收方案 0.0.53](TC-G16c验收方案-0.0.53.md)。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode、冻结 IR 或公共 ABI。

### 0.1 规范分层

- 出口准则、G16c、语义/IR/诊断/退出码和失败关闭是 `CONTRACT`。
- 测试入口、workload、fixture、原始计数日志和报告是 `EVIDENCE`。
- 模块名、容器布局、分析算法和工具方案是 `GUIDANCE`。
- 文档、生成器和门禁不得形成闭环自证；产品行为必须由独立探针、Oracle 或对拍锚定。

### 0.2 证据等级

| 等级 | 本版用途 |
| --- | --- |
| E0 | 设计、计划、PhaseSpec 和 schema 只证明义务与形状 |
| E1 | 真实源码、fixture、manifest 和 loader 证明文件存在与可解析 |
| E2 | 可执行 harness 与负向变异证明失败关闭 |
| E3 | 独立操作计数探针、产品测试和 profile 探针证明特定行为 |
| E4 | 跨 profile、确定性、对抗和发布证据证明系统级回归 |

本文件当前不包含 E3/E4 实现证据，也不声明 G16c PASS。

### 0.3 设计与测试追溯

- 每条 `CONTRACT` 必须映射到设计条款、至少一个测试入口和一个独立 Oracle；
- 每个正式阈值必须绑定 metric ID、fixture ID、profile、phase、构建身份和判定方向；
- 每个负向变异必须绑定稳定 ID、目标源码、测试入口和预期失败；
- 文档、PhaseSpec、manifest 和报告之间的字段对应是 `EVIDENCE` 契约，不构成产品行为证明。

## 1. 范围与产品结果

### 1.1 范围

- SEM 成员、结构体字段与局部变量索引。
- 声明语句到局部槽位的直接映射。
- SEM/CT const/static 声明到 member 的直接映射。
- CT 函数成员、模块声明结果、局部 const 结果访问映射。
- IRGen 局部、标签、函数 ID 和静态对象映射。
- AArch64/ARM32/RISC-V32 源文件定位表动态化。
- 编译性能操作计数、分配计数、内存和时间证据。
- 语义密集型规模 fixture 与防退化对抗。

### 1.2 产品结果

TC 前端在标准库大规模扩展前完成算法复杂度硬化：已知热路径不再依赖无界线性扫描，规模扩展可独立度量，AOT 源文件定位不再隐藏固定 256 限制，且语义、诊断、IR、产物、调试和确定性零回归。

### 1.3 非目标

- SSA、regalloc、内联、JIT、前端并行和优化器 pass。
- 公共性能 CLI、源码性能注解或公共 C ABI。
- 跨宿主墙钟排名和广义生产就绪度结论。
- 默认流式 Lexer；仅作为 M0 条件项。
- 修改 4 MiB 源码、8192 模块、4096 诊断等既有上限。

## 2. 能力矩阵

| 能力 | VM W32 | VM W64 | AArch64 user | AArch64 bare-metal | ARM32 bare-metal | RISC-V32 bare-metal |
| --- | --- | --- | --- | --- | --- | --- |
| 前端语义与诊断 | 必选回归 | 必选回归 | 必选回归 | 必选回归 | 必选回归 | 必选回归 |
| 编译期索引 | 宿主能力 | 宿主能力 | 宿主能力 | 宿主能力 | 宿主能力 | 宿主能力 |
| AOT source-file 表 | 不适用 | 不适用 | 必选 | 必选 | 必选 | 必选 |
| 操作计数遥测 | 私有统计构建 | 私有统计构建 | 私有统计构建 | 私有统计构建 | 私有统计构建 | 私有统计构建 |
| 规模 fixture | 静态检查 | 静态检查 | asm/elf 冒烟 | asm/elf 冒烟 | asm/elf 冒烟 | asm/elf 冒烟 |
| 确定性 | 必选 | 必选 | 必选 | 必选 | 必选 | 必选 |

## 3. 质量目标

### 3.1 正确性

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| C1 | 语法、类型、const_expr、诊断码和诊断顺序不变 | 全量 static/runtime conformance、diagnostics golden/JSON |
| C2 | 首声明、可见性、public/private 和 import 解析不变 | 独立语义对拍、重复名称 fixture |
| C3 | 冻结 IR、类型身份、对象布局和 source span 不变 | IR dump、结构体尺寸、跨阶段身份测试 |
| C4 | VM/AOT stdout、trap、提交、调试和产物不变 | 差分、平台、linemap/GDB 和确定性套件 |
| C5 | OOM、非法 ID、索引损坏和部分构建失败关闭 | fault injection、负向变异、产物不存在断言 |
| C6 | 字段首项、字段顺序、只读属性和布局不变 | 独立字段解析模型、重复/未知/只读字段 fixture |
| C7 | CT 缓存身份、求值顺序、首错和静态属性不变 | CT 独立对拍、跨模块/跨函数引用 fixture |
| C8 | label index 不改变 block ID、分支目标和 switch 顺序 | IR dump 对拍、标签/分支/switch fixture |

### 3.2 确定性

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| D1 | hash 探测和扩容不改变诊断、IR 或产物顺序 | 重复构建逐字节比较 |
| D2 | source-file 下标由首次观察顺序决定 | 跨根/重复发射比较 |
| D3 | 索引不引入地址、随机数或墙钟 | 确定性报告字段审计 |
| D4 | 相同输入在不同工作树路径下保持显示路径规则 | 既有跨根确定性套件 |

### 3.3 性能与资源

| 编号 | 目标 | 验收方式 |
| --- | --- | --- |
| P1 | 热路径查询为期望 O(1)，构建为 O(n) | 操作计数模型、源码审计、负向变异 |
| P2 | 索引常驻内存不抵消 G16a 收益 | arena peak、分配和复制预算 |
| P3 | 普通小程序不回退 | 冻结审查带/失败带 |
| P4 | 墙钟只作观测或冻结双阈值输入 | Stats OFF 配对 B0/Bf |
| P5 | AOT source-file 无隐藏固定 256 限制 | 255/256/257 产品测试 |
| P6 | CT/IR 直接映射查询固定为一次边界检查和一次读取 | 操作计数探针、错位/越界变异 |

正式数值、fixture 和统计口径由 M0 冻结；当前草案不得直接用于 PASS/FAIL 判定。

## 4. Fixture 与度量

### 4.1 Fixture ID

| ID 前缀 | 类别 | 规模 | 目的 |
| --- | --- | --- | --- |
| `FP-SMALL` | 普通小程序 | 38 B | 小程序回退基线 |
| `FP-TOP-*` | 顶层变量 | 0.5/1/2/4 MiB | const/static member、CT 声明与静态对象映射 |
| `FP-FUN-*` | 函数 | 0.5/1/2/4 MiB | 成员查找、CT/IR 函数映射与局部查找 |
| `FP-STRUCT-*` | 结构体 | 0.5/1/2/4 MiB | 字段索引、类型成员与局部查找 |
| `FP-CALL-*` | 多参数调用 | 0.5/1/2/4 MiB | 函数 ID 与调用解析 |
| `FP-CTLOCAL-*` | CT 局部常量 | 0.5/1/2/4 MiB | CT 局部索引、可见性与结果访问映射 |
| `FP-SWITCH-*` | switch/标签 | 0.5/1/2/4 MiB | 标签、局部查找与控制流 |
| `FP-LONGID-*` | 长标识符 | 0.5/1/2/4 MiB | hash 与字符串比较成本 |
| `FP-COMMENT-*` | 注释 | 0.5/1/2/4 MiB | Lex/Parse 对照 |
| `FP-IMPORT-*` | 多模块 | 1/4/16/32/64/128/256 | 模块与 AOT source-file 边界 |

函数和调用 fixture 绑定根模块与库模块总字节数；每个规模点唯一，不得重复计入拟合。

fixture manifest 必须记录完整文件集，而不是只记录根模块：

- 每个文件保存归一化相对路径、字节数和 SHA-256；
- fixture 保存总字节数、模块数和拓扑计数；
- 拓扑至少包含 members、fields、locals、ct_locals、functions、statics、labels、source_files 与按文件顺序排列的 module_members；
- 多模块 fixture 的根模块、import 闭包和每个文件的角色必须可唯一判定；
- 生成器只在 `.tmp/` 物化大 fixture，manifest 从真实文件计算，不从 PhaseSpec 字段反推。
- fixture 级 `sha256` 固定为按 `path` 排序后的 `[{path, role, bytes, sha256}]` 紧凑 JSON（UTF-8、无额外空白）的 SHA-256；逐文件哈希仍独立保存。

必须另设小规模语义边界 fixture，覆盖：

- 空表、单元素、重复成员/字段/局部/标签；
- 参数、当前声明初始化器、声明点前后可见性；
- 多模块同名成员和跨模块函数/静态引用；
- 255/256/257 个不同 source-file 显示名及重复文件引用；
- hash 碰撞、扩容、长标识符和 `SIZE_MAX`/`UINT32_MAX`  sentinel。

### 4.2 指标

- `frontend.member_lookup_operations`
- `frontend.field_lookup_operations`
- `frontend.local_lookup_operations`
- `frontend.ct_local_lookup_operations`
- `frontend.function_lookup_operations`
- `frontend.ct_value_lookup_operations`
- `frontend.static_lookup_operations`
- `frontend.label_lookup_operations`
- `frontend.source_file_lookup_operations`
- `frontend.index_build_operations`
- `frontend.index_allocations`
- `frontend.index_copied_bytes`
- `frontend.index_peak_bytes`
- `cli.arena_peak_bytes`
- `process.maxrss_bytes`（仅观测）
- `compile.wall_ns`（仅观测或冻结双阈值输入）

指标口径：

- 名称查询分别记录 probe 和 string comparison；直接映射记录边界检查和槽位读取；
- 构建记录 insert、grow、rehash 和 zero-slot 次数；
- `index_allocations`、`index_copied_bytes`、`index_peak_bytes` 按 member/field/local/CT/IR/label/source-file 分类报告；
- `cli.arena_peak_bytes` 与 `process.maxrss_bytes` 分开，后者只进入观测报告；
- 每个原始样本绑定 repeat index；同一正式 measurement 键聚合原始样本，不丢弃失败或跳过样本。

### 4.3 采样候选规则

M0 必须冻结或替换以下候选值：

- 1 次 warmup；
- 默认 5 次重复；
- ≥2 MiB 慢用例 3 次；
- 报告中位数、CV 和原始样本；
- Stats OFF 测时间，Stats ON 测操作计数、内存和复制；
- B0/Bf 同宿主、同工具链、同 profile、同 fixture 身份；
- 跳过显式记录且不计为通过。

正式 measurement 唯一键为 `(phase, fixture_id, profile, report_kind)`。`deterministic_core` 的重复样本必须一致；`observational_full` 保存中位数、CV 和全部原始样本。时间与操作计数不得使用同一 Stats 构建身份。

## 5. 测试体系

### 5.1 CTest 入口

M0 冻结后至少注册：

| 入口 | 覆盖 | 建议标签 |
| --- | --- | --- |
| `toolchain.frontend_performance_contract` | PhaseSpec、schema、fixture 哈希、条件项和 gate tag | `toolchain`, `fast` |
| `toolchain.frontend_performance_fixtures` | 40 个规模 fixture、17 个语义边界 fixture 与 255/256/257 四 profile 产物检查 | `toolchain`, `fast` |
| `frontend.performance_unit` | 索引语义、可见性、顺序、生命周期和直接映射 | `unit`, `fast` |
| `frontend.performance_scale` | 唯一规模点、操作计数、分配和内存 | `toolchain`, `slow` |
| `frontend.performance_time` | Stats OFF 配对 B0/Bf、冻结采样 | `toolchain`, `slow` |
| `frontend.performance_reproducible` | 候选编译器/参数绑定和报告一致性 | `toolchain`, `slow` |
| `frontend.performance_source_files` | B3 `FP-IMPORT-256` 报告与冻结 source-file 操作数门槛 | `toolchain`, `slow` |
| `adversarial.frontend_performance` | 索引与性能证据负向变异 | `toolchain`, `slow` |
| `adversarial.frontend_source_file` | 重复引用、257 文件扩容、四 profile 顺序/引用/确定性与顺序变异 | `toolchain`, `aot`, `slow` |

硬门槛进入 slow/gate 套件，不进入 PR fast 套件。既有 `frontend.unit`、`sem.unit`、`ct.unit`、`ir.unit`、`oom.unit`、AOT、平台、调试和确定性套件继续必选。

### 5.2 单元与语义对拍

| 领域 | 必需覆盖 | 主要入口/Oracle |
| --- | --- | --- |
| 成员索引 | 首成员、重复成员、import、Self、public/private、多模块同名 | `frontend.performance_unit`、`sem.unit`、独立名称解析模型 |
| 字段索引 | 首字段、重复/未知/只读字段、字段顺序、布局、构造参数顺序 | `frontend.performance_unit`、`sem.unit`、独立字段模型 |
| 局部索引 | 参数、变量、常量、当前声明、重复名称、声明点前后可见性 | `frontend.performance_unit`、`sem.unit`、`ir.unit`、独立作用域模型 |
| CT 映射 | 函数 ID/retained index、模块声明槽位、局部 const 槽位、跨模块引用、缓存首错 | `frontend.performance_unit`、`ct.unit`、`ir.unit`、CT 对拍 |
| IR 映射 | function ID、static object ID、label index/block ID、switch 目标顺序 | `frontend.performance_unit`、`ir.unit`、冻结 IR 对拍 |
| source-file | 首次观察顺序、重复文件、不同显示路径、255/256/257、空 span | `frontend.performance_unit`、`aot.unit`、`toolchain.frontend_performance_fixtures`、`adversarial.frontend_source_file`、独立 asm/ELF 解码器 |
| 直接映射 | statement/parse/decl/label 边界、`SIZE_MAX`/`UINT32_MAX`、越界、稀疏键选择 | `frontend.performance_unit`、操作计数探针 |
| OOM/损坏 | 每个索引分配点和扩容点、半初始化表、悬垂键、部分发布 | `aot.unit`、`oom.unit`、`adversarial.frontend_performance`、`adversarial.frontend_source_file` |

### 5.3 负向变异

每个变异使用稳定 ID，并绑定目标源码、聚焦测试和证据哈希：

| ID | 变异 | 目标 | 预期杀死入口 |
| --- | --- | --- | --- |
| `G16c-MUT-01` | 删除成员索引插入 | SEM member index | `frontend.performance_unit` |
| `G16c-MUT-02` | 同名成员覆盖首索引 | SEM/retained member index | `frontend.performance_unit`、`sem.unit` |
| `G16c-MUT-03` | 字段索引遗漏或覆盖首字段 | struct field index | `frontend.performance_unit`、`sem.unit` |
| `G16c-MUT-04` | 局部索引忽略 `visible_from` | SEM local index | `frontend.performance_unit`、`sem.unit` |
| `G16c-MUT-05` | `stmt_to_local` 偏移一位 | SEM statement map | `frontend.performance_unit` |
| `G16c-MUT-06` | IRGen 局部索引暴露当前声明 | IRGen local index | `frontend.performance_unit`、`ir.unit` |
| `G16c-MUT-07` | CT parse→retained 映射错位 | CT function map | `frontend.performance_unit`、`ct.unit` |
| `G16c-MUT-08` | CT 声明映射返回错误模块/相邻槽位 | CT decl map | `frontend.performance_unit`、`ct.unit` |
| `G16c-MUT-09` | CT 局部映射使用错误 unit | CT local map | `frontend.performance_unit`、`ct.unit` |
| `G16c-MUT-10` | IR function ID 映射使用错误模块 | IR function map | `frontend.performance_unit`、`ir.unit` |
| `G16c-MUT-11` | static object 映射返回相邻对象 | IR static map | `frontend.performance_unit`、`ir.unit` |
| `G16c-MUT-12` | label index 改变源序或 block 目标 | IRGen label index | `frontend.performance_unit`、`ir.unit` |
| `G16c-MUT-13` | source-file hash 返回错误有序下标 | AOT source-file hash | `frontend.performance_unit`、`adversarial.frontend_source_file`、artifact 解码 |
| `G16c-MUT-14` | source-file 动态表恢复固定 256 上限 | 三后端 source-file 表 | `frontend.performance_unit`、`toolchain.frontend_performance_fixtures`、255/256/257 产品测试 |
| `G16c-MUT-15` | hash 扩容依赖遍历顺序 | 名称索引扩容 | 确定性对拍 |
| `G16c-MUT-16` | 索引 OOM 后继续发布部分 IR/产物 | 全部分配/发布路径 | `oom.unit`、产物不存在断言 |

每个变异必须由聚焦测试杀死，并记录目标文件、测试入口、killed 结果和证据 SHA-256；未杀死即阻塞 G16c。

## 6. 阶段计划

### M0：冻结性能架构

交付：

- 冻结热路径、复杂度预算、fixture、指标 schema 和验收命令。
- 建立 B0 操作计数、分配、内存和时间基线。
- 冻结负向变异和条件项规则。
- PhaseSpec `status=frozen` 并绑定 commit。

出口：

- fixture manifest 由真实文件生成并校验。
- 每个正式门槛绑定 metric ID、fixture ID、profile、构建身份和判定方向。
- B0 报告可重复生成。
- SEM/CT/IRGen 热路径清单逐项闭合，遗漏的 field/CT/label 扫描已有索引化决策或非热路径证据。
- schema/契约检查器能拒绝缺失 fixture、哈希漂移、重复 measurement、空阈值、错误 profile 和弱证据。
- 至少一个负向变异证明每个新增门禁失败关闭。
- 不修改产品行为。

### M1：局部查找与槽位映射

交付：

- `SemLocalIndex`。
- `stmt_to_local` 直接映射。
- `UnitBuild` 局部索引。
- 可见性、首声明和重复名称对拍。

出口：

- `local_slot`/`lookup_local`/`find_local` 热路径不再无界线性扫描。
- 操作计数符合 M0 模型。
- 聚焦单元、语义对拍和小程序回退通过。

### M2：成员与函数映射

交付：

- SEM 临时成员索引。
- 结构体字段索引。
- retained member hash 复用。
- SEM/retained const/static 声明直接映射。
- CT parse→retained 直接映射。
- CT 模块声明与局部 const 结果访问映射。
- IR function ID 与 static object 映射。
- IRGen label index。

出口：

- `find_member`、`find_struct_field`、`value_member_at`、`func_member_index`、`value_member`、CT 结果访问器、`find_local`、`label_index_of`、`func_id_for`、`static_object_for` 热路径不再无界线性扫描。
- 多模块、同名和失败路径测试通过。
- 内存与复制预算不超 M0 门槛。

### M3：AOT 源文件表

交付：

- 三后端动态有序 `source_files`。
- 确定性 `source_file_hash`。
- 255/256/257 边界测试。
- trap/location 元数据确定性。

出口：

- 移除固定 `TC_*_MAX_SOURCE_FILES=256` 能力上限。
- 容量耗尽按 OOM/70 处理。
- 无部分产物发布。
- 四 profile 产物确定性零回归。

### M4：规模、对抗与门禁

交付：

- 完整规模矩阵和操作计数拟合。
- 全套负向变异。
- 完整 CTest、全套对抗、确定性和 closeout。
- G16c 证据 bundle 与 `gate-v0.0.53-g16c`。

出口：

- 满足 [G16c 验收方案](TC-G16c验收方案-0.0.53.md) 全部条件。
- 无 SKIP，无未实现项冒充完成。
- 发布审计和 `docs.cleanup` 通过。

## 7. 性能测量

### 7.1 测量方法

- 直接 API 与 CLI 分开。
- stdin/stdout/stderr、输出路径、profile、构建模式和工具链显式记录。
- 操作计数、分配、arena peak、RSS 和墙钟分层报告。
- B0/Bf 使用相同冻结算术、脚本和 fixture manifest。
- 时间取中位数和冻结尾统计量，不进入确定性字段。
- 规模拟合每个 `(phase, fixture_id, profile, report_kind)` 唯一；同一键的重复测量聚合为原始样本集合，不得删除失败或跳过样本。

### 7.2 复杂度判定

正式门槛由 M0 冻结。判定必须同时考虑：

- 热路径源码审计：不存在无界线性扫描；
- 操作计数：总比较/探测次数符合冻结模型；
- 内存与分配：索引成本符合冻结预算；
- 语义与确定性：零回归。

硬门槛与观测项分开：

- 硬门槛：冻结的操作计数、分配、复制、峰值、普通小程序回退和 255/256/257 行为；
- 观测项：RSS、wall/user/system time、log-log 斜率、gprof/perf/Callgrind 热点；
- 未冻结的观测项不得单独决定 PASS/FAIL；时间只有被 M0 明确纳入双阈值时才阻塞。

log-log 斜率只作诊断/观测，不得在未冻结时单独作为硬门禁。

### 7.3 候选验收命令

```sh
cmake -S . -B .tmp/build-0.0.53 -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build-0.0.53
ctest --test-dir .tmp/build-0.0.53 --output-on-failure \
  -R '^(toolchain\.frontend_performance_contract|frontend\.performance_.*|adversarial\.frontend_performance)$'
ctest --test-dir .tmp/build-0.0.53 --output-on-failure
ctest --test-dir .tmp/build-0.0.53 --output-on-failure -R '^adversarial\.'
python3 tests/closeout.py --build-dir .tmp/build-0.0.53
python3 tests/tools/docs_cleanup_check.py
```

上述入口在 M0 注册前仅为计划，不得表述为当前可执行能力。

## 8. 验收条件

G16c-AC01–G16c-AC12 的完整契约、Oracle 和证据要求见 [G16c 验收方案](TC-G16c验收方案-0.0.53.md)。摘要：

1. PhaseSpec、fixture、指标和正式门槛冻结。
2. 热路径无界线性扫描已消除或约束。
3. 操作计数符合冻结复杂度预算。
4. 内存、分配和复制预算满足。
5. 普通小程序不回退。
6. AOT 255/256/257 行为正确。
7. 语义、诊断、IR、产物、调试和确定性零回归。
8. 负向变异全部杀死。
9. 完整 CTest、对抗、发布审计和 closeout 通过。
10. 条件项有明确 completed/N/A 记录。
11. 证据 bundle schema 和逐文件哈希通过。
12. `gate-v0.0.53-g16c` 为 annotated tag 且精确指向 evidence commit。

## 9. 证据 bundle

至少包含：

- PhaseSpec、schema、fixture manifest 和脚本 SHA-256；
- commit、source tree、候选二进制和工具链身份；
- B0/B1/B2/B3/Bfc 操作计数、分配、内存和观测报告；
- 每个规模点的原始样本和去重拟合数据；
- CTest/JUnit、对抗变异、确定性、调试和 ASan/UBSan 证据；
- 条件项决策；
- closeout 记录；
- 回滚 tag 和独立通过决策。

measurement 以 `(phase, fixture_id, profile, report_kind)` 为唯一键；跳过不得计为通过；时间戳必须为合法 RFC3339。

证据验证器除 JSON schema 外还必须检查：

- fixture/measurement/test/mutation/AC 集合完整且无重复；
- 每个报告引用真实文件并复核 SHA-256、profile、phase、build 和 source-tree 身份；
- 原始样本数量、repeat index、中位数/CV 与冻结采样规则一致；
- 每个硬门槛的结果与 PhaseSpec 冻结值逐项一致；
- 每个变异的目标源码、测试入口和 killed 结果完整；
- closeout 记录为 51 个唯一 ID，且日志/JUnit 非空、无 SKIP/disabled/隐藏失败；
- 所有证据路径归一化且不逃逸 evidence root；
- passing evidence 的 annotated rollback tag 精确指向 evidence commit。

## 10. 条件项

- 流式 Lexer 默认 `not_applicable`。
- 仅当 M0 证据证明 Lex/Parse 为 G16c 主要瓶颈时，另行冻结范围、阈值和回滚点。
- 条件项不计入已交付能力。
- 32 位宿主未验证时记录 `not_verified`，不以 W32 target 回归替代。

## 11. 回滚与发布

- G16c 失败只回滚本版索引、度量与 AOT source-file 改动，不撤销 G16a/G16b。
- G16c 通过后生成 `gate-v0.0.53-g16c`。
- R1/`v0.0.52` 范围不变；G16c 纳入 R2，R2 终点为 `v0.0.56`。
- G17 只有在 G16c 通过后才能进入 M0 冻结和实现。
- 已发布 tag 不可移动；修复使用新的 corrective tag。

## 12. 交付物

- 0.0.53 工具链版本。
- 编译性能架构详细设计和本开发测试计划。
- G16c PhaseSpec、验收方案和 schema。
- 新增 CTest、fixture 生成器、manifest、traceability 和性能工具。
- G16c 证据 bundle、门禁记录和 gate tag。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
- R2 列车终点候选提交。
