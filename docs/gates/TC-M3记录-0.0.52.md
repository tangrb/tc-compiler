# TC 0.0.52 M3 当前记录

## 结论与范围

M3 实现前端生命周期分层与 retained index：compilation、SEM scratch、function scratch、CT、IR builder 与冻结 IR arena 分离；SEM 发布稳定 member 索引后释放 scratch；CT 结果在 IR 冻结后复制到 compilation arena；IR 全部数组、字符串、operand field path、raw asm aux 与 init image 深度冻结后释放 builder/CT；ParseArena 在最后消费者完成后释放。语言语义、诊断集合、冻结 IR 和目标运行时不变。

证据等级：E4（生命周期单测、直接 API、B3 探针、完整回归、50 轮对抗与 closeout）。回滚点为 `m3-v0.0.52`。G16a 当前修复候选 `2da89b2f` 本地复验通过，正式 CI/签名证据与纠正 gate tag 尚未生成，见 [G16a 记录](TC-G16a门禁报告-0.0.52.md)；G16b 尚未验收，M4–M5 未完成。

## 证据入口

- `frontend.memory_lifecycle`：SEM-only/完整分析的 arena 释放、retained lookup、CT image、IR 深度所有权、IR copied-byte 下界与 `parse_other` 遥测。
- `frontend.memory_baseline`：FM-00/FM-SMALL B3 deterministic_core 与冻结门槛。
- `oom.unit`、`ct.unit`、`ir.unit`、`sem.unit`：失败原子性、CT 查询、IR 冻结与 SEM 回归。
- `adversarial.frontend_memory_lifecycle`：10 类攻击 × 5 种 profile/模式变体，共 50 轮独立审查。
- `adversarial.mutation`：retained 索引、scratch/CT/builder 释放、CT image 借用、IR 浅冻结与 ParseArena 提前释放负向变异。

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52 -j 4
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(frontend\.memory_lifecycle|frontend\.memory_baseline|oom\.unit|ct\.unit|ir\.unit|sem\.unit)$'
python3 tests/tools/frontend_memory_baseline.py --build-dir .tmp/build-0.0.52 \
  --phase B3 --fixture FM-00 --output .tmp/frontend_memory/B3-FM-00.json \
  --repeat 2 --verify-repeat --check-thresholds
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^adversarial\.frontend_memory_lifecycle$'
ctest --test-dir .tmp/build-0.0.52 --output-on-failure -R '^adversarial\.mutation$'
```

## 当前结果

- FM-00 B3 SEM arena peak：4,574,432 B；门槛 10,485,760 B。
- FM-00 B3 CLI arena peak：49,412,080 B；门槛 62,914,560 B。
- FM-SMALL B3 CLI arena peak：196,608 B，与 B0 一致。
- `frontend.memory_lifecycle`：通过。
- 50 轮生命周期对抗：通过。
- 当前 G16a ASan/UBSan 聚焦 8/8（另 1 项 fixture setup）与 50 轮生命周期对抗：通过。
- 源码/证据变异与完整回归的当前结果见 [G16a 记录](TC-G16a门禁报告-0.0.52.md)。

## 当前限制

- 32 位宿主未验证；W32 为 target profile 回归。
- retained index 为每模块确定性开放寻址表，不参与输出顺序。
- CT 稳定结果随 compilation 保留；求值 arena 在 IR 冻结后释放。
- 既有 `gate-v0.0.52-g16a` 指向 `f3dcee3`，是当前候选祖先；当前候选的正式冻结 tag 与签名证据尚未生成。G16b 尚未验收。
