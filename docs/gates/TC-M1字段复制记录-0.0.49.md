# TC M1 字段访问与小结构体复制记录 0.0.49

## 结论与范围

- **PASS**：四 profile 字段直接访问、1–16 字节小结构体 `copy` 内联、`memmove` helper 回退与共享整数语义热路径已落地。
- AArch64 使用最小 identity MMU 将 TC RAM 标记为 Normal Memory，页表复用 rodata 页；ARM32 使用原生 1/2/4 字节访问；RISC-V32 对齐时原生访问，否则字节回退。
- 静态基址复用、字段 offset 合并寻址和窄类型 high-word 置零已接入；checked 路径保留 `define_range` 与既有 trap 语义。
- B1 相对不可变 B0 三次重复一致，动态指令与 ELF 文本段/文件大小门槛全部通过。

## 证据入口

| 范围 | 结果 | 入口 |
| --- | --- | --- |
| 字段/复制执行 | 26 case、35 子用例；四 profile release/checked AOT | `backend.execution`、`backend.asm_shape` |
| 全尺寸复制 | 1–16 字节、padding、bool、恒等、不同对象 | `TC-BE-0003.01/.02` |
| 写保护/checked | 参数写保护、直接访问 shadow、未对齐提交 | `TC-BE-0019`–`TC-BE-0021` |
| B1 | 四 profile `struct.field`/`struct.copy` 三次重复与跨根产物一致 | `backend.perf`、`.tmp/build/backend-efficiency-b1.json` |
| M1 对抗 | 汇编形态、断言词表、重复/阈值/体积失败关闭 | `adversarial.backend_efficiency_m1` |

## B1 动态指令

| profile | `struct.field` B0→B1 | 下降 | `struct.copy` B0→B1 | 下降 |
| --- | ---: | ---: | ---: | ---: |
| AArch64 Linux user | 1,273,954→1,047,282 | 17.79% | 1,273,652→991,251 | 22.17% |
| AArch64 baremetal | 1,000,183→821,891 | 17.83% | 1,000,133→777,965 | 22.21% |
| ARM32 | 1,001,155→821,010 | 17.99% | 1,000,921→740,530 | 26.02% |
| RISC-V32 | 3,473,581→2,628,615 | 24.33% | 3,472,859→2,300,109 | 33.77% |

## 复现命令

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
ctest --test-dir .tmp/build -R '^backend\.(execution|asm_shape|perf)$' --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.backend_efficiency_m1$' --output-on-failure
```

## 当前限制

- 后续 M2–M4 与 G13 的当前结论见 [G13 记录](TC-G13门禁报告-0.0.49.md)。
- 本记录不宣称发布门禁通过。
