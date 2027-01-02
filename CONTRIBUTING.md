# 贡献指南

感谢关注 TC-Compiler。G0–G16c 全部通过：
0.0.46 clean-sheet 基线、0.0.47 工具链与工程模型、0.0.48 运行时模块化、0.0.49 后端执行效率、
0.0.50 内联汇编与私有 intrinsics、0.0.51 发布编排与发布安全加固均已交付。其[语言标准](docs/standards/TC语言及编译器标准-0.0.50.md)、
[内联汇编与运行时 intrinsics 设计](docs/designs/TC内联汇编与运行时Intrinsics设计-0.0.50.md)和
[开发测试计划](docs/plans/TC开发计划-0.0.50.md)已冻结，G14 PASS，v0.0.50 已正式发布。后续版本顺序见
[TC 开发目标规划 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md)，已交付范围与契约见
[TC开发调试工具链-0.0.47.md](docs/designs/TC开发调试工具链-0.0.47.md) 与
[TC工程模型-0.0.47.md](docs/designs/TC工程模型-0.0.47.md)。
最新正式发布分支为 **`tc-0.0.52`**，v0.0.52 已正式发布，G16a/G16b PASS。当前开发分支为 **`tc-0.0.54`**，G16c 已 PASS，G17 M0 v2 已冻结并由 M0 v3 增补条件编译，rollback tag 为 `gate-v0.0.53-g16c-corrective-4`。

English: [CONTRIBUTING.en.md](CONTRIBUTING.en.md)

参与即表示同意遵守 [行为准则](CODE_OF_CONDUCT.md)（[English](CODE_OF_CONDUCT.en.md)）。安全问题请按 [SECURITY.md](SECURITY.md)（[English](SECURITY.en.md)）私下报告。

## 当前可贡献内容

- 已发布 0.0.50 内联汇编与隐藏 runtime intrinsics 的回归、证据与文档一致性维护。
- 已发布 0.0.49 的回归、证据与文档一致性维护。
- 发布流程与 Release 门禁维护。
- 0.0.54/G17c 条件编译与 G17d 动态内存产品实现，以及 M1a/G17a、M1b/G17b 的对抗加固、证据和文档一致性维护。
- 0.0.50 标准、设计与测试计划的一致性维护，以及已交付 0.0.46 标准的歧义澄清与诊断/平台档案修订。
- 原生编译器设计补全（IR、ABI、profile、路线图）。
- `src/` 冻结契约、模块边界与前端接口。
- 32/64 字长语义、`usize`/`isize`、`sizeof`/`bitcast`/`trunc`/布局的目标相关规则。

当前**不接受**：

- 恢复历史实现或 C 宿主公共库/嵌入 API。
- 以旧实现行为为依据、绕过 0.0.46/0.0.50/0.0.54 标准的兼容补丁。
- 与当前文档任务无关的大规模重构。

## 文档优先

语言/语义/诊断变更必须先更新对应版本的标准；0.0.50 工作以 [TC 语言及编译器标准 0.0.50](docs/standards/TC语言及编译器标准-0.0.50.md) 为唯一规范权威，0.0.54 工作以 [TC 语言及编译器标准 0.0.54](docs/standards/TC语言及编译器标准-0.0.54.md) 为唯一规范权威，已交付基线见 [0.0.46 标准](docs/standards/TC语言及编译器标准-0.0.46.md)。设计文档、`src/CONTRACTS.md` 与测试计划不得增加、放宽或替代标准。intrinsics registry 只使用 TC 核心类型；私有 helper 签名与调用约定属于实现细节，不是 ABI 契约。架构变更同步对应设计文档。
0.0.47 已交付范围以两份 0.0.47 设计为准；0.0.48 的
[开发测试计划](docs/plans/TC开发计划-0.0.48.md)与[运行时模块化设计](docs/designs/TC运行时模块化设计-0.0.48.md)
已冻结，后续版本按 [TC 开发目标规划 0.0.51–0.0.61](docs/plans/TC开发目标规划-0.0.51-0.0.61.md)
的顺序推进。设计验收条款不是当前实现证据。

## 分支与提交

- 最新正式发布分支：`tc-0.0.52`，G16a/G16b PASS；当前开发分支：`tc-0.0.54`，G16c 已 PASS，G17 M0 v2 已冻结，rollback tag 为 `gate-v0.0.53-g16c-corrective-4`。
- 提交信息前缀遵循 [AGENTS.md](AGENTS.md) 的当前版本约定。
- 不要提交 `build/`、`.tmp/` 或生成物。

## 构建与测试

```sh
python3 tests/run.py --preset fast
python3 tests/run.py --preset ci
# 完整本地验证
python3 tests/run.py --build-dir .tmp/build
# 生成可复用证据的完整验证（core + gates + closeout）
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
python3 tests/closeout.py --build-dir .tmp/build
# macOS 日常 fast / 完整验证
python3 tests/run.py --preset macos-dev --parallel
# 可选：Ninja + ccache/sccache 自动发现
python3 tests/run.py --preset macos-dev-cache --parallel
python3 tests/run.py --preset macos-dev-full --parallel
```

构建依赖：Clang（严格 C11，禁用 GNU 语言扩展）、CMake 3.16+、Python 3、POSIX 2008 环境。
完整验证前可运行 `bash .github/scripts/required-tools.sh`；它检查 LLVM/QEMU/GDB 等必需工具，并确认 inline asm 外部符号 stub 已被 git 跟踪，缺失时立即失败。
可选加速依赖：macOS 执行 `brew install ninja ccache`（或 `brew install ninja sccache`），
Debian/Ubuntu 执行 `sudo apt-get install ninja-build ccache`。`macos-dev-cache` 使用 Ninja 与
`TC_COMPILER_CACHE=AUTO`；正式证据构建默认 `OFF`，缓存只加速编译，不缓存测试执行。
宿主特性测试宏必须按翻译单元收窄；使用 `realpath` 时定义 `_XOPEN_SOURCE=700`。
当前仅允许 format attribute、冻结运行时 section attribute 与目标平台受限内联汇编，溢出检查、CLZ、宽整数、
临时文件发布与断连处理采用可移植 C11/POSIX 实现。新增编译器扩展或平台接口前，请更新
[`src/CONTRACTS.md`](src/CONTRACTS.md#implementation-language-and-host-boundary)。

构建产物为私有 `tc_core` 与 `tc`/`tc-vm`/`tc-aot`。当前能力、CLI、平台与实现限制统一见
[README.md](README.md)，模块所有权见 [src/README.md](src/README.md) 与
[src/CONTRACTS.md](src/CONTRACTS.md)。`--syntax-only`/`--sem-only`/`--static-only`
都是部分检查；普通 `tc-vm` 执行参考 VM，普通 `tc-aot` 发射目标汇编。

测试入口、标签、证据与性能口径统一见 [tests/README.md](tests/README.md)。耗时脚本支持
`--jobs` 有界并行；mutation 使用定向增量构建；`TC_TEST_METRICS=1` 可开启观测性耗时与
子进程计数，时间与 RSS 仍不作为门禁阈值。当前测试基建还包含性能基线工具链绑定、
审查证据 JSON/JUnit/worktree/输出身份完整性校验、构建树产品工具发现、root 权限负向测试
与 LEX fuzz 确定性分片。root 执行时，权限负向子进程会切换到 `nobody`，缺少账户或 fixture
不可遍历均失败关闭，不以 SKIP 跳过。常用命令：

测试调度使用版本化耗时模型、父级聚合 fixture 子项与身份绑定续跑；`adversarial.mutation`
分为 4 个独立 shard，`backend.perf` 共享环境基线，`frontend.memory_baseline` 分为 12 个 report
子项。重 CPU 测试申请全部 CPU 槽，重建/长跳转测试共享 `tc-heavy` 资源锁。

耗时与缓存观测命令：

```sh
python3 tests/tools/acceptance_report.py --report-dir .tmp/acceptance \
  --phase ctest --shard-count 4 --top 20 --check
ccache --show-stats   # 或 sccache --show-stats
```

`duration_s` 是测试项自身耗时，`effective_duration_s` 包含归属 fixture，`shard_duration_s`
才是阶段批次墙钟时间。当前没有覆盖构建、core、gates、closeout 与静态清单的端到端总计时器；
耗时和缓存命中率只作观测，不改变门禁。

`tests/run.py --parallel` 默认将构建与 fast CTest 并行度上限设为 4；`macos-dev-full`
使用独立构建、内部 2 并发与 CTest 2 路并行，避免 QEMU 高并发争用。可用 `--jobs`/
`--test-jobs` 显式覆盖。

```sh
# 快速回归
ctest --test-dir .tmp/build -L '^fast$' -j 4 --output-on-failure
# PR 影响分析（基础设施或共享契约变更自动回退全量）
python3 tests/tools/test_impact.py --base <base-sha> --head HEAD --build-dir .tmp/build
# 本地 staged、unstaged 与 untracked 改动
python3 tests/tools/test_impact.py --worktree --build-dir .tmp/build
# 对抗测试（fast 与 slow 入口）
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
# harness 高负载压力回归
ctest --test-dir .tmp/build -R '^harness\.selftest_stress$' --output-on-failure
# 工程、调试与发布回归
ctest --test-dir .tmp/build -R '^project\.|^linemap\.|^p4a\.|^toolchain\.(debug_elf|g11_evidence|diag_json|presets|reduce|performance_baseline)|^determinism\.s1_runner$|^t[124]\.|^gdb_|^vm\.gdb\.|^release\.(layout|t6_repro|s10_audit|audit_selftest)' --output-on-failure
# S1 确定性分片反馈（不替代完整 determinism.s1）
python3 tests/determinism/s1_determinism.py .tmp/build/src/driver/tc-vm \
  .tmp/build/tc_adapter.py tests/conformance .tmp/determinism-shard \
  --phase repeated --shard-index 0 --shard-count 8
# 使用 CMake 配置的工具链环境执行手工脚本
python3 tests/run.py --build-dir .tmp/build --exec -- \
  python3 tests/tools/s9_capacity_report.py --check
# 完整收尾门禁（2 项自动门禁 + 51 项收尾检查；48 项复用 CTest 证据）
python3 tests/closeout.py --build-dir .tmp/build
```

每次实现默认评估并补齐 `tests/adversarial/` 覆盖：PR 运行 fast/受影响对抗，候选与分支收尾
运行全套对抗测试并完成 `review-tc-code` 自审；审查以 `src/**/*.c` 与 `src/**/*.h` 实现代码为主，
Python 脚本仅作为测试、证据与工具链支撑。候选/收尾自动执行 `tests/closeout.py` 的差异/对抗门禁
与 51 项收尾检查；该命令默认复用身份匹配的 acceptance gates 证据，48 项重复 CTest 检查不再次执行，
3 项独立审计有界并行。CI/ASan/Release 与 PR 模板按 PR、候选、发布层级暴露同一套门禁义务。

子目录 README 按“用途与范围 → 快速开始 → 结构与入口 → 契约与规则 → 验证与证据 → 参考”
组织。新增目录时先提供可运行的最小命令，再说明入口与失败策略；能力清单和测试计数链接到
根 README、`src/CONTRACTS.md` 与 `tests/README.md`，不在多处复制。

默认构建注册 204 项（fast 108），`TC_FRONTEND_MEMORY_STATS=ON` 统计构建注册 233 项；收尾包含 2 项自动门禁与 51 项收尾检查。G0–G16c 全部通过，v0.0.52 已正式发布；G16c active rollback tag 为 `gate-v0.0.53-g16c-corrective-4`。
源码规模由 `toolchain.source_size` 管理：新增 C/H 文件超过 2,500 行或 120 KiB 会失败，超过 1,500 行或 80 KiB 会提醒；当前无 allowlist。SEM、IRGen、工程测试 runner、AOT 驱动、三后端 emitter 与 GDBstub 已按职责拆分。
0.0.54/G17 M0 v2 已冻结，M0 v3 已增补条件编译并重新冻结；M1a/G17a 已关闭。M1b/G17b 已实现枚举 SYN/SEM/CT/IR lowering、四个诊断和六项聚焦套件，独立 Oracle、`G17-MUT-14`–`G17-MUT-18` 正式变异、本地全量 CTest、closeout 与全套对抗验证通过；扩展对抗覆盖全部底层类型、符号/后缀/范围、const_expr、哈希碰撞、跨模块 CT 启动顺序、精确诊断位置、比较/switch/sizeof 与四 profile AOT ABI 边界。annotated gate tag `gate-v0.0.54-g17b-r2` 已创建；签名 CI evidence 已通过，catalog 中 G17b 为 passed。M2/G17c 已实现条件环境、Token 选择、条件导入、调用入口与四个诊断，独立 Oracle 和 `G17-MUT-19`–`G17-MUT-24` 正式变异通过；annotated gate tag `gate-v0.0.54-g17c` 已创建，签名 CI evidence 已通过，catalog 中 G17c 为 passed。`toolchain.g17_contract`、`g17_evidence.py` 与 `gate_evidence.py` 校验冻结契约和证据语义；M3–M5/G17d 动态内存契约已冻结，尚未实现，0.0.54 诊断表为 95 码。
PR 运行 fast/受影响测试，全量回退使用单批 CTest；push/`workflow_dispatch` 在 Linux Release statistics
构建上运行完整 core/gates/closeout，push 另跑特权 GDB peer 门禁，macOS 运行并行 fast、代表性 AOT 冒烟与隔离长分支证据；
Linux core 排除绑定 macOS B0 工具链的 `frontend.memory_time`，ASan core 排除要求非 sanitizer Release 候选的
`frontend.memory_reproducible` 与 `frontend.performance_time`；
macOS build、host 与 G16 准备合并为单个 job，避免多次获取 hosted runner；`frontend.memory_time` 在 macOS 生成隔离 acceptance 证据，Linux 按 macOS build artifact 身份校验后组装、签名和上传最终 bundle；
`conformance.s10_long_branch` 日志/JUnit 纳入签名 G16a/G16b bundle，Release 仍独立复跑。发布工作流变更必须保持自动/手动 tag 的
commit/tag、catalog gate evidence 引用、candidate/ASan bundle、measurement host report 与签名 G11 证据门禁、action SHA 固定、默认只读权限、禁止
`pull_request_target` 和失败开放步骤，并通过 `adversarial.release_workflow` 与 `release.s10_audit`。
AOT 差分/工具链测试需要
`clang`、`llvm-ar`、`llvm-nm`、`ld.lld`、`qemu-system-aarch64`、`qemu-system-arm` 与
`qemu-system-riscv32`；P4a 另需 `llvm-dwarfdump`，T2/T3 另需 `gdb`。完整依赖与
`-DTC_ENABLE_AOT_TESTS=OFF` 边界见 README。

## 发布

正式发布必须遵循 [TC 发布流程](docs/process/TC发布流程.md)。核心约束：

- 分支 CI、ASan、签名 G11 证据、tag 与 Release 绑定同一个最终候选提交；
- 自动 Release 的 `workflow_run` 使用 `master` 上的工作流，因此必须先将 `master` 快进到最终候选提交；
- 独立 `GDB Evidence` 工作流生成的签名证据必须绑定最终提交和发布分支；
- candidate bundle 必须依赖 macOS `test-host`；Release Evidence 主动调度候选 CI/ASan，Release gate 验证签名 Release Evidence 并拒绝重复发布；
- Release Evidence、Release Gate、双平台构建、布局验证与 Publish 全部成功后才能关闭门禁；Release tag 不重复完整 CI/ASan；
- 已发布 tag 不得移动；未发布 tag 的移动必须取得明确确认。

## 提 Issue

请先搜索已有 Issue 与文档。报告请包含：

- 目标文档与章节（标准/设计）；
- 期望规则 vs 当前文本；
- 若涉及 32/64：明确字长与示例；
- 是否有可复现的 TC 片段（可用 `--static-only` 复现静态阶段行为）。

## 提 Pull Request

1. 基于 `master` 或当前开发分支开短生命周期分支。
2. 做最小必要改动；避免无关格式化。
3. 检查文档内部链接与 `§` 引用。
4. 用户可见变更更新 [CHANGELOG.md](CHANGELOG.md) / [CHANGELOG.en.md](CHANGELOG.en.md)。
5. 评估并补齐对抗覆盖：PR 运行 fast/受影响对抗，候选与分支收尾运行全套对抗测试，完成 `review-tc-code` 自审。
6. 阶段/分支收尾按 [AGENTS.md](AGENTS.md) 的“收尾工作”和
   [详细收尾清单](.stepcode/constraints/closeout.md) 清理文档；`tests/closeout.py` 自动执行差异/对抗门禁与 51 项收尾检查。
7. Agent 协作使用 [StepCode 项目资源](.stepcode/README.md) 中的技能与 `/closeout` 提示词；项目规则仍以 [AGENTS.md](AGENTS.md) 为准。
