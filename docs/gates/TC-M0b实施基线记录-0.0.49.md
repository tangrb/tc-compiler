# TC M0b 实施基线记录 0.0.49

## 结论与范围

- **PASS**：M0b 的宿主能力/事实/帧分析/报告接口、fixture 验证与四 profile B0 已落地。
- 新增模块只加入宿主编译器 `tc_core`，不进入目标运行时，也未被三后端 lowering 消费；既有生成指令保持不变。
- 报告 DTO、23 个 reason code、固定字段顺序与 JSON 序列化已实现；产品 `--opt-report` CLI 接线尚未实施。
- B0 使用 M0a calibration 的固定迭代数；calibration 原始环境保留在 `calibration_environment`，当前 provenance 记录 M0b 宿主文件。

## 证据入口

| 范围 | 结果 | 入口 |
| --- | --- | --- |
| 能力/访问事实 | 四 profile 能力表、W32/W64 标量宽度、直接访问资格 | `backend.opt_facts` |
| 帧分析 | 保守 registry、checked shadow、frame pointer candidate、static base | `backend.frame_analysis` |
| 报告契约 | 字段/类型/顺序、saved mask、reason code、JSON 确定性 | `backend.report` |
| fixture | 26 case、35 子用例、496 checks、169 结构断言 | `backend.execution` |
| 四 profile B0 | 9 workload 的 asm/obj/ELF/flat 跨根字节一致，dynamic insns 与 calibration 一致 | `backend.perf`、`.tmp/build/backend-efficiency-b0.json` |
| M0b 对抗 | fixture 断言词表、B0 profile/artifact/count 失败关闭 | `adversarial.backend_efficiency_m0b` |
| 完整回归 | 132/132 CTest 通过 | 完整 CTest |
| 收尾门禁 | 对抗 11/11、51/51 静态检查通过 | `tests/closeout.py --build-dir .tmp/build` |

## 复现命令

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
ctest --test-dir .tmp/build -R '^backend\.(opt_facts|frame_analysis|report|execution|perf)$' --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.backend_efficiency_m0b$' --output-on-failure
python3 tests/closeout.py --build-dir .tmp/build
```

## 当前限制

- 后续 M1–M4 与 G13 的当前结论见 [G13 记录](TC-G13门禁报告-0.0.49.md)。
- 本记录只证明 M0b 宿主基线，不宣称后续性能提升或产品优化实现通过。
- ARM32 F64 仍为软件 helper；RISC-V32 F/D 的最终实现状态见 G13 记录。
