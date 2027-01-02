# 0.0.49 后端效率 fixture

本目录保存冻结的 `manifest.json`、26 个 case 的侧车与源码/证据，以及
`perf_workloads/calibration.json` 的四 profile 迭代校准结果。manifest 字段由
`docs/plans/TC开发计划-0.0.49.md` §3.3 定义，由 `backend_efficiency_manifest.py` 严格校验；
不得通过目录遍历推断覆盖。

manifest 字段、子用例 ID 和期望来源见 `docs/plans/TC开发计划-0.0.49.md` §3.3、§3.4 和附录 A。
性能子用例的 `iterations` 与 `stdout` 使用 profile 映射，以保存四 profile 各自的校准结果。
删除或修改 fixture 时，必须同步 manifest、侧车、traceability、calibration 与附录 A。

`calibration.json` 的 tools 字段保留原始校准环境身份，不要求其他开发机使用相同绝对路径。
协议检查可在任意满足结构约束的工具链上重复；当工具版本与冻结环境不同时，
`backend.perf.environment` 会在 `.tmp/` 下用当前工具链重新构建冻结基线源码并采集一份共享
同环境基线，4 个 `backend.perf.<profile>` fixture 子项统一消费该基线，父项聚合并验证完整报告，
避免混用不同工具链的动态指令或 ELF 指标。
