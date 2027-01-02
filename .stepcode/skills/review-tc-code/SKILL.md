---
name: review-tc-code
description: >-
  Review TC-Compiler changes for contract violations, semantic regressions,
  portability problems, unsafe filesystem behavior, missing tests, and stale
  documentation. Use for PR review, code review, pre-merge checks, or focused
  self-review, including Chinese requests such as 审查代码, 代码审查, PR review,
  合并前检查, 检查这次改动.
---

# Review TC-Compiler Code

Review the diff, not the whole repository. Start with `git status --short` and
`git diff --stat`, then inspect the changed files and their owning contracts in
[src/CONTRACTS.md](../../../src/CONTRACTS.md). The primary review target is the
C/H implementation under `src/**/*.c` and `src/**/*.h`; Python files are supporting
test, evidence and toolchain code unless the change explicitly targets them.

Apply the [implementation-evidence constraint](../../constraints/implementation-evidence.md)
to every review. A document, manifest or generator passing its own checks is not
proof that the described artifact or behavior exists. Require real files, an
executable consumer, a failing negative mutation and an independent observation
before accepting a semantic or admission claim.

For long review runs, apply the
[token-efficiency constraint](../../constraints/token-efficiency.md). Avoid
polling, repeated full-file reads and unbounded command output; checkpoint when
the review context grows large with `/checkpoint`, then run `/compact`.

## Correctness and contracts

- [ ] The change follows the authoritative standard and design; it does not
  derive semantics from old implementations or current output.
- [ ] Frozen IR layouts, opcode shapes, type identity rules, pointer-state rules,
  and diagnostic ordering remain intact.
- [ ] The diagnostic set is unchanged unless the target standard explicitly
  changes; implementation errors are not added as language diagnostics.
- [ ] Arithmetic, conversion, formatting, and input behavior reuse the shared
  runtime semantic core rather than a second implementation.
- [ ] CT, VM, and AOT agree on exception priority, rounding, traps, and committed
  I/O for the same profile.
- [ ] W32 and W64 behavior is explicit for `usize`/`isize`, `sizeof`, `bitcast`,
  `trunc`, layout, constants, and diagnostics.
- [ ] The zero-pass policy and private `tc_core` boundary are preserved.
- [ ] No C host public library, embedding API, or AOT embed mode was reintroduced.

## C11, ownership, and errors

- [ ] Host code remains strict C11 and POSIX 2008; feature-test macros are local
  to the translation unit that needs them.
- [ ] Compiler extensions remain limited to the documented format attribute and
  target-seam inline assembly.
- [ ] Allocation failure follows the private implementation-error mapping:
  IO/UNAVAILABLE/OOM to 70, INTERNAL to 71, usage to 2.
- [ ] Resources have clear ownership and cleanup on every success and failure path.
- [ ] Comments explain invariants, reasons, or standard/design clauses; they do
  not cite process records or narrate the change.
- [ ] Formatting follows `.editorconfig` and surrounding code.

## Filesystem, output, and process safety

- [ ] Paths keep canonical identity separate from display text.
- [ ] Source, import, manifest, sidecar, and output operations use the required
  descriptor anchoring, nofollow behavior, identity checks, and bounded reads.
- [ ] Output aliases are rejected before diagnostics or artifacts are published.
- [ ] Temporary files are private, identity-checked, and cleaned up on failure.
- [ ] AOT workspace lifecycle remains owned by `driver/aot_workspace.c`.
- [ ] Child stderr is bounded and drained; external-tool failures do not publish
  partial artifacts.
- [ ] Test workers are isolated, reaped, and cannot escape the bound project root.

## Backend and platform review

- [ ] The backend consumes finalized IR and does not re-parse source or mutate the
  frozen type table.
- [ ] Target-independent runtime policy stays in `backend/common/`; lowering and
  platform instances stay under `backend/<target>/`.
- [ ] AAPCS64, AAPCS32, or RISC-V ILP32 argument and return rules match the ABI
  matrix in [tests/conformance/abi/README.md](../../../tests/conformance/abi/README.md).
- [ ] Far branches, stack/frame limits, static data, reset/BSS behavior, and device
  policies are covered where affected.
- [ ] Checked-build checks add UB detection without changing mandatory traps.

## Tests and documentation

- [ ] A focused regression reproduces the bug or pins the new behavior.
- [ ] Every acceptance item has a real artifact and an executable consumer; metadata alone is not evidence.
- [ ] Contract mappings are semantic, not inferred from matching IDs, ordering or set coverage.
- [ ] At least one negative mutation proves that missing, corrupted or mismatched evidence fails closed.
- [ ] Manifests and traceability tables are generated from, or individually bound to, real files.
- [ ] Evidence levels are reported explicitly; static shape checks are not presented as behavioral proof.
- [ ] Expectations come from the standard, design, or an independent oracle.
- [ ] The relevant unit, conformance, differential, ABI, platform, adversarial,
  or determinism coverage is updated.
- [ ] New CTest entries are registered and documented at the appropriate index.
- [ ] Current capabilities, commands, limits, and test counts are updated only in
  their authoritative documents.
- [ ] Relative links and standard/design section references resolve.

## Validation

Run the narrowest relevant checks first:

```sh
git diff --check
ctest --test-dir .tmp/build -R '<focused-entry>' --output-on-failure
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
```

The adversarial suite is mandatory for every implementation review. Then run
the full suite when the change crosses modules or affects observable
behavior:

```sh
cmake -S . -B .tmp/build -DCMAKE_C_COMPILER=clang
cmake --build .tmp/build
python3 tests/acceptance.py --build-dir .tmp/build --phase ctest \
  --exclude '^adversarial\.' --shard-count 4 --all-shards --mode single \
  --test-jobs 4 --resume
python3 tests/closeout.py --build-dir .tmp/build
```

Report exact commands and results. Distinguish passed, failed, skipped, and not
run. For performance-sensitive changes, include `acceptance_report.py --top N`
and compiler-cache statistics when available; keep them observational. Do not
commit or push unless the user explicitly requests it.
