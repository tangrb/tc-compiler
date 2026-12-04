# TC 0.0.48 M0 基线记录

## 结论

**M0 PASS。** 已建立四 profile B0、验证 15 个固定 fixture，并在 `.tmp/` 中完成双 allocator
arena 原型测量。后续 M1–M3 已通过，当前阶段状态见 [门禁总表](README.md)。

## 范围与证据

| 项目 | 当前结果 | 入口 |
| ---- | ---- | ---- |
| 固定 fixture | 15 个 case id、目录、严格侧车与计划附录一致 | `toolchain.runtime_size_fixtures` |
| 四 profile B0 | 60 个 profile/case；asm/obj/elf/flat、重复 ELF、独立 ELF section/program header/BSS 与归档闭包 | `toolchain.size_baseline` |
| arena 原型 | 四 profile 分别运行；整数/浮点 allocator 分离；16 KiB Token、混合读取、restart/replay | `toolchain.arena_prototype` |

B0 ELF 字节范围与 `.bss`：

| profile | ELF 范围 | `.bss` |
| ---- | ----: | ----: |
| `aarch64-linux-user` | 114184–115360 | 8426064 |
| `aarch64-baremetal` | 114976–116160 | 8426096 |
| `arm32-baremetal` | 138836–139432 | 168496 |
| `riscv32-baremetal` | 64752–65496 | 168512 |

arena 原型峰值（四 profile 相同）：

| 场景 | 当前精确增长：整数/浮点 | 几何增长：整数/浮点 |
| ---- | ----: | ----: |
| 16 KiB 整数 Token | 32768 / 0 | 32768 / 0 |
| 16 KiB 浮点 Token | 49152 / 17506656 | 49152 / 196704 |
| 混合读取 + restart | 68 / 65568 | 68 / 65568 |
| 浮点 pause + restart/replay | 65536 / 17506656 | 65536 / 196704 |

几何增长原型满足 64 KiB 整数 arena 与 384 KiB 浮点 arena；当前精确增长仅作为 B0 问题基线。
时间和 RSS 不作为阈值。

报告为 schema 1：B0 报告包含 `kind: "B0"`、fixture 清单摘要、逐 case 源/产物摘要、
独立 ELF section/program header/BSS 与归档闭包；arena 报告按 variant/profile 记录
整数/浮点峰值。M0 退出时的 B0 生成路径为 `.tmp/build/runtime-size-b0.json`；当前 CTest
已转为生成 M1 B1 报告 `.tmp/build/runtime-size-b1.json`，arena 报告仍为
`.tmp/build/arena-prototype.json`。

## 验证状态

- M0 聚焦 5 项 CTest 与 M0 退出时完整 CTest 全部通过；当前测试规模见门禁总表。
- M0 退出时对抗套件与 9 个关键源码变异全部通过。
- `docs.cleanup`、`toolchain.presets` 与 case id 检查通过。

## 复现

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure \
  -R '^toolchain\.(runtime_size_fixtures|size_baseline|arena_prototype)$'
```

## 当前限制

- B0 来自 0.0.47 产品运行时，不代表 M1–M3 后的最终体积或依赖闭包。
- 归档闭包是未定义符号传递图；实际链接器抽取与函数/描述符级 GC 已由 M1/M2 验收。
- arena 原型是宿主 allocator 注入测量；目标 freestanding 容量与错误映射已由 M3 验收，M4 继续覆盖全路径与目标负向变异。
- 四 profile 原生差分已随完整 CTest 执行；G12 已随 0.0.48 发布关闭，见 [G12 记录](TC-G12门禁报告-0.0.48.md)。
