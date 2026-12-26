# 0.0.52 M0 基线记录

## 结论与范围

M0 基线已冻结：前端内存测量、正式门槛、四个 fixture、B0 报告、125 组 stdio/终端预检矩阵、PhaseSpec/报告/证据 schema、契约与对抗检查均已落地。M0 不改变产品 CLI、语言语义、冻结 IR 或目标运行时；G16a 结论见 [G16a 记录](TC-G16a门禁报告-0.0.52.md)，G16b 本地收尾完成，Bfb 预算与 M4 N/A 已通过。

## 当前契约

- 证据等级：M0 本地证据为 E1–E3；E4 跨 profile/确定性/对抗/发布证据由 G16a/G16b 全量验收产生。
- 正式门槛由 [PhaseSpec](../plans/TC-PhaseSpec-0.0.52.json) 冻结，覆盖 arena peak、copied bytes、分配次数、结构体尺寸、时间双阈值和 6 GiB CI 内存限制。
- 报告必须匹配冻结 fixture/profile；B0 freeze commit 必须存在且为当前候选祖先；gate rollback tag 另按精确提交绑定校验。
- `deterministic_core` 可重复且不含 RSS/墙钟；`observational_full` 才包含观测字段。
- 统计构建默认关闭，仅用于宿主私有探针和 CI 证据。

## 证据入口

- `toolchain.frontend_memory_contract`
- `toolchain.frontend_memory_fixtures`
- `frontend.memory_baseline`
- `frontend.memory_preflight`
- `frontend.memory_stats_isolation`
- `adversarial.frontend_memory`
- `tests/fixtures/frontend_memory/b0/`

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(toolchain\.frontend_memory_.*|frontend\.memory_.*|adversarial\.frontend_memory)$'
python3 tests/tools/frontend_memory_baseline.py \
  --build-dir .tmp/build-0.0.52 --phase B0 --fixture FM-00 \
  --output .tmp/frontend_memory/B0.json --verify-repeat --check-thresholds
```

## 当前限制

- 32 位宿主未验证，按 PhaseSpec 显式记录 `not_verified`。
- 流式 Lexer 是 G16b 条件项，未启动时不计入交付能力。
- 本地 M0 证据不替代 G16a/G16b 的全量回归、对抗、closeout 和发布列车验收。
