# TC 0.0.52 M1 当前记录

## 结论与范围

M1 完成 Parse 热点瘦身：token chunk、四内联项 SmallVec、parse tagged union、body/fields 独立 scratch 与精确冻结、唯一名称 intern、raw asm 文本/行跨度所有权、IRGen consts 容量修复，以及驱动预检逐行 token arena 回收和有界 fd 重开。语言语义、诊断集合、冻结 IR 与目标运行时不变。

证据等级：E3（产品探针与单元/差分测试）；完整回归、对抗与 closeout 为 E4。

## 证据入口

- `frontend.memory_unit`：SmallVec/ChunkVec 边界、精确冻结失败原子性、字符串 intern、token 跨 chunk、parse union 与 source/token/raw asm 生命周期。
- `frontend.memory_baseline`：FM-00/FM-SMALL B1 deterministic_core 与冻结门槛。
- `frontend.memory_preflight_fd`：低 `RLIMIT_NOFILE` 下诊断与有效 AOT 产物一致。
- `adversarial.frontend_memory`、`adversarial.mutation`：契约失败关闭与关键源码变异。

## 当前结果

| 指标 | 结果 |
| --- | ---: |
| parse arena peak | 23,263,216 B |
| CLI arena peak | 88,025,248 B |
| builder copied bytes | 16,239,167 B（相对 B0 下降 64.46%） |
| 前端 allocation count | 76 |
| `TcParseArg` / `TcParseConstInit` / `TcParseStmt` | 184 / 224 / 424 B |
| FM-SMALL CLI arena peak | 196,608 B（与 B0 相同） |

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52 -j 4
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(frontend\.memory_unit|frontend\.memory_baseline|frontend\.memory_preflight_fd|frontend\.memory_stats_isolation|adversarial\.frontend_memory)$'
python3 tests/tools/frontend_memory_baseline.py \
  --build-dir .tmp/build-0.0.52 --phase B1 --fixture FM-00 \
  --output .tmp/frontend_memory/B1.json --repeat 2 --verify-repeat --check-thresholds
```

## 当前限制

- 宿主通用 arena 从 64 KiB 分块增长；ConstructScratchArena 从 4 KiB 几何增长至 1 MiB；`TC_TARGET_RUNTIME` 保持固定块策略与布局。
- token arena 在 parse 返回时释放；SEM/CT/IR 的 retained index 与早期释放属于 M3。
- 驱动预检 allocation-count 正式门槛属于 M3。
- 32 位宿主未验证；W32/W64 target 回归保持必选。
