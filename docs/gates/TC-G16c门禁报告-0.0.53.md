# TC G16c 门禁报告（0.0.53）

## 结论与范围

**G16c PASS。** G16c M0–M4 已完成，evidence commit 为 `e621cff205be8a2de8d06ea7168119e97de58d0d`，annotated rollback tag 为 `gate-v0.0.53-g16c`。语言语义、诊断集合、冻结 IR、公共 ABI 与目标产物保持不变。

- 已交付编译性能架构、确定性 fixture/报告、前端局部/成员/字段/CT/IR/标签索引，以及三后端动态有序 source-file 表和确定性 hash。
- M3 已冻结：固定 256 文件上限已移除，容量耗尽映射为 OOM/70，失败不发布部分产物；四 profile 的 source-file 顺序、trap/location 引用、重复与跨根确定性均有产品测试覆盖。
- M4 已交付 Bfc 全规模报告、9 类操作计数拟合、B0/Bfc 配对内存/时间观测、`G16c-MUT-01`–`G16c-MUT-16` 正式变异证据，以及 G16c evidence bundle 生成/语义校验工具。
- 干净候选提交上非对抗 acceptance 162/162、gates 28/28、closeout 51/51、ASan/UBSan 15/15 通过；正式变异 16/16 killed，AC01–AC12 全部 pass。
- G16c 是 G17 标准库实现的强制前置；R1/`v0.0.52` 范围不变，G16c 纳入 R2。

## 证据入口

| 范围 | 入口 |
| --- | --- |
| 规范与机器可读契约 | [详细设计](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md)、[开发测试计划](../plans/TC开发计划-0.0.53.md)、[PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json)、[验收方案](../plans/TC-G16c验收方案-0.0.53.md) |
| Fixture 与边界 | [fixture manifest](../../tests/fixtures/frontend_performance/manifest.json)、[boundary manifest](../../tests/fixtures/frontend_performance/boundary/manifest.json)、`toolchain.frontend_performance_contract`、`toolchain.frontend_performance_fixtures` |
| 前端索引与直接映射 | `frontend.performance_unit`、`sem.unit`、`ct.unit`、`ir.unit`、`adversarial.frontend_local_index`、`adversarial.frontend_member_index` |
| AOT source-file 表 | `aot.unit`、`oom.unit`、`frontend.performance_source_files`、`adversarial.frontend_source_file` |
| 性能报告与对抗 | `frontend.performance_scale`、`frontend.performance_time`、`frontend.performance_reproducible`、`frontend.performance_final`、`adversarial.frontend_performance`、`adversarial.frontend_performance_mutations`、`adversarial.mutation` |
| 证据 bundle | `toolchain.frontend_performance_evidence`、`tests/tools/frontend_performance_evidence.py`、`.tmp/g16c-evidence-pass/evidence.json`、`.tmp/g16c-reports/Bfc/final.json`、`.tmp/g16c-mutations/mutations.json` |
| 证据 schema | [前端性能 PhaseSpec](schemas/frontend-performance-phase-spec.schema.json)、[前端性能报告](schemas/frontend-performance-report.schema.json)、[fixture manifest](schemas/frontend-performance-fixture-manifest.schema.json)、[boundary manifest](schemas/frontend-performance-boundary-manifest.schema.json)、[G16c evidence](schemas/g16c-evidence.schema.json) |

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.53 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake -S . -B .tmp/build-0.0.53-time -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=OFF
cmake --build .tmp/build-0.0.53
cmake --build .tmp/build-0.0.53-time
python3 tests/tools/frontend_performance_fixtures.py --check
python3 tests/tools/frontend_performance_boundary_fixtures.py --check
python3 tests/tools/frontend_performance_model.py --selftest
python3 tests/tools/frontend_performance_contract.py --check
ctest --test-dir .tmp/build-0.0.53 --output-on-failure \
  -R '^(frontend\.performance_unit|sem\.unit|ct\.unit|ir\.unit|oom\.unit|frontend\.memory_lifecycle|toolchain\.frontend_performance_.*|frontend\.performance_.*|adversarial\.frontend_(local_index|member_index|source_file|performance.*))$'
python3 tests/tools/frontend_performance_reports.py \
  --build-dir .tmp/build-0.0.53 --phase B2 --report-kind deterministic_core \
  --check-thresholds --output-dir .tmp/frontend-performance-b2 \
  --work-dir .tmp/frontend-performance-b2-work
python3 tests/tools/frontend_performance_reports.py \
  --build-dir .tmp/build-0.0.53 --phase B3 --fixture FP-IMPORT-256 \
  --profile aarch64-linux-user --report-kind deterministic_core \
  --check-thresholds --output-dir .tmp/frontend-performance-b3 \
  --work-dir .tmp/frontend-performance-b3-work
ctest --test-dir .tmp/build-0.0.53 --output-on-failure \
  -R '^(frontend\.performance_final|adversarial\.frontend_performance_mutations)$'
ctest --test-dir .tmp/build-0.0.53 --output-on-failure -j2
python3 tests/closeout.py --build-dir .tmp/build-0.0.53
python3 tests/tools/frontend_performance_evidence.py generate \
  --build-dir .tmp/build-0.0.53 --time-build-dir .tmp/build-0.0.53-time \
  --reports-dir .tmp/g16c-reports --mutations-dir .tmp/g16c-mutations \
  --acceptance-dir .tmp/g16c-acceptance --asan-build-dir .tmp/build-asan \
  --asan-log .tmp/g16c-asan.log --asan-junit .tmp/g16c-asan.xml \
  --output-dir .tmp/g16c-evidence --rollback-tag gate-v0.0.53-g16c
python3 tests/tools/frontend_performance_evidence.py verify --bundle .tmp/g16c-evidence
```

## 当前限制

- 本地 G16c gate 已关闭；正式 R2 Release 仍须按发布流程生成签名的 candidate/ASan evidence，并验证 gate tag 为最终 Release 候选提交的祖先。
- Passing evidence 绑定干净工作树、完整测量矩阵、16 项 killed 变异、51 项 closeout 与精确指向 evidence commit 的 annotated gate tag。
- 墙钟时间只作观测，不声明全场景编译时间提升；Bfc 保留配对计时、内存、原始样本与规模拟合。
- 32 位宿主未验证；W32/W64 target 回归已执行。
