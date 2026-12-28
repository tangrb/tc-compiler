# TC G16c 门禁报告（0.0.53）

## 结论与范围

**G16c 尚未 PASS。** M0 已冻结，M1 已实施，M2 已冻结；M3/M4 与最终门禁仍未完成。语言语义、诊断集合、冻结 IR、公共 ABI 与目标产物保持不变。

- M0：40 个规模 fixture、17 个语义边界 fixture、80 份 B0 报告、15 个正式门槛、24 个热点接线检查与 PhaseSpec 已冻结。
- M1：SEM/IRGen 局部名称索引、SEM statement→local 直接映射与 B1 报告已实现。
- M2：SEM 成员/字段/声明映射、CT 函数/声明/局部映射、IR 函数/静态对象映射、标签索引与 IMPORT 冲突预检已冻结，冻结提交为 `7323c28918dd224bea0194378eb72227a7bc4875`。
- M3：AArch64/ARM32/RISC-V32 动态 source-file 表仍待实现。
- M4：配对性能验证、PhaseSpec 正式变异证据、证据 bundle 与 gate tag 仍待完成。

## 阶段范围

| 阶段 | 当前范围 | 主要证据 |
| --- | --- | --- |
| M0 | 编译性能架构、热点分类、fixture/B0、正式阈值、PhaseSpec 与失败关闭验证器 | `toolchain.frontend_performance_contract`、`toolchain.frontend_performance_fixtures`、`frontend.performance_*`、`adversarial.frontend_performance` |
| M1 | SEM/IRGen 局部索引、statement 直接映射、可见性与首声明保持 | `frontend.performance_unit`、`sem.unit`、`ir.unit`、`adversarial.frontend_local_index` |
| M2 | 成员/字段/声明/CT/IR/标签映射、IMPORT 预检与 B2 | `frontend.performance_unit`、`sem.unit`、`ct.unit`、`ir.unit`、`adversarial.frontend_member_index`、`adversarial.mutation` |

## 当前结果

- B2 deterministic_core：40/40 fixture 通过，11/11 阶段阈值通过。
- B2 重复确定性与 observational_full：各 40/40 报告通过。
- M2 产品对抗：34/34 通过。
- M2 源码变异：14/14 杀死。
- 完整 CTest：184/184 通过。
- 全套对抗选择：26/26 通过（25 个对抗入口加 1 个 fixture setup）。
- 注册源码/证据变异：96/96 杀死。
- ASan/UBSan 聚焦：7/7 通过。
- M2 富集 OOM 故障注入：通过，失败时无部分 IR。
- closeout 静态检查：51/51 通过。

## M2 冻结

- 冻结提交：`7323c28918dd224bea0194378eb72227a7bc4875`；证据生成时工作区干净。
- 身份：source tree `a81f2c02e81e0c61af2fbfa9e05809e8887e32b2f225a4c3c258757a8802ab53`，统计二进制 `1cf95e00a8414e5aaa8ea48d019b741768ba2f6d99918f7d7d8b4e8a86660d6c`，Stats OFF 二进制 `0d6103f9b15e2c9496b900c7afe8db41a570a10107ab5ffe4fa83174b806e445`。
- B2 deterministic_core、reproducible 与 observational_full 各 40 份报告均绑定冻结提交；11 项 B2 阶段阈值全部通过。

| 指标 | 观测值 | 冻结上限 |
| --- | ---: | ---: |
| member lookup operations | 95,628 | 1,778,992 |
| field lookup operations | 3,252 | 26,016 |
| CT local lookup operations | 1,725 | 4,096 |
| function lookup operations | 18,531 | 148,248 |
| CT value lookup operations | 8,728 | 8,728 |
| static lookup operations | 994 | 994 |
| label lookup operations | 621,412 | 2,142,176 |
| index build operations | 380,644 | 395,376 |
| index allocations | 18,558 | 24,788 |
| index copied bytes | 0 | 1,585,600 |
| index peak bytes | 1,325,080 | 1,597,888 |

## 证据入口

- [详细设计](../designs/TC编译性能架构与算法复杂度设计-0.0.53.md)
- [开发测试计划](../plans/TC开发计划-0.0.53.md)
- [PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json)
- [G16c 验收方案](../plans/TC-G16c验收方案-0.0.53.md)
- [fixture manifest](../../tests/fixtures/frontend_performance/manifest.json)
- [boundary manifest](../../tests/fixtures/frontend_performance/boundary/manifest.json)
- `toolchain.frontend_performance_contract`、`toolchain.frontend_performance_fixtures`
- `frontend.performance_unit`、`frontend.performance_scale`、`frontend.performance_time`、`frontend.performance_reproducible`
- `adversarial.frontend_local_index`、`adversarial.frontend_member_index`、`adversarial.frontend_performance`、`adversarial.mutation`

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
  -R '^(frontend\.performance_unit|sem\.unit|ct\.unit|ir\.unit|oom\.unit|frontend\.memory_lifecycle|toolchain\.frontend_performance_.*|frontend\.performance_.*|adversarial\.frontend_(local_index|member_index|performance))$'
python3 tests/tools/frontend_performance_reports.py \
  --build-dir .tmp/build-0.0.53 --phase B2 --report-kind deterministic_core \
  --check-thresholds --output-dir .tmp/frontend-performance-b2 \
  --work-dir .tmp/frontend-performance-b2-work
python3 tests/adversarial/mutation_test.py --jobs 2
ctest --test-dir .tmp/build-0.0.53 --output-on-failure -j2
python3 tests/closeout.py --build-dir .tmp/build-0.0.53 --phase static
```

## 当前限制

- AOT 动态 source-file 表属于 M3；G16c 必须等待 M3/M4 完成后才能判定 PASS。
- PhaseSpec 冻结的 `G16c-MUT-01`–`G16c-MUT-16` 正式变异证据、证据 bundle 与 gate tag 属于 M4；当前 14 个 M2 定向源码变异属于阶段补充覆盖。
- 墙钟观测混合，不声明全场景编译时间提升；M4/Bfc 须完成配对计时与固定开销优化。
- 32 位宿主未验证；W32/W64 target 回归已执行。
