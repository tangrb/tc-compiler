# TC 发布流程

本文规定 TC 工具链从候选分支到 GitHub Release 的标准发布流程。语言语义、诊断、ABI 与平台契约以
[TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准；发布流程不改变这些契约。

## 1. 发布原则

1. **唯一正式 Release 候选提交**：正式 Release 的分支 CI、ASan、签名证据、Release tag 与 Release 必须绑定同一个最终候选提交；各 gate tag 绑定各自 gate 的通过提交。
2. **先同步 master，再生成签名证据与发布 tag**：`workflow_dispatch` 要求 `GDB Evidence` 工作流位于默认
   分支，`workflow_run` 触发的 Release 也使用默认分支 `master` 上的工作流文件，因此 master 必须先包含
   最终候选提交以及最终的 `GDB Evidence`/Release workflow。
   Release gate 必须等待 tag CI 与 tag ASan 均成功，任一失败、取消或超时均失败关闭。
3. **证据绑定提交与分支**：独立 `GDB Evidence` 工作流生成的 G11 证据必须绑定最终候选提交，签名分支必须与发布分支一致；G16a/G16b/G16c 证据 bundle 必须由 CI 签名，并在 Release gate 绑定最终提交、tag、仓库与工作流。
4. **失败关闭**：SKIP、缺失工具、证据不完整、审计失败或资产校验失败均不得发布。
5. **已发布 tag 不可移动**：Release 已发布后，修复必须使用新版本或 patch 版本，不得重写 tag。
6. **未发布 Release tag 移动需确认**：Release tag 已推送但 Release 尚不存在时，修复会产生新候选提交；
   移动 Release tag 前必须确认没有已发布 Release 或下游依赖。gate tag 始终不可移动。
7. **发布记录不是语义证据**：GitHub Release、CI、Issue 与在线页面只用于发布溯源；语言、设计、
   测试和门禁结论以仓库内部文档与可复现验证为准。
8. **Gate tag 与 Release 列车分离**：单 gate 生成不可变 `gate-vX.Y.Z` 回滚 tag，子 gate 生成
    `gate-vX.Y.Z-g<gate>` tag；正式 Release 在 R0–R4 列车终点生成 `vX.Y.Z` tag。Release gate
    验证所有必需 gate tag 均为最终候选提交的祖先且证据链完整；G16 passing evidence 还要求
    annotated rollback tag 精确指向 evidence commit，仅祖先关系不足。条件子 gate 未启动时以显式 N/A 决策记录替代。R0 单 gate 可同提交；R2 通过 release train 同时校验 0.0.53–0.0.56 的 PhaseSpec、gate tag 与条件项记录。

## 2. 发布前检查

发布分支约定为 `tc-X.Y.Z`，单 gate tag 约定为 `gate-vX.Y.Z`，子 gate tag 约定为
`gate-vX.Y.Z-g<gate>`，正式 Release tag 约定为 `vX.Y.Z`。
R0 只包含 G15，因此 gate 版本与 Release 版本相同；后续列车使用列车终点版本作为 Release 版本。
当前列车映射为 R0→`v0.0.51`、R1→`v0.0.52`、R2→`v0.0.56`、R3→`v0.0.59`、R4→`v0.0.61`；
R1 验证 G16a/G16b 双 bundle，G16c 纳入 R2，其实现在前不得宣称 Release 已验证 G16c evidence。
命令中使用以下变量：

```sh
GATE_VERSION=0.0.51
RELEASE_VERSION=0.0.51
BRANCH="tc-$RELEASE_VERSION"
GATE_TAG="gate-v$GATE_VERSION"
TAG="v$RELEASE_VERSION"
BASE_TAG=v0.0.50
CANDIDATE="$(git rev-parse HEAD)"
```

子 gate 示例使用 `GATE_TAG="gate-v0.0.52-g16a"`；同一版本的 G16a/G16b 必须使用不同 tag。

开始前确认：

- 工具链版本、语言版本与契约版本已按本版本目标更新；
- CHANGELOG、README、文档地图、测试计数与门禁记录已同步；
- `tests/tools/g11_evidence.py` 的 `SIGNER_REF` 指向本版本发布分支；
- 工作区干净，没有未提交或未跟踪的发布相关文件；
- Release workflow 中所有调用 `toolchain.install()` 的步骤都显式绑定 `TC_BUILD_DIR` 与
  `TC_TOOLCHAIN_JSON`，且 `adversarial.release_workflow` 覆盖这些绑定。
- candidate bundle 必须依赖 macOS `test-host`、`g16-evidence` 与 `g16c-evidence`；Release gate 必须包含 CI/ASan 有界等待、
  G16a/G16b/G16c attestation 验证与重复发布保护，`adversarial.release_workflow` 必须覆盖这些依赖。
- 列车内所有必需 gate tag 均存在、不可变、绑定各自 gate 通过提交，且为 `CANDIDATE` 的祖先；G16a/G16b/G16c evidence 的 rollback tag 必须精确指向各自 evidence commit；条件子 gate 未启动时具有显式 N/A 决策记录；R1–R4 的 Release workflow 扩展必须在列车开始前完成。

本地完整验证：

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --shard-count 4 --all-shards --report-dir .tmp/acceptance/release-local
python3 tests/closeout.py --build-dir .tmp/build --base "$BASE_TAG" \
  --acceptance-report-dir .tmp/acceptance/release-local
python3 tests/tools/s10_release_audit.py --check
python3 tests/adversarial/release_workflow_adversary.py
git diff --check "$BASE_TAG..HEAD"
```

`acceptance.py` 全量运行默认逐项执行 CTest、写入 checkpoint 并生成虚拟分片；显式
`--mode single` 才一次调用批量 CTest。`closeout.py` 复用 48 项身份匹配的 CTest 证据，只补跑
3 项独立审计，避免完整 CTest 后再次运行全套 adversarial。

## 3. 推送候选分支并等待 CI

```sh
git push origin "$BRANCH"
```

等待分支 CI 与 ASan 全部成功。普通 push 不会生成签名证据，因为 `gdb-evidence` 仅限手动触发。

## 4. 快进 master

确认 master 是候选提交的祖先，然后将 master 快进到同一个候选提交：

```sh
git fetch origin master
git merge-base --is-ancestor origin/master "$CANDIDATE"
git push origin "$CANDIDATE":refs/heads/master
git fetch origin master
test "$(git rev-parse origin/master)" = "$CANDIDATE"
```

不要创建 merge commit；快进可保持候选 SHA 不变，并使默认分支包含最终的 `GDB Evidence` 与 Release
workflow。随后按第 5 节在候选分支上生成签名证据。

## 5. 生成签名 G11 证据

默认分支 `master` 必须已包含 `GDB Evidence` 工作流，否则 `workflow_dispatch` 无法触发。在最终候选提交上
手动运行独立工作流；`--ref` 选择候选分支的提交，工作流定义来自默认分支：

```sh
gh workflow run gdb-evidence.yml --ref "$BRANCH" \
  -f container_digest="$(gh variable get TC_GDB_CONTAINER_DIGEST)"
```

等待 `GDB Evidence` 工作流成功，并确认 `gdb-e2e-evidence` artifact 存在且未过期。
该工作流只运行签名证据所需测试，不重跑 Linux/macOS 完整矩阵。
证据查询必须绑定最终提交、`workflow_dispatch` 事件与成功状态；本地合成证据不能替代签名 artifact。

## 6. 创建并推送发布 tag

### 6.1 Gate tag

每个必需 gate 关闭时，在该 gate 的通过提交上创建 annotated gate tag。条件子 gate 未启动时生成显式 N/A
决策记录，不创建能力 gate tag。正式 Release 阶段只验证既有 gate tag 或 N/A 记录，不得使用最终
`CANDIDATE` 重写早期 gate tag：

```sh
GATE_COMMIT="$CANDIDATE"  # R0；后续 gate 使用各自的通过提交
git tag -a "$GATE_TAG" -m "TC $GATE_VERSION gate" "$GATE_COMMIT"
git push origin "$GATE_TAG"
```

R0 中 `GATE_COMMIT` 等于 `CANDIDATE`；后续列车中每个必需 gate 使用各自的 `GATE_COMMIT`。Gate tag 不可移动，
后续 gate tag 可以是早期 gate tag 的后代，但不得移动或重写早期 tag。
既有 tag 已指向旧提交时，不得通过移动或重写该 tag 适配新候选；应为新候选创建新的 annotated
corrective gate tag，并同步 PhaseSpec、证据生成器和发布审计。子 gate 的纠正 tag 使用
`gate-vX.Y.Z-g<gate>-corrective-<N>`，其中 `N` 为无前导零的正十进制整数；当前 active tag 以
PhaseSpec 的 `gates[].tag` 为准，schema、证据生成器、校验器与发布审计均消费该字段。

### 6.2 Release tag

列车终点创建 annotated Release tag：

```sh
git tag -a "$TAG" -m "TC $RELEASE_VERSION release" "$CANDIDATE"
git push origin "$TAG"
```

若 Release tag 已存在但 Release 尚未发布，必须先取得明确确认，才能执行：

```sh
git tag -f -a "$TAG" -m "TC $RELEASE_VERSION release" "$CANDIDATE"
git push --force origin "$TAG"
```

## 7. 等待自动 Release

Release tag push 会触发 tag CI 与 ASan。candidate bundle 必须等 macOS `test-host` 成功后生成；tag CI 成功后，
`workflow_run` 会从 master 读取 Release workflow 并自动执行。Release gate 先有界等待 tag CI 与 tag ASan
均成功；`GateEvidenceReady` 状态验证列车内所有必需 gate tag 均为最终候选提交的祖先且证据链完整、G16a/G16b/G16c rollback tag 精确指向各自 evidence commit、条件子 gate 具有显式 N/A 决策记录，然后下载并验证最终候选提交的 candidate/ASan/G16a/G16b/G16c bundle；G16a/G16b bundle 由 `tests/tools/frontend_memory_attestation.py` 校验签名与提交/tag/工作流身份，G16c bundle 由 `tests/tools/frontend_performance_evidence.py --require-attestation` 校验，并复跑
长分支、分支 diff 和发布审计，不重复完整 CTest/adversarial。CI/ASan 任一失败、
取消或等待超时均失败关闭；已正式发布的 Release 不得重复构建或覆盖资产。
性能、longterm 与扩展 fuzz 由独立 nightly 工作流运行，只作持续观测，不替代发布门禁。
标准流程不需要手动触发 Release。

依次确认：

- tag CI 的 Linux correctness/evidence core lane、gates 矩阵分片与 aggregate、closeout 证据复用 job 成功，macOS 宿主 fast/AOT 冒烟、隔离长分支与 G16c host-bound 性能证据成功，candidate bundle 与已签名的 G16a/G16b/G16c evidence bundle 已生成；
- tag ASan 成功，ASan bundle 已生成；
- 列车内所有必需 gate tag 均为最终候选提交的祖先且证据完整；G16a/G16b/G16c rollback tag 精确指向各自 evidence commit；条件子 gate 未启动时具有显式 N/A 决策记录；
- Release 的 `Wait for tag CI and ASan` 成功；
- Release 的 `Verify candidate acceptance bundles` 与 G16a/G16b/G16c attestation 验证成功；
- Release 的 `Run release-only verification` 成功；
- Release 的 Gate 成功；
- Ubuntu 与 macOS 构建成功；
- `Verify relocated release layout` 成功；
- Publish 成功。

若自动 Release 已失败但尚未发布，修复后必须生成新的候选提交，重新快进 master 并生成签名证据，并按第 6 节
处理未发布 tag。已关闭的 gate tag 不移动；修复生成新 gate tag。手动 dispatch Release 仅作为恢复手段，且必须选择 tag ref。

## 8. 发布验收

```sh
gh release view "$TAG" \
  --json tagName,isDraft,isPrerelease,publishedAt,url,assets
gh run list --workflow Release --limit 5
```

确认：

- Release 不是 draft 或 prerelease；
- Linux 与 macOS 资产都存在且状态为 `uploaded`；
- Release tag、master 与最终候选提交一致；所有必需 gate tag 为最终候选提交的祖先且证据链完整，条件子 gate 具有显式 N/A 决策记录；
- Release workflow 的 Gate、双平台构建与 Publish 全部成功。

## 9. 关闭门禁与同步文档

每个必需 gate 关闭时：

- 将对应 gate/子 gate 记录更新为 PASS，记录内部测试入口和复现命令；
- 生成不可变 gate tag、证据 bundle 和回滚说明。

条件子 gate 未启动时：

- 将对应记录标记为 N/A，说明未启动原因和不计入交付能力；
- 生成显式 N/A 决策记录，不创建能力 gate tag。

正式 Release 成功后：

- 同步 README、AGENTS、CONTRIBUTING、CHANGELOG、文档地图与测试 README；
- 提交发布后的文档同步；不要移动已发布 gate tag 或 Release tag；
- 确认 `git status` 干净，`build/`、`.tmp/` 与生成物未入库。

## 10. 失败分类

- **确定性失败**：manifest 路径错误、权限不足、签名分支不匹配、digest/identity 不匹配、资产布局失败。
  必须修复后重新生成候选提交与证据，不得靠重试绕过。
- **瞬时失败**：网络中断、GitHub API 限流或 artifact 尚未传播。可有限重试，但必须保持 fail-closed。
- **发布后失败**：已发布 tag 不得移动；使用新 patch 版本修复并重新执行完整流程。
