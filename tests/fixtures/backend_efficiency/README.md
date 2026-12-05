# 0.0.49 后端效率 fixture

本目录保存 M0a 冻结的 `manifest.json`、26 个 case 的侧车与源码/证据草案，以及
`perf_workloads/calibration.json` 的四 profile 迭代校准结果。manifest 字段由
`docs/TC开发计划-0.0.49.md` §3.3 定义，由 `backend_efficiency_manifest.py` 严格校验；
不得通过目录遍历推断覆盖。

manifest 字段、子用例 ID 和期望来源见 `docs/TC开发计划-0.0.49.md` §3.3、§3.4 和附录 A。
性能子用例的 `iterations` 与 `stdout` 使用 profile 映射，以保存四 profile 各自的校准结果。
删除或修改 fixture 时，必须同步 manifest、侧车、traceability、calibration 与附录 A。
