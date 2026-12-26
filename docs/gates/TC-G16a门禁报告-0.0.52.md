# TC G16a 门禁报告（0.0.52）

## 结论与范围

**G16a 候选验收中：本地复验与 CI 已通过，等待 CI 依赖安装加固后的最终 ASan 与签名 evidence。**
M1–M3 的前端内存、复制字节、分配次数、结构体尺寸与生命周期目标已满足；语言语义、诊断集合、
冻结 IR、VM/AOT 产物、调试与确定性不变。

- 当前候选包含 arena release 旧 block 链保留、严格时间门禁与冻结 5 次采样证明、候选编译器绑定的
  可复现构建、`parse_other`/IR copied-byte 遥测修正及 W32 DI 自动化。
- 既有 `gate-v0.0.52-g16a` 指向 `f3dcee3`，保持不可变；active annotated tag
  `gate-v0.0.52-g16a-corrective-3` 用于最终候选验证。

- FM-00 Bfa：parse peak 23,263,216 B、SEM peak 4,512,992 B、CLI peak 49,412,080 B；
  builder copied bytes 16,239,167 B，相对 B0 下降 64.46%；前端分配 87 次，驱动预检 14,981 次。
- FM-SMALL Bfa：CLI peak 196,608 B，与 B0 相同；独立 arena 使用 compact 起始块，不为小程序保留
  额外的 64 KiB block。
- 512 KiB、1 MiB、4 MiB 固定压力 fixture 均通过确定性探针与 6 GiB CI 内存限制。
- DI 独立参考模型、候选/线性/分块、4096 上限、retained index、早期释放、token/source/CT/IR
  所有权、OOM、hash 碰撞、悬垂与文件身份对抗通过。
- 统计构建注册 175 项，关键源码/证据变异 79 个。
- 当前分支本地 Homebrew Clang 统计构建：CTest 175/175、closeout 51/51、关键源码/证据变异 79/79、
  前端内存失败关闭 76 项、ASan/UBSan 聚焦 8/8（另 1 项 fixture setup）、发布工作流对抗 417 项通过。
- 当前契约：rollback tag 精确绑定 evidence commit；长分支日志/JUnit 纳入签名 G16a/G16b bundle；CI 默认
  token 权限为只读；AOT 工作区清理记录父目录 fd、叶子名和目录身份，替换时失败关闭。

## 证据入口

| 入口 | 覆盖 |
| --- | --- |
| `frontend.memory_baseline` | Bfa deterministic_core/observational_full 与 FM-SMALL 报告、冻结阈值 |
| `frontend.memory_time` | 非 sanitizer `--time-only` 严格时间双阈值、冻结 5 次迭代与 B0 工具链身份 |
| `frontend.memory_reproducible` | 读取 CMake 实际编译器/参数，比较候选与两次独立构建的探针及确定性报告 |
| `frontend_memory_stage_reports.py` | 从 m1/m2/m3 annotated stage tag 重建 B1/B2/B3 与对应二进制 |
| `frontend.memory_stress` | FM-00/FM-14/FM-15 确定性压力探针 |
| `frontend.memory_di` / `frontend.memory_di_w32` | 独立 DI 参考模型、W64/W32、分块顺序与 4095/4096/4097 |
| `frontend.memory_lifecycle` | retained lookup、scratch/ParseArena/CT/IR builder 释放、深度所有权、IR copied-byte 与 `parse_other` 遥测 |
| `frontend.memory_unit` | arena mark/release 旧 block 链与嵌套 mark、SmallVec/ChunkVec、parse union、OOM 与规模边界 |
| `adversarial.frontend_memory` | PhaseSpec、报告、schema、证据根、阈值、类型化补充证据、closeout 与回滚 tag 精确绑定失败关闭 |
| `adversarial.frontend_memory_lifecycle` | 50 轮独立生命周期与四 profile 确定性对抗 |
| `adversarial.filesystem` | 输出身份、发布原子性与 AOT 工作区替换失败关闭 |
| `conformance.s10_long_branch` | 30000 指令 far-branch 隔离日志/JUnit，纳入签名 G16a/G16b bundle |
| `adversarial.mutation` | 79 个关键源码/证据变异必须全部杀死 |
| `toolchain.frontend_memory_evidence` | G16a/G16b bundle v2 生成器自测与身份/JUnit/结构化变异/类型化补充证据/`time_sampling`/长分支证据证明失败关闭 |
| `toolchain.frontend_memory_attestation` | G16a/G16b bundle 与 CI attestation 绑定、失败关闭 |
| 完整 CTest / closeout / ASan | 全 profile 回归、51 项收尾与宿主消毒器证据 |

CI 的 `g16-evidence` job 生成并签名 `g16a-evidence-bundle` 与 `g16b-evidence-bundle` artifact，其 subject 均为
各自 bundle 内的 `g16-evidence.json`；bundle 内 stress、两次可复现构建报告、ASan/UBSan 日志/JUnit 与长分支日志/JUnit
均为类型化证据。macOS `test-host` 先以隔离 acceptance 运行 `frontend.memory_time` 和
`conformance.s10_long_branch`。Linux 对时间测试按同一提交的 worktree、toolchain、CMake cache 与
build-artifact fingerprint 校验 acceptance 身份，仅合并通过的 JUnit testcase，并保留 host acceptance
state、identity、日志与 JUnit；长分支证据则校验日志/JUnit 为精确的单测试通过记录。Release gate 使用
`tests/tools/frontend_memory_attestation.py` 复核 schema、集合、提交/tag/
工作流身份、attestation、逐文件哈希及其语义，并验证 closeout 日志非空、JUnit 严格通过。
本地生成器自测入口为
`toolchain.frontend_memory_evidence`，不得把本地未签名产物替代 CI attestation。

## 复现命令

```sh
# 正式证据使用与 B0 相同的 Homebrew LLVM Clang；路径按本机调整。
env -u PWD cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=/opt/homebrew/opt/llvm/bin/clang -DTC_FRONTEND_MEMORY_STATS=ON
env -u PWD cmake --build .tmp/build-0.0.52 -j 4
env -u PWD ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  --output-junit .tmp/g16a-ctest.xml
env -u PWD ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^conformance\.s10_long_branch$' \
  --output-log .tmp/g16a-long-branch.log \
  --output-junit .tmp/g16a-long-branch.xml
python3 tests/acceptance.py --build-dir .tmp/build-0.0.52 --phase gates \
  --shard-count 2 --all-shards --report-dir .tmp/g16a-acceptance
python3 tests/closeout.py --build-dir .tmp/build-0.0.52 \
  --acceptance-report-dir .tmp/g16a-acceptance
python3 tests/tools/s10_release_audit.py --check
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(toolchain\.frontend_memory_evidence|toolchain\.frontend_memory_attestation)$'
```

正式 CI bundle 生成还必须传入 `--long-branch-log .tmp/g16a-long-branch.log` 与
`--long-branch-junit .tmp/g16a-long-branch.xml`；缺失或非单测试通过证据时失败关闭。

## 当前限制

- G16b 本地收尾完成；Bfb 预算、M4 N/A、完整 CTest 175/175 与 closeout 51/51 均通过，正式 gate tag 待干净候选提交与签名 CI/ASan 证据。
- 32 位宿主未验证；W32 由 target profile 静态/运行时回归覆盖。
- 当前 macOS ASan 不支持 `detect_leaks`；宿主消毒器证据使用 ASan/UBSan，系统 `leaks --atExit`
  对内存单元、生命周期单元与直接 API 探针均报告 0 leaks。Linux CI 的 LSan 仍由 ASan 工作流执行。
- ASan/UBSan 构建只跳过 Release 墙钟双阈值，仍执行全部内存与语义门槛；正式 G16 时间证据只从
  非 sanitizer Release 构建生成。
- B0 二进制不在不同宿主上精确重建；其身份由 PhaseSpec 冻结的 B0 报告哈希与报告内二进制 SHA-256
  共同绑定。B1/B2/B3 则在证据宿主上从各自 annotated stage tag 重建，并绑定实际二进制。
- 工具链清单绑定配置期工具路径；验证器要求 CMake 实际解析的 C 编译器路径与清单一致，探针二进制、
  测量脚本与报告分别由源码树、二进制和脚本摘要绑定，可复现构建使用与候选相同的编译器配置。
  最终候选的签名 bundle 与 GitHub attestation 需在 CI/ASan 成功后确认。
- 核心阈值 CTest 可跨工具链比较冻结数值门槛；正式 G16 证据仍要求 B0 工具链身份与时间带。
- 既有 `gate-v0.0.52-g16a` 指向旧提交 `f3dcee3`，不可移动或重写。active annotated corrective
  gate tag `gate-v0.0.52-g16a-corrective-3` 必须满足 `tagged_commit == evidence["commit"]`；仅祖先关系不足。
