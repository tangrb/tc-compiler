# TC-Compiler — Agent 指南

本文件由 StepCode 始终加载，只保留当前基线、非协商规则和路由。详细项目状态、导航与收尾清单已拆分到
[.stepcode/reference/project-state.md](.stepcode/reference/project-state.md)、
[.stepcode/reference/navigation.md](.stepcode/reference/navigation.md) 和
[.stepcode/constraints/closeout.md](.stepcode/constraints/closeout.md)，按需读取。

## 当前基线

- 当前开发分支为 `tc-0.0.54`；0.0.54/G17 M0 已冻结。
- 版本：0.0.54 工具链、0.0.54 语言与契约 3 已落地；工具链版本不参与语言契约检查。
- 当前语言契约以 `docs/standards/TC语言及编译器标准-0.0.54.md` 为准；0.0.50 为已交付语言增量，
  clean-sheet 实现基线见 `docs/standards/TC语言及编译器标准-0.0.46.md`。
- G17a/G17b 已关闭；G17c 产品行为已实现但 gate 尚未关闭；G17d 尚未实现。未关闭当前 gate 不得启动其依赖的下一 gate。
- 默认构建注册 CTest 204 项（fast 108）；统计构建注册 233 项。默认对抗套件 35 项，统计构建 36 项。
- 源码模块化已完成；`toolchain.source_size` 管理 C/H 文件规模，当前 0 个 allowlist、0 个硬门禁违规。
- 当前跨架构与调试验证入口包括 `riscv32`、S10、`t2.debug`、`t2.gdb`、`vm.gdb.protocol` 与 `--gdb-stdout-journal`；完整入口见项目状态参考。
- 不提供 C 宿主公共库、嵌入 API/ABI；三个入口只链接私有静态 `tc_core`。实现上限、退出码和平台边界见项目状态参考与 `src/CONTRACTS.md`。

## StepCode 项目资源

| 场景 | 资源 |
| ---- | ---- |
| 定位模块、调用链、诊断或权威文档 | `/skill:tc-architecture` |
| 新增语言、编译器、运行时、后端或工具链能力 | `/skill:add-compiler-feature` |
| 构建、选择测试、排查失败或运行确定性/性能检查 | `/skill:run-tests` |
| 代码审查、PR 审查或合并前自检 | `/skill:review-tc-code` |
| 长会话检查点与压缩 | `/checkpoint` |
| 文档、注释与收尾验证 | `/closeout` |

技能只提供工作流与路由，不是事实源。当前能力、实现限制、测试入口与计数必须从
`README.md`、`src/README.md`、`src/CONTRACTS.md` 与 `tests/README.md` 获取；不得在技能中复制后逐渐过期。

## 工作规则

1. **先读文档，再动骨架**：语义/诊断以标准为准，架构以设计说明书为准。
   **实现证据优先硬约束**：文档只定义义务，不构成实现证据。禁止从文档表格、字段名或编号关系直接外推源码、
   fixture、manifest、测试期望或产品行为；任何 `PASS`/准入结论必须由真实文件、可执行 harness、独立探针或
   产品测试锚定，并注明证据等级。完整判定、停止条件与审查清单见
   [.stepcode/constraints/implementation-evidence.md](.stepcode/constraints/implementation-evidence.md)。
2. **不要恢复旧实现**：不得从 git 历史或旧分支复制旧实现；0.0.46 按设计重写。
3. **标准规范不得反向依赖过程性文档或产物**：语言标准规范必须自包含，不得引用开发计划、门禁报告、测试计划、
   审计记录、CI、Release、Evidence 或具体源码、二进制、报告作为语义、诊断或合规依据；过程材料只能引用标准。
4. **文档改动最小化**：只改相关章节；不得凭旧实现行为反推语义。
5. **每版本单一 gate 文档**：`docs/gates/` 下每个版本只能保留一份 gate 文档；子 gate、子阶段和条件项作为文档内章节。
   多 gate 版本使用父 gate 名称命名，例如 `TC-G0-G10门禁报告-0.0.46.md` 与 `TC-G16门禁报告-0.0.52.md`。
6. **32/64 同时考虑**：`usize`/`isize`、`sizeof`、`bitcast`/`trunc`、布局与诊断的字长差异必须显式处理。
7. **构建与测试**：完整验证先生成 core acceptance 证据，再运行 closeout：
   `cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang && cmake --build .tmp/build && python3 tests/acceptance.py --build-dir .tmp/build --phase ctest --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single --test-jobs 4 --resume && python3 tests/closeout.py --build-dir .tmp/build`。
   fast/impacted 分片不能替代该完整覆盖；原始 `ctest` 仍可用于诊断，但不生成 closeout 复用证据。
   `--syntax-only`/`--sem-only`/`--static-only` 都是部分检查，退出 0 不表示程序有效；`--static-only` 含 CT 与 IR 最终化。
   普通 `tc-vm` 执行参考 VM；普通 `tc-aot` 发射目标汇编，`--emit=asm|obj|elf|flat` 经 clang/lld 生成产物。
   无后端/工具链映射的档案显式退出 70 且不发布错误产物。S1 分片只作反馈，不得替代完整 `determinism.s1`；
   性能报告只记录观测，不得把时间或 RSS 当成未约定门禁。工具链依赖与 focused 命令见 `/skill:run-tests`。
8. **临时文件隔离**：所有临时脚本、fixture、日志与编译产物必须放在项目根目录 `.tmp/`；不得使用系统临时目录或
   其它项目外位置。不得提交 `build/`、`.tmp/` 或生成物。
9. **对抗与审查默认强制**：每次实现都必须评估是否新增或更新 `tests/adversarial/` 覆盖；语义、运行时、后端、
   工具链、文件身份或发布门禁变更不得以 N/A 跳过。PR 运行 fast/受影响对抗；候选与分支收尾运行
   `ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure`，并按 `/skill:review-tc-code` 审查本次 diff。
   发布工作流变更还必须通过 `adversarial.release_workflow` 与 `release.s10_audit`。
10. **提交信息**：`docs(0.0.54): ...` 或 `chore(0.0.54): ...`。
11. **代码注释边界**：注释只解释代码本身、引用标准/设计条款或自包含事实；不得引用阶段编号、门禁报告、
    测试计划或审计结果。测试用例 id 只用于测试/覆盖追溯。
12. **收尾即清理**：每个阶段或分支收尾必须执行下方“收尾工作”；文档清理是门禁的一部分，不是可选整理。
13. **正式发布**：必须遵循 `docs/process/TC发布流程.md`；最终候选提交、签名 Release Evidence、master、tag 与
    Release 必须一致。未完成当前列车不得启动下一列车。
14. **语言标准自包含审查**：审查任何版本的语言标准时，只能以被审标准正文及其明确引用的国际标准或正式规范为依据；
    不得用设计文档、开发计划、PhaseSpec/schema、实现代码、测试、旧版本标准、门禁报告或审计记录补足、反向解释或
    裁定语义。标准自身未定义、冲突或不可判定的内容，必须作为标准问题报告。
15. **工具调用与上下文预算**：遵守
    [.stepcode/constraints/token-efficiency.md](.stepcode/constraints/token-efficiency.md)。禁止轮询后台任务，合并细碎命令并
    限制工具输出；长任务在上下文约 300k token 或连续工具调用约 200 次时使用 `/checkpoint`，然后 `/compact`。
16. **始终加载上下文预算**：`AGENTS.md` 只保留当前基线、非协商规则和路由。详细状态、导航、清单和流程必须放入
    `.stepcode/reference/` 或 `.stepcode/constraints/`；`docs.cleanup` 会检查文件大小和拆分接线，
    `toolchain.source_size` 会检查 C/H 文件规模，禁止把长清单或巨型实现文件重新塞回核心模块。

## 收尾工作

阶段/分支收尾按以下清单执行，顺序固定；第 6 步的完整命令与 51 项检查见
[.stepcode/constraints/closeout.md](.stepcode/constraints/closeout.md)。

1. **冻结规范文档**：不改标准、设计、测试计划的语义条款；只允许修正链接或必要的交叉引用。
2. **清理过程与历史内容**：从非规范文档中删除逐轮审查、勘误/修复日志、环境快照、过期状态与已被取代的约定。
3. **收敛门禁记录**：`docs/gates/` 只保留 G 状态表与每版本一份 gate 文档；子 gate 作为文档内章节。
4. **归并当前约定**：仍影响实现的诊断位置、边界裁定、已知限制与移交事项写入 `src/CONTRACTS.md`。
5. **同步当前状态**：更新 README/AGENTS/CONTRIBUTING/文档地图/测试 README 的当前能力、计数、门禁状态与链接。
6. **全量验证**：执行完整构建/CTest、`tests/closeout.py`、全套对抗测试及详细清单中的静态用例表、fuzz、golden、
   traceability 与文档检查。聚焦命令不能替代完整清单。
7. **提交与洁净**：以规定提交信息提交清理结果；确认 `git status` 干净，`build/`、`.tmp/` 与生成物未入库。

`docs.cleanup`（`tests/tools/docs_cleanup_check.py`）是上述清理的固定门禁；出现过程记录、提交固定引用、
门禁记录超长、changelog 版本重复或 `AGENTS.md` 超出上下文预算时失败。

## 详细参考

- 当前项目状态、实现边界与验证入口：[project-state.md](.stepcode/reference/project-state.md)
- 模块、测试、证据与发布导航：[navigation.md](.stepcode/reference/navigation.md)
- 收尾工作详细清单：[closeout.md](.stepcode/constraints/closeout.md)
- StepCode 资源索引：[.stepcode/README.md](.stepcode/README.md)
