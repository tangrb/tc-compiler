# TC 发布流程

本文规定 TC 工具链从候选分支到 GitHub Release 的标准流程。当前已发布语言基线为
[TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md)；R2 候选语言语义、诊断、ABI 与平台契约以
[TC 语言及编译器标准 0.0.54](../standards/TC语言及编译器标准-0.0.54.md) 为准。发布流程不改变这些契约。

发布目录与证据模型以 [TC 发布目录与证据模型 0.0.54](../designs/TC发布目录与证据模型-0.0.54.md) 为准。

## 1. 发布原则

1. **唯一发布目录**：列车、正式版本、phase、gate、tag 与 commit 由
   [trains.json](../releases/trains.json) 统一登记；workflow、PhaseSpec 和审计工具不得另建清单。
2. **阶段版本不是 Release**：R2 包含 0.0.53–0.0.56，但正式 Release 只为 `v0.0.56`。
3. **Gate tag 不可变**：gate tag 精确指向该 gate 的通过提交，不随最终候选移动。
4. **最终候选单独签署**：Release Evidence 在最终候选提交上生成，绑定所有 passed gate、`not_applicable` gate 的 N/A record、CI、ASan、G11、host matrix 和 artifact 哈希。
5. **先证据后 tag**：先完成列车全部 passed gate 与 `not_applicable` gate 的 N/A record、候选 CI/ASan/G11 和 Release Evidence，再创建正式 Release tag。
6. **失败关闭**：未登记 tag、缺失证据、身份漂移、SKIP、审计失败或资产校验失败均不得发布。
7. **已发布 tag 不可移动**：发布后修复必须使用新版本或 patch 版本。
8. **本地 tag 不是事实源**：本地 tag 只是远程 ref 的缓存；正式验证从 `origin` fetch 或直接使用 commit SHA。

## 2. 当前列车

| 列车 | 包含 gate | 正式 Release |
| --- | --- | --- |
| R0 | G15 | `v0.0.51` |
| R1 | G16a、G16b | `v0.0.52` |
| R2 | G16c、G17a、G17b、G17c、G17d、G18、G19a、G19b | `v0.0.56` |
| R3 | G20、G21、G22 | `v0.0.59` |
| R4 | G23a、G23b（条件）、G24 | `v0.0.61` |

R2 当前状态：G16c 已 PASS；0.0.54/G17 M0 已冻结，M1a/G17a、M1b/G17b 与 M2/G17c 已关闭。M1b/G17b 已实现并通过六项聚焦测试、独立 Oracle、五项正式变异、扩展对抗与收尾验证，覆盖全部底层类型、符号/后缀/范围、const_expr、哈希碰撞、跨模块 CT 启动顺序、精确诊断位置、比较/switch/sizeof 与四 profile AOT ABI 边界；annotated gate tag `gate-v0.0.54-g17b-r2` 已创建，签名 CI evidence 已通过，catalog 中 G17b 为 passed。M2/G17c 条件编译产品、独立 Oracle 与六项正式变异已完成；annotated gate tag `gate-v0.0.54-g17c` 已创建，签名 CI evidence 已通过，catalog 中 G17c 为 passed。M3–M5/G17d 动态内存契约已冻结，尚未实现。

## 3. Tag 规则

- 正式 Release tag：`vX.Y.Z`，只在列车终点创建。
- Gate tag：`gate-vX.Y.Z-g<gate>`；R0 单 gate 使用 `gate-vX.Y.Z`。
- Gate tag 必须为 annotated，并精确指向 gate evidence commit。
- 新 gate 通过前不得创建 tag；发布前修复不创建 corrective tag。
- gate 重新开放后使用 `-r<N>` revision tag，旧 tag 不移动。
- 不再创建 `m1/m2/m3-*` milestone tag；阶段身份使用 commit SHA。
- 既有 `corrective-*` 与 `m*` tag 作为历史记录保留，新工具不得依赖。

## 4. 发布前检查

```sh
BRANCH=tc-0.0.56
BASE_TAG=v0.0.52
CANDIDATE="$(git rev-parse HEAD)"
```

开始前确认：

- 工作区干净，候选分支为 `tc-X.Y.Z`；
- 工具链版本、语言版本、契约版本、CHANGELOG、README、文档地图和测试计数已同步；
- Release catalog 有效，所有必需 gate 均为 `passed` 或 `not_applicable`；`passed` gate 的 commit 非空，`not_applicable` gate 的 tag/commit/evidence 均为 `null`；
- 所有 `passed` gate tag 为 annotated，并精确指向 catalog commit；
- 每个 passed gate 的 evidence 引用已回填，并可通过通用 gate evidence verifier 验证；
- 每个 `not_applicable` gate 具有 `tc-gate-na-v1` 记录，且可被 Release Evidence 绑定；
- 候选提交是所有 passed gate commit 的后代；
- Release Evidence workflow 与 Release workflow 已位于默认分支 `master`；
- 发布审计、对抗测试和 `docs.cleanup` 通过。

本地完整验证：

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --report-dir .tmp/acceptance/release-local
python3 tests/closeout.py --build-dir .tmp/build --base "$BASE_TAG" \
  --acceptance-report-dir .tmp/acceptance/release-local
python3 tests/tools/release_catalog.py --check --verify-git --fetch
python3 tests/tools/s10_release_audit.py --check
git diff --check "$BASE_TAG..HEAD"
```

正式证据构建保持 `TC_COMPILER_CACHE=OFF`。Ninja/ccache/sccache 仅用于开发加速，不得改变候选
构建 identity、测试选择或证据内容。
验收耗时可用 `tests/tools/acceptance_report.py --top N` 观察；`shard_duration_s` 表示阶段批次
墙钟时间，`effective_duration_s` 包含归属 fixture。当前没有端到端总计时器，耗时与缓存统计
不得替代签名证据或完整覆盖。

## 5. 候选分支 CI

```sh
git push origin "$BRANCH"
```

普通分支 push 用于快速反馈，不生成正式 Release Evidence。Release Evidence 工作流会在最终候选分支上重新 dispatch 一次完整 CI/ASan，并使用该次 run 生成正式证据。

## 6. 快进 master

确认 master 是候选提交的祖先，然后快进：

```sh
git fetch origin master
git merge-base --is-ancestor origin/master "$CANDIDATE"
git push origin "$CANDIDATE":refs/heads/master
git fetch origin master
test "$(git rev-parse origin/master)" = "$CANDIDATE"
```

不要创建 merge commit。master 必须包含候选代码、Release Evidence/Release workflow 和门禁记录；签名的 GDB Evidence 与 Release Evidence 在 §7/§8 于候选提交上生成，不要求预先写入 master。

## 7. 生成签名 G11 证据

在最终候选提交上手动运行独立工作流：

```sh
gh workflow run gdb-evidence.yml --ref "$BRANCH" \
  -f container_digest="$(gh variable get TC_GDB_CONTAINER_DIGEST)"
```

等待 `GDB Evidence` 成功，并确认 `gdb-e2e-evidence` artifact 存在且未过期。证据查询必须绑定最终提交、`workflow_dispatch` 事件和成功状态。

## 8. 生成 Release Evidence

在最终候选提交上手动运行独立工作流：

```sh
gh workflow run release-evidence.yml --ref "$BRANCH" \
  -f train=R2 \
  -f candidate_commit="$(git rev-parse HEAD)" \
  -f ref="refs/heads/$BRANCH"
```

该工作流：

1. 校验 Release catalog、所有 passed gate tag 与 `not_applicable` gate 的 N/A record；
2. 在候选分支上 dispatch CI（`release_evidence=true`）与 ASan，并等待两者成功；
3. 定位同一候选分支的成功 G11 run；
4. 下载 candidate、ASan、G11，以及 catalog 指定 run/artifact 的 gate evidence bundle 和 `not_applicable` gate 的 N/A record；
5. 从 candidate bundle 的 measurement host report 派生 host matrix，并核对其 `test_ids` 与 host acceptance 记录一致；
6. 配置保留完整 CTest 注册的 Release statistics build，生成并验证 `release-evidence.json`；G16a/G16b 验证绑定该 build；
7. 对 manifest 做 GitHub attestation；
8. 上传 `release-evidence-bundle`。

 macOS host job 默认使用 `macos-15`；设置仓库变量 `TC_RELEASE_MACOS_RUNNER` 后，Release Evidence 模式的 CI 会使用该专用 runner。变量未设置时保持兼容行为；实际测量身份以 host report 为准，组装端不得推断。

Release Evidence 必须绑定最终候选 commit、train、Release tag、所有 passed gate tag/commit、`not_applicable` gate 的 N/A record、CI/ASan/G11 run、host matrix 和逐文件哈希。
生成与校验入口为 `tests/tools/release_evidence.py`，目录校验入口为 `tests/tools/release_catalog.py`，gate tag 与条件记录入口为 `tests/tools/release_gate_evidence.py`。

## 9. 创建并推送发布 tag

标准流程由 Release Evidence 成功自动触发 Release workflow。Gate job 下载并验证 manifest 后创建并推送 annotated Release tag；已存在 tag 只校验其指向，不移动、不强推。

Release tag 只能使用 catalog 登记的 tag。直接推送 `v0.0.53` 等阶段版本必须在 preflight 阶段失败。手动恢复仅用于已创建 tag 但尚未发布的场景：

```sh
gh workflow run release.yml --ref "$TAG"
```

## 10. 自动 Release

Release Evidence 成功后 Release workflow 自动执行。门禁依次验证：

- tag 指向已证据化候选提交；
- catalog 与 PhaseSpec gate 身份一致；
- 所有 passed gate tag 为候选提交祖先；
- catalog/PhaseSpec 的 passed 与 `not_applicable` gate 集合一致，N/A record 完整且已绑定；
- Release Evidence manifest 及其 attestation 有效；
- candidate、ASan、G11、列车全部 passed gate evidence bundle 与 `not_applicable` gate 的 N/A record 有效；
- Release-only 长分支与发布审计通过；
- Linux/macOS 构建、重定位布局和 Publish 成功。

Release Evidence 已绑定同一 commit，tag push 不再触发完整 CI/ASan；candidate bundle 使用 Release Evidence 记录的候选分支 ref 与 run ID 验证。

## 11. 发布验收

```sh
gh release view "$TAG" \
  --json tagName,isDraft,isPrerelease,publishedAt,url,assets
gh run list --workflow Release --limit 5
gh run list --workflow "Release Evidence" --limit 5
```

确认：

- Release 不是 draft 或 prerelease；
- Linux 与 macOS 资产均为 `uploaded`；
- Release tag 指向最终候选提交；
- Release Evidence 绑定同一候选提交；
- 所有 passed gate tag 为候选提交祖先且证据完整；`not_applicable` gate 的 N/A record 已绑定；
- Release workflow 的 Gate、双平台构建与 Publish 全部成功。

## 12. 发布后同步

正式 Release 成功后：

- 同步 README、AGENTS、CONTRIBUTING、CHANGELOG、文档地图与测试 README；
- 提交发布后的文档同步；
- 不移动已发布 gate tag 或 Release tag；
- 确认 `git status` 干净，`build/`、`.tmp/` 与生成物未入库。

master 可以包含 tag 之后的文档/元数据提交，但不得包含未发布的代码变更。

## 13. 失败分类

- **schema failure**：未知字段、非法枚举/状态、类型错误、集合不完整、不安全相对路径（包括反斜杠和 Windows drive 前缀）失败关闭，不重试为成功。
- **identity failure**：仓库、commit、ref、workflow/run、attestation、measurement host 或 host `test_ids` 不一致，失败关闭。
- **确定性失败**：权限不足、签名分支不匹配、digest/identity 不匹配、资产布局失败。必须修复后生成新候选与证据。
- **证据失败**：commit/tag/集合/attestation 不匹配、跨引用类别重复 path 或 N/A record 缺失，失败关闭。
- **基础设施失败**：网络、artifact 传播或 runner 容量问题，允许有界重试。
- **未启动取消**：未执行任何 step 的 cancelled job，允许有界重试。
- **发布后失败**：已发布 tag 不得移动；使用新 patch 版本重新执行完整流程。
