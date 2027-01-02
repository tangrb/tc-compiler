## Summary / 摘要

<!-- What and why (1–3 bullets). Link related issues: Fixes #N -->
<!-- 做了什么、为什么（1–3 条）。关联 Issue：Fixes #N -->

## Test plan / 测试清单

- [ ] PR impact verification: `python3 tests/tools/test_impact.py --base <base-sha> --head HEAD --build-dir .tmp/build`; fast and impacted tests pass
- [ ] Local worktree changes are included when applicable: `python3 tests/tools/test_impact.py --worktree --build-dir .tmp/build`
- [ ] Optional development cache is configured only when used: `python3 tests/run.py --preset macos-dev-cache --parallel`; formal evidence builds keep `TC_COMPILER_CACHE=OFF`
- [ ] Performance-sensitive changes include observational timing/cache evidence: `python3 tests/tools/acceptance_report.py --report-dir .tmp/acceptance --phase ctest --shard-count 4 --top 20 --check` and `ccache --show-stats` (or `sccache --show-stats`); no timing/cache threshold is introduced
- [ ] Release candidate / branch closeout: `cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang && cmake --build .tmp/build && python3 tests/acceptance.py --build-dir .tmp/build --phase ctest --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single --test-jobs 4 --resume && python3 tests/closeout.py --build-dir .tmp/build`
- [ ] `review-tc-code` self-review completed with `src/**/*.c` and `src/**/*.h` as the primary target; findings fixed or documented
- [ ] Adversarial coverage passes: fast/impacted suite for PRs, full `ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure` for candidates and closeout
- [ ] New conformance cases registered under `tests/conformance/**` with traceability ids
- [ ] Adversarial coverage added or updated under `tests/adversarial/**` for semantic, runtime, backend, toolchain, identity, ABI or release-gate changes; if no new case is needed, explain why existing coverage fully exercises the change
- [ ] Review-evidence JSON/JUnit/worktree/output-identity integrity and root permission-negative behavior verified where affected; no SKIP is counted as a pass
- [ ] Release workflow changes pass `adversarial.release_workflow` and `release.s10_audit`; actions stay SHA-pinned and permissions minimal (or N/A)
- [ ] Diagnostics unchanged, or updated together with the current standard's §13.3 (or N/A)
- [ ] `usize`/`isize` and 32/64-bit profile differences considered where relevant (or N/A)
- [ ] Docs updated when semantics / CLI / targets change (or N/A); `python3 tests/tools/docs_cleanup_check.py` passes
- [ ] Internal documentation links, current test counts and Chinese/English entry docs agree (or N/A)
- [ ] User-visible change noted in `CHANGELOG.md` (or N/A)

## Notes / 备注

<!-- Optional: risk, follow-ups, screenshots -->
<!-- 可选：风险、后续、截图 -->
