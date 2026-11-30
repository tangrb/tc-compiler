# G3 门禁报告（0.0.46）

## 结论

**PASS。** S3 的名称、类型、转换与布局出口准则满足。

## 范围

实现模块成员/命名空间/可见性、类型表 intern 与 Analyze 后冻结、字面量按 W 定型、
`cast`/`trunc`/`bitcast` 矩阵、结构体布局与 `@padding`、`sizeof` 类型参数、字段/赋值路径、
指令形状/类型/模式矩阵，以及 `@align`/`@range` 的 W 范围。最终 IR 已物化 CFG/DI。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| 名称/可见性/成员 | `src/frontend/sem.*`；`TC-SEM-NAME-*` |
| 类型表/等价/冻结 | `tc_sem_test`；`TC-UNIT-TYPE-0001`、`TC-UNIT-CONV-0001@w32/@w64` |
| 字面量/转换/模式 | `TC-SEM-LIT-*`、`TC-SEM-CONV-*`、`TC-SEM-MODE-*`；bitcast 矩阵 |
| 结构体/布局/字段 | `TC-SEM-FIELD-*`、`TC-SEM-LAYOUT-*`；`TC-UNIT-LAYOUT-0001@w32/@w64` |
| 指令形状/位置 | `TC-SEM-OP-*`；命名操作数与 `OPERAND_COUNT` 助记符定位 |
| 32/64 档案 | `flip32_64`；`w32` 静态档案 |
| 覆盖 | `tests/traceability/coverage-report.md`；`tests/traceability/coverage.py --check` |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure
python3 tests/conformance/static/s2s3_cases.py --check
python3 tests/traceability/coverage.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- 未类型化 `call_indirect nullptr` 在 SEM 按 `LITERAL_TYPE` 拒绝；已定型空 `fnptr`
  在运行时触发 `TC_RE_NULL_FUNCTION_POINTER`。
- `--static-only` 含 CT 求值与 IR 最终化，但仍是部分检查，退出 0 不表示程序有效。
- 普通 `tc-vm` 执行参考 VM（正常退出 0、trap 退出 1）；普通 `tc-aot` 发射目标汇编。
- 单源文件 4 MiB、单 Token 16 KiB、类型/块嵌套 256 层的超限结果为退出 71，不是语言诊断。
