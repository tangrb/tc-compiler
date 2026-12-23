# TC 0.0.52 M2 当前记录

## 结论与范围

M2 已冻结 SEM DI 稀疏化：可达 `var` 候选过滤、参数不占位、线性 CFG 快速路径、256 候选分块 in/out pool、虚拟诊断 sequence 有序插入、4096 上限与 OOM 优先级，以及 candidate/block/pool/linear 遥测。语言语义、诊断集合、冻结 IR 和目标运行时不变。

证据等级：E3（W64/W32 产品对拍与 B2 探针）；完整回归与对抗为 E4。回滚点为 `m2-v0.0.52`。G16a 当前修复候选 `2da89b2f` 本地复验通过，正式 CI/签名证据与纠正 gate tag 尚未生成，见 [G16a 记录](TC-G16a门禁报告-0.0.52.md)；G16b 尚未验收。

## 证据入口

- `frontend.memory_di`、`frontend.memory_di_w32`：独立数据流参考模型、21 个语义/规模/上限场景与 64 个固定种子生成式场景、W64/W32 对拍。
- `frontend.memory_baseline`：FM-00 B2 deterministic_core、时间双阈值与正式门槛。
- `oom.unit`：300 候选 DI 压力源码逐分配点失败注入。
- `contract.unit`：诊断有序插入、非法记录与 OOM。
- `adversarial.frontend_memory`、`adversarial.mutation` 与完整对抗套件。

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52 -j 4
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(frontend\.memory_di|frontend\.memory_di_w32|frontend\.memory_baseline|oom\.unit|contract\.unit)$'
python3 tests/tools/frontend_memory_di.py --build-dir .tmp/build-0.0.52 \
  --require-m2 --fuzz-count 64 --output .tmp/frontend_memory/B2-di-w64.json
python3 tests/tools/frontend_memory_di.py --build-dir .tmp/build-0.0.52 \
  --profile arm32-baremetal --require-m2 --fuzz-count 64 \
  --output .tmp/frontend_memory/B2-di-w32.json
python3 tests/tools/frontend_memory_baseline.py --build-dir .tmp/build-0.0.52 \
  --phase B2 --fixture FM-00 --output .tmp/frontend_memory/B2-FM-00.json \
  --repeat 2 --verify-repeat --check-thresholds
```

## 当前结果

- FM-00 B2 SEM arena peak：4,574,432 B；门槛 10,485,760 B。
- FM-00 B2 CLI arena peak：49,412,080 B；门槛 83,886,080 B。
- FM-SMALL B2 CLI arena peak：196,608 B，与 B0 一致。
- B2 时间双阈值通过，无审查或失败带告警。
- M2 DI：W64/W32 各 85 场景通过；4095/4096/4097 返回码为 1/1/71。
- M2 阶段的完整回归计数已由 G16a 最终复验取代；当前结果见 [G16a 记录](TC-G16a门禁报告-0.0.52.md)。

## 当前限制

- 32 位宿主未验证；W32 为 target profile 回归。
- block size 固定为 256；256/512/1024 仅影响性能，不改变语义。
- retained index 与早期释放属于 M3。
- 流式 Lexer 是 G16b 条件项，未启动。
