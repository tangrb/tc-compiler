# TC G16a 门禁报告（0.0.52）

## 结论与范围

**G16a PASS，回滚点为 `gate-v0.0.52-g16a`。** M1–M3 的前端内存、复制字节、分配次数、
结构体尺寸与生命周期目标已满足；语言语义、诊断集合、冻结 IR、VM/AOT 产物、调试与确定性不变。

- FM-00 Bfa：parse peak 23,263,216 B、SEM peak 4,512,992 B、CLI peak 49,412,080 B；
  builder copied bytes 16,239,167 B，相对 B0 下降 64.46%；前端分配 87 次，驱动预检 14,981 次。
- FM-SMALL Bfa：CLI peak 196,608 B，与 B0 相同；独立 arena 使用 compact 起始块，不为小程序保留
  额外的 64 KiB block。
- 512 KiB、1 MiB、4 MiB 固定压力 fixture 均通过确定性探针与 6 GiB CI 内存限制。
- DI 独立参考模型、候选/线性/分块、4096 上限、retained index、早期释放、token/source/CT/IR
  所有权、OOM、hash 碰撞、悬垂与文件身份对抗通过。
- 统计构建注册 175 项，关键源码/证据变异 79 个。
- 最终 Homebrew Clang 统计构建：CTest 175/175、closeout 51/51、关键源码/证据变异 79/79、
  前端内存失败关闭 61 项、ASan/UBSan 聚焦 8/8（另 1 项 fixture setup）、发布工作流对抗 281 项通过。

## 证据入口

| 入口 | 覆盖 |
| --- | --- |
| `frontend.memory_baseline` | Bfa deterministic_core/observational_full 与 FM-SMALL 报告、冻结阈值 |
| `frontend.memory_time` | B0/Bfa 同迭代数时间双阈值 |
| `frontend.memory_reproducible` | 两次独立 Release 统计构建与候选编译器/探针/确定性报告绑定 |
| `frontend_memory_stage_reports.py` | 从 m1/m2/m3 annotated stage tag 重建 B1/B2/B3 与对应二进制 |
| `frontend.memory_stress` | FM-00/FM-14/FM-15 确定性压力探针 |
| `frontend.memory_di` / `frontend.memory_di_w32` | 独立 DI 参考模型、W64/W32、分块顺序与 4095/4096/4097 |
| `frontend.memory_lifecycle` | retained lookup、scratch/ParseArena/CT/IR builder 释放与深度所有权 |
| `frontend.memory_unit` | arena mark/release、SmallVec/ChunkVec、parse union、OOM 与规模边界 |
| `adversarial.frontend_memory` | PhaseSpec、报告、schema、证据根、阈值、类型化补充证据、closeout 与回滚失败关闭 |
| `adversarial.frontend_memory_lifecycle` | 50 轮独立生命周期与四 profile 确定性对抗 |
| `adversarial.mutation` | 79 个关键源码/证据变异必须全部杀死 |
| `toolchain.frontend_memory_evidence` | G16 bundle v2 生成器自测与身份/JUnit/结构化变异/类型化补充证据/时间采样证明失败关闭 |
| `toolchain.frontend_memory_attestation` | G16 bundle 与 CI attestation 绑定、失败关闭 |
| 完整 CTest / closeout / ASan | 全 profile 回归、51 项收尾与宿主消毒器证据 |

CI 的 `g16-evidence` job 生成并签名 `g16-evidence-bundle` artifact，其 subject 为
`g16-evidence.json`；bundle 内 stress、两次可复现构建报告与 ASan/UBSan 日志/JUnit 均为类型化
证据。Release gate 使用 `tests/tools/frontend_memory_attestation.py` 复核 schema、集合、提交/tag/
工作流身份、attestation、逐文件哈希及其语义，并验证 closeout 日志非空、JUnit 严格通过。
本地生成器自测入口为
`toolchain.frontend_memory_evidence`，不得把本地未签名产物替代 CI attestation。

## 复现命令

```sh
env -u PWD cmake -S . -B .tmp/build-0.0.52 -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang -DTC_FRONTEND_MEMORY_STATS=ON
env -u PWD cmake --build .tmp/build-0.0.52 -j 4
env -u PWD ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  --output-junit .tmp/g16a-ctest.xml
python3 tests/acceptance.py --build-dir .tmp/build-0.0.52 --phase gates \
  --shard-count 2 --all-shards --report-dir .tmp/g16a-acceptance
python3 tests/closeout.py --build-dir .tmp/build-0.0.52 \
  --acceptance-report-dir .tmp/g16a-acceptance
python3 tests/tools/s10_release_audit.py --check
ctest --test-dir .tmp/build-0.0.52 --output-on-failure \
  -R '^(toolchain\.frontend_memory_evidence|toolchain\.frontend_memory_attestation)$'
```

## 当前限制

- G16b 尚未验收；M4 流式 Lexer 未启动，不计入交付能力。
- 32 位宿主未验证；W32 由 target profile 静态/运行时回归覆盖。
- 当前 macOS ASan 不支持 `detect_leaks`；宿主消毒器证据使用 ASan/UBSan，系统 `leaks --atExit`
  对内存单元、生命周期单元与直接 API 探针均报告 0 leaks。Linux CI 的 LSan 仍由 ASan 工作流执行。
- ASan/UBSan 构建只跳过 Release 墙钟双阈值，仍执行全部内存与语义门槛；正式 G16 时间证据只从
  非 sanitizer Release 构建生成。
- B0 二进制不在不同宿主上精确重建；其身份由 PhaseSpec 冻结的 B0 报告哈希与报告内二进制 SHA-256
  共同绑定。B1/B2/B3 则在证据宿主上从各自 annotated stage tag 重建，并绑定实际二进制。
- 工具链清单绑定配置期工具路径；验证器要求 CMake 实际解析的 C 编译器路径与清单一致，探针二进制、
  测量脚本与报告分别由源码树、二进制和脚本摘要绑定，可复现构建使用与候选相同的编译器配置。
  签名 bundle 的实际生成与 GitHub attestation 验证在提交后的 CI/Release 中执行。
- 核心阈值 CTest 可跨工具链比较冻结数值门槛；正式 G16 证据仍要求 B0 工具链身份与时间带。
