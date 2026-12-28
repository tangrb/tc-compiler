# Changelog

## [Unreleased]

### 交付

- 路线图新增 0.0.53/G16c 编译性能架构与算法复杂度门禁，原 0.0.53–0.0.60 后移至 0.0.54–0.0.61；G16c 成为 G17 标准库实现的强制前置，R1/`v0.0.52` 范围不变。
- 完成 0.0.53/G16c M0 冻结：40 个规模 fixture、17 个语义边界 fixture、80 份 B0 deterministic/observational 报告、私有操作与索引资源计数、15 个正式门槛、24 个热点接线检查、PhaseSpec commit 绑定及契约/对抗 CTest；产品索引与 AOT 动态 source-file 表留待 M1–M3。
- G16c M0 候选完整 CTest 182/182、closeout 51/51 通过。
- 完成 G16c M1：SEM/IRGen 局部名称索引、SEM statement→local 直接映射、可见性与首声明回归、B1 规模/确定性/观测报告；`FP-CALL-40` 局部查找操作 221,136，低于冻结上限 4,842,817。
- G16c M1 对抗覆盖包含 11 个局部索引产品对抗用例与 3 个源码变异，全套对抗 CTest 25/25 通过。
- 完成 G16c M2：SEM 成员/字段索引、SEM/retained 声明映射、CT 函数/声明/局部结果映射、IR 函数/静态对象映射、SEM/IRGen 标签索引与 IMPORT 冲突预检索引；40 份 B2 deterministic_core 报告与 11 项阶段阈值通过。
- 新增 `adversarial.frontend_member_index`，覆盖重复成员/字段、未知字段、IMPORT 本地名冲突、缺失/重复标签、多模块同名、CT 局部同名、前向标签与强制 hash 碰撞/扩容。
- G16c M2 完整回归通过：CTest 184/184、全套对抗 26/26、注册源码变异 87/87、ASan/UBSan 聚焦 7/7、closeout 静态检查 51/51。
- B2 墙钟观测混合：查询密集大负载提升 3.35–3.60x，但 40 个 fixture 中 29 个回退；时间仍为 observational，M4/Bfc 须进一步配对验证与固定开销优化。

## [0.0.52]

### 交付

- G16b 收尾工具链：`frontend.memory_baseline` 生成 FM-14/FM-15 Bfa/Bfb，新增 M4 N/A 决策校验、Bfb/FM-14 可复现构建、G16b evidence/attestation 与 CI/Release 双 bundle 验证；G16b PASS 并随 v0.0.52 正式发布。
- 补齐 Release gate 使用的 `TC-0.0.52-M4-NA.json` 显式条件项记录，并绑定 G16b 门禁报告与 PhaseSpec。
- candidate acceptance bundle 合并 macOS 隔离的 `frontend.memory_time` 宿主证据，避免 Release 验证时 ctest item set 不完整。
- Release 验证 ASan bundle 时显式排除 sanitizer 不支持的 `frontend.memory_reproducible`，候选 bundle 仍校验完整 item set。
- acceptance 全量运行默认改为逐项 CTest 执行与逐项 checkpoint，新增软时间预算和身份绑定续跑，避免外层超时丢失整批进度。
- CI 实验：Linux/macOS/ASan 构建以 SHA-256 校验归档复用并保留可执行权限，core/gates 矩阵分片与同身份 aggregate，closeout 跨 job 复用 core 证据；签名 candidate/ASan/G16a/G16b bundle 与 Release 门禁保持不变。
- Core 耗时优化：拆分为 4 个 correctness 与 4 个 evidence 分片，`backend.perf` 按 profile、前端 stress 按 fixture、preflight 按 stdio case 有界并行，报告保持固定顺序。
- CI 墙钟预算：固定重型 evidence lane，PR 全量回退改为单批 CTest；macOS 构建、host 冒烟、长分支证据与 G16 准备合并为单个 job，G16 reports、stress/reproducible 与 ASan 准备并行，最终 job 只做签名打包；core/evidence/gates 增加软预算与 timing 报告，并支持 `workflow_dispatch` 全量测试验证。
- CI evidence 边界：Linux statistics 构建固定为 Release；Linux core 排除绑定 macOS B0 工具链的 `frontend.memory_time`，macOS 生成隔离 acceptance 证据并由 Linux 按 macOS build artifact 身份校验后合入 G16a/G16b bundle；ASan core 排除要求非 sanitizer Release 候选的 `frontend.memory_reproducible`，正式时间与可复现证据仍由 macOS G16 和非 sanitizer 本地构建覆盖。
- macOS CI 容量：build、host 与 G16 准备合并为单个 macOS job，避免多次获取 GitHub hosted macOS arm64 runner；最终 bundle 在 Linux 组装、签名和上传，并继续与 Linux matrix 重叠。
- macOS 本地验证：新增 `macos-dev`/`macos-dev-full` preset 与 `tests/run.py --parallel`，日常 fast 默认最多 4 路并行，完整套件因 QEMU 资源争用默认 2 路并行；CI macOS host 冒烟同步启用 CTest 并行。
- 0.0.52 前端内存优化：私有统计构建、确定性 fixture/PhaseSpec/schema、Parse 热点瘦身与 SEM DI 稀疏化；默认产品 CLI、语言语义、冻结 IR 和目标运行时不变。
- 0.0.52 M3 生命周期：分离 compilation/SEM/function/CT/IR builder/冻结 IR arena，发布 retained member 索引，深度冻结 IR 所有权，并在最后消费者后释放 scratch 与 ParseArena。
- 0.0.52 G16a：补齐 compact 分析 arena、512 KiB/1 MiB/4 MiB 压力测试与失败关闭的 G16 证据 bundle 工具；active annotated tag 为 `gate-v0.0.52-g16a-corrective-9`，G16a PASS 并随 v0.0.52 正式发布。既有 `gate-v0.0.52-g16a` 仍指向祖先 `f3dcee3`。
- 0.0.52 G16a：arena release 保留旧 block 链，时间门禁仅在非 sanitizer `--time-only` 模式严格执行并绑定冻结 5 次采样，可复现构建绑定 CMake 实际编译器与候选探针，修正 `parse_other` 与 IR copied-byte 遥测，自动化 W32 DI。
- 修复跨函数诊断虚拟序号重复，引入私有结构化诊断排序键并保持 `TcDiagnostic` 冻结布局不变。
- G16 证据升级为 v2：阶段 tag/commit、源码/二进制/实际编译器/工具链身份、阈值重算、严格 JUnit、结构化变异记录、类型化 stress/可复现/ASan 证据、`time_sampling`、closeout 日志/JUnit 与独立通过决策全部失败关闭；新增严格时间双阈值、候选绑定可复现构建与 W32 DI CTest。
- ASan/UBSan 前端内存门禁跳过 time-only 墙钟报告，baseline 报告单次采样并提高 CTest 超时，避免 sanitizer 开销造成假超时。
- G16a 证据与安全工作流加固：rollback tag 精确绑定 evidence commit；长分支日志/JUnit 纳入签名 G16a/G16b bundle；CI 默认 token 权限为只读；AOT 工作区清理记录父目录 fd、叶子名和目录身份，替换时失败关闭；`release.layout` 覆盖 symlinked TMPDIR 路径脱敏。
- G16a corrective gate tag：既有不可变 tag 指向旧候选时，PhaseSpec、证据 schema、生成器、校验器与发布审计统一使用 active corrective tag，不移动或重写旧 tag。
- ASan CI 依赖安装增加 15 分钟步骤超时、apt 网络超时与有限重试，gates shard job 超时提高到 30 分钟，避免 hosted runner 网络抖动取消门禁。

### 验证

- FM-00 Bfa：parse peak 23,263,216 B、SEM peak 4,512,992 B、CLI peak 49,412,080 B；copied bytes 相对 B0 下降 64.46%，FM-SMALL CLI peak 保持 196,608 B。
- 统计构建注册 175 项，关键源码/证据变异 79 个，前端内存失败关闭检查 82 项；G16a/G16b 证据 bundle v2 校验 schema、阶段身份、类型化补充证据与逐文件哈希。
- 当前分支本地 Homebrew Clang 统计构建：CTest 175/175、closeout 51/51、关键源码/证据变异 79/79、前端内存失败关闭 82 项、ASan/UBSan 聚焦 8/8（另 1 项 fixture setup）、发布工作流对抗 419 项通过。
- G16b PASS：FM-14/FM-15 Bfa/Bfb 门槛、M4 N/A、Bfb/FM-14 可复现构建、G16b evidence/attestation 与双 bundle Release 验证均通过。
- G16a/G16b PASS；分支/tag CI/ASan、签名 G11 evidence、Release gate、双平台构建与 Publish 全部成功，[v0.0.52](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.52) 已正式发布。

## [0.0.51]

### 交付

- 完善自动发布依赖：Release gate 有界等待 tag CI 与 ASan 均成功，candidate bundle 依赖 macOS host，并拒绝重复发布已正式发布的 Release。
- Release gate 校验 annotated gate tag、gate commit 与最终候选一致且为候选祖先；Release 按 tag 直接查询，draft 仅允许手动 dispatch 恢复。
- 工具链版本升级为 0.0.51，SIGNER_REF 指向 `tc-0.0.51`；发布审计同步校验当前版本、G15 记录与冻结状态。
- ASan 选项由共享脚本按平台选择：Linux 启用 leak detection，macOS 自动关闭，其他平台失败关闭。
- 建立版本化路线与阶段文档结构：引入 G16a/G16b、G19a/G19b、G23a/G23b 子阶段，gate tag 与 R0–R4 发布列车；当前路线已延伸至 0.0.61，具体版本映射见 Unreleased 与开发目标规划。
- 补齐各阶段详细设计、开发测试计划和验收标准；固定缓冲区标准库、字符串标准库、核心数组、核心字符串/字面量、源码级 C FFI、通用并发及 SSA/regalloc/inline 不在主线。

### 验证

- 完整 CTest 158/158、对抗 20/20、ASan core 137/137、ASan gates 21/21、closeout 51/51、发布工作流对抗 257 项通过。
- G15 PASS，分支 CI/ASan、签名 G11 evidence、Release gate、双平台构建与 Publish 全部成功；[v0.0.51](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.51) 已正式发布。

## [0.0.50]

### 交付

- 冻结 0.0.50 标准、设计与开发测试计划：AOT-only raw asm、52 个源码 opcode、53 个内部 IR opcode、87 个诊断码与私有运行时 intrinsics 边界。
- 实现 raw asm 前端、IR/行表、三后端 lowering、外部符号私有允许集合、按来源区分的链接前对象审计、literal pool/mapping symbol/ELF REL addend 处理，以及 raw-line 调试与确定性。
- 实现私有 read/write/writeln/trap/platform-exit intrinsics、VM/AOT 四 profile 一致、`uint64` 零扩展 write 位模式、heap 保留 ID 拒绝与顶层条件出口。
- 加固发布门禁：严格 Clang C11/POSIX 构建、inline asm fixture tracked 检查、CI 必需工具失败关闭、raw-line/label/range/token 索引化与规模回归、observation cleanup 错误域、mutation kill 分类和性能环境 B0 向上迭代校准；发布流程先快进 master 再生成签名 G11 证据，并审计流程顺序、当前标准链接与测试计数；acceptance bundle 校验统一绝对 build 路径，避免 Release gate 与 CI 的 closeout item ID 漂移。
- 加固实现安全边界：布局/帧/参数拷贝不回绕运算、VM 字段区间检查、导入与诊断预算、线性查重、二进制测试侧车上限，以及 GDB 同 UID/GID peer credential 校验。
- ARM32 对非陷阱的 add-zero 恒等操作直接搬运值，消除字段热点中的标量 helper 调用；GDB 增加私有 peer 判定模块、降权身份自证和 CI 特权跨用户拒绝门禁。
- 修复 `tc --test` 空 `tests/` 目录对空名称数组调用 `qsort` 的未定义行为并增加回归；同步 GDB Unix socket 文档与 CLI help。
- `tc --test` 拒绝非目录 `tests` 根及 socket 命名项，避免未过滤运行假绿；根路径检查与打开之间的替换失败关闭。

### 验证

- 完整 CTest 158/158、对抗 20/20、ASan/UBSan 聚焦 12/12、closeout 51/51 通过；干净检出构建与 fixture 校验通过。
- G14 PASS，0.0.50 分支收尾完成；[v0.0.50](https://github.com/tangrb/tc-compiler/releases/tag/v0.0.50) 已正式发布。

### 测试基础设施

- CTest 生成默认资源规格并通过 `TC_TEST_JOBS` 限制嵌套并发；内部并行测试按实际槽位运行。
- 统一验收 runner 支持单进程 CTest 调度、显式分片、历史耗时加权、身份绑定续跑、JUnit/JSON 证据、超时分类与失败关闭聚合。
- `tests/closeout.py` 保留 51 项收尾义务，其中 48 项复用身份匹配的 CTest 证据，3 项独立审计有界并行；支持 `--phase all|gates|static` 与中断续跑。
- 修复 macOS 高并发下 CLI PTY 测试过早关闭 slave 导致漏读 stdout 的竞态，并增加 64 并发 `tc --help` 回归。
- CI 使用 PR 影响分析、Linux 完整候选矩阵与 macOS 宿主冒烟；独立 `GDB Evidence` 工作流生成签名证据，CI/ASan 为 push/tag 生成 candidate/ASan acceptance bundle。
- nightly 独立运行性能、longterm、长跳转与扩展 fuzz；验收遥测只报告观测，不改变语义 deadline 或性能阈值。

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
