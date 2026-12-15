# Runtime size fixtures

Fixed source and sidecar corpus for the 0.0.48 runtime-size baseline. The
manifest maps each `TC-SIZE-S11-*` case id to a directory under this folder;
expectations are defined by the development plan and are not generated from
compiler output.

## Quick start

```sh
# Validate manifest, sidecars and traceability
ctest --test-dir .tmp/build -R '^toolchain\.runtime_size_fixtures$' \
  --output-on-failure

# Collect the four-profile final size/dependency report
ctest --test-dir .tmp/build -R '^toolchain\.size_baseline$' \
  --output-on-failure
```

## Layout and manifest

`manifest.json` uses schema 1 and fixes the identifiers
`TC-SIZE-S11-0001` through `TC-SIZE-S11-0015`. Each case directory contains:

| File | Meaning |
| --- | --- |
| `root.tc` | Root TC source |
| `lib.tc` | Optional imported library source |
| `stdin.bin` | Byte-exact stdin |
| `stdout.bin` | Byte-exact expected stdout |
| `trap` | Empty for no trap, otherwise one `TC_RE_*` code |
| `exit` | Expected VM exit status |

The `checked` case alone runs with `--checked`; all other cases use the ordinary
VM profile. Generated artifacts and measurement reports belong under `.tmp/`,
not in this directory.

## Validation and reports

- `toolchain.runtime_size_fixtures` validates case order, directories, required
  sidecars, symlink policy and development-plan traceability.
- `toolchain.size_baseline` executes all 15 cases on all four profiles and writes
  a schema 1 JSON report containing source/artifact hashes, asm/obj/elf/flat
  sizes, repeated-ELF identity, independent ELF section/program-header/BSS data
  and archive dependency closure. It supports ordered `--jobs` parallelism and
  caches runtime archive symbol graphs per profile.
- `TC_TEST_METRICS=1` adds observational elapsed-time and subprocess counters;
  it does not change the report schema or introduce a timing threshold.

The current CTest writes the final four-profile size/dependency report and compares it
with the frozen M1 B1 baseline. B0 remains the historical M0 baseline; the final report
is the delivered S11/M5 gate.

## References

- [0.0.48 development test plan](../../../docs/plans/TC开发计划-0.0.48.md)
- [Runtime modularization design](../../../docs/designs/TC运行时模块化设计-0.0.48.md)
- [M0 baseline record](../../../docs/gates/TC-M0基线记录-0.0.48.md)
- [M1 link-layout record](../../../docs/gates/TC-M1链接布局记录-0.0.48.md)
- [Testing guide](../../README.md)
