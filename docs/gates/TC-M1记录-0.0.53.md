# 0.0.53 G16c M1 当前记录

## 结论与范围

M1 已实现 SEM 与 IRGen 的局部名称索引、SEM statement→local 直接映射和 B1 性能报告。局部查找不再依赖无界线性扫描；参数可见性、声明后可见、首声明、重复名称诊断和冻结 IR 身份保持不变。

证据等级：E3（真实编译器、聚焦单元、独立操作计数模型与 B1 报告）；完整 CTest 为 E4。G16c 尚未 PASS；M1 阶段时 M2/M3 未完成，当前 M2 已实施，M3/M4 待完成。

## 实现与证据入口

- `src/frontend/sem.c`：`SemLocalIndex`、`stmt_to_local`、`lookup_local`/`local_slot` 索引化。
- `src/frontend/irgen.c`：`UnitBuild` 局部名称索引与 `find_local` 索引化。
- `src/frontend/name_hash.h`：SEM/IRGen 共享确定性名称 hash。
- `frontend.performance_unit`：真实产品探针验证 SEM/IRGen 局部索引、直接映射与统计计数。
- `sem.unit`、`ir.unit`：声明前引用、初始化自引用、重复名称、参数可见性及 W32/W64 IR 身份。
- `frontend.performance_scale`、`frontend.performance_reproducible`、`frontend.performance_time`：B1 规模、重复确定性与观测报告。
- `adversarial.frontend_local_index`：11 个固定产品对抗用例，覆盖可见性、重复名称、参数、强制 hash 碰撞/扩容、statement 链与 W32/W64 IR 身份。

## 当前结果

| 指标 | 结果 |
| --- | ---: |
| `FP-CALL-40` 局部查找操作 | 221,136 |
| B1 冻结上限 | 4,842,817 |
| B1 deterministic_core | 40/40 fixture 通过 |
| B1 重复确定性 | 通过 |
| B1 observational_full | 通过 |
| `FP-SMALL` CLI arena peak | 196,608 B（与 B0 相同） |
| 完整 CTest | 183/183 通过 |
| 当前注册 CTest | 183（统计构建） |
| 全套对抗 CTest | 25/25 通过（含 1 项 fixture setup） |
| 源码变异 | 3/3 杀死 |
| closeout | 51/51 通过 |

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.53 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.53
ctest --test-dir .tmp/build-0.0.53 --output-on-failure \
  -R '^(frontend\.performance_unit|sem\.unit|ir\.unit|toolchain\.frontend_performance_.*|frontend\.performance_.*|adversarial\.frontend_(local_index|performance))$'
python3 tests/adversarial/frontend_local_index_adversary.py \
  --tc-vm .tmp/build-0.0.53/src/driver/tc-vm
python3 tests/adversarial/mutation_test.py --jobs 2 \
  --only g16c-m1-sem-local-visibility \
  --only g16c-m1-sem-statement-map-offset \
  --only g16c-m1-irgen-local-index-omission
python3 tests/tools/frontend_performance_reports.py \
  --build-dir .tmp/build-0.0.53 --phase B1 --fixture FP-CALL-40 \
  --report-kind deterministic_core --check-thresholds \
  --output-dir .tmp/frontend-performance-b1 \
  --work-dir .tmp/frontend-performance-b1-work
```

## 负向覆盖与当前限制

- `g16c-m1-sem-local-visibility`：删除 SEM 可见性检查，固定产品对抗用例杀死。
- `g16c-m1-sem-statement-map-offset`：statement 映射偏移一位，固定产品对抗用例杀死。
- `g16c-m1-irgen-local-index-omission`：省略 IRGen 局部索引插入，固定产品对抗用例杀死。
- 其余 G16c 源码变异仍由 M4 统一记录；M1 不声明 G16c PASS。
- 32 位宿主未验证；W32/W64 target 回归已执行。
