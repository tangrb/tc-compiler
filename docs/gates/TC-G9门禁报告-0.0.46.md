# G9 门禁报告（0.0.46）

## 结论

**PASS。** S9 的 freestanding 平台、ARM32 目标、ABI 与 32/64 分档案出口准则满足。

## 范围

实现无 libc 的 freestanding 运行时核/平台缝，以及 `aarch64-baremetal`（PL011 UART0
stdout/分帧 stdin、UART1 退出记录、PSCI SYSTEM_OFF、无 semihosting）。首个 32 位目标
`arm32-baremetal` 使用 Cortex-M7 MPS2 AN500、AAPCS32/ILP32 softfp、独立 ARM32 后端，
实现全部 51 个 opcode、EABI 64 位除法/内存辅助、未对齐访问、四设备策略与 checked build。
`tc-aot` 支持目标分派、`--device=`、裸机链接脚本/区布局和 ELF/flat 产物。实现依据为
[标准](../standards/TC语言及编译器标准-0.0.46.md) §6/§8/§10/§11/§13，
[设计](../designs/TC原生编译器设计说明书-0.0.46.md) §7/§8/§10/§11/§14，以及测试计划 S9。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| freestanding 与 AArch64 baremetal | `conformance.s9_baremetal`；ELF/区/符号、无 libc/动态依赖/INTERP、UART、trap、设备矩阵与 ELF/flat |
| ARM32 语义与语料 | `conformance.s9_arm32`；curated 31、S6/S8 corpus 306，全部 VM↔AOT 一致 |
| AAPCS32 独立 C caller | `conformance.s9_arm32_interop`；C-caller 14 |
| 双向 ABI | `reverse_interop_cases.py`；reverse ABI 总数 19，其中 ARM32 9 |
| 静态一致与档案隔离 | `conformance.s9_static_parity`；静态源 1072，按档案比较；`conformance.s9_profiles` |
| 辅助函数与软浮点 | `s9_softfloat_audit.py`、`s9_capacity_report.py`；ARM32 int64/float64、未对齐访问与区预算 |
| 确定性与覆盖 | `determinism.s9`、`tests/traceability/coverage.py --check`；G9 基线为 80 码，当前 0.0.50 码集为 87 |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure
python3 tests/conformance/platform/s9_baremetal_cases.py --check
python3 tests/conformance/platform/s9_arm32_cases.py --check
python3 tests/conformance/abi/s9_arm32_interop.py --check
python3 tests/conformance/abi/reverse_interop_cases.py --check
python3 tests/tools/abi_mutation_audit.py --check
python3 tests/tools/s9_capacity_report.py --check
python3 tests/tools/s9_softfloat_audit.py --check
python3 tests/conformance/tools/s9_static_parity.py --check
python3 tests/conformance/platform/s9_profiles.py --check
python3 tests/determinism/s9_determinism.py --check
python3 tests/traceability/coverage.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- ARM32 使用 softfp ABI；binary32 使用 Cortex-M7 FPv5-D，binary64 由整数算法实现，
  不含 `d` 寄存器浮点指令，VFP 寄存器类调用变体不在当前 ABI 范围内。
- `arm32-baremetal` 的 stdout/终止使用 semihosting，退出记录使用 CMSDK UART0。
- `arm32-baremetal` 栈为 1 MiB、`D=32`、静态区 1 MiB；当前运行时使用 64 KiB 整数 arena
  与 384 KiB 浮点 arena，帧表为 `D+1`。资源超限为实现错误（退出 71）。
- ARM32 代码窗口为 1 MiB；超出窗口的函数在链接阶段被拒绝，不发布产物。
- qemu-user/Linux-user 不在门禁路径；门禁使用 qemu-system。
- 900005 字节静态对象已占 ARM32 1 MiB 静态区约 86%；更大静态数据需要新的 profile 设计。
