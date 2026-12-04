# TC 0.0.48 M1 链接布局记录

## 结论

**M1 PASS。** 四 profile 已启用 4 KiB 最大页对齐、`--gc-sections` 与精确根集合，保留
`--icf=none` 和 RISC-V `--no-relax`，并保存 B1。后续 M2–M3 已通过，当前阶段状态见
[门禁总表](README.md)。

## 范围与证据

| 项目 | 当前结果 | 入口 |
| ---- | ---- | ---- |
| 四 profile B1 | 60 个 profile/case；asm/obj/elf/flat、重复 ELF、ELF section/program header/BSS 与归档闭包 | `toolchain.size_baseline` |
| 4 KiB 对齐 | 所有 `PT_LOAD.p_align == 4096` | `toolchain.runtime_layout` |
| 链接期回收 | 测试归档中的未引用成员未进入实际 link map | `toolchain.runtime_layout` |
| 根集合 | `_start`、`tc_main`、代码锚点、ARM32 向量表与 `funcaddr` 重定位目标保留 | `toolchain.runtime_layout` |
| 目标参数 | `--icf=none` 先于 `--gc-sections`；RISC-V 保留 `--no-relax` | `toolchain.runtime_layout` |
| 全 fixture 结构覆盖 | 15 个 fixture × 四 profile；入口/锚点/段地址/flat 重复/ICF 地址 | `toolchain.runtime_layout` |
| 对抗验证 | 49 项失败关闭检查、20 个 M1 负向变异全部杀死 | `adversarial.runtime_layout` |
| 测试基建 | 有界 `--jobs`、原生进程快照、mutation 增量构建与观测性 `TC_TEST_METRICS=1` | `tests/README.md`、`src/CONTRACTS.md` |

B1 ELF 字节范围与 `.bss`：

| profile | ELF 范围 | `.bss` |
| ---- | ----: | ----: |
| `aarch64-linux-user` | 57136–57256 | 8426064 |
| `aarch64-baremetal` | 57408–61632 | 8426096 |
| `arm32-baremetal` | 73300–73896 | 168496 |
| `riscv32-baremetal` | 64752–69592 | 168512 |

报告为 schema 1、`kind: "B1"`，生成路径为 `.tmp/build/runtime-size-b1.json`；结构报告为
`.tmp/runtime-layout/runtime-layout.json`。BSS 在 M1 不变，体积门槛在 M5 对最终产物验收。

## 复现

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure \
  -R '^(toolchain\.(size_baseline|runtime_layout)|adversarial\.runtime_layout)$'

# 可选观测性耗时与子进程计数，不形成时间阈值
TC_TEST_METRICS=1 ctest --test-dir .tmp/build \
  -R '^toolchain\.runtime_layout$' --output-on-failure
```

## 当前限制

- M1 验收归档成员级回收；函数/描述符级 GC 已由 M2 的逐函数/逐单元 section 验收。
- 运行时 C 模块拆分已由 M2 完成；`D+1` 帧表与双 arena 已由 M3 验收。
- B1 用于最终体积比较；G12 已随 0.0.48 发布关闭，见 [G12 记录](TC-G12门禁报告-0.0.48.md)。
