# Adversarial tests

This directory contains independent, fail-closed checks that complement the
conformance and differential suites.  Expectations are derived from the 0.0.46
standard or from the published ABI/workflow contracts, never from compiler
output.

| Entry point | Focus | Default CTest label |
| --- | --- | --- |
| `semantics_oracle.py` | Independent integer/float arithmetic and formatting models | `unit`, `fast` |
| `diagnostic_adversary.py` | First-diagnostic priority and exact positions | `conformance`, `fast` |
| `pointer_state_adversary.py` | Null/live/one-past/dangling permission matrix | `conformance`, `fast` |
| `filesystem_adversary.py` | Output aliases, hardlinks, symlinks, FIFOs and stdio mixing | `toolchain`, `fast` |
| `release_workflow_adversary.py` | Release gate structure, shell syntax and negative mutations | `toolchain`, `fast` |
| `mutation_test.py` | Source mutation kills for diagnostics, semantics and ABI | `toolchain`, `slow` |

Registered CTests are `adversarial.semantics_oracle`, `adversarial.diagnostics`,
`adversarial.pointer_state`, `adversarial.filesystem`, `adversarial.release_workflow`
and `adversarial.mutation`. The first five are fast; the mutation test is slow and
currently requires all five registered source mutants to be killed.

```sh
ctest --test-dir .tmp/build -R '^adversarial\.' --output-on-failure
```

Rules:

- A skipped, timed out or crashed adversarial case is a failure.
- VM/AOT agreement is not an independent oracle; these tests use Python models,
  explicit standard-derived tables or negative workflow mutations.
- Temporary files and mutation builds stay under the repository `.tmp/`.
- Timing and memory are observations only unless a test explicitly checks a
  documented implementation limit.
