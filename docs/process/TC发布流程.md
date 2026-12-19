# TC 发布流程

本文规定 TC 工具链从候选分支到 GitHub Release 的标准发布流程。语言语义、诊断、ABI 与平台契约以
[TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准；发布流程不改变这些契约。

## 1. 发布原则

1. **唯一候选提交**：分支 CI、ASan、签名证据、tag 与 Release 必须绑定同一个最终候选提交。
2. **先同步 master，再生成签名证据与发布 tag**：`workflow_dispatch` 要求 `GDB Evidence` 工作流位于默认
   分支，`workflow_run` 触发的 Release 也使用默认分支 `master` 上的工作流文件，因此 master 必须先包含
   最终候选提交以及最终的 `GDB Evidence`/Release workflow。
   Release gate 必须等待 tag CI 与 tag ASan 均成功，任一失败、取消或超时均失败关闭。
3. **证据绑定提交与分支**：独立 `GDB Evidence` 工作流生成的 G11 证据必须绑定最终候选提交，签名分支必须与发布分支一致。
4. **失败关闭**：SKIP、缺失工具、证据不完整、审计失败或资产校验失败均不得发布。
5. **已发布 tag 不可移动**：Release 已发布后，修复必须使用新版本或 patch 版本，不得重写 tag。
6. **未发布 tag 移动需确认**：tag 已推送但 Release 尚不存在时，修复会产生新候选提交；移动 tag 前必须确认
   没有已发布 Release 或下游依赖。
7. **发布记录不是语义证据**：GitHub Release、CI、Issue 与在线页面只用于发布溯源；语言、设计、
   测试和门禁结论以仓库内部文档与可复现验证为准。

## 2. 发布前检查

发布分支约定为 `tc-X.Y.Z`，发布 tag 约定为 `vX.Y.Z`。命令中使用以下变量：

```sh
VERSION=0.0.51
BRANCH="tc-$VERSION"
TAG="v$VERSION"
BASE_TAG=v0.0.50
CANDIDATE="$(git rev-parse HEAD)"
```

开始前确认：

- 工具链版本、语言版本与契约版本已按本版本目标更新；
- CHANGELOG、README、文档地图、测试计数与门禁记录已同步；
- `tests/tools/g11_evidence.py` 的 `SIGNER_REF` 指向本版本发布分支；
- 工作区干净，没有未提交或未跟踪的发布相关文件；
- Release workflow 中所有调用 `toolchain.install()` 的步骤都显式绑定 `TC_BUILD_DIR` 与
  `TC_TOOLCHAIN_JSON`，且 `adversarial.release_workflow` 覆盖这些绑定。
- candidate bundle 必须依赖 macOS `test-host`；Release gate 必须包含 CI/ASan 有界等待与重复发布保护，
   `adversarial.release_workflow` 必须覆盖这些依赖。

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

`acceptance.py` 一次调用 CTest 并生成虚拟分片；`closeout.py` 复用 48 项 CTest 证据，只补跑
3 项独立审计，避免完整 CTest 后再次运行全套 adversarial。

## 3. 推送候选分支并等待 CI

```sh
git push origin "tc-$VERSION"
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
gh workflow run gdb-evidence.yml --ref "tc-$VERSION" \
  -f container_digest="$(gh variable get TC_GDB_CONTAINER_DIGEST)"
```

等待 `GDB Evidence` 工作流成功，并确认 `gdb-e2e-evidence` artifact 存在且未过期。
该工作流只运行签名证据所需测试，不重跑 Linux/macOS 完整矩阵。
证据查询必须绑定最终提交、`workflow_dispatch` 事件与成功状态；本地合成证据不能替代签名 artifact。

## 6. 创建并推送发布 tag

使用 annotated tag：

```sh
git tag -a "v$VERSION" -m "TC $VERSION release" "$CANDIDATE"
git push origin "v$VERSION"
```

若 tag 已存在但 Release 尚未发布，必须先取得明确确认，才能执行：

```sh
git tag -f -a "v$VERSION" -m "TC $VERSION release" "$CANDIDATE"
git push --force origin "v$VERSION"
```

## 7. 等待自动 Release

tag push 会触发 tag CI 与 ASan。candidate bundle 必须等 macOS `test-host` 成功后生成；tag CI 成功后，
`workflow_run` 会从 master 读取 Release workflow 并自动执行。Release gate 先有界等待 tag CI 与 tag ASan
均成功，再下载并验证同一提交的 candidate/ASan bundle，只补跑 CI 未覆盖的 release-only 长跳转、分支 diff
和发布审计，不重复完整 CTest/adversarial。CI/ASan 任一失败、取消或等待超时均失败关闭；已正式发布的
Release 不得重复构建或覆盖资产。
性能、longterm 与扩展 fuzz 由独立 nightly 工作流运行，只作持续观测，不替代发布门禁。
标准流程不需要手动触发 Release。

依次确认：

- tag CI 的 Linux 完整 core/gates/closeout job 成功，macOS 宿主 fast/AOT 冒烟成功，candidate bundle 已生成；
- tag ASan 成功，ASan bundle 已生成；
- Release 的 `Wait for tag CI and ASan` 成功；
- Release 的 `Verify candidate acceptance bundles` 成功；
- Release 的 `Run release-only verification` 成功；
- Release 的 Gate 成功；
- Ubuntu 与 macOS 构建成功；
- `Verify relocated release layout` 成功；
- Publish 成功。

若自动 Release 已失败但尚未发布，修复后必须生成新的候选提交，重新快进 master 并生成签名证据，并按第 6 节
处理未发布 tag。手动 dispatch Release 仅作为恢复手段，且必须选择 tag ref。

## 8. 发布验收

```sh
gh release view "v$VERSION" \
  --json tagName,isDraft,isPrerelease,publishedAt,url,assets
gh run list --workflow Release --limit 5
```

确认：

- Release 不是 draft 或 prerelease；
- Linux 与 macOS 资产都存在且状态为 `uploaded`；
- tag、master 与最终候选提交一致；
- Release workflow 的 Gate、双平台构建与 Publish 全部成功。

## 9. 关闭门禁与同步文档

发布成功后：

- 将对应 G 门禁记录更新为 PASS，记录内部测试入口与复现命令；Release run 只作发布溯源；
- 同步 README、AGENTS、CONTRIBUTING、CHANGELOG、文档地图与测试 README；
- 提交发布后的文档同步；不要移动已发布 tag；
- 确认 `git status` 干净，`build/`、`.tmp/` 与生成物未入库。

## 10. 失败分类

- **确定性失败**：manifest 路径错误、权限不足、签名分支不匹配、digest/identity 不匹配、资产布局失败。
  必须修复后重新生成候选提交与证据，不得靠重试绕过。
- **瞬时失败**：网络中断、GitHub API 限流或 artifact 尚未传播。可有限重试，但必须保持 fail-closed。
- **发布后失败**：已发布 tag 不得移动；使用新 patch 版本修复并重新执行完整流程。
