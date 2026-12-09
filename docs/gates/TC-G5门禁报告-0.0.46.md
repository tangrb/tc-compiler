# G5 门禁报告（0.0.46）

## 结论

**PASS。** S5 的 CT 求值、静态初值、IR 最终化与打印出口准则满足。

## 范围

交付 CT allowlist 与严格语义、错误映射、跨模块按需求值与缓存、`const`/`static var`
静态初值、IR 最终化/冻结和 IR 打印。实现依据为
[标准](../standards/TC语言及编译器标准-0.0.46.md) §3.10/§3.11、§4.7/§4.10/§4.11.4、§6.3–§6.6、
§12.5.1、§13.2.2，以及[设计](../designs/TC原生编译器设计说明书-0.0.46.md) §2.2/§3.1–§3.4/§5。

## 证据入口

| 项 | 证据 |
| ---- | ---- |
| CT 码、位置与阶段 | `TC-CT-OVERFLOW-*`、`TC-CT-DIVZERO-*`、`TC-CT-SHIFT-*`、`TC-CT-FLOATINVALID-*`、`TC-CT-FLOATUNDERFLOW-*`、`TC-CT-CAST-*`、`TC-CT-STATIC-0001`、`TC-CT-LOCAL-0001`、`TC-CT-STAGE-0001`、`TC-CT-ORDER-0001`…`0007` |
| 按需求值、成功/失败缓存 | `ct.unit`；`TC-UNIT-CT-0002`…`0004` |
| IR 形态、打印与构造增长 | `ir.unit`；`TC-UNIT-IR-0001`…`0010`；W32/W64 长基本块、多次扩容与分配字节数回归；`oom.unit` 多 block/指令扩容故障注入 |
| 类型表冻结后只读 | `sem.unit`、`ir.unit`、`ct.unit`；CT/IR 不再 intern |
| 静态初值与 32/64 布局 | `TC-CT-STATIC-0001`、`TC-TOOL-CT-STATIC-0001`、`TC-TOOL-CT-WCAST-0001`、`TC-CT-OVERFLOW-0004`、`TC-CT-CAST-0004`/`0005`、`ir.unit` W 矩阵 |
| 一致性与确定性 | `s1_cases.py`、`s2s3_cases.py`、`s4_cases.py`、`s5_cases.py`；重复运行、哈希种子与反向顺序检查 |

## 复现命令

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure
python3 tests/conformance/static/s1_cases.py --check
python3 tests/conformance/static/s2s3_cases.py --check
python3 tests/conformance/static/s4_cases.py --check
python3 tests/conformance/static/s5_cases.py --check
python3 tests/traceability/coverage.py --check
python3 tests/tools/docs_cleanup_check.py .tmp/build
```

## 当前限制

- `--sem-only` 只覆盖语义阶段；`--static-only` 含 CT 与 IR 最终化，二者都是部分检查，
  退出 0 不表示程序有效。阶段与求值约定见 [CONTRACTS](../../src/CONTRACTS.md)。
- 普通 `tc-vm` 执行参考 VM（正常退出 0、trap 退出 1）；普通 `tc-aot` 发射目标汇编。
- 静态初值已由 VM 预载与 AOT `.data` 一致性套件验证；对象与字段子对象由当前 VM 实现。
- CT 浮点求值要求宿主 `FLT_EVAL_METHOD == 0` 且构建禁用 FMA 收缩；不满足的平台在编译期拒绝。
- 单源文件 4 MiB、单 Token 16 KiB、类型/块嵌套 256 层超限返回退出 71，不是语言诊断。
