# 0.0.53 G16c M2 当前记录

## 结论与范围

M2 已实现 SEM 临时成员索引、结构体字段索引、SEM/retained const/static 声明直接映射、CT
函数/声明/局部结果映射、IR 函数 ID/静态对象映射、SEM/IRGen 标签索引与 IMPORT 名称冲突预检
索引。成员、字段、CT、IR 与标签热路径不再依赖无界线性扫描；首项、可见性、诊断顺序、CT
缓存身份和冻结 IR 身份保持不变。

证据等级：E3（真实编译器、聚焦单元、独立操作计数模型与 B2 报告）；完整回归为 E4。G16c
尚未 PASS，M3/M4 仍未完成。

## 实现与证据入口

- `src/frontend/name_index.h`：确定性开放寻址名称索引、已知容量预分配与统计接线。
- `src/frontend/sem.c`：成员/字段/标签索引、声明直接映射、retained 索引容量收紧与 IMPORT 预检。
- `src/frontend/ct.c`：parse→retained 函数映射、模块声明→CT slot、CT 局部名称与 statement 映射。
- `src/frontend/irgen.c`：模块函数 ID、静态对象 ID 直接映射与 label 名称索引。
- `frontend.performance_unit`：真实产品探针验证成员、字段、CT、IR、标签索引与直接映射计数。
- `sem.unit`、`ct.unit`、`ir.unit`、`frontend.memory_lifecycle`：语义、CT/IR 身份与生命周期回归。
- `adversarial.frontend_member_index`：17 个固定产品对抗用例。
- `adversarial.mutation`：5 个 M2 源码变异。
- `frontend.performance_scale`、`frontend.performance_reproducible`、`frontend.performance_time`：B2 报告。

## 当前结果

| 指标 | 结果 | 冻结上限 |
| --- | ---: | ---: |
| `FP-CALL-40` member lookup operations | 95,628 | 1,778,992 |
| `FP-STRUCT-40` field lookup operations | 3,252 | 26,016 |
| `FP-CTLOCAL-40` CT local lookup operations | 1,725 | 4,096 |
| `FP-CALL-40` function lookup operations | 18,531 | 148,248 |
| `FP-TOP-40` CT value lookup operations | 8,728 | 8,728 |
| `FP-TOP-40` static lookup operations | 994 | 994 |
| `FP-SWITCH-40` label lookup operations | 621,412 | 2,142,176 |
| `FP-CALL-40` index build operations | 380,644 | 395,376 |
| `FP-CALL-40` index allocations | 18,558 | 24,788 |
| `FP-CALL-40` index copied bytes | 0 | 1,585,600 |
| `FP-CALL-40` index peak bytes | 1,325,080 | 1,597,888 |

- B2 deterministic_core：40/40 fixture 通过，11/11 阶段阈值通过。
- B2 重复确定性：通过。
- B2 observational_full：通过。
- M2 产品对抗：17/17 通过。
- M2 源码变异：5/5 杀死。
- ASan/UBSan 聚焦：7/7 通过。
- 完整 CTest：184/184 通过；全套对抗 CTest：26/26 通过；注册源码变异：87/87 杀死。
- closeout 静态检查：51/51 通过。

## 墙钟时间观测

B0（0.0.52 实现基线）与 B2 使用同一 Clang 23.1.5、工具链、fixture manifest 和
`aarch64-linux-user` profile。查询密集大负载的墙钟时间明显下降：`FP-CALL-40` 为
1167.55 ms → 324.33 ms（3.60x），`FP-FUN-40` 为 822.52 ms → 245.52 ms（3.35x）。

全量 40 个 fixture 中，33 个总操作数下降，但只有 11 个墙钟时间下降，29 个回退；墙钟速度
中位数为 0.92x，几何均值为 1.04x。`FP-COMMENT-40`、`FP-IMPORT-256` 与 CT 局部负载出现
固定索引建设开销，`FP-SMALL` 中位数增加约 1.88 ms，但 CLI arena peak 保持 196,608 B。

因此 M2 只声明算法复杂度和查询密集大负载的收益，不声明全场景墙钟编译时间提升。时间仍为
observational 项；M4/Bfc 须进行配对 B0/B2 A/B 计时、固定开销剖析与必要优化后，才能形成
G16c 整体性能结论。

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.53 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake -S . -B .tmp/build-0.0.53-time -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=OFF
cmake --build .tmp/build-0.0.53
cmake --build .tmp/build-0.0.53-time
ctest --test-dir .tmp/build-0.0.53 --output-on-failure \
  -R '^(frontend\.performance_unit|sem\.unit|ct\.unit|ir\.unit|frontend\.memory_lifecycle|adversarial\.frontend_(local_index|member_index|performance))$'
python3 tests/tools/frontend_performance_reports.py \
  --build-dir .tmp/build-0.0.53 --phase B2 --report-kind deterministic_core \
  --check-thresholds --output-dir .tmp/frontend-performance-b2 \
  --work-dir .tmp/frontend-performance-b2-work
python3 tests/adversarial/mutation_test.py --jobs 2 \
  --only g16c-m2-sem-member-index-omission \
  --only g16c-m2-sem-field-index-omission \
  --only g16c-m2-ct-decl-map-offset \
  --only g16c-m2-irgen-function-map-omission \
  --only g16c-m2-irgen-label-index-omission
ctest --test-dir .tmp/build-0.0.53 --output-on-failure -j2
python3 tests/closeout.py --build-dir .tmp/build-0.0.53 --phase static
```

## 负向覆盖与当前限制

- `g16c-m2-sem-member-index-omission`：删除临时成员索引插入，固定产品对抗用例杀死。
- `g16c-m2-sem-field-index-omission`：删除字段索引插入，有效字段访问对抗用例杀死。
- `g16c-m2-ct-decl-map-offset`：CT 声明映射偏移一位，固定产品对抗用例杀死。
- `g16c-m2-irgen-function-map-omission`：IR 函数 ID 映射留空，多模块调用对抗用例杀死。
- `g16c-m2-irgen-label-index-omission`：省略 IRGen label 索引插入，前向标签对抗用例杀死。
- 32 位宿主未验证；W32/W64 target 回归已执行。
- AOT 动态 source-file 表属于 M3；全套 G16c 变异、证据 bundle 与 gate tag 属于 M4。
