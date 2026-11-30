# G1 门禁报告（0.0.46）

## 结论

**PASS。** S1 的 LEX/SYN 与扁平 parse IR 出口准则满足。

## 范围

实现 UTF-8 读取与解码、精确十进制字面量转换、注释与续行、最长匹配、关键字/助记符/
后缀/注解、EBNF、模式/层序/可见性、字段路径、命名实参、`switch` 目标、span 与行列；
LEX/SYN 阶段只报告七个对应诊断码。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| 读取/LEX/SYN/parse IR | `src/frontend/input.*`、`num.*`、`lex.*`、`parse.*` |
| LEX/SYN 诊断与位置 | `src/frontend/diag.h`；`tests/conformance/static/lex/`、`syn/`、`accept/` |
| 前端单元测试 | `frontend.unit`：词法/语法、全部 opcode、parse IR 形态、位置、限制与确定性 |
| 一致性用例 | `s1_cases.py` 生成并 `--check`；诊断、接受与属性用例 |
| 确定性 | `determinism.s1` |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build -R 'frontend.unit|conformance.s1_cases|determinism.s1' --output-on-failure
python3 tests/conformance/static/s1_cases.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- `--syntax-only` 只完成语法阶段检查，退出 0 不表示程序有效。
- `--sem-only` 与 `--static-only` 也都是部分检查；后者包含 CT 求值与 IR 最终化。
- 普通 `tc-vm` 执行参考 VM（正常退出 0、trap 退出 1）；普通 `tc-aot` 发射目标汇编。
- 单源文件 4 MiB、单 Token 16 KiB、类型/块嵌套 256 层是文档化实现上限；超出为
  `tc_error_internal`（退出 71），不是语言诊断。
