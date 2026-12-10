# ABI conformance and C interop

This directory checks the published calling conventions independently of the
reference VM. The VM executes calls without an ABI, and a TC-to-TC call uses the
same argument planner on caller and callee, so neither is an independent ABI
oracle. The C-caller and TC-caller suites are.

## Quick start

```sh
python3 tests/conformance/abi/s8_interop_cases.py --check
python3 tests/conformance/abi/s9_arm32_interop.py --check
python3 tests/conformance/abi/s10_riscv32_interop.py --check
python3 tests/conformance/abi/s10_reverse_interop.py --check
python3 tests/conformance/abi/s10_abi_fuzz.py --check --seeds 32
python3 tests/conformance/abi/reverse_interop_cases.py --check
```

CTest runs the same suites through the shared build-tree toolchain environment;
see [tests/README.md](../../README.md).

## Reference and scope

- AArch64 follows AAPCS64 (LP64).
- ARM32 follows the base AAPCS32 PCS.
- RISC-V 32 follows the base integer calling convention of the RISC-V ELF psABI v1.0
  (ILP32, soft-float argument passing).
- The ARM reference is the [2024Q3 release](https://github.com/ARM-software/abi-aa/releases/tag/2024Q3),
  including the 2021Q1 Rule C.4 clarification for over-aligned HFAs.

TC uses compact structure layout and has no over-aligned types, bit-fields,
vector types or variadic functions. `@align` is a pointer-parameter precondition,
not a type-alignment attribute. C ABI forms requiring those source constructs are
outside the TC mapping and are not claimed as interoperable.

`TcABIDesc` fields are validated profile metadata. Each backend rejects a
profile whose descriptor does not match its fixed classifier limits:

| Profile | Composite threshold | HFA | Stack alignment |
| --- | ---: | --- | ---: |
| AArch64 | 16 bytes | Up to 4 registers | 16 bytes |
| ARM32 | 4 bytes | No HFA register class | 8 bytes |
| RISC-V 32 | 8 bytes | No HFA register class | 16 bytes |

## Suites

| Suite | Direction | Cases | Purpose |
| --- | --- | ---: | --- |
| `s8_interop_cases.py` | C caller → TC callee (AAPCS64) | 33 | Callee-side oracle: composites, HFA, stack spill, indirect returns and narrow values |
| `s9_arm32_interop.py` | C caller → TC callee (AAPCS32) | 14 | Base AAPCS32 callee oracle, including Rule C.5 splits and by-value composites |
| `s10_riscv32_interop.py` | C caller → TC callee (RISC-V ILP32) | 32 | Callee oracle: one-register 2×XLEN split, packed/nested composites, 64-bit pairs, sret+arguments, 20-argument stack cases and a C callback |
| `s10_reverse_interop.py` | TC caller → C callee (RISC-V ILP32) | 14 | Caller-side oracle on target-neutral reverse cases, including sret+arguments and a TC function pointer called by C |
| `s10_abi_fuzz.py` | Generated C/TC signatures on all three AOT targets | 48 script default; 192 CTest | Two directions, random scalars/composites/padding, expected checksum from a Python model |
| `reverse_interop_cases.py` | TC caller → C callee (AAPCS64, AAPCS32 and RISC-V ILP32) | 19 | Caller-side oracle; redirects the TC caller's call to a C callee |

The reverse suite is test infrastructure only. TC has no extern/FFI declaration:
the suite compiles the TC caller to assembly, makes `tc_function_1` global,
redirects its call target to a C `c_callee`, and lets a C `tc_main` invoke it.

`s10_abi_fuzz.py` generates matched TC/C signatures from a Python model. CTest
uses 32 seeds × 3 AOT targets × two directions. All-float AArch64 HFA candidates
are padding-free because a packed C padding member would change HFA membership.

## Rule matrix

| Area | AArch64 evidence | ARM32 evidence | RISC-V evidence | Notes |
| --- | --- | --- | --- | --- |
| Integer/pointer register arguments | `s8_interop` 2/9-argument, pointer-spill and mixed cases; `reverse` 1/2/3 | `s9_interop` 5-argument; `reverse` 11/12 | `s10_interop` 4/5/8/20-argument; C callback; `s10_reverse` 1/2/3 and TC function pointer called by C | AArch64 x0–x7; ARM32 r0–r3; RISC-V a0–a7 |
| Narrow signed/unsigned values | `s8_interop` extension and narrow returns | `s9_interop` extension; `reverse` 9/18 | `s10_interop` extension; `reverse` 9/18 | Signed values sign-extend; unsigned values zero-extend to a full word |
| `int64`/`float64` pairs | `s8_interop` int64; `reverse` 3 | `s9_interop`/`reverse` 12 | `s10_interop` 7/8-register split and stack pairs; `reverse` 3/12 | ARM32 even-aligned core pairs; RISC-V a0–a7 pairs and one-register split |
| Scalar `float32` | `s8_interop`; `reverse` 4 | `s9_interop`; `reverse` 15 | `s10_interop`; `reverse` 15 | AArch64 s0; ARM32/RISC-V one core word under soft-float |
| HFA/HVA | `s8_interop` HFA2/HFA3/HFA4 and stack spill; `reverse` 5/8 | `s9_interop`/`reverse` 17 (by-value words, indirect return) | `s10_interop` two-double and five-float composites (by reference) | HFA only for 1–4 uniquely addressable float members on AArch64 |
| Composites ≤ threshold | `s8_interop` Pair/Small/M; `reverse` 7 | `s9_interop` Pair/Small; `reverse` 13/16 | `s10_interop` Pair/Small/S5; `reverse` 13/16 | AArch64 x registers; ARM32/RISC-V packed memory words |
| Composites > threshold | `s8_interop` Big/R; `reverse` 6/10 | `s9_interop` Big; `reverse` 14/19 | `s10_interop` Big; `s10_reverse` 14/19 | AArch64 caller copy + pointer; ARM32 by-value words; RISC-V by-reference copy |
| Indirect returns | `s8_interop` 17/72-byte; `reverse` 10 | `s9_interop` Big; `reverse` 19 | `s10_interop` Big and sret with six/seven preceding arguments; `s10_reverse` 19 | x8 on AArch64; hidden r0/a0 on ARM32/RISC-V |
| Stack alignment | HFA2 spill after v0–v7 and x-register exhaustion | Partial Rule C.5 split; stack words | 8-byte/64-bit and packed-composite stack slots; split aggregate; 20 ints + Pair + int64 | AArch64 sp 16-byte; ARM32 sp 8-byte; RISC-V sp 16-byte |
| Callee-saved registers | Frame gets/sets in `s8_interop` and `reverse` | Frame gets/sets in `s9_interop`/`reverse` | Frame gets/sets in `s10_interop`/`s10_reverse` | C caller/callee exposes leaks |

## Explicit gaps

These are ABI scope limits, not missing tests:

- over-aligned HFA/composite: TC cannot express type over-alignment;
- bit-field composites: TC has no bit-field type;
- variadic calls: TC has no variadic function type;
- vector/HVA register classes: TC has no vector type;
- padded AArch64 HFA: a packed C struct needs a non-float member for explicit
  padding and is then no longer an HFA.

## References

- [Conformance guide](../README.md)
- [Testing guide](../../README.md)
- [ARM ABI 2024Q3](https://github.com/ARM-software/abi-aa/releases/tag/2024Q3)
- [RISC-V ELF psABI v1.0](https://github.com/riscv-non-isa/riscv-elf-psabi-doc/releases/tag/v1.0)
