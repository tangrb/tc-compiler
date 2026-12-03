# TC 0.0.48 M3 运行时缓冲记录

## 结论

**M3 PASS。** 目标运行时按 profile 编译 `D+1` 帧表，输入与精确十进制转换分别使用
64 KiB 和 384 KiB 私有 arena。Token 容量限制为 16 KiB 加 NUL，replay 上界为
16640 字节，`num.c` 使用几何增长；空 allocator 与 OOM 通过独立状态码区分。

## 范围与证据

| 项目 | 当前结果 | 入口 |
| ---- | ---- | ---- |
| 帧表 | 四 profile 分别为 513/257/33/65 帧，符号大小与 `sizeof(TcRtFrame)` 一致 | `toolchain.runtime_layout` |
| 双 arena | 整数读取仅含 64 KiB arena；浮点读取额外含 384 KiB arena；非读取程序不含 arena | `toolchain.runtime_layout` |
| 输入缓冲 | 16 KiB Token、短读/EOF、混合整数/浮点读取与 restart/replay | `runtime.unit` |
| 状态码 | 空 allocator 为 `TC_RT_INVALID_ARGUMENT`，分配失败为 `TC_RT_OOM` | `runtime.unit` |
| 十进制转换 | 显式 allocator、几何增长与容量边界；format 缓冲仍位于栈上 | `runtime.unit`、`toolchain.arena_prototype` |
| 消毒器 | 普通与 ASan/UBSan `runtime.unit` 通过 | `runtime.unit` |

结构报告为 `.tmp/runtime-layout/runtime-layout.json`（schema 1、`kind: "M3"`）。
`runtime.unit` 为 147 checks；布局对抗包含 100 项失败关闭检查与 39 个负向变异。

## 复现

```sh
cmake -S . -B .tmp/build
cmake --build .tmp/build
ctest --test-dir .tmp/build --output-on-failure \
  -R '^(runtime\.unit|toolchain\.runtime_layout|adversarial\.runtime_layout)$'
ctest --test-dir .tmp/build --output-on-failure
```

## 当前限制

- 最终 B1→ELF/BSS 体积门槛、M4 全量目标负向变异与 G12 属于 M4–M5，尚未执行。
- 自定义 freestanding 目标运行时不由宿主消毒器执行；目标路径由 QEMU、平台与结构测试覆盖。
