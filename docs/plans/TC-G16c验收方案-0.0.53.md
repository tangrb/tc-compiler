# TC G16c 验收方案 0.0.53

## 0. 文档定位

- 文档状态：重建版草案；M0 冻结后生效。
- 验收门禁：G16c。
- 机器可读范围见 [TC PhaseSpec 0.0.53](TC-PhaseSpec-0.0.53.json)。
- 开发测试流程见 [TC 开发计划 0.0.53](TC开发计划-0.0.53.md)。
- 实现契约见 [TC 编译性能架构与算法复杂度设计 0.0.53](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md)。
- 本文规定验收义务，不构成实现证据；当前状态为规划中，不声明 PASS。

## 1. 验收原则

1. **证据优先**：文档、manifest 和 schema 只证明形状，不证明产品行为。
2. **独立 Oracle**：操作计数模型、语义对拍和产物解码不得由被测实现自我生成。
3. **失败关闭**：缺失、损坏、错序、超限或身份不匹配均不得通过。
4. **零可观察回归**：首诊、诊断顺序、IR、trap、stdout、提交、调试和产物确定性优先于性能收益。
5. **无 SKIP**：未实现项不计入交付；条件项必须明确 completed 或 not_applicable。
6. **不可变 tag**：通过证据的 annotated rollback tag 必须精确指向 evidence commit。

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

| ID | 契约 | 主要 Oracle | 证据 | 判定 |
| --- | --- | --- | --- | --- |
| G16c-AC01 | PhaseSpec、fixture、指标和正式门槛冻结 | schema/manifest 校验器 | PhaseSpec SHA、fixture SHA、工具链身份 | 硬 |
| G16c-AC02 | SEM 成员索引保留首成员、源序和诊断行为 | 独立名称解析对拍 | 单元、重复成员/import fixture | 硬 |
| G16c-AC03 | 局部索引与 stmt→local 保留可见性和首声明 | 独立作用域模型 | 参数/变量/常量/重复名称 fixture | 硬 |
| G16c-AC04 | CT/IR 函数与静态对象映射身份正确 | 冻结 IR 身份对拍 | 函数 ID、object ID、跨模块引用 | 硬 |
| G16c-AC05 | AOT source-file 动态表在 255/256/257 正确 | 独立产物解码 | 三后端 asm/elf、trap/location | 硬 |
| G16c-AC06 | 热路径操作计数符合冻结复杂度预算 | 操作计数探针 | B0/B1/B2/B3/Bfc 报告 | 硬 |
| G16c-AC07 | 索引内存、分配和复制符合冻结预算 | 私有统计探针 | arena peak、allocation、copied bytes | 硬 |
| G16c-AC08 | 普通小程序不回退 | 配对 B0/Bf | 时间审查带/失败带、内存 | 硬 |
| G16c-AC09 | 语义、诊断、IR、产物、调试和确定性零回归 | conformance、差分、GDB、确定性 | CTest/JUnit、逐字节比较 | 硬 |
| G16c-AC10 | 负向变异全部杀死 | mutation harness | 每个变异的 killed 证据 | 硬 |
| G16c-AC11 | 完整 CTest、对抗、发布审计和 closeout 通过 | 现有门禁 | 日志、JUnit、closeout 记录 | 硬 |
| G16c-AC12 | 证据 bundle 完整且 gate tag 精确绑定 | evidence validator | schema、SHA、tag/commit | 硬 |

## 4. 硬门槛与观测项

### 4.1 硬门槛

M0 必须冻结：

- 每类热路径的操作计数上限或复杂度模型；
- 索引 `nallocations`、`copied_bytes`、`peak_bytes` 上限；
- 普通小程序内存和时间审查带/失败带；
- AOT source-file 255/256/257 的预期结果；
- 每个门槛的 metric ID、fixture ID、profile、构建身份和判定方向。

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

## 6. 负向变异

至少执行：

1. 删除成员索引插入。
2. 同名成员覆盖首索引。
3. 局部索引忽略可见性。
4. `stmt_to_local` 偏移一位。
5. IRGen 局部索引暴露当前声明。
6. CT parse→retained 映射错位。
7. IR function ID 使用错误模块。
8. static object 返回相邻对象。
9. source-file hash 返回错误有序下标。
10. source-file 表恢复固定 256 上限。
11. hash 扩容依赖遍历顺序。
12. 索引 OOM 后继续发布部分产物。

每个变异必须记录目标源码、测试入口、killed 结果和证据 SHA-256。

## 7. 通过、失败与 N/A

### 7.1 通过

- AC01–AC12 全部满足；
- 无 SKIP；
- 所有测试 `pass`；
- 所有变异 `killed=true`；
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

measurement 以 `(kind, fixture_id)` 为唯一键；报告 schema 为 `tc-frontend-performance-v1`；证据 schema 为 `tc-g16c-evidence-v1`。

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
- [ ] AC01–AC12 均有真实证据。
- [ ] 负向变异全部杀死。
- [ ] 无 SKIP，条件项记录完整。
- [ ] 完整 CTest、对抗、closeout、发布审计通过。
- [ ] 证据 bundle 逐文件哈希和 schema 通过。
- [ ] annotated gate tag 精确指向 evidence commit。
- [ ] G17 仅在 G16c 通过后启动。
