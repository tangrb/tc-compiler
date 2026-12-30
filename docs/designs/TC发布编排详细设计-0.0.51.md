# TC 发布编排详细设计 0.0.51

## 0. 文档定位

- 文档状态：已冻结；G15 PASS，v0.0.51 已正式发布。
- 共同契约以 [TC 0.0.51–0.0.61 阶段共同契约](TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 语言语义、诊断、opcode、ABI 和可观察行为以 [TC 语言及编译器标准 0.0.50](../standards/TC语言及编译器标准-0.0.50.md) 为准。
- 版本顺序和发布列车以 [TC 开发目标规划 0.0.51–0.0.61](../plans/TC开发目标规划-0.0.51-0.0.61.md) 为准。
- 本文规定设计义务，不构成实现证据。

## 1. 范围与信任边界

本版只改变发布治理，不改变语言、IR、ABI、诊断或程序语义。信任边界包括：

- 候选分支提交；
- 默认分支上的 Release/GDB Evidence 工作流定义；
- gate tag 与正式 Release tag；
- CI、ASan 和签名 G11 artifact；
- candidate/ASan bundle；
- Release 资产与发布记录。

任何边界上的身份、内容或状态不一致都必须失败关闭。

## 2. Gate tag 与 Release 列车

- G15 结束时生成不可变 `gate-v0.0.51` tag。
- R0 列车只包含 G15；正式发布使用 `v0.0.51` tag。
- R0/G15 使用历史单 gate tag `gate-vX.Y.Z`；0.0.54 起后续列车内每个必需 gate（包括单 gate）统一使用 `gate-vX.Y.Z-g<gate>`。条件子 gate 未启动时生成显式 N/A 决策记录；正式 Release 在列车终点生成 `vX.Y.Z` tag。
- gate tag 绑定该 gate 的通过提交；Release gate 验证所有必需 gate tag 均为最终候选提交的祖先且证据链完整，条件子 gate 未启动时具有显式 N/A 决策记录。R0 只含 G15，可同提交。
- gate tag 用于回滚，Release tag 用于正式发布；已发布 tag 不可移动。

## 3. 发布状态机

```text
CandidateReady
  -> GateEvidenceReady
  -> MasterFastForwarded
  -> SignedEvidenceReady
  -> ReleaseTagPushed
  -> TagCiAndAsanSucceeded
  -> BundlesVerified
  -> ReleaseOnlyChecksPassed
  -> AssetsBuilt
  -> Published
```

- 每个状态转换必须绑定同一个完整 commit SHA。
- `GateEvidenceReady` 表示所有必需 gate tag 和条件子 gate N/A 记录均已验证。
- 自动 `workflow_run` 与手动 `workflow_dispatch` 进入同一状态机。
- 已发布状态拒绝重复转换；未发布失败状态只能通过新候选或明确恢复流程重入。
- 修复使用新 gate tag 或新 patch Release。

## 4. 身份与内容绑定

Release gate 必须验证：

1. Release tag 解析到唯一提交，且等于最终候选 commit。
2. 列车内所有必需 gate tag 均存在、不可变、绑定各自 gate 通过提交，且为最终候选提交的祖先；条件子 gate 未启动时具有显式 N/A 决策记录。
3. CI/ASan 查询绑定 commit、push 事件、tag ref 和成功结论。
4. G11 证据绑定 commit、手动事件、签名工作流和成功状态。
5. bundle provenance 绑定仓库、工作流、事件、ref、runner 和内容哈希。
6. bundle 阶段记录与完整 CTest/gate/closeout 项集合一致。
7. Release 工作流定义来自默认分支，且默认分支已快进到最终候选。

## 5. 重复发布与并发

- 同一 Release tag 使用单一 concurrency group，不取消正在执行的 gate。
- 发布前查询直接绑定 tag，不得依赖有限列表分页作为唯一判据。
- 已正式发布的 Release 拒绝覆盖资产；draft 恢复只能由显式恢复流程触发。
- Publish 步骤必须消费 gate 输出的 commit/tag，不得重新推导 ref。

## 6. 失败与清理

- 候选目录只允许在专用 `mktemp` 根内清理。
- 外部工具、artifact 下载、校验或资产构建失败不得发布部分产物。
- 输出 reservation、staging 和 rename 继续使用既有身份检查。
- 失败分类为确定性失败、瞬时失败和发布后失败；瞬时重试必须有界且保持 fail-closed。

## 7. 验收设计

- 自动/手动 tag 使用同一 candidate、bundle 和证据校验路径。
- 负向变异覆盖：等待步骤删除、超时清零、ASan 失败开放、重复保护移除、macOS host 依赖移除、commit/ref 错配、bundle 损坏、候选目录逃逸、必需 gate tag 或 N/A 记录缺失、gate tag 非祖先/错提交和子 gate tag 碰撞。
- 发布审计必须验证 action SHA、只读默认权限、`pull_request_target`/失败开放禁令和签名证据。
- G15 只有在完整 CTest、全套对抗、closeout、release audit 和实际发布流程验证均通过后关闭。
