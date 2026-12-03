# TC 0.0.48 M2 运行时模块记录

## 结论

**M2 PASS。** 目标运行时已按 core、memory、allocator、input 与类型专用 I/O 拆分为独立归档
成员；运行时 C、启动/AEABI/semihost 汇编、TC 函数与单元描述符使用命名 section。四 profile
的函数/描述符级 GC、模块闭包与 helper 隔离通过，语言与可观察语义无回归。

## 范围与证据

| 项目 | 当前结果 | 入口 |
| ---- | ---- | ---- |
| 运行时模块 | 单体 `runtime.c` 移除；core/memory/allocator/input/I/O 独立对象 | `toolchain.runtime_layout` |
| 类型专用 helper | 整数、float32、float64 与跨精度 cast/read/write 分派；ARM32/RISC-V32 使用对应包装 | `runtime.unit`、`toolchain.runtime_layout` |
| 输入隔离 | `input.o` 不引用 `num`/frontend arena；浮点读取位于独立对象 | `toolchain.runtime_layout` |
| 函数/描述符 GC | 未引用 TC 函数与单元描述符从实际 link map 消失 | `toolchain.runtime_layout` |
| section | C 逐函数/数据 section；`_start`、AEABI、semihost、TC 函数与描述符命名 section | `conformance.s8_artifact`、`determinism.s7/s8/s9/s10` |
| 调试与统计 | 命名 text section 的 `code_bytes`、DWARF、linemap、真实 gdb 断点/单步通过 | `t1.observe`、`p4a.debug`、`t2.gdb*` |
| 语义回归 | 四 profile 差分、ABI、checked、平台、确定性与发布复现通过 | S7–S10、`release.t6_repro` |
| 宿主单元 | `runtime.unit` 覆盖类型专用 float32/整数路径与混合读取 | `runtime.unit` |
| 对抗验证 | 75 项失败关闭检查、35 个 M1/M2 负向变异全部杀死 | `adversarial.runtime_layout` |
| 流程自动化 | 对抗覆盖评估、全套对抗测试、`review-tc-code` 与 closeout 门禁默认执行 | `AGENTS.md`、`tests/closeout.py`、CI/ASan/Release |

结构报告为 `.tmp/runtime-layout/runtime-layout.json`（schema 1、`kind: "M2"`）。当前 CTest
注册 115 项（fast 57）；收尾包含 2 项自动门禁与 51 项静态检查。

## 复现

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure \
  -R '^(runtime\.unit|toolchain\.runtime_layout|conformance\.s8_artifact|t1\.observe|p4a\.debug|t2\.gdb.*)$'
ctest --test-dir .tmp/build --output-on-failure
python3 tests/closeout.py --build-dir .tmp/build --gates-only
python3 tests/closeout.py --build-dir .tmp/build
```

## 当前限制

- `D+1` 帧表、64 KiB/384 KiB 双 arena 与十进制缓冲几何增长属于 M3，尚未实施。
- 最终 B1→ELF/BSS 体积门槛、M4 全量对抗变异与 G12 属于 M4–M5，尚未执行。
