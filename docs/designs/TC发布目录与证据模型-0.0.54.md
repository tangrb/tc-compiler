# TC 发布目录与证据模型 0.0.54

## 0. 文档定位

- 文档状态：已冻结；本文件规定发布目录、gate tag、Gate/Phase/Release Evidence 与 CI 分层的机器可读契约，对应工具链已实现。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 当前已发布语言基线为 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md)；R2 候选语言语义以 [TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。
- 发布流程见 [TC 发布流程](../process/TC发布流程.md)。
- 本文不改变语言、诊断、IR、ABI 或目标产物契约。

规范优先级为：语言/编译器标准 → release catalog → 对应 JSON schema → 本文 → 发布流程。机器可读 schema 规定字段形状，本文规定验证与失败关闭语义；冲突时不得发布。

## 1. 问题与目标

旧模型把阶段版本、gate tag、最终候选、CI 证据和本地 tag 混在一起，导致：

- 内部阶段版本被误解为正式 Release；
- 最终候选变化后反复创建 corrective gate tag；
- 本地 milestone tag 成为证据工具依赖；
- macOS hosted runner、跨宿主身份和重复完整 CI 放大发布脆弱性。

新模型将版本、gate、证据和发布拆开，并保持失败关闭。

候选必须满足语言标准 0.0.54 的完整静态与运行时可观察契约，包括 95 个诊断码、52 个源码 opcode、53 个内部 IR opcode、W32/W64、四个正式 AOT profile 以及标准 §14.4 的全部验证项。Release Evidence 必须绑定该标准版本与契约版本，但不得把流程文档反向变成语言语义。

## 2. 唯一发布目录

机器可读事实源为 [trains.json](../releases/trains.json)，schema 为
[release-catalog.schema.json](../gates/schemas/release-catalog.schema.json)。

目录记录：

- `train`：R0–R4 发布列车；
- `release`：列车终点的正式版本、tag 和 commit；
- `phase`：内部阶段版本、状态和 PhaseSpec；
- `gate`：gate ID、状态、annotated tag 和通过提交；`not_applicable` gate 的 `tag`、`commit`、`evidence` 均为 `null`。
- `evidence`：passed gate 的不可变 `tc-gate-evidence-ref-v1` 引用；planned/active/not_applicable gate 为 `null`。

规则：

1. 正式 Release 只能使用目录中登记的 `release.tag`。
2. 阶段版本不是正式 Release 版本。
3. 已发布列车的 release commit 和 gate commit 不可变。
4. 新 gate 通过前不得创建 gate tag。
5. 目录、PhaseSpec、workflow 和审计工具不得各自维护列车成员清单。
6. catalog 使用 `tc-release-catalog-v2`；train ID、phase version、gate ID、gate tag 与 release tag 在目录内必须唯一。
7. `released` 列车的 release commit、phase/gate 状态与 gate commit 不可变；后续修复使用新版本或 patch 版本。
8. schema 拒绝未知字段、非法状态组合、空 commit/tag 和不符合 legacy/modern 名称规则的 gate tag。
9. `not_applicable` gate 必须具有显式 `tc-gate-na-v1` 决策记录；Release Evidence 以 artifact 路径和 SHA-256 绑定该记录，不得用能力 gate tag 或空 evidence 代替。

## 3. Tag 契约

- 正式 Release tag：`vX.Y.Z`，只在列车终点创建。
- 正式 Release tag 只能在 Release Evidence 生成并验证后创建；已存在 tag 只校验其指向，不移动、不强推。
- Gate tag：0.0.54 起统一使用 `gate-vX.Y.Z-g<gate>`；只有 R0/G15 历史单 gate 允许 `gate-vX.Y.Z`。
- R0/G15 reopen 使用 `gate-vX.Y.Z-r<N>`；现代 gate reopen 使用 `gate-vX.Y.Z-g<gate>-r<N>`。
- Gate tag 必须为 annotated，并精确指向 catalog 中该 gate 的通过提交；验证必须查询远程 ref 或直接使用 commit SHA，不得以本地 tag 作为事实源。
- 既有 `corrective-*` tag 作为历史证据保留；新 gate 不再使用 corrective 流程。
- gate 重新开放后使用 `-r<N>` revision tag，旧 tag 不移动。
- 不再创建 `m1/m2/m3-*` milestone tag；阶段身份使用 commit SHA。
- 本地 tag 只是远程 ref 的缓存。工具必须从 `origin` fetch 或直接使用 commit SHA。
- 0.0.51–0.0.53 的 historical gate 可使用 schema 的 legacy `corrective-*` 名称；0.0.54 起的现代 gate 只能使用 `-r<N>` reopen 名称。

## 4. Gate Evidence 与 Release Evidence

### 4.1 Gate Evidence

Gate Evidence 在 gate 通过提交上生成，包含：

- PhaseSpec、fixture、报告、测试、变异和条件项；
- gate tag 与 evidence commit 精确绑定；
- CI run、工作流、仓库和 artifact 身份；
- 测量宿主、工具链、二进制和源码树身份。

Gate tag 永久指向该 evidence commit，不随最终 Release 候选移动。

Gate Evidence 的 PhaseSpec 哈希必须绑定 evidence 提交中的 `docs/plans/TC-PhaseSpec-0.0.54.json` 精确字节。验证历史 evidence 时从该 evidence commit 读取 PhaseSpec，不得使用后续工作树中的新版 PhaseSpec；当前 PhaseSpec 只用于生成新 evidence 和校验当前契约。PhaseSpec schema 演进必须保留历史 schema，或由验证器按 evidence schema 版本选择对应历史 schema。

release catalog 的 passed gate 同时记录不可变 `tc-gate-evidence-ref-v1` 引用，字段为 `schema`、`workflow`、`run_id`、`event`、`ref`、`artifact`、`path`、`sha256`。`event` 只允许 `push` 或 `workflow_dispatch`；`run_id` 为正整数；`sha256` 必须匹配 artifact 内容的精确 SHA-256。

evidence `path` 必须是 artifact 内的安全相对路径，不得为绝对路径、包含 `..` 组件、NUL、反斜杠或 Windows drive 前缀；`artifact` 名称必须精确匹配 workflow 产物名。未知字段、重复 artifact/path、跨 gate/run/host/N/A 引用的重复 path、哈希不匹配或 attestation 身份不一致均失败关闭。新 gate 的 evidence artifact 必须由固定 workflow 生成并 attest；历史 gate 在迁移期可暂为 `null`，但正式 Release Evidence 生成前必须回填并验证。

条件 gate 的 N/A record 使用 `tc-gate-na-v1`；普通条件项完成时使用 `tc-gate-conditional-v1`，其 evidence 必须记录路径与 SHA-256。条件 gate 的 N/A record 本身必须由 Release Evidence 作为 artifact 绑定；普通条件项的 N/A record 由 release gate evidence 验证。

Phase Evidence 只在 schema 和 verifier 冻结后生成，只绑定该 phase 的 gate evidence，用于阶段关闭/审查，不用于正式发布。当前 0.0.54–0.0.61 尚未冻结 Phase Evidence 机器契约，因此为可选保留项。

### 4.2 Release Evidence

Release Evidence 在列车最终候选提交上生成，是正式 Release 的唯一总证据。manifest 使用 `tc-release-evidence-v2`，顶层必须包含 `schema`、`train`、`release`、`repository`、`candidate`、`gates`、`conditional_not_applicable`、`runs`、`host_matrix`、`assembly_host`、`artifacts`、`created_at`。

`candidate` 必须记录 `commit`、`worktree_sha256`、`toolchain_manifest_sha256`、`cmake_cache_sha256`、`build_artifacts_sha256`、`binary_sha256`。`gates` 中每项记录 `phase`、`gate`、`tag`、`commit` 和完整 Gate Evidence 引用；集合必须与 catalog 中该列车的 `passed` gate 完全一致。`conditional_not_applicable` 中每项记录 `phase`、`gate`、`path` 和 `sha256`，集合必须与 catalog 中的 `not_applicable` gate 完全一致。

`runs` 必须分别记录 `ci`、`asan`、`g11` 的 `workflow`、`run_id`、`event`、`ref`、`bundle_path`、`bundle_sha256`。`host_matrix` 的每一项记录实际测量 OS、arch、runner label/name、workflow/run/event/ref、工具链清单哈希、测量报告路径/哈希和测试 ID 集合。`artifacts` 的每一项记录 `role`、`path`、`sha256`、`size`；`bundle_path`、`report_path`、`path` 均应用 Gate Evidence 的安全相对路径规则，`size` 必须为非负整数。

`created_at` 必须为 RFC3339 时间；`repository` 必须与 workflow 运行仓库一致。schema 拒绝未知字段、非法枚举、空集合和非正 run ID；verifier 额外拒绝重复 ID/tag/path、跨引用类别重复 path、集合缺项或多项。

Release gate 验证：

```text
gate tag → gate evidence commit
gate evidence commit → candidate 的祖先
candidate → Release Evidence
release tag → candidate
```

最终候选必须重新覆盖所有 passed gate 的测试和确定性门槛；`not_applicable` gate 以 N/A decision record 替代，不需要为旧 gate 创建 corrective tag。

每个 phase 只生成其 gate 对应的 Gate Evidence；Phase Evidence 仅在 schema 和 verifier 冻结后可选生成。正式 Release Evidence 只在列车终点生成，并绑定 catalog 登记的全部 passed gate 与 `not_applicable` gate 的 N/A record。Phase Evidence 不用于正式发布。

## 5. CI 分层

- 普通 PR/分支：运行快速 correctness 和受影响测试，不生成正式 Release bundle。
- Gate/Phase：只生成对应 Gate Evidence；Phase Evidence 仅在机器契约冻结后生成，不生成正式 Release Evidence。
- Release candidate：release-evidence workflow 在候选分支上 dispatch 一次完整 CI/ASan，等待成功后生成签名总证据；验证前必须配置并构建保留完整 CTest 注册的 Release statistics build，G16a/G16b 验证必须绑定该 build。
- Release tag：只验证 tag 指向已证据化 commit，并执行发布构建/冒烟，不重复完整 macOS 证据链。
- 发布门禁：消费 Release Evidence，失败关闭。

candidate bundle、CI/ASan/G11 bundle 与 Release Evidence 必须绑定同一 candidate commit、仓库、ref 和工具链身份；gate evidence 绑定其 gate commit，并作为 candidate 的祖先参与验证。任何身份漂移都不得通过。

Release Evidence 模式的 macOS host job 通过仓库变量 `TC_RELEASE_MACOS_RUNNER` 选择专用 runner；未设置时回退到 `macos-15`。基础设施取消与确定性失败必须分类处理。

## 6. 跨宿主身份

每份测量报告必须区分：

- `measurement_host`：实际执行测量的 OS、架构、runner 和工具链；
- `assembly_host`：汇总和签名证据的主机；
- `source_commit`、`source_tree_sha256`、`binary_sha256`；
- `toolchain_manifest_sha256`、`fixture_manifest_sha256`。

Release Evidence 的 host 条目还必须记录 `runner_label`、`runner_name`、workflow/run/event/ref、`report_path`、`report_sha256` 和唯一 `test_ids`。`assembly_host` 只记录 `os`、`arch`、`runner_label`，不得冒充 measurement host。

host matrix 必须从测量报告派生，不能由组装机推断。Linux 组装不得改写 macOS 测量身份。

每个实际测量的 host job 在 acceptance 完成后生成 `tc-measurement-host-v1` 报告，记录 OS、arch、runner、工具链和从 acceptance state 派生的测试集合，并随 candidate bundle attest。Release Evidence collector 只解析该报告，不接受组装端提供的测量身份；`test_ids` 必须与 candidate bundle 的 host 记录集合完全一致。

## 7. 失败分类

- `code_failure`：测试或契约失败，不自动重试。
- `evidence_failure`：commit/tag/digest/集合不匹配，失败关闭。
- `infra_failure`：网络、artifact 传播或 runner 容量问题，允许有界重试。
- `cancelled_before_start`：未执行任何 step 的取消，允许有界重试。
- `schema_failure`：未知字段、非法枚举、路径不安全、集合不完整或类型错误，失败关闭，不重试为成功。
- `identity_failure`：仓库、commit、ref、workflow/run、attestation 或宿主身份不一致，失败关闭。

mutation 被信号杀死属于有效 kill，不得归类为基础设施失败。

基础设施重试必须有明确上限，且只能重试未产生确定性证据的步骤；重试后生成新的 run/artifact 身份，不得复用旧 digest。

## 8. 迁移

- R0/R1 保留发布时 gate tag 和 release commit。
- 历史 gate 的 tag、commit 与 evidence 引用只从 release catalog 读取；本文不固定具体 commit SHA，避免设计文档与目录事实源分叉。
- 0.0.54/G17 起使用新模型：无 milestone tag、无 corrective 流程；R2 列车最终候选生成 Release Evidence。
- 旧 `m*` tag 保留为 legacy，新工具不得依赖。
- 迁移期间不得删除或移动任何 `v*`、`gate-v*` tag。

## 9. 验收

- 非目录 Release tag 必须失败。
- clean clone `--no-tags` 后，远程证据验证必须成功。
- gate tag 不随最终候选移动。
- 最终候选必须覆盖所有 passed gate 测试集合；`not_applicable` gate 必须具有 N/A decision record。
- host matrix 必须从测量报告派生。
- 重复发布、错误 commit、缺失证据和 tag 后代码变更必须失败关闭。
- catalog/evidence schema 校验、未知字段、非法状态、重复 gate/tag/path 与不安全相对路径必须失败。
- `not_applicable` gate 必须具有 `tc-gate-na-v1` record，并出现在 Release Evidence 的 `conditional_not_applicable` artifact 集合中；普通条件项 completed 必须具有 `tc-gate-conditional-v1` record 和逐项 SHA-256。
- 所有 passed gate tag 必须为 annotated、精确指向 catalog commit，并且是 candidate 的祖先；Release tag 必须精确指向 candidate。
- Gate/Release Evidence 的 artifact 路径、SHA-256、size、attestation 与 workflow/run/event/ref 必须逐项匹配。
- host matrix 必须由实际 measurement host report 派生；assembly host 不得改写或补造测量身份。
- measurement host report 的 `test_ids` 必须从 acceptance state 派生，并与 candidate bundle 的 host 记录集合完全一致。
- Release Evidence 验证前必须存在保留完整 CTest 注册的候选 build；G16a/G16b 验证必须绑定该 build。
- candidate 的 worktree、toolchain、CMake cache、build artifacts 与二进制哈希必须与 Release Evidence 一致。
- 标准 0.0.54/契约 3 的 95 码、52/53 opcode、W32/W64、四 profile 与 §14.4 验证项必须全部纳入候选证据。
- clean clone `--no-tags` 后，远程证据验证必须成功；重复 Release、已存在但指向错误的 tag、draft/prerelease 状态和资产缺失均不得发布。
