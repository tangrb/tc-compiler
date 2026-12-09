# G6 门禁报告（0.0.46）

## 结论

**PASS。** S6 的运行时语义核、确定性 I/O 与参考 VM 出口准则满足。

## 范围

实现 W 相关运行时语义（整数 strict/wrap、除/模/移位边界、binary32/64 算术与异常
优先级、精确下溢、`cast`/`trunc`/`bitcast`）、§11.2 精确格式化、§11.3 输入，以及
参考 VM 的五区、运行时对象与字段子对象、指针状态、全部 51 个 opcode、调用/`D`、I/O
记录、必选 trap、提交语义和 checked 检测。实现依据为
[标准](../standards/TC语言及编译器标准-0.0.46.md) §1.2/§1.3、§3.4/§3.11/§3.12、§6.2–§6.13、
§11、§12.5.2、§13.2，以及[设计](../designs/TC原生编译器设计说明书-0.0.46.md) §4/§7/§8/§9。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| 全部 opcode 与边界 | `s6_cases.py`、`s6_static_cases.py`；正常、边界、trap 与静态错误矩阵 |
| 15 个 `TC_RE_*` | `TC-RT-INT-*`、`TC-RT-F*`、`TC-RT-MEM-*`、`TC-RT-CALL-*`、`TC-RT-IO-*`、`TC-UNIT-VM-0006`；必选 trap 在 release VM 执行 |
| 对象/字段/指针与 checked | `vm.unit`；对象表、字段子对象、指针状态、越界/悬垂/未初始化检测 |
| 提交与终止 | `TC-RT-CTRL-0002`、`TC-RT-INT-0004`…`0006`、`TC-RT-MEM-0005`…`0017`、`TC-RT-CALL-0002`/`0004`、`TC-RT-IO-0003`/`0004` |
| W=32/64 golden | `tests/golden/w64/`、`tests/golden/w32/`；`golden.run` 分档案执行 |
| 确定性与调用边界 | `determinism.s6`、`TC-RT-CALL-0006`；重复执行、哈希种子与用例顺序扰动 |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure
python3 tests/conformance/static/s1_cases.py --check
python3 tests/conformance/static/s2s3_cases.py --check
python3 tests/conformance/static/s4_cases.py --check
python3 tests/conformance/static/s5_cases.py --check
python3 tests/conformance/runtime/s6_cases.py --check
python3 tests/conformance/static/s6_static_cases.py --check
python3 tests/golden/validate.py
python3 tests/golden/run.py .tmp/build/src/driver/tc-vm
python3 tests/traceability/coverage.py --check
python3 tests/traceability/check_case_ids.py
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- 普通 `tc-vm` 执行参考 VM，正常退出 0、trap 退出 1；普通 `tc-aot` 发射目标汇编。
- checked 对象检查按字节区间解析，不追踪指针来源；相邻对象或复用帧槽可能隐藏 UB，
  但不会拒绝同一包含对象内的合法 padding/跨字段访问。边界约定见
  [CONTRACTS](../../src/CONTRACTS.md)。
- 指针状态由目标地址与对象表判定，不携带独立 provenance；one-past 与相邻对象起始
  地址重合时以最内层 live 对象为准。
- 相邻结构体字段是独立子对象；跨兄弟字段且 `n>1` 的 `memmove T` 不构成单个 live 对象。
- 内置档案帧区/栈为 16 MiB，设备区基址/大小/策略按档案实例定义；资源超限退出 71，
  不是语言诊断。
- `call_indirect` 签名不符或伪造为 UB，不执行静态拒绝；未类型化 `nullptr` 在 SEM 拒绝，
  已定型空 `fnptr` 在运行时触发 `TC_RE_NULL_FUNCTION_POINTER`。
