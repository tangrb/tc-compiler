# TC M2 栈帧与调用记录 0.0.49

## 结论与范围

- **PASS**：三后端已接入保守帧分析、`TcRtFrameTable` 内联 registry、容量溢出 helper 回退、static-base 省略与 AArch64 strict int32 快速路径。
- 正常 registry enter/leave 不调用 helper；`__tc_call_depth` 与 `call_indirect` null 优先级保持既有路径。
- checked shadow 由内联 enter 清零，store/`copy`/`make` 继续维护 `define_range`；非叶函数保持 frame pointer。
- B2 相对不可变 B0 三次重复一致，`call.leaf`/`call.nested` 动态指令与 ELF 体积门槛全部通过。

## 证据入口

| 范围 | 结果 | 入口 |
| --- | --- | --- |
| 帧/调用执行 | 逃逸、递归、checked、fnptr null、四 profile | `backend.frame_abi` |
| 帧表契约 | `TcRtFrameTable` 单头文件、固定偏移、`.bss.tc_frames` | `toolchain.runtime_layout` |
| B2 | 四 profile 两次调用 workload 三次重复与跨根产物一致 | `backend.perf`、`.tmp/build/backend-efficiency-b2.json` |
| 回归 | S8 差分/checked、S9 ARM32、S10 RISC-V/checked | 对应 CTest |
| 对抗 | M2 帧/调用失败关闭与 ARM32 内联 leave 等源码变异 | `adversarial.backend_efficiency_m2`、`adversarial.mutation` |

## B2 动态指令

| profile | `call.leaf` B0→B2 | 下降 | `call.nested` B0→B2 | 下降 |
| --- | ---: | ---: | ---: | ---: |
| AArch64 Linux user | 1,273,845→1,131,089 | 11.21% | 1,273,745→1,124,495 | 11.72% |
| AArch64 baremetal | 1,000,198→887,894 | 11.23% | 1,000,116→882,704 | 11.74% |
| ARM32 | 1,000,815→797,491 | 20.32% | 1,001,459→806,159 | 19.50% |
| RISC-V32 | 3,473,048→2,358,443 | 32.09% | 3,473,176→2,318,702 | 33.24% |

## 复现命令

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
ctest --test-dir .tmp/build -R '^backend\.(frame_abi|perf)$' --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
```

## 当前限制

- 最终 Bf、完整 CTest、ASan/UBSan 与 G13 结论见 G13 记录。
- 本记录不宣称发布门禁通过。
