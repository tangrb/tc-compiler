# TC 发布目录与证据模型 0.0.54

## 0. 文档定位

- 文档状态：冻结；本文件规定发布目录、gate tag、Release Evidence 与 CI 分层的机器可读契约。
- 版本顺序以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 语言语义以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准。
- 发布流程见 [TC 发布流程](../process/TC发布流程.md)。
- 本文不改变语言、诊断、IR、ABI 或目标产物契约。

## 1. 问题与目标

旧模型把阶段版本、gate tag、最终候选、CI 证据和本地 tag 混在一起，导致：

- 内部阶段版本被误解为正式 Release；
- 最终候选变化后反复创建 corrective gate tag；
- 本地 milestone tag 成为证据工具依赖；
- macOS hosted runner、跨宿主身份和重复完整 CI 放大发布脆弱性。

新模型将版本、gate、证据和发布拆开，并保持失败关闭。

## 2. 唯一发布目录

机器可读事实源为 [trains.json](../releases/trains.json)，schema 为
[release-catalog.schema.json](../gates/schemas/release-catalog.schema.json)。

目录记录：

- `train`：R0–R4 发布列车；
- `release`：列车终点的正式版本、tag 和 commit；
- `phase`：内部阶段版本、状态和 PhaseSpec；
- `gate`：gate ID、状态、annotated tag 和通过提交。

规则：

1. 正式 Release 只能使用目录中登记的 `release.tag`。
2. 阶段版本不是正式 Release 版本。
3. 已发布列车的 release commit 和 gate commit 不可变。
4. 新 gate 通过前不得创建 gate tag。
5. 目录、PhaseSpec、workflow 和审计工具不得各自维护列车成员清单。

## 3. Tag 契约

- 正式 Release tag：`vX.Y.Z`，只在列车终点创建。
- Gate tag：`gate-vX.Y.Z-g<gate>`；R0 单 gate 允许 `gate-vX.Y.Z`。
- Gate tag 必须为 annotated，并精确指向该 gate 的通过提交。
- 既有 `corrective-*` tag 作为历史证据保留；新 gate 不再使用 corrective 流程。
- gate 重新开放后使用 `-r<N>` revision tag，旧 tag 不移动。
- 不再创建 `m1/m2/m3-*` milestone tag；阶段身份使用 commit SHA。
- 本地 tag 只是远程 ref 的缓存。工具必须从 `origin` fetch 或直接使用 commit SHA。

## 4. Gate Evidence 与 Release Evidence

### 4.1 Gate Evidence

Gate Evidence 在 gate 通过提交上生成，包含：

- PhaseSpec、fixture、报告、测试、变异和条件项；
- gate tag 与 evidence commit 精确绑定；
- CI run、工作流、仓库和 artifact 身份；
- 测量宿主、工具链、二进制和源码树身份。

Gate tag 永久指向该 evidence commit，不随最终 Release 候选移动。

### 4.2 Release Evidence

Release Evidence 在最终候选提交上生成，是正式 Release 的唯一总证据。它记录：

- candidate commit；
- train 与 release tag；
- 所有 gate tag、gate commit 和 Gate Evidence digest；
- candidate 上的完整 correctness、host、ASan、long-branch 和 G11 结果；
- 统一测试集合与 host matrix；
- 工具链、二进制、fixture 和源码树身份。

Release gate 验证：

```text
gate tag → gate evidence commit
gate evidence commit → candidate 的祖先
candidate → Release Evidence
release tag → candidate
```

最终候选必须重新覆盖所有 gate 的测试和确定性门槛，但不需要为旧 gate 创建 corrective tag。

## 5. CI 分层

- 普通 PR/分支：运行快速 correctness 和受影响测试，不生成正式 Release bundle。
- Release candidate：release-evidence workflow 在候选分支上 dispatch 一次完整 CI/ASan，等待成功后生成签名总证据。
- Release tag：只验证 tag 指向已证据化 commit，并执行发布构建/冒烟，不重复完整 macOS 证据链。
- 发布门禁：消费 Release Evidence，失败关闭。

Release Evidence 模式的 macOS host job 通过仓库变量 `TC_RELEASE_MACOS_RUNNER` 选择专用 runner；未设置时回退到 `macos-15`。基础设施取消与确定性失败必须分类处理。

## 6. 跨宿主身份

每份测量报告必须区分：

- `measurement_host`：实际执行测量的 OS、架构、runner 和工具链；
- `assembly_host`：汇总和签名证据的主机；
- `source_commit`、`source_tree_sha256`、`binary_sha256`；
- `toolchain_manifest_sha256`、`fixture_manifest_sha256`。

host matrix 必须从测量报告派生，不能由组装机推断。Linux 组装不得改写 macOS 测量身份。

## 7. 失败分类

- `code_failure`：测试或契约失败，不自动重试。
- `evidence_failure`：commit/tag/digest/集合不匹配，失败关闭。
- `infra_failure`：网络、artifact 传播或 runner 容量问题，允许有界重试。
- `cancelled_before_start`：未执行任何 step 的取消，允许有界重试。

mutation 被信号杀死属于有效 kill，不得归类为基础设施失败。

## 8. 迁移

- R0/R1 保留发布时 gate tag 和 release commit。
- R2 的 G16c 现有 corrective tag 作为历史 active tag 保留。
- 0.0.54/G17 起使用新模型：无 milestone tag、无 corrective 流程、最终候选生成 Release Evidence。
- 旧 `m*` tag 保留为 legacy，新工具不得依赖。
- 迁移期间不得删除或移动任何 `v*`、`gate-v*` tag。

## 9. 验收

- 非目录 Release tag 必须失败。
- clean clone `--no-tags` 后，远程证据验证必须成功。
- gate tag 不随最终候选移动。
- 最终候选必须覆盖所有 gate 测试集合。
- host matrix 必须从测量报告派生。
- 重复发布、错误 commit、缺失证据和 tag 后代码变更必须失败关闭。
