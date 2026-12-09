# G4 门禁报告（0.0.46）

## 结论

**PASS。** S4 的 CFG/DI、控制流、调用、安全与注解静态检查出口准则满足。

## 范围

交付 CFG/可达性、DI 最大固定点、`MISSING_RETURN`、标签与控制指令、调用检查顺序与
调用安全、`unsafe` 上下文矩阵和注解静态矩阵。实现依据为
[标准](../standards/TC语言及编译器标准-0.0.46.md) §5.4/§5.7、§6.15、§7、§8、§9、§10.9、§12，
以及[设计](../designs/TC原生编译器设计说明书-0.0.46.md) §3.3/§5/§6。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| DI 固定点与路径语义 | `TC-SEM-DI-0001`…`0009`、`TC-SEM-CFG-0024`/`0029`、`TC-TOOL-SEM-0101`/`0102`/`0115`/`0117`/`0123` |
| `MISSING_RETURN` | `TC-SEM-CFG-0001`…`0028`、`TC-TOOL-SEM-0104` |
| 调用参数顺序与安全 | `TC-SEM-CALL-0101`…`0127`、`TC-TOOL-SEM-0106`、`TC-SEM-SAFE-0114` |
| 标签/控制与首诊组合 | `TC-SEM-CFG-0005`…`0029`、`TC-TOOL-SEM-0112`/`0118`；L0 比较器测试 |
| 安全静态保证 | `TC-SEM-SAFE-0101`…`0117`、`TC-SEM-CALL-0108`…`0111`/`0121`、`TC-TOOL-SEM-0107`/`0108`/`0113`/`0114`/`0119` |
| 注解矩阵与 const 端点 | `TC-SEM-ANN-0201`…`0258`、`TC-SEM-CONST-0004`…`0026`、`TC-TOOL-SEM-0109`/`0110`/`0111`/`0116`/`0124`…`0145`、`TC-UNIT-ANN-0001` |
| 32/64 注解参数 | `TC-SEM-ANN-0213`、`TC-TOOL-SEM-0017`/`0120`/`0121` |
| 一致性与确定性 | `s1_cases.py`、`s2s3_cases.py`、`s4_cases.py`；重复运行、哈希种子与反向顺序检查 |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure
python3 tests/conformance/static/s1_cases.py --check
python3 tests/conformance/static/s2s3_cases.py --check
python3 tests/conformance/static/s4_cases.py --check
python3 tests/traceability/coverage.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- `@align`/`@range` 的常量端点由 SEM 常量解析器求值；合法值按 W 校验并写入 `TcParam`。
  strict 求值失败返回未解析，由 CT 报告 `TC_CE_CONST_*`；浮点规则与实现约定见
  [CONTRACTS](../../src/CONTRACTS.md)。
- 未类型化 `call_indirect nullptr` 在 SEM 按 `LITERAL_TYPE` 拒绝；已定型空 `fnptr`
  的运行时报 `TC_RE_NULL_FUNCTION_POINTER`。
- CFG/DI 已在 IR 最终化阶段物化；`--static-only` 含 CT 与 IR 最终化，但仍是部分检查。
- 单源文件 4 MiB、单 Token 16 KiB、类型/块嵌套 256 层超限返回 `tc_error_internal`
  （退出 71），不是语言诊断。
