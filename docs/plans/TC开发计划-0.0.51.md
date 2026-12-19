# TC 0.0.51 开发测试计划

## 0. 文档定位

- 文档状态：已冻结；G15 本地发布门禁通过，正式 Release 待执行。
- 交付基线：0.0.50 工具链，语言/契约为 0.0.50/2，G0–G14 已通过，v0.0.50 已发布。
- 工具链版本目标：`0.0.51`；语言版本保持 `0.0.50`；契约版本保持 `2`。
- 验收门禁：G15；发布列车：R0；正式 Release：`v0.0.51`。
- 详细设计以 [TC 发布编排详细设计 0.0.51](../designs/TC发布编排详细设计-0.0.51.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.60](../designs/TC阶段共同契约-0.0.51-0.0.60.md) 为准。
- 本文不改变语言标准、诊断集合、IR、ABI 或目标产物格式。

## 1. 范围与产品结果

### 1.1 范围

- 候选提交、gate tag、master 快进、签名 G11 证据、Release tag 和 Release 资产的身份绑定。
- CI、ASan、candidate/ASan bundle 和 Release-only 验证边界。
- 自动/手动发布统一状态机、有界等待、重复保护和失败关闭。
- 发布审计、工作流负向变异和证据 bundle 校验。

### 1.2 产品结果

正式 Release 只能从唯一候选提交、签名证据、Release tag 与 Release 一致的状态发布；列车内各 gate tag 绑定各自通过提交并构成最终候选提交的祖先链。失败、取消、超时和重复发布均不得产生部分发布。

### 1.3 非目标

- 不改变语言、opcode、诊断码、IR、ABI、调试信息或程序语义。
- 不引入新的公共运行时符号或 C ABI。
- 不以 Release 页面或 CI 页面替代仓库内验证证据。

## 2. 能力矩阵

| 能力 | 要求 |
| --- | --- |
| 自动 tag 发布 | 必选 |
| 手动 tag 发布 | 必选，恢复路径与自动路径共用 gate |
| gate tag | 必选，不可变 |
| 条件子 gate N/A 记录 | 条件子 gate 未启动时必选；不生成能力 gate tag |
| 签名 G11 证据 | 必选 |
| candidate/ASan bundle | 必选 |
| tag CI/ASan 有界等待 | 必选 |
| 重复发布保护 | 必选 |
| 发布目录身份清理 | 必选 |
| 语言/IR/ABI 变化 | 禁止 |

## 3. 里程碑

### M0：发布边界冻结

- 冻结 PhaseSpec、状态机、gate tag 命名/祖先规则、Release 列车和回滚点。
- 冻结 CI/ASan/bundle/Release-only 边界。
- 冻结失败分类、瞬时重试和发布后失败处理。

### M1：Release 依赖与等待

- candidate bundle 依赖 macOS `test-host`。
- Release gate 有界等待 tag CI 与 tag ASan 均成功。
- 失败、取消或超时不得发布。

### M2：身份与证据校验

- commit/tag/evidence 查询绑定最终候选提交。
- candidate/ASan bundle 内容、provenance 和 attestation 校验。
- action SHA 固定、默认只读权限、禁止 `pull_request_target` 和失败开放步骤。

### M3：重复发布与清理保护

- 拒绝覆盖已正式发布的 Release。
- 候选目录清理限定在专用临时目录。
- 外部工具失败不得发布部分产物。

### M4：验证与发布

- 完整 CTest、对抗、ASan/UBSan、closeout、release audit 和实际发布流程验证。
- 生成 `gate-v0.0.51`，关闭 G15，执行 R0 正式 Release。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| 工作流静态审计 | action SHA、权限、trigger、continue-on-error、ref/commit 绑定 |
| 发布状态机测试 | 自动/手动入口、等待、失败、取消、超时、重复发布 |
| Bundle 测试 | 内容身份、阶段记录完整性、provenance、attestation、损坏/缺失 |
| G11 证据测试 | commit、事件、签名工作流、状态、双文件、artifact 哈希 |
| 负向变异 | 删除等待、清零超时、ASan 失败开放、移除重复保护、macOS 依赖移除、gate tag 缺失/轻标签/错提交/非祖先、Release 列表查询、自动恢复 draft、commit/ref 错配、目录逃逸 |
| 全量回归 | CTest、全套对抗、closeout、release audit、docs cleanup |

## 5. 独立 Oracle 与对抗

- 发布审计脚本独立解析工作流和 bundle，不依赖 GitHub 页面作为语义权威。
- 工作流变异必须被审计拒绝；未拒绝即失败。
- bundle 损坏、缺失、错版本、错 commit、错 event/ref 和 attestation 不匹配必须失败关闭。
- 重复发布保护必须在证据收集和资产构建前生效。

## 6. 验收标准

G15 通过必须同时满足：

1. PhaseSpec、状态机、gate tag 命名/祖先规则、条件子 gate N/A 规则和回滚点已冻结。
2. 自动/手动 tag 发布使用同一 candidate、bundle 和证据校验路径。
3. Release gate 完整等待 tag CI/ASan；失败、取消、超时均失败关闭。
4. 重复发布被拒绝，候选目录清理限定在专用临时目录。
5. 语言、IR、ABI、诊断和产物格式不变。
6. 完整 CTest、全套对抗、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
7. 无 SKIP，无未实现项冒充完成。
8. `gate-v0.0.51`、证据 bundle 和回滚说明完整。
9. R0 正式 Release 的 tag、master、候选提交和资产一致。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(adversarial\.release_workflow|release\.s10_audit|toolchain\.g11_evidence)$'
python3 tests/adversarial/release_workflow_adversary.py
python3 tests/tools/s10_release_audit.py --check
python3 tests/closeout.py --build-dir .tmp/build
```

实际发布流程见 [TC 发布流程](../process/TC发布流程.md)。

## 8. 交付

- 0.0.51 工具链版本与 G15 记录。
- `gate-v0.0.51` 和 R0 正式 Release。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
- 发布审计、工作流变异和 bundle 证据。
