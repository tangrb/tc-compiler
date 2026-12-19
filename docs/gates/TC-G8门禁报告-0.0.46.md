# G8 门禁报告（0.0.46）

## 结论

**PASS。** S8 的全量运行时、全量 AArch64 后端、一致性与 checked 出口准则满足。

## 范围

实现浮点/转换/位重解释、复杂内存与指针、`make`/`copy`/`memmove`、struct 布局与复制、
bool 规范化、volatile、设备/退出策略；全量 AArch64 后端覆盖全部 51 个 opcode，以及
AAPCS64 复合/HFA/大复合按引用/大 struct 间接返回、`fnptr`/`call_indirect`、
`funcaddr`/`funceq`/`funcne`、多尺寸与未对齐访问和 checked build。入口/产物包括复位
入口、区基址、静态 `.data`、代码区、ELF 与禁用 ICF。实现依据为
[标准](../standards/TC语言及编译器标准-0.0.46.md) §1.2/§1.9、§3、§6、§7、§8、§10、§11、§13，
[设计](../designs/TC原生编译器设计说明书-0.0.46.md) §7/§8/§10/§12，以及测试计划 S8。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| 全量 VM↔AOT 差分 | `conformance.s8_diff`；S8 differential CASES 172 |
| ABI 与独立 C caller | `conformance.s8_abi`、`conformance.s8_interop`；AAPCS64 C-caller interop 33 |
| 生成式与静态变异 | `s8_abi_fuzz.py`、`s8_layout_fuzz.py`、`s8_mem_fuzz.py`、`s8_fp_fuzz.py`、`s8_static_fuzz.py` |
| checked 与必选 trap | `conformance.s8_checked`；越界、悬空、one-past、未初始化、合法访问与 trap 分离 |
| 一致性与产物 | `conformance.s8_consistency`、`conformance.s8_artifact`；§13.4 八项、freestanding/符号审计、禁用 ICF |
| 发射形态与确定性 | `aot.unit`、`determinism.s8`；O0/O2、重复 `.s`/ELF/执行一致 |
| 覆盖与码集 | `tests/traceability/coverage.py --check`；G8 基线为 80 码，当前 0.0.50 码集为 87 |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure
python3 tests/conformance/diff/s8_cases.py --check
python3 tests/conformance/diff/s8_abi_fuzz.py --check
python3 tests/conformance/diff/s8_layout_fuzz.py --check
python3 tests/conformance/diff/s8_mem_fuzz.py --check
python3 tests/conformance/diff/s8_fp_fuzz.py --check
python3 tests/conformance/abi/s8_abi_cases.py --check
python3 tests/conformance/abi/s8_interop_cases.py --check
python3 tests/conformance/checked/s8_checked_cases.py --check
python3 tests/conformance/consistency/s8_consistency_cases.py --check
python3 tests/conformance/tools/s8_artifact_cases.py --check
python3 tests/conformance/tools/s8_static_fuzz.py --check
python3 tests/determinism/s8_determinism.py --check
python3 tests/traceability/coverage.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- AArch64 门禁实例为 qemu-system-aarch64 + semihosting；`aarch64-baremetal`
  支持全部四设备策略。
- 语言核心没有分配 API，当前 profile 不创建语言堆对象；非对象地址按
  `TC_RE_ADDR_UNAVAILABLE` 处理。
- 绝对区基址由平台实例/链接器决定；VM/AOT 只保证同档案区内偏移与静态初值字节一致。
- 静态对象布局受档案静态区（1 MiB）限制；AOT 还检查
  `frame_total*(D+1) <= stack_size`。超出时退出 71 且不发布错误产物。
- checked 对象检查按字节区间解析，不追踪指针来源；相邻对象或复用帧槽可能隐藏 UB。
- 普通 `tc-aot` 发射目标汇编；`--emit=asm|obj|elf|flat` 经 clang/lld 生成对应产物。
