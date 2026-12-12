# 0.0.50 inline-assembly fixtures

本目录保存 FD 冻结的 fixture 清单草案与诊断位置样本，不是已实现的产品测试套件。
`manifest.json` 与 `TC开发计划-0.0.50.md` 附录 A 的 50 个 case 一一对应；每个 case
显式枚举子用例、profile、selector、构建模式、期望、契约 ID 和测试入口。

- `status: frozen-draft` 只表示清单已冻结；源码与侧车由 M0b 建立。
- `asm_external_symbols` 默认空集，只由私有测试 harness 消费，不进入公开 CLI。
- `diagnostic_positions.json` 冻结 7 个 asm 专用码的位置样本；产品首诊由 M1 验证。
- 期望来源必须引用标准或计划，不得从当前编译器输出反推。

校验命令：

```sh
python3 tests/tools/inline_asm_manifest_gen.py
python3 tests/tools/inline_asm_gate.py --check
python3 tests/tools/inline_asm_gate.py --selftest
```

生成器只重建清单草案；生成结果必须与冻结文件一致，不得手工追加未映射的 case。
