# TC 0.0.59 开发测试计划

## 0. 文档定位

- 文档状态：重建版草案；G22 M0 冻结 PhaseSpec、能力矩阵、目标 manifest schema、验收命令和回滚点后进入实现。
- 前置条件：0.0.58 工具链与 G21 通过后，以语言/契约 0.0.54/3 为基线进入 G22；当前 G21 尚未通过。
- 工具链版本目标：`0.0.59`；语言版本保持 `0.0.54`；契约版本保持 `3`。
- 验收门禁：G22；发布列车：R3。
- 详细设计以 [TC AOT 目标边界详细设计 0.0.59](../designs/TC-AOT目标边界详细设计-0.0.59.md) 为准。
- 共同契约以 [TC 阶段共同契约 0.0.51–0.0.61](../designs/TC阶段共同契约-0.0.51-0.0.61.md) 为准。
- 本文不改变语言标准、诊断集合、核心 opcode 或公共 ABI。

## 1. 范围与产品结果

### 1.1 范围

- 四 profile 目标 manifest 基线、增量条目和最终冻结快照。
- 运行时符号、section、复位入口、BSS、区基址、栈/帧、Region、metadata、中断/任务上下文和链接契约。
- manifest 持续生成器、独立 ELF/归档解码器和哈希验证。
- raw asm 与私有符号隔离、跨 profile/版本/重复/未定义失败关闭。

### 1.2 产品结果

四 profile 的私有目标边界形成可审计、可版本化、可独立解码的冻结契约；后续执行事实层和优化器可以稳定消费目标事实。

### 1.3 非目标

- 不引入源码级 C FFI、公共 C 符号、C 类型映射或头文件解析。
- 不把 variadic、vector、bit-field 或 over-aligned 互操作纳入范围。
- 不把“能链接”当作语言互操作完成。
- 不改变既有 profile 的公共可观察行为。

## 2. 能力矩阵

| 产物/能力 | AArch64 user | AArch64 bare-metal | ARM32 bare-metal | RISC-V32 bare-metal |
| --- | --- | --- | --- | --- |
| asm/obj/elf/flat | 必选 | 必选 | 必选 | 必选 |
| 复位/BSS/section GC | 必选 | 必选 | 必选 | 必选 |
| 目标 manifest | 必选 | 必选 | 必选 | 必选 |
| 中断/任务 ABI | 不适用 | 不适用 | 必选 | 不适用 |
| raw asm 隔离 | 必选 | 必选 | 必选 | 必选 |
| 公共 C 符号 | 禁止 | 禁止 | 禁止 | 禁止 |

## 3. 里程碑

### M0：manifest schema 冻结

- 冻结 manifest 字段、版本、profile、工具链、归档和 linker script 身份。
- 冻结独立解码器输入输出、失败分类和回滚 tag。

### M1：持续生成与基线

- 从源码、链接脚本和运行时资源生成确定性 manifest。
- 补齐四 profile 基线条目和 G20/G21 增量。
- 实现 manifest 哈希和 schema 校验。

### M2：独立产物审计

- 独立解码 ELF/归档，验证符号、section、入口、栈、ABI、metadata 和 GC 根。
- 实现缺失、重复、错版本、跨 profile 和 raw asm 隔离负向测试。

### M3：冻结与 gate

- 冻结 G22 manifest 快照，绑定 G20/G21 gate tag。
- 完成四 profile asm/obj/elf/flat、确定性、对抗和发布审计。
- 生成 `gate-v0.0.59-g22`，关闭 G22。

## 4. 测试体系

| 层级 | 覆盖 |
| --- | --- |
| Schema | 版本、字段、profile、工具链、归档、linker script、哈希 |
| 生成器 | 确定性、源码/资源变更检测、增量条目 |
| ELF 解码 | 符号、section、入口、PT_LOAD、BSS、GC、重定位 |
| 归档解码 | 成员身份、未定义符号、依赖闭包、重复/缺失 |
| ABI | 帧/栈、Region、metadata、中断/任务 saved mask、FP |
| 隔离 | raw asm/编译器/运行时来源、跨 profile、私有符号 |
| 对抗 | 损坏 manifest、错版本、漏 section、错入口、跨 profile、raw asm 引用 |

## 5. 独立 Oracle 与对抗

- ELF/归档解码器独立于后端 emitter，不读取 emitter 自报结论作为唯一证据。
- manifest 生成器和解码器分别实现，交叉验证字段和哈希。
- 负向变异必须覆盖符号可见性、section GC 根、复位入口、栈/帧 ABI、metadata 区和 raw asm 隔离。

## 6. 验收标准

G22 通过必须同时满足：

1. 目标 manifest schema、生成器和独立解码器已冻结并版本化。
2. 四 profile manifest 覆盖符号、section、复位、BSS、区、栈/帧、Region、metadata、中断/任务和链接规则。
3. manifest 由源码、链接脚本和运行时资源持续生成，输出确定且绑定工具链身份。
4. 独立 ELF/归档解码验证四 profile asm/obj/elf/flat 产物。
5. 未定义、重复、错版本、跨 profile 和 raw asm 隔离违规均在发布产物前失败关闭。
6. 中断/任务 ABI 只在声明 profile 验证，未支持 profile 显式拒绝。
7. 不增加源码级 C FFI、公共 C 符号或 C 类型系统。
8. 确定性、产物审计、对抗、全套 CTest、ASan/UBSan、closeout、release audit 和 `docs.cleanup` 通过。
9. 无 SKIP；`gate-v0.0.59-g22`、manifest 快照和回滚说明完整。

## 7. 复现入口

```sh
ctest --test-dir .tmp/build --output-on-failure -R '^(toolchain\.(runtime_layout|size_baseline)|conformance\.s8_artifact|determinism\.s8|adversarial\.)'
python3 tests/closeout.py --build-dir .tmp/build
```

新增套件在 M0 冻结并完成测试注册后使用本计划 §4 的命名；未实现前不计入当前测试计数。

## 8. 交付

- 0.0.59 工具链版本、目标 manifest schema 和 G22 记录。
- `gate-v0.0.59-g22`、四 profile manifest 快照与 R3 证据。
- manifest 生成器、ELF/归档解码器和产物审计套件。
- README、AGENTS、CHANGELOG、文档地图和测试 README 同步。
