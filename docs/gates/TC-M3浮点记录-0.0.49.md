# TC M3 浮点快速路径记录 0.0.49

## 结论与范围

- **PASS**：AArch64 F32/F64、ARM32 F32、RISC-V32 F/D 已接入原生算术与比较；ARM32 F64 保持软件 helper。
- 函数入口/出口保存并恢复 FPCR/FPSR、FPSCR、fcsr 与 `mstatus.FS`；正常路径禁止 FMA，strict/NaN/异常结果回退既有 helper。
- `mod`、float↔整数 cast 和未证明场景继续使用 helper；canonical NaN、负零、trap 与位模式语义保持不变。
- B3 相对不可变 B0 三次重复一致、跨根产物一致，适用 F32/F64 dynamic-insn 与 ELF text/file 3% 门槛全部通过。

## 证据入口

| 范围 | 结果 | 入口 |
| --- | --- | --- |
| 浮点执行与 fuzz | 四 profile 正常/特殊位模式、strict trap、NaN/cast、固定种子差分 | `backend.float_fuzz` |
| 汇编与状态 | 生成汇编包含 FP 状态保存恢复、原生指令与 helper 回退；独立 observer 自测验证 RISC-V32 状态读写；三后端调用生成 TC F32/F64 函数，检查正常/NaN/Inf 返回值、调用者 FP 状态、strict trap、helper 实际命中与子进程超时 | `backend.float_fuzz`、`toolchain.backend_efficiency_fp`、`toolchain.backend_efficiency_fp_state` |
| B3 | 四 profile 适用 workload 三次重复与跨根产物一致 | `backend.perf`、`.tmp/build/backend-efficiency-b3.json` |
| 平台回归 | S8 差分/checked、S9 ARM32/interop、S10 RISC-V/checked | 对应 CTest |
| 对抗 | 全套 15 项通过 | `adversarial.*` |

## B3 动态指令

| profile | F32 B0→B3 | 下降 | F64 B0→B3 | 下降 |
| --- | ---: | ---: | ---: | ---: |
| AArch64 Linux user | 1,273,948→905,935 | 28.89% | 1,274,318→648,611 | 49.10% |
| AArch64 baremetal | 1,000,344→710,827 | 28.94% | 1,000,536→508,343 | 49.19% |
| ARM32 | 1,000,065→711,991 | 28.81% | 软件 helper | — |
| RISC-V32 | 3,472,445→2,344,985 | 32.47% | 3,473,864→1,887,681 | 45.66% |

## 复现命令

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
ctest --test-dir .tmp/build -R '^backend\.(float_fuzz|perf)$' --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
```

## 当前限制

- 最终 Bf、完整 CTest、ASan/UBSan 与 G13 结论见 G13 记录。
- 本记录不宣称发布门禁通过。
