# TC M0a 前置证据记录 0.0.49

## 结论与范围

- **PASS**：FD-01–FD-06 均已有可复现证据；M0a 不代表产品 lowering 或 G13 通过。
- 临时基线为 `v0.0.48` 加 ARM32 函数返回帧表平衡修复；产品源哈希、工具链版本与产物摘要记录在
  `tests/fixtures/backend_efficiency/perf_workloads/calibration.json`。
- FD-02 取同时满足 `dynamic_insns ≥ 1,000,000` 与 `empty/workload ≤ 1%` 的最小迭代数。
- FD-05 使用 QEMU `-accel tcg,one-insn-per-tb=on -d exec -D`，独立解析 `Trace`，计数截至目标退出指令，
  不计 QEMU 关闭尾。

## 证据入口

| 范围 | 结果 | 入口 |
| --- | --- | --- |
| fixture/追溯 | 26 case、35 子用例、15 契约；9 个负向用例 | `toolchain.backend_efficiency_manifest` |
| 报告/能力矩阵 | 23 reason code、7 行矩阵；14 个负向用例 | `toolchain.backend_efficiency_report` |
| RISC-V32 FP 状态 observer | `mstatus.FS` Initial/Dirty、`fcsr` 0x25/0x7f 观察者自测通过 | `toolchain.backend_efficiency_fp` |
| 四 profile 校准 | 9 workload 均达联合目标；最坏 startup：AArch64 baremetal 0.8140%、AArch64 Linux user 1.0000%、ARM32 0.7857%、RISC-V32 1.0000% | `toolchain.backend_efficiency_perf`、`calibration.json` |
| 重复/跨根 | 四 profile 各 3 次计数一致，跨根 ELF/计数一致 | `toolchain.backend_efficiency_perf` |
| ARM32 基线修复 | 600 次循环调用与 int64 返回通过；平台/ABI/确定性通过 | `conformance.s9_arm32`、`conformance.s9_arm32_interop`、`determinism.s9` |
| M0a 对抗 | manifest 路径/身份、Trace、ELF、报告失败关闭通过 | `adversarial.backend_efficiency_m0a` |
| 源码变异 | 10/10 killed，含 ARM32 frame-leave | `adversarial.mutation` |
| 完整回归 | 126/126 CTest 通过 | 完整 CTest |
| 收尾门禁 | 对抗 10/10、51/51 静态检查通过 | `tests/closeout.py --build-dir .tmp/build` |

## 复现命令

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
ctest --test-dir .tmp/build -R '^toolchain\.backend_efficiency_(manifest|report|fp|perf)$' --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.backend_efficiency_m0a$' --output-on-failure
python3 tests/tools/backend_efficiency_manifest.py --check
python3 tests/tools/backend_efficiency_report.py --check
```

校准原始 Trace（gzip 保存）、解析结果与产物摘要位于
`.tmp/backend-efficiency-m0a/calibration/`；协议检查原始 Trace 位于
`.tmp/backend-efficiency-perf/protocol-check/`。

## 当前限制

- 后续 M0b–M4 与 G13 的当前结论见 [G13 记录](TC-G13门禁报告-0.0.49.md)。
- 本记录只证明 M0a 前置证据，不宣称后续性能提升或产品实现通过。
- ARM32 F64 仍为软件 helper；RISC-V32 F/D 的最终实现状态见 G13 记录。
