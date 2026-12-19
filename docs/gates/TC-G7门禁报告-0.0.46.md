# G7 门禁报告（0.0.46）

## 结论

**PASS。** S7 的 AArch64 AOT 路径、VM↔AOT 差分、ABI 与工具链出口准则满足。

## 范围

建立 AArch64 lowering、AAPCS64 子集、帧/静态区布局、汇编发射、`tc-aot`
`--emit=asm|obj|elf`、clang/lld/qemu 驱动，以及 L5 差分、L6 ABI/工具链和零 pass 证据。
G7 验收时 AArch64 W=64 后端已扩展为实现全部 51 个基础 opcode；32 位后端与 freestanding 实例
分别由 G9/G10 覆盖。实现依据为[标准](../standards/TC语言及编译器标准-0.0.46.md)
§1.2/§1.9、§6.3–§6.13、§10、§11、§13，
[设计](../designs/TC原生编译器设计说明书-0.0.46.md) §7/§8/§10/§11/§12，以及测试计划 S7。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| VM↔AArch64 差分 | `conformance.s7_diff`；stdout 字节、首个 `TC_RE_*` 与退出状态一致 |
| ABI 与生成式测试 | `conformance.s7_abi`、`conformance.s7_fuzz`；固定种子生成程序 |
| 产物与工具链 | `conformance.s7_tools`；`--emit=obj/elf`、ELF 头、权限与重复运行 |
| 确定性与零 pass | `determinism.s7`；O0/O2、重复 `.s`/ELF/执行一致；`TC-RT-OPT-0001` |
| 静态一致 | `conformance.s7_static_parity`；`tc-vm --static-only` 与 `tc-aot --static-only` 首诊一致 |
| 限制与拒绝 | `conformance.s7_tools`；无后端/工具链映射时退出 70 且不发布错误产物 |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure
python3 tests/conformance/diff/s7_cases.py --check
python3 tests/conformance/diff/s7_fuzz.py --check
python3 tests/conformance/abi/s7_abi_cases.py --check
python3 tests/conformance/tools/s7_toolchain_cases.py --check
python3 tests/conformance/tools/s7_static_parity.py --check
python3 tests/determinism/s7_determinism.py --check
python3 tests/traceability/coverage.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- 工具链测试需要 clang、llvm-ar（或目标 ar）、ld.lld 与 qemu-system-aarch64；缺失时
  CMake 配置失败。`-DTC_ENABLE_AOT_TESTS=OFF` 只关闭 lld/qemu 测试项。
- `aarch64-linux-user` 的门禁实例是 qemu-system-aarch64 virt + semihosting，不是
  Linux 用户态 EL0 运行时；stdout 使用 semihosting，trap 码与退出策略使用侧信道。
- AOT 平台输入使用 QEMU loader 的 `tc-stdin.bin` 镜像（8 字节长度 + 字节）；空镜像为
  EOF，镜像窗口为 1 MiB，声明长度超限时降级为空流。
- 绝对区基址由平台实例/装载器决定；VM/AOT 保证同档案区内偏移，不比较绝对地址。
- 可选优化管线未启用，O0/O2 保持零 pass；`@fast`/`@inline` 只记录不消费。
- 普通 `tc-aot` 发射目标汇编；源/输出 IO、能力不可用与实际 OOM 按实现错误映射退出 70，
  INTERNAL 退出 71。
