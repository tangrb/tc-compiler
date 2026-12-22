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
- 完整 CTest 171/171、对抗 22/22、源码/证据变异 70/70、ASan/UBSan 聚焦 7/7、
  acceptance gates 22/22、closeout 51/51、Release 审计与 `docs.cleanup` 通过。

## 证据入口

| 入口 | 覆盖 |
| --- | --- |
| `frontend.memory_baseline` | 最终提交 B1/B2/B3/Bfa 与 FM-SMALL Bfa 报告、冻结阈值 |
| `frontend.memory_stress` | FM-00/FM-14/FM-15 确定性压力探针 |
| `frontend.memory_di` | 独立 DI 参考模型、W32/W64、分块顺序与 4095/4096/4097 |
| `frontend.memory_lifecycle` | retained lookup、scratch/ParseArena/CT/IR builder 释放与深度所有权 |
| `frontend.memory_unit` | arena mark/release、SmallVec/ChunkVec、parse union、OOM 与规模边界 |
| `adversarial.frontend_memory` | PhaseSpec、报告、schema、证据根、阈值与回滚失败关闭 |
| `adversarial.frontend_memory_lifecycle` | 50 轮独立生命周期与四 profile 确定性对抗 |
| `adversarial.mutation` | 70 个关键源码/证据变异全部杀死 |
| `toolchain.frontend_memory_evidence` | G16 bundle 生成器自测与路径/JUnit/变异映射失败关闭 |
| 完整 CTest / closeout / ASan | 全 profile 回归、51 项收尾与宿主消毒器证据 |

证据 bundle 位于 `.tmp/g16a-evidence/g16-evidence.json`，由
`tests/tools/frontend_memory_evidence.py` 生成，并由
`tests/tools/frontend_memory_contract.py --evidence` 复核 schema、集合、身份与逐文件哈希。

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
python3 tests/tools/frontend_memory_contract.py --check \
  --evidence .tmp/g16a-evidence/g16-evidence.json \
  --evidence-root .tmp/g16a-evidence \
  --toolchain-manifest .tmp/build-0.0.52/tc-toolchain.json
```

## 当前限制

- G16b 尚未验收；M4 流式 Lexer 未启动，不计入交付能力。
- 32 位宿主未验证；W32 由 target profile 静态/运行时回归覆盖。
- 当前 macOS ASan 不支持 `detect_leaks`；宿主消毒器证据使用 ASan/UBSan，系统 `leaks --atExit`
  对内存单元、生命周期单元与直接 API 探针均报告 0 leaks。Linux CI 的 LSan 仍由 ASan 工作流执行。
