# 0.0.50 inline-assembly fixtures

本目录保存 0.0.50 的 fixture 清单、诊断位置样本与 descriptor 协议；fixture 本体不是独立产品套件，但由真实前端、IR、后端、运行时与对抗套件消费。
`manifest.json` 使用 schema 2，与 `TC开发计划-0.0.50.md` 附录 A 的 50 个 case 一一对应；
每个 case 显式枚举一个或多个子用例与源码/descriptor 文件；另有导入模块与外部符号 stub 作为真实链接输入。

## 执行模型

- `fixture_kind=asm-source`：源码为 TC 文件，selector 必须为 `aarch64`、`arm32` 或
  `riscv32`；AOT profile 必须与 selector 匹配。VM 拒绝使用 `execution_mode=vm` 与
  W32/W64 档案。
- `fixture_kind=intrinsic-ir`：源码为私有 IR JSON descriptor，selector 为 `null`，不得
  携带 asm 目标元数据。descriptor 包含数值 ID、TC 核心参数/结果类型、terminator、效果、
  trap 集合与保留状态；intrinsics 不是 TC 源码语法。
- `fixture_kind=asm-ir`：使用 JSON descriptor 表达源码无法覆盖的 `TC_ASM` IR 形状或输出路径，
  descriptor 必须记录 selector、raw body、operand、clobber、label、line span 与 aux 所有权。
- `fixture_kind=toolchain`：使用 JSON descriptor 表达独立汇编器/对象审计变体，必须记录
  selector、结构化变异与期望退出码；外部 probe 实际消费 descriptor 生成汇编并执行对象审计。
- `expect_target_mismatch=true`：显式列出不匹配的 profile/selector 对，并期望
  `TC_CE_ASM_TARGET`；未知 selector 只允许用于该路径。
- 复杂 case 使用多个子用例表达互斥期望，不得把多个首诊或退出结果压缩到单个子用例。

## 覆盖要求

- `TC-ASM-0027` 与 `TC-ASM-0046` 包含非空 `asm_external_symbols` 正向路径；`0046`
  同时保留默认空集拒绝路径。正向路径以同名 `<symbol>.S` stub 作为真实链接输入；这些 stub 必须纳入版本控制，CI 通过 `git ls-files` 防止本地未跟踪文件造成假通过。
- 后端测试额外覆盖 AArch64/ARM32 literal pool 外部符号默认拒绝、私有 allowlist 正例、pool 跳过执行、raw `$foo`/`$d` 定义拒绝、注释/字符串中的 mapping/compiler-helper 名称、同 section 多 range 与跨 section 来源审计，以及 100k raw-line 与 20k managed-label 规模回归。
- `asm_external_symbols` 只由私有测试 harness 消费，不进入公开 CLI。
- `diagnostic_positions.json` 冻结 7 个 asm 专用码的位置样本；loader 直接从源码校验 token 行列，产品首诊由前端测试验证。
- `assertions` 中的 `cover:<id>` 是机器可读结构覆盖标记；fixture 与外部探针共同覆盖计划 §3.5 的 100 个要求。
- CRLF、bare CR 与 `end` 尾随空格使用受控 LF 模板；loader 通过 `materialize_source()` 在 `.tmp/` 物化真实字节变体，避免在版本库中保留故意空白。
- 当前 0.0.54 语料对 `TC-ASM-0037` 使用显式标准增量：raw body 行注释不透明，`end /// comment` 报告 `TC_CE_SYNTAX`；已发布的 0.0.50 计划保持历史原文。
- 期望来源必须引用标准或计划，不得从当前编译器输出反填；正例 stdout、终止性、导入闭包、外部符号 stub 与诊断位置均由 loader 校验。

## 校验命令

```sh
python3 tests/tools/inline_asm_fixtures.py --check
python3 tests/tools/inline_asm_fixtures.py --selftest
python3 tests/tools/inline_asm_manifest_gen.py
python3 tests/tools/inline_asm_gate.py --check --require-frozen
python3 tests/tools/inline_asm_gate.py --selftest
python3 tests/adversarial/inline_asm_gate_adversary.py
```

生成器只重建冻结清单；生成结果必须与版本化文件一致，不得手工追加未映射的 case。
