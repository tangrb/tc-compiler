# 收尾工作详细清单

本文件是 [AGENTS.md](../../AGENTS.md)“收尾工作”第 6 步的详细清单，只在阶段或分支收尾时按需读取。
顺序和门禁要求不得自行放宽；聚焦命令不能替代完整清单。

## 1. 冻结规范文档

不改标准、设计、测试计划的语义条款；只允许修正链接或必要的交叉引用。

## 2. 清理过程与历史内容

从 README、AGENTS、CONTRIBUTING、CHANGELOG、`docs/gates/`、`src/README.md`、
`src/CONTRACTS.md`、`tests/*/README.md` 等非规范文档中删除：

- 逐轮审查、早期复核、勘误与修复日志；
- 环境快照、逐轮实测记录和已完成提交的固定引用；
- 把在线 Release、CI、Issue 或网页作为语义/验收权威的表述；
- 按日期堆叠的迭代 changelog 条目、过期阶段状态与计数；
- 已被当前实现取代的约定或“历史实现如何做”的叙述。

详细过程保留在 git 历史中，不进入分支文档。

## 3. 收敛门禁记录

`docs/gates/` 只保留 G 状态表与每版本一份 gate 文档；子 gate、子阶段和条件项作为文档内章节保留。
每份 gate 文档只包含当前结论、范围、证据入口、复现命令与当前限制，不复述审查过程。

## 4. 归并当前约定

仍影响实现的诊断位置、边界裁定、已知限制与后续阶段移交事项写入 `src/CONTRACTS.md`，
不留在门禁过程记录中。

## 5. 同步当前状态

更新 README/AGENTS/CONTRIBUTING/文档地图/测试 README 的当前能力、测试计数、门禁状态与链接；
CHANGELOG 按发布版本收敛为当前条目。

## 6. 全量验证

先执行：

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang &&
cmake --build .tmp/build &&
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
```

再运行 closeout；它会执行/复用全套 adversarial gates，并复用身份匹配的 48 项 core CTest 证据：

```sh
python3 tests/closeout.py --build-dir .tmp/build
```

该命令默认验证并复用身份匹配的 acceptance gates 证据；不匹配或缺失时执行原始 gates，
并执行 `git diff --check HEAD` 与全套 `adversarial.*` CTest。gates 与收尾检查均支持中断后续跑：

- 已完成 gates 时使用 `--phase static`；
- 需要强制重跑原始门禁时使用 `--no-reuse-gates`；
- 需要强制重跑收尾检查时使用 `--no-resume-static`。

随后确认以下检查全部通过：

```sh
tests/conformance/static/*_cases.py --check
tests/conformance/runtime/s6_cases.py --check
tests/conformance/static/s6_static_cases.py --check
tests/conformance/diff/s7_cases.py --check
tests/conformance/diff/s7_fuzz.py --check
tests/conformance/abi/s7_abi_cases.py --check
tests/conformance/tools/s7_toolchain_cases.py --check
tests/conformance/tools/s7_static_parity.py --check
tests/determinism/s7_determinism.py --check
tests/conformance/diff/s8_cases.py --check
tests/conformance/abi/s8_abi_cases.py --check
tests/conformance/abi/s8_interop_cases.py --check
tests/conformance/diff/s8_*_fuzz.py --check --seeds 64
tests/conformance/checked/s8_checked_cases.py --check
tests/conformance/tools/s8_static_fuzz.py --check
tests/conformance/consistency/s8_consistency_cases.py --check
tests/conformance/tools/s8_artifact_cases.py --check
tests/determinism/s8_determinism.py --check
tests/conformance/platform/s9_baremetal_cases.py --check
tests/conformance/platform/s9_arm32_cases.py --check
tests/conformance/abi/s9_arm32_interop.py --check
tests/conformance/abi/reverse_interop_cases.py --check
tests/tools/abi_mutation_audit.py --check
tests/tools/s9_capacity_report.py --check
tests/tools/s9_softfloat_audit.py --check
tests/conformance/tools/s9_static_parity.py --check
tests/conformance/platform/s9_profiles.py --check
tests/determinism/s9_determinism.py --check
tests/conformance/platform/s10_riscv32_cases.py --check
tests/conformance/platform/s10_limits_cases.py --check
tests/conformance/abi/s10_riscv32_interop.py --check
tests/conformance/abi/s10_reverse_interop.py --check
tests/conformance/abi/s10_abi_fuzz.py --check --seeds 32
tests/conformance/tools/s10_static_parity.py --check
tests/conformance/tools/s8_static_fuzz.py --check --profile=riscv32-baremetal
tests/conformance/tools/s10_frontend_scale.py --check
tests/conformance/checked/s10_checked_cases.py --check
tests/conformance/platform/s10_long_branch.py --check
tests/conformance/longterm/s10_longterm.py --check
tests/determinism/s10_determinism.py --check
tests/tools/s10_release_audit.py --check
tests/golden/validate.py
tests/golden/run.py .tmp/build/src/driver/tc-vm
tests/traceability/coverage.py --check
tests/tools/docs_cleanup_check.py
```

`docs.cleanup` 是上述清理的固定门禁：出现逐轮审查记录、勘误日志、提交固定引用、门禁记录超长或
changelog 版本重复时失败。

## 7. 提交与洁净

以 `docs(0.0.54): ...` 或 `chore(0.0.54): ...` 提交清理结果；确认 `git status` 干净，
`build/`、`.tmp/` 与生成物未入库。未获得用户明确要求时，不自动提交、推送或改写 Git 历史。
