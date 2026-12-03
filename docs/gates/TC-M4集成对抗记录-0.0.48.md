# TC 0.0.48 M4 集成与对抗记录

## 结论

**M4 PASS。** 四 profile 的语义、差分、ABI、checked、平台、调试、确定性与对抗回归通过；
S11 产物和确定性套件已注册，B1→最终 ELF/BSS 门槛通过，44 个布局变异全部杀死。

## 范围与证据

| 项目 | 当前结果 | 入口 |
| ---- | ---- | ---- |
| 全量回归 | 119 项 CTest 全部通过 | 完整 CTest |
| 产物 | 15 fixture × 四 profile 的 asm/obj/ELF/flat、4 KiB、重复字节与静态 section | `conformance.s11_artifact` |
| 确定性 | 四 profile asm/ELF/flat 重复、跨根归一化、O0/O2 与 checked/release 分离 | `determinism.s11` |
| 体积 | `min-int`/`struct`/`call-heavy` ELF 不大于 B1；指定 BSS 不增大且每 profile 严格下降 | `toolchain.size_baseline` |
| 对抗 | 118 项失败关闭检查、44 个负向变异；2 项目标故障注入验证 `TC-INTERNAL`/71 与 OOM/`TC_RE_IO` 分离 | `adversarial.runtime_layout` |
| 消毒器 | 普通与 ASan/UBSan `runtime.unit` 通过 | `runtime.unit` |

B1 固定报告为 `tests/fixtures/runtime_size/b1.json`，包含 M1 来源 commit、工具链与文件系统
信息；比较器校验报告结构、60 个 profile/case、来源与固定 SHA-256。最终报告、比较、S11 产物与
确定性报告分别由 CTest 写入构建树 `runtime-size-final*.json`、`s11-artifact.json` 与
`s11-determinism.json`。

## 复现

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure \
  -R '^(conformance\.s11_artifact|determinism\.s11|toolchain\.size_baseline|adversarial\.runtime_layout)$'
ctest --test-dir .tmp/build --output-on-failure
ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 \
  ctest --test-dir .tmp/build-asan --output-on-failure -R '^runtime\.unit$'
```

## 当前限制

- macOS 不支持 AddressSanitizer leak detection；本机使用 `detect_leaks=0`，Linux CI 保持
  `detect_leaks=1`。
- 自定义 freestanding 目标运行时不由宿主消毒器执行；目标路径由 QEMU、平台与结构测试覆盖。
- M5 本地版本与文档收尾完成；G12 必须在发布流水线校验签名 G11 证据后关闭。
