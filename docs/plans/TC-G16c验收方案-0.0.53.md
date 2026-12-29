# TC G16c 验收方案 0.0.53

## 0. 文档定位

- 文档状态：M0–M4 已完成，G16c PASS；evidence commit 为 `e621cff2`，annotated rollback tag 为 `gate-v0.0.53-g16c`，产品验收按本方案执行。
- 验收门禁：G16c。
- 机器可读范围见 [TC PhaseSpec 0.0.53](TC-PhaseSpec-0.0.53.json)。
- 开发测试流程见 [TC 开发计划 0.0.53](TC开发计划-0.0.53.md)。
- 实现契约见 [TC 编译性能架构与算法复杂度设计 0.0.53](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md)。
- 本文规定验收义务，不构成实现证据；M0 冻结不声明 G16c PASS。

## 1. 验收原则

1. **证据优先**：文档、manifest 和 schema 只证明形状，不证明产品行为。
2. **独立 Oracle**：操作计数模型、语义对拍和产物解码不得由被测实现自我生成。
3. **失败关闭**：缺失、损坏、错序、超限或身份不匹配均不得通过。
4. **零可观察回归**：首诊、诊断顺序、IR、trap、stdout、提交、调试和产物确定性优先于性能收益。
5. **无 SKIP**：未实现项不计入交付；条件项必须明确 completed 或 not_applicable。
6. **不可变 tag**：通过证据的 annotated rollback tag 必须精确指向 evidence commit。

### 1.1 验收单元

- **M0 冻结验收**：只证明范围、fixture、指标、Oracle、命令和回滚点已冻结，不证明产品性能。
- **阶段验收**：M1/M2/M3 分别证明局部、成员/字段/CT/IR/标签、AOT source-file 的契约和阶段预算。
- **G16c 门禁验收**：AC01–AC12 全部满足，且具有 E3/E4 证据。
- **发布准入**：在 G16c 基础上验证 R2 列车、签名证据、Release 审计和 tag 祖先关系。

## 2. 证据等级

| 等级 | 用途 | 不能证明 |
| --- | --- | --- |
| E0 | 设计、计划、PhaseSpec、schema | 文件存在、行为正确 |
| E1 | 源码、fixture、manifest、loader | 产品语义、跨 profile 一致性 |
| E2 | harness + 负向变异 | 尚未实现的产品行为 |
| E3 | 独立操作计数探针、产品测试、平台探针 | 未覆盖 profile 或错误路径 |
| E4 | 跨 profile、确定性、对抗、发布证据 | 标准未定义行为 |

G16c 通过至少需要 E3；发布准入需要 E4。

## 3. 验收矩阵

| ID | 契约 | 设计条款 | 主要 Oracle | 最低证据 | 判定 |
| --- | --- | --- | --- | --- | --- |
| G16c-AC01 | PhaseSpec、fixture、指标和正式门槛冻结 | 设计 §16；计划 §6 M0 | schema/manifest 校验器、真实文件哈希 | E1 + E2 | 硬 |
| G16c-AC02 | SEM 成员与字段索引保留首项、顺序、布局和诊断行为 | 设计 §4、§6 | 独立名称/字段解析模型 | E3 | 硬 |
| G16c-AC03 | SEM/IRGen 局部索引与 stmt 映射保留可见性和首声明 | 设计 §7.1–§7.2 | 独立作用域模型、IR 对拍 | E3 | 硬 |
| G16c-AC04 | CT/IR 函数、声明、局部、标签与静态对象映射身份正确 | 设计 §7.3、§8 | CT/冻结 IR 身份对拍 | E3 | 硬 |
| G16c-AC05 | AOT source-file 动态表在 255/256/257 正确且确定 | 设计 §9、§13 | 独立 asm/ELF 解码器、重复/跨根比较 | E3/E4 | 硬 |
| G16c-AC06 | 热路径操作计数符合冻结复杂度预算 | 设计 §4、§11 | 独立操作计数模型 | E3 | 硬 |
| G16c-AC07 | 索引内存、分配和复制符合冻结预算 | 设计 §4.4、§10–§12 | 私有统计探针、arena 账单 | E3 | 硬 |
| G16c-AC08 | 普通小程序不回退 | 设计 §11–§12 | 配对 B0/Bfc、冻结时间/内存规则 | E3 | 硬 |
| G16c-AC09 | 语义、诊断、IR、产物、调试和确定性零回归 | 设计 §13–§14 | conformance、差分、GDB、确定性 | E4 | 硬 |
| G16c-AC10 | 负向变异全部杀死 | 计划 §5.3 | mutation harness、独立失败观察 | E2 | 硬 |
| G16c-AC11 | 完整 CTest、对抗、发布审计和 closeout 通过 | 计划 §6 M4 | 现有门禁与严格 JUnit | E4 | 硬 |
| G16c-AC12 | 证据 bundle 完整且 gate tag 精确绑定 | 验收 §8 | evidence validator、git tag 查询 | E4 | 硬 |

## 4. 硬门槛与观测项

### 4.1 硬门槛

M0 必须冻结：

- 每类热路径的操作计数上限或复杂度模型；
- 索引 `nallocations`、`copied_bytes`、`peak_bytes` 上限；
- 普通小程序内存和时间审查带/失败带；
- AOT source-file 255/256/257 的预期结果；
- 每个门槛的 metric ID、fixture ID、profile、构建身份和判定方向。

每个正式门槛必须使用统一记录形状：

| 字段 | 含义 |
| --- | --- |
| `id` | 稳定门槛 ID，不得复用 |
| `metric` | PhaseSpec 中的 metric ID |
| `fixture` | fixture ID；普通小程序等全局门槛允许显式 `null` |
| `profile` | 目标 profile；宿主门槛使用明确宿主标识 |
| `phase` | `B0`、`B1`、`B2`、`B3` 或 `Bfc` |
| `comparison` | `<=`、`>=` 或 `==` |
| `value` | 冻结比较值，不得为 `null` |
| `unit` | `operations`、`bytes`、`allocations`、`percent` 或 `ns` |
| `build_identity` | 构建类型、stats 模式、工具链/脚本/fixture 哈希绑定 |

空阈值、缺失 fixture/profile、未知 metric、重复 ID 或比较方向缺失均使 M0 冻结失败。

### 4.2 观测项

- RSS；
- wall/user/system time，除非 M0 明确纳入冻结双阈值；
- log-log 斜率；
- gprof/perf/Callgrind 热点；
- 合成负载的绝对吞吐。

观测项可以触发评审，但不得在未冻结时单独决定 PASS/FAIL。

## 5. Oracle 要求

- **语义 Oracle**：独立作用域/成员解析模型，不使用编译器输出回填期望。
- **操作计数 Oracle**：独立统计预期 hash 探测、直接映射访问和扩容次数。
- **产物 Oracle**：独立解码 asm/ELF，验证 source-file 标签、trap/location 和确定性。
- **失败 Oracle**：fault injection 验证 OOM、损坏索引和部分构建失败关闭。
- **确定性 Oracle**：重复构建、跨根路径和不同工作树逐字节比较。

| Oracle ID | 输入 | 独立观察 | 禁止依赖 |
| --- | --- | --- | --- |
| `OR-META-01` | PhaseSpec、manifest、报告和证据文件 | 形状、身份、完整性、阈值绑定和 tag/commit 绑定 | 把文档生成的元数据当作产品行为证据 |
| `OR-SCOPE-01` | TC 源码、模块图和显式作用域规则 | 首声明、可见性、成员/字段顺序、诊断序列 | 编译器 lookup 返回值回填期望 |
| `OR-OPS-01` | 固定 fixture 和冻结 hash/直接映射模型 | 每个 probe、comparison、direct access、grow/rehash 次数 | 被测二进制自报总数为唯一期望 |
| `OR-CT-01` | CT 声明/局部引用图和独立缓存模型 | 求值顺序、缓存命中、首错、函数/声明/局部身份 | CT 实现输出作为期望 |
| `OR-IR-01` | parse 源序和稳定 ID 规则 | function/object/label/block ID 与冻结 IR 结构 | 当前 IR dump 反推规则 |
| `OR-ART-01` | asm/ELF/flat 字节 | source-file 标签、顺序、trap/location、确定性 | emitter 内部表直接作为唯一解码依据 |
| `OR-FAIL-01` | allocator fault injection、损坏 descriptor | OOM/70、internal/71、无部分产物 | 仅检查进程非零退出 |
| `OR-DET-01` | 重复构建、跨根/工作树、hash 扰动 | 诊断、IR、产物和确定性核心逐字节一致 | 归一化掉语义字段 |

## 6. 负向变异

执行计划 §5.3 的 `G16c-MUT-01`–`G16c-MUT-16`，覆盖成员、字段、局部、CT、IR、标签、source-file、hash 扩容和 OOM 部分发布。

每个变异必须记录：

- 稳定 ID 和目标源码位置；
- 实际测试入口和命令；
- 预期失败类别（语义、身份、顺序、复杂度、内存、退出码或产物不存在）；
- `killed` 结果和证据 SHA-256；
- 若未杀死，修复测试或变异后重跑，不得删除该变异。

## 7. 通过、失败与 N/A

### 7.1 通过

- AC01–AC12 全部满足；
- 无 SKIP；
- 所有测试 `pass`；
- 所有变异 `killed=true`；
- AC01–AC12 的 evidence 集合完整，且每条 AC 至少引用一个独立 Oracle；
- measurement 唯一键为 `(phase, fixture_id, profile, report_kind)`，无重复、无缺失、无跳过；
- 所有硬门槛与 PhaseSpec 冻结值逐项一致；
- 条件项 completed/N/A 记录完整；
- `rollback_tag` 为 `gate-v0.0.53-g16c` 或合法 corrective tag；
- tag 精确指向 evidence commit。

### 7.2 失败

- 任一硬门槛不满足；
- 证据缺失、哈希漂移、身份错配或 schema 失败；
- 出现可观察回归；
- 变异未杀死；
- 条件项记录不完整。

失败证据的 `rollback_tag` 必须为 `null`，不得生成能力 gate tag。

### 7.3 条件项

- `streaming_lexer` 默认 `not_applicable`。
- 只有 M0 证据证明 Lex/Parse 为主要瓶颈时才可 completed。
- 32 位宿主未验证记录 `not_verified`，不计入宿主能力。

## 8. 证据 bundle

至少包含：

- PhaseSpec、schema、fixture manifest 和脚本 SHA-256；
- commit、source tree、候选二进制和工具链身份；
- B0/B1/B2/B3/Bfc 报告；
- 每个规模点的原始样本和去重拟合数据；
- CTest/JUnit、对抗变异、确定性、调试和 ASan/UBSan；
- 条件项决策；
- closeout 记录；
- 回滚 tag 和独立通过决策。

measurement 以 `(phase, fixture_id, profile, report_kind)` 为唯一键；报告 schema 为 `tc-frontend-performance-v1`；证据 schema 为 `tc-g16c-evidence-v1`。

evidence validator 必须执行以下语义检查，不能只做 JSON schema 校验：

1. PhaseSpec 为 frozen，commit 为候选祖先，fixture manifest 和所有 schema 哈希匹配；
2. fixture 文件集完整、路径归一化、逐文件 SHA-256 和总字节数匹配；
3. B0/B1/B2/B3/Bfc 的必需 fixture/profile/report_kind 集合完整，原始样本与聚合值一致；
4. 每个硬门槛绑定唯一 metric/fixture/profile/phase/build identity，且比较结果满足冻结值；
5. 测试结果无 SKIP、disabled、空/嵌套/仅计数或隐藏失败；JUnit 汇总与 testcase 一致；
6. 变异 ID 集合与 PhaseSpec 完全一致，目标源码、测试入口、killed 和证据哈希完整；
7. closeout 为 51 个唯一记录，日志/JUnit 非空且身份匹配；
8. 条件项和 32 位宿主状态有明确决策，不以 W32 target 替代宿主验证；
9. 所有证据路径位于 evidence root，文件哈希复核通过；
10. passing evidence 的 rollback tag 为 annotated tag 且精确指向 evidence commit；失败证据为 `null`。

## 9. 复现命令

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

上述入口在 M0 注册前仅为计划。

## 10. 签署清单

- [ ] PhaseSpec 已冻结并绑定 commit。
- [ ] fixture manifest 由真实文件生成。
- [ ] 正式门槛绑定 metric/fixture/profile/build identity。
- [ ] 热路径清单覆盖成员、字段、局部、CT、IR、标签和 source-file，且无未解释的线性扫描。
- [ ] 操作计数、分配、复制、峰值、原始样本和聚合报告符合冻结 schema。
- [ ] AC01–AC12 均有真实证据。
- [ ] 每条 AC 至少引用一个独立 Oracle。
- [ ] 负向变异全部杀死。
- [ ] 无 SKIP，条件项记录完整。
- [ ] 完整 CTest、对抗、closeout、发布审计通过。
- [ ] 证据 bundle 逐文件哈希和 schema 通过。
- [ ] annotated gate tag 精确指向 evidence commit。
- [ ] evidence validator 的语义检查全部通过。
- [ ] G17 仅在 G16c 通过后启动。
