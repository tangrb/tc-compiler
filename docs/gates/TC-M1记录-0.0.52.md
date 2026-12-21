# TC 0.0.52 M1 当前记录

## 结论与范围

M1 已冻结。M1 完成 Parse 热点瘦身：token chunk、四内联项 SmallVec、parse tagged union、body/fields
独立 scratch 与精确冻结、唯一名称 intern、raw asm 文本/行跨度所有权、IRGen consts 容量修复，
以及驱动预检逐行 token arena 回收和有界 fd 重开。Body/fields 使用内联首 chunk 与独立
ConstructScratchArena，冻结后立即释放；默认构建不包含统计字段。语言语义、诊断集合、冻结 IR
与目标运行时不变。

证据等级：E3（真实产品探针与单元/差分测试）；全量回归、对抗与 closeout 为 E4，负向变异由
`adversarial.mutation` 执行。
G16a/G16b 尚未验收，M2–M5 未实现。

## 证据入口

- `frontend.memory_unit`：SmallVec 0/1/4/5、ChunkVec 255/256/257、精确冻结失败原子性、
  内联首 chunk spill、字符串 intern/hash bucket 碰撞、token 跨 chunk、parse union 错误 kind
  断言与 source/token/raw asm 生命周期。
- `frontend.memory_baseline`：直接执行 FM-00 B1 deterministic_core 重复性与冻结门槛。
- `frontend.memory_preflight_fd`：低 `RLIMIT_NOFILE` 下诊断与有效 AOT 产物保持一致。
- `adversarial.frontend_memory`、`adversarial.mutation`：契约失败关闭与 M1 源码变异。
- 既有 `frontend.unit`、`sem.unit`、`ct.unit`、`ir.unit`、`oom.unit` 与完整回归套件。
- 干净实现提交的统计构建完整验证：CTest 166/166、对抗 21/21、源码变异 39/39、acceptance gates 22/22、closeout 51/51。

## 提交与证据身份

- M1 实现提交：`05459148830b471befefea308aacc07b7ab573d5`。
- M1 冻结标签：`m1-v0.0.52`（annotated，指向包含本记录的冻结提交）。
- FM-00 B1：`.tmp/frontend_memory/B1-frozen-FM-00.json`，
  SHA-256 `323dfdbfa94531b24dc670f44bdd5d720bb3c92c38c70f38e3e711ad5dc5267d`。
- FM-SMALL B1：`.tmp/frontend_memory/B1-frozen-FM-SMALL.json`，
  SHA-256 `073cbb58a5d4f9401564c42e213f16ec0addec892b15388c72cd895d5756f788`。
- acceptance gates 身份：`36f24b47dce8335bd2b86808f23fabb0e3e14076bd28e04fd5db3ead5ce9383b`。
- closeout 身份：`d4684f56f6a3ffb0eff855c71f7c71899870cf9f54d2abdc9a5df6c2aa1094bd`。

FM-00 B1（aarch64-linux-user、Release、私有统计构建）：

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
  --output .tmp/frontend_memory/B1-frozen-FM-00.json --repeat 2 --verify-repeat --check-thresholds
python3 tests/tools/frontend_memory_baseline.py \
  --build-dir .tmp/build-0.0.52 --phase B1 --fixture FM-SMALL \
  --output .tmp/frontend_memory/B1-frozen-FM-SMALL.json --repeat 2 --verify-repeat --check-thresholds
```

## 当前限制

- 宿主通用 arena 从 64 KiB 分块增长；ConstructScratchArena 从 4 KiB 几何增长至 1 MiB；
  `TC_TARGET_RUNTIME` 保持原有固定块策略与布局。
- token arena 在 parse 返回时释放；SEM/CT/IR 的 retained index 与早期释放属于 M3。
- 驱动预检已逐行回收，但预检 allocation-count 正式门槛属于 M3。
- 32 位宿主仍未验证；W32/W64 target 回归保持必选。
