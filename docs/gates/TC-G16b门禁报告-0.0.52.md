# TC G16b 门禁报告（0.0.52）

## 结论与范围

**G16b 本地收尾完成：Bfb 规模预算、M4 N/A、完整 CTest 与 51 项 closeout 均通过；正式 gate tag 仍待干净候选提交、签名 evidence 与 CI/ASan 验收。**

本版验证 FM-14/FM-15 的 Bfa/Bfb deterministic_core 与 observational_full 报告、冻结时间双阈值、可复现构建、压力探针和 M4 流式 Lexer 条件项。语言语义、诊断集合、冻结 IR、VM/AOT 产物、调试与确定性不变。

## 当前结果

- FM-14 Bfb：CLI arena peak 113,434,848 B，前端分配 148，驱动预检 29,960。
- FM-15 Bfb：CLI arena peak 881,352,016 B，前端分配 867，驱动预检 119,838。
- 上述数值满足 PhaseSpec 的 120 MiB/1 GiB、1024/4096、32768/131072 冻结门槛。
- FM-14/FM-15 observational_full 各通过 3 项冻结时间阈值，warnings 为空。
- M4 判定为 `not_applicable`：M1–M3 后固定规模预算已满足，无需流式 Lexer。
- `frontend.memory_baseline` 现同时生成 G16a Bfa 与 G16b Bfa/Bfb 报告。
- `frontend_memory_evidence.py --gate G16b`、M4 决策校验和 G16b attestation 已实现。
- 最终全量 CTest **175/175 通过**；closeout **51/51 通过**，无失败、未完成、未运行或超时。
- `adversarial.release_workflow` **417 项检查通过**；`release.s10_audit`、G16a/G16b evidence/attestation 与前端内存对抗均通过。
- 直接发布审计命令 `TC_BUILD_DIR=.tmp/build-0.0.52 TC_TOOLCHAIN_JSON=.tmp/build-0.0.52/tc-toolchain.json python3 tests/tools/s10_release_audit.py --check` 通过。

## 证据入口

| 入口 | 覆盖 |
| --- | --- |
| `frontend.memory_baseline` | G16a Bfa、G16b Bfa/Bfb 与冻结门槛 |
| `frontend.memory_time` | 非 sanitizer 5 次迭代时间双阈值 |
| `frontend.memory_reproducible` | 候选与两次独立构建；G16b 使用 Bfb/FM-14 |
| `frontend.memory_stress` | FM-00/FM-14/FM-15 确定性压力探针 |
| `toolchain.frontend_memory_contract` | PhaseSpec、fixture、报告与 G16a/G16b evidence 语义 |
| `toolchain.frontend_memory_evidence` | G16a/G16b bundle 生成、M4 N/A、身份与哈希失败关闭 |
| `toolchain.frontend_memory_attestation` | G16a/G16b bundle 与 CI attestation 绑定 |
| `adversarial.frontend_memory` | G16b fixture、Bfb、M4 决策与 evidence 缺失负向覆盖 |
| `adversarial.release_workflow` | 双 bundle 下载、 attestation 与 Release 依赖对抗 |
| `TC-0.0.52-M4-NA.json` | Release gate 的 M4 显式 N/A 记录 |
| 完整 CTest / closeout / ASan | 全 profile 回归、51 项收尾与消毒器证据 |

## 复现命令

```sh
cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
cmake --build .tmp/build-0.0.52
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(frontend\.memory_(baseline|time|reproducible|stress)|toolchain\.frontend_memory_(contract|evidence|attestation)|adversarial\.frontend_memory)$'
python3 tests/tools/frontend_memory_reproducible.py \
  --build-dir .tmp/build-0.0.52 --output-dir .tmp/g16b-repro \
  --phase Bfb --fixture FM-14 --jobs 4
python3 tests/closeout.py --build-dir .tmp/build-0.0.52
python3 tests/tools/s10_release_audit.py --check
```

## 当前限制

- 正式 evidence 生成与 gate tag 绑定要求干净候选提交；当前本地收尾结果不替代 CI 签名证据。
- active annotated tag 为 `gate-v0.0.52-g16b-corrective-3`；既有 `gate-v0.0.52-g16b` 保持不可变，不得表述为 G16b PASS。
- 正式 Release 还需要 CI 生成并签名 G16a/G16b bundle、tag CI/ASan 成功和 Release attestation。
- 32 位宿主未验证；W32 由 target profile 回归覆盖。
- 性能报告只覆盖冻结 fixture，不构成任意规模源码或广义生产就绪度保证。
