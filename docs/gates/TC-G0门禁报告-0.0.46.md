# G0 门禁报告（0.0.46）

## 结论

**PASS。** S0 的跨模块契约、私有构建与测试基建出口准则满足。

## 范围

冻结类型、IR、对象与区、平台档案、诊断和零 pass 契约；建立私有静态 `tc_core`、
`tc`/`tc-vm`/`tc-aot` 三入口边界，以及 L0/L1 测试框架、harness、码表和覆盖矩阵。
不提供公共宿主库、嵌入 API/ABI 或 install 规则。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| 类型/IR/对象/档案契约 | `src/ir/`、`src/runtime/`、[CONTRACTS](../../src/CONTRACTS.md)；L0 `TC-L0-TYPE-0001`、`TC-L0-IR-0001`、`TC-L0-OBJ-0001` |
| 诊断闭集与首诊 | `src/diagnostic/`；`trace.codes`、`trace.gen_c_table`、`trace.harness_codes`（G0 基线 80 码，当前 0.0.50 为 87 码） |
| 零 pass 与私有构建 | `src/contract/optimizer.*`；三入口只链接私有 `tc_core`，无公共 ABI |
| 测试基建 | `tests/harness/`、`tests/traceability/`、`tests/golden/`；失败关闭自测 |
| 当前规模 | CTest 注册总数为 161（fast 81），2 项自动门禁与 51 项收尾检查（48 项复用 CTest 证据、3 项独立审计并行） |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure
python3 tests/traceability/coverage.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- `--syntax-only`、`--sem-only`、`--static-only` 都是部分检查；`--static-only` 含 CT
  求值与 IR 最终化，退出 0 不表示程序有效。
- 普通 `tc-vm` 执行参考 VM，正常退出 0、trap 退出 1；普通 `tc-aot` 发射目标汇编。
- 可选优化管线未启用，基线保持零 pass。
- 文档化资源上限为单源文件 4 MiB、单 Token 16 KiB、类型/块嵌套 256 层；超出返回
  `tc_error_internal`（退出 71），不是语言诊断。
