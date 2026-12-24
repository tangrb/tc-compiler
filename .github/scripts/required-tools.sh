#!/bin/sh
set -eu

missing=0
for tool in clang llvm-ar llvm-nm llvm-readelf llvm-dwarfdump ld.lld \
            qemu-system-aarch64 qemu-system-arm qemu-system-riscv32 \
            python3 cmake git; do
    if command -v "$tool" >/dev/null 2>&1; then
        echo "OK   $tool -> $(command -v "$tool")"
    else
        echo "MISS $tool" >&2
        missing=1
    fi
done

if command -v gdb >/dev/null 2>&1; then
    echo "OK   gdb -> $(command -v gdb)"
elif command -v gdb-multiarch >/dev/null 2>&1; then
    echo "OK   gdb -> $(command -v gdb-multiarch)"
else
    echo "MISS gdb" >&2
    missing=1
fi

if [ -f .github/scripts/build-artifact.py ]; then
    echo "OK   .github/scripts/build-artifact.py"
else
    echo "MISS .github/scripts/build-artifact.py" >&2
    missing=1
fi

for required_file in \
    tests/fixtures/inline_asm/external_symbol_root/asm_test_root.S \
    tests/fixtures/inline_asm/external_symbol_allowlist/asm_test_root.S \
    tests/fixtures/inline_asm/external_symbol_allowlist/my_tc_x.S \
    tests/fixtures/inline_asm/external_symbol_allowlist/foo.tc_bar.S; do
    if git ls-files --error-unmatch "$required_file" >/dev/null 2>&1; then
        echo "OK   tracked $required_file"
    else
        echo "MISS tracked $required_file" >&2
        missing=1
    fi
done

exit "$missing"
