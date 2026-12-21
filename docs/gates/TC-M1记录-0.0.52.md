# TC 0.0.52 M1 当前记录

## 结论与范围

M1 已实现 Parse 热点瘦身：token chunk、四内联项 SmallVec、parse tagged union、body/fields
独立 scratch 与精确冻结、唯一名称 intern、raw asm 文本/行跨度所有权、IRGen consts 容量修复，
以及驱动预检逐行 token arena 回收。语言语义、诊断集合、冻结 IR 与目标运行时不变。

证据等级：E3（真实产品探针与单元/差分测试）；负向变异由 `adversarial.mutation` 执行。
G16a/G16b 尚未验收，M2–M5 未实现。

## 证据入口

- `frontend.memory_unit`：SmallVec 0/1/4/5、ChunkVec 255/256/257、精确冻结失败原子性、
  字符串 intern、token 跨 chunk、union 错误 kind 断言与 source/token/raw asm 生命周期。
- `frontend.memory_baseline`：FM-00 deterministic_core 重复一致，B1 冻结门槛通过。
- `adversarial.frontend_memory`、`adversarial.mutation`：契约失败关闭与 M1 源码变异。
- 既有 `frontend.unit`、`sem.unit`、`ct.unit`、`ir.unit`、`oom.unit` 与完整回归套件。
- 当前统计构建完整验证：CTest 165/165、对抗 21/21、源码变异 36/36、acceptance gates 22/22、closeout 51/51。

FM-00 B1（aarch64-linux-user、Release、私有统计构建）：

| 指标 | 结果 |
| --- | ---: |
| parse arena peak | 22,210,816 B |
| CLI arena peak | 88,025,248 B |
| builder copied bytes | 16,235,351 B（相对 B0 下降 64.47%） |
| 前端 allocation count | 68 |
| `TcParseArg` / `TcParseConstInit` / `TcParseStmt` | 184 / 224 / 424 B |
| FM-SMALL CLI arena peak | 196,608 B（与 B0 相同） |

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52 -j 4
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(frontend\.memory_unit|frontend\.memory_baseline|adversarial\.frontend_memory)$'
python3 tests/tools/frontend_memory_baseline.py \
  --build-dir .tmp/build-0.0.52 --phase B1 --fixture FM-00 \
  --output .tmp/frontend_memory/B1.json --repeat 2 --verify-repeat --check-thresholds
```

## 当前限制

- 宿主 arena 使用分块增长；`TC_TARGET_RUNTIME` 保持原有固定块策略与布局。
- token/parse scratch 在 parse 返回时释放；SEM/CT/IR 的 retained index 与早期释放属于 M3。
- 驱动预检已逐行回收，但预检 allocation-count 正式门槛属于 M3。
- 32 位宿主仍未验证；W32/W64 target 回归保持必选。
