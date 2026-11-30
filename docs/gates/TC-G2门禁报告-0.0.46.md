# G2 门禁报告（0.0.46）

## 结论

**PASS。** S2 的模块发现与 IMPORT 出口准则满足。

## 范围

实现根 `#program` 校验、import 源序深度优先遍历、导入目录到 include roots 的搜索、
解析路径实例键与固定 `module_order`；覆盖五个 IMPORT 码、导入名冲突和阶段优先规则。
`#program` 的导入目标仍做 LEX/SYN，但不递归导入。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| 发现/搜索/实例 | `src/frontend/module.*`；`TC-UNIT-MODULE-0001`、`TC-UNIT-MODULE-0002` |
| 五个 IMPORT 码 | `TC-IMP-0001`…`TC-IMP-0005`；阶段、位置与关联位置断言 |
| 阶段优先 | `TC-IMP-0006`、`TC-IMP-0007`；IMPORT 先于 SEM，LEX/SYN 先于已记录 IMPORT |
| 钻石/同名实例 | `TC-TOOL-SEM-0006`、`TC-TOOL-SEM-0024`、`TC-UNIT-MODULE-0002` |
| 确定性 | `determinism.s2s3`；harness JSON 在哈希种子与顺序扰动下一致 |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build -R 'sem.unit|determinism.s2s3' --output-on-failure
python3 tests/conformance/static/s2s3_cases.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- 模块身份与搜索遵循解析路径实例键和固定模块序，不按宿主绝对路径形成语言身份。
- `#program` 导入目标不递归展开其 IMPORT；该边界由本阶段规则固定。
- `--sem-only` 与 `--static-only` 均为部分检查；`--static-only` 另含 CT 与 IR 最终化。
- 普通 `tc-vm` 执行参考 VM（正常退出 0、trap 退出 1）；普通 `tc-aot` 发射目标汇编。
