# Changelog

## [0.0.50]

### 规范与设计

- 冻结 0.0.50 标准、设计与开发测试计划：AOT-only raw asm、52 个源码 opcode、53 个内部 IR opcode、87 个诊断码与私有运行时 intrinsics 边界。
- 明确 raw asm 的 directive、标签、符号、section、调试与文件访问边界，冻结非托管标签、数值标签定义/引用与符号赋值的封闭词法规则，以及纯输出清零、`TC_ASM` 无结果 IR 模型、`imm`、ABI、寄存器、浮点状态和 intrinsics 结果/终止符契约。
- 收敛 intrinsics registry 为 TC 核心类型（`ptr<uint8>`/`usize`/`void`），helper 调用方式仅作实现细节；新增 `TC_CE_ASM_SYMBOL`，加固标签、语句分隔符和块注释后的 directive 边界，并将对象符号审计改为按 raw asm/编译器来源区分。
- 标准内部完成去重与着重标记清理，明确标准相对设计、实现约定和测试计划的唯一规范效力。
- 明确 raw asm 浮点字面量必须使用 `0.5` 形式，孤立 `.` 与 `.5` 均按点号符号候选拒绝；外部符号 descriptor 名称不得重复。
- FD 可执行门禁与 M0a 工具链检查通过：schema 2 manifest 从 50 个 case、135 个真实源码/descriptor 与 sidecar 生成，覆盖 100 项结构要求；fixture loader 校验语义期望、诊断位置、导入闭包与外部符号 stub，M0a probe 消费 8 个 toolchain descriptor，修复 `$d` GLOBAL UND 分类并独立观察 RISC-V PASS/FAIL。M0a 报告固化 commit、工具版本与产物摘要并由 CI 上传。
- M0b 完成：落地 `TcParseAsm`、`TcInstrAux`、`TcAsmOperand`、`TcIntrinsicId`、linemap raw-line 接口、53 opcode/87 诊断/10 项 registry 表与四 profile 可复现 B0；8 个产品套件以 WILL_FAIL 骨架注册，旧实现按预期失败且不改变既有接受集或 lowering。
- 扩大 M0b 对抗审查：新增 `adversarial.inline_asm_m0b`，覆盖 B0 身份/报告/基线/M0a 漂移、WILL_FAIL 唯一注册、sidecar 身份与旧实现预期失败原因；完整 CTest 155/155、对抗 18/18、closeout 51/51 通过。
- M1 前端完成：实现 raw asm 扫描、上下文关键字、目标/VM/安全/CT 检查、operand/clobber/label/symbol/effect SEM、7 个 asm 诊断、raw-line span 与 DI 检查；`frontend.inline_asm` 覆盖 113 个冻结子用例及 29 个扩展对抗样本，完整 CTest 155/155、对抗 18/18、ASan/UBSan 聚焦 5/5 通过。
- M2 IR/行表完成：实现 `TC_ASM` lowering、aux/operand/object ID、字段子对象、托管标签、`imm` 64 位规范化、IR 冻结/校验、确定性打印与多 raw-line linemap；`ir.asm_intrinsics` 覆盖 51 个有效 fixture、字段输出、负立即数、256 标签规模与确定性，完整 CTest 155/155、对抗 18/18、ASan/UBSan 聚焦 4/4 通过。
- M3 后端完成：三后端实现 operand 分配、clobber 保存/恢复、基址恢复、raw-line 调试、来源映射对象审计、外部符号私有测试注入与失败关闭；`backend.inline_asm_shape`、`backend.asm_execution`、`conformance.s12_inline_asm`、`determinism.s12` 与 `adversarial.inline_asm` 成为真实套件，完整 CTest 155/155、对抗 18/18、ASan/UBSan 聚焦 11/11 通过。

- M4 intrinsics/集成完成：核心 read/write/writeln/trap/platform-exit 降为 `TC_INTRINSIC`，write 使用 `uint64` 零扩展位模式；VM/AOT 四 profile 一致，12 个冻结 intrinsic-IR 子用例真实执行，heap 保留 ID 拒绝，顶层 `br_if` EOF 显式生成 platform exit；完整 CTest 157/157、对抗 19/19、ASan/UBSan 聚焦 8/8、closeout 51/51，G14 PASS。
- 修复 raw asm 语句前缀 `.5`/孤立点的诊断归类、`end` 异常行首个非法字节/Token 定位，以及 raw `.L*` 对象符号的来源分类，并补充冻结 fixture 与对抗回归。

### 发布门禁加固

- 修复严格 Clang C11/Linux 构建的 POSIX 声明，补齐并跟踪 inline asm 外部符号 stub；CI 统一必需工具检查并在缺失时立即失败。
- 修复 raw asm literal pool 外部符号 allowlist 绕过与 mapping symbol 分类，支持 ELF REL addend，索引化 raw-line/label/range/token 查找并增加规模回归；mapping token 扫描区分代码与注释/字符串，避免合法 literal pool 误报。
- 修正 AOT observation cleanup 错误域与 mutation kill 分类；性能环境 B0 在冻结迭代数之上按当前工具链校准并绑定完整 provenance。最终完整 CTest 157/157、对抗 19/19、ASan/UBSan 聚焦 10/10、closeout 51/51 通过。

### 测试基础设施

- CTest 生成默认资源规格并通过 `TC_TEST_JOBS` 限制嵌套并发；内部并行测试按实际槽位运行。
- 统一验收 runner 支持单进程 CTest 调度、显式分片、历史耗时加权、身份绑定续跑、JUnit/JSON 证据、超时分类与失败关闭聚合。
- `tests/closeout.py` 保留 51 项收尾义务，其中 48 项复用身份匹配的 CTest 证据，3 项独立审计有界并行；支持 `--phase all|gates|static` 与中断续跑。
- CI 改为 PR 影响分析、Linux 完整候选矩阵与 macOS 宿主冒烟；新增独立 `GDB Evidence` 签名工作流，不再为签名重跑完整 CI。
- CI/ASan 为 push/tag 生成签名的 candidate/ASan acceptance bundle；Release 验证同一提交 bundle 后只补跑 release-only 长跳转、分支 diff 与发布审计。
- 新增 PR 影响分析器与 nightly 工作流；共享契约、CMake、测试基建和工作流变更自动回退全量，性能、longterm、长跳转与扩展 fuzz 不进入 PR/Release 关键路径。
- `toolchain.backend_efficiency_perf` 与 `runtime.intrinsics` 改为有界并行；`backend.perf` 的 profile 并行因无收益回退。
- 新增验收遥测报告，输出耗时分位数和基础设施超时校准建议；语义 deadline 与性能阈值保持不变。
- 差分执行器在 QEMU 超时时终止整个进程组并回收继承管道，避免变异测试完成工作后仍卡在退出阶段。

## [0.0.49]

### 交付

- 交付字段访问、小结构体复制、栈帧/调用、AArch64 F32/F64、ARM32 F32 与 RISC-V32 F/D 快速路径；ARM32 F64 保持软件实现。
- 语言、契约、51 个源码 opcode、80 个诊断码、公开 ABI 与平台映射不变。
- G13 PASS，[v0.0.49](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.49) 已正式发布。

### 验证

- 完整 CTest 141/141、对抗 15/15、ASan/UBSan 140/140 与 closeout 51/51 通过。
- 27 个关键源码/证据变异与 44 个布局变异全部杀死。

## [0.0.48]

- 交付四 profile 4 KiB 对齐、section GC、精确根集合、运行时模块化、`D+1` 帧表、双 arena、真实分配器对齐与 S11 产物/确定性门禁。
- 语言与契约版本保持 0.0.46/1；G12 PASS，[v0.0.48](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.48) 已正式发布。

## [0.0.47]

- 交付工程模型、开发调试工具链、共享行表、诊断 JSONL、VM GDBstub、调试 ELF、统一测试 runner 与可复现发布门禁。
- 语言与契约版本保持 0.0.46/1；G0–G11 PASS，[v0.0.47](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.47) 已正式发布。
