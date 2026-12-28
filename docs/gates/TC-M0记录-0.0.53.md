# 0.0.53 G16c M0 冻结记录

## 结论与范围

M0 已冻结：40 个规模 fixture、17 个语义边界 fixture、80 份 B0 deterministic_core/observational_full 报告、
24 个热点接线检查、15 个正式门槛、PhaseSpec commit 绑定与失败关闭验证器均已落地。
M0 不改变产品语义、诊断、冻结 IR、公共 ABI 或目标产物；G16c 尚未 PASS。

- 证据等级：M0 本地证据为 E1–E4 回归覆盖；G16c 产品索引证据已由 M1/M2 产生，M3/M4 待完成。
- 冻结基线：`04ecda47c7a02a4c998d82b8459b2785df03da9b`；B0 报告从干净工作树生成，绑定源码、工具链、测量脚本与 fixture manifest 哈希。
- 正式门槛：成员/字段/局部/CT 局部/函数/CT 值/静态/标签/source-file 查询、索引构建与资源、
  普通小程序内存不回退；时间仍为观测项。
- 条件项：`streaming_lexer=not_applicable`；B0 注释对照与语义密集报告未证明 Lex/Parse 为主瓶颈。

## 热点分类

| 路径 | 分类 | 阶段 |
| --- | --- | --- |
| SEM `find_member`、`find_struct_field`、`lookup_local`、`local_slot`、`value_member_at` | 本版索引化/直接映射 | M1/M2 |
| SEM `find_label_index`、类型位置标签扫描 | 本版索引化 | M2 |
| SEM IMPORT 名称冲突预检、`body_has_local_named`、`func_has_name` | B0 证明随模块/局部规模超线性，纳入索引化 | M2 |
| CT `ct_find_local_entry`、`value_member`、`func_member_index`、声明/局部结果访问器 | 本版索引化/直接映射 | M2 |
| IRGen `find_local`、`label_index_of`、`func_id_for`、`static_object_for` | 本版索引化/直接映射 | M1/M2 |
| 三后端 source-file 线性表与固定 256 上限 | 本版动态有序表/hash | M3 |
| retained `name_slots` | 复用现有索引；M2 审计增长条件 | M2 |
| 注解、调用参数匹配、结构体布局顺序 | 冻结 fixture 中非主导；继续作为回归观察 | 非本版默认范围 |

B0 独立模型按每个模块复现 retained index 的 insert/grow/rehash/zero-slot/分配/复制/峰值。
M1 独立局部模型按 `sem_name_hash`、16 槽起始容量、75% 装载率和首项保留规则模拟
probe/comparison/扩容；`FP-CALL-40` 的最大探测链为 24，B1 局部操作上限冻结为 4,842,817。
B0 模型记录了按 `module->nretained` 总量增长造成的确定性过度分配；M2 已改为按临时索引的
唯一名称数预分配 retained 容量，在不改变成员顺序与首项语义的前提下收紧该行为。

## 证据入口

- `toolchain.frontend_performance_contract`、`toolchain.frontend_performance_fixtures`
- `frontend.performance_unit`、`frontend.performance_scale`、`frontend.performance_time`、
  `frontend.performance_reproducible`、`adversarial.frontend_performance`
- `tests/tools/frontend_performance_model.py`、`tests/tools/frontend_performance_thresholds.py`
- [PhaseSpec](../plans/TC-PhaseSpec-0.0.53.json)
- [fixture manifest](../../tests/fixtures/frontend_performance/manifest.json)
- [boundary manifest](../../tests/fixtures/frontend_performance/boundary/manifest.json)
- `tests/fixtures/frontend_performance/b0/`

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
  -R '^(toolchain\.frontend_performance_.*|frontend\.performance_.*|adversarial\.frontend_performance)$'
```

## 实际结果与负向验证

- 40/40 fixture 由 `tc-vm --static-only` 接受；代表性格 fixture 由 `tc-aot --emit=asm` 接受。
- 17/17 语义边界 case 通过真实编译器校验；255/256 source-file 接受，257 在 B0 命中固定容量限制。
- deterministic_core 重复样本一致；observational_full 保存全部原始样本、中位数与 CV。
- 最终候选 `475944f4` 完整 CTest **182/182** 通过，closeout **51/51** 通过。
- 契约 selftest 拒绝 8 类缺失/漂移/重复/空阈值/弱证据/观测聚合漂移/热点断接线。
- 对抗入口杀死 report-total、report-profile、saturated-counters、manifest-hash、missing-fixtures、
  empty-thresholds、scale-threshold、reproducible-baseline、time-aggregate、threshold-identity、
  boundary-sentinel 与 wrong-fixture。

## 当前限制

- B0 报告记录 `worktree_dirty=false`；最终候选提交仅更新 PhaseSpec 与报告哈希，不改变被测源码树。
- RSS 使用子进程高水位标记，只进入 observational_full，不作为确定性字段或硬门槛。
- 32 位宿主未验证，不以 W32 target 回归替代。
- M0 只证明冻结契约与 B0 可复现，不证明 M1–M3 索引或 AOT 动态表已实现。

## 准入

可以进入 M1；G17 仍须等待 G16c 完整通过。
