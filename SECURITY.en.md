# Security Policy

The repository contains the TC language compiler, reference VM, AOT toolchain, project model, debugger toolchain, and test infrastructure. Current language, diagnostic, and ABI contracts are defined by `docs/standards/TC语言及编译器标准-0.0.50.md`; the delivered baseline remains `docs/standards/TC语言及编译器标准-0.0.46.md`. Security issues include specification/design ambiguities, compiler/runtime/debugger implementation vulnerabilities, path and file-handling issues, and repository/toolchain configuration problems.

## Reporting

**Do not open a public Issue for exploitable details.**

Report privately by email to:

**yanhuang8923@qq.com**

Please include:

- affected document and section;
- issue type (spec ambiguity, safety issue, toolchain configuration);
- for 32/64 issues, the word size and an example;
- expected rule vs current text;
- possible security impact (undefined behavior, out-of-bounds access, privilege bypass, debug-session disclosure, etc.).

## What to expect

1. Acknowledgement within **7 days** of a clear report.
2. Assessment as a specification, design, or repository issue.
3. A revision or mitigation plan; coordinated disclosure when practical.
4. Credit in `CHANGELOG` if desired (opt-out available).

## Scope

**In scope**:

- ambiguities in the specification/design that could lead to undefined behavior, memory unsafety, or safety-model bypass in an implementation;
- gaps in the safety model (`unsafe`, `@fast`, pointer state, write protection);
- implementation or configuration issues in the compiler, VM, AOT runtime, debugger, test runner, or build/CI setup;
- release-workflow, tag/commit binding, signed-evidence, action-pinning or permission-configuration issues.

**Out of scope**:

- feature requests and language-design preferences;
- documented fail-fast/diagnostic behavior;
- issues requiring an already-compromised host.

## Public channels

Public Issues, PRs, and Discussions must not include exploit details before a fix.
