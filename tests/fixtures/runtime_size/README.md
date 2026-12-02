# Runtime size fixtures

`manifest.json` maps the `TC-SIZE-S11-*` case ids used by the 0.0.48 development
plan to fixed source and sidecar files. Each case directory contains `root.tc`,
an optional `lib.tc`, and byte-exact `stdin.bin`, `stdout.bin`, `trap`, and
`exit` sidecars. The `checked` case runs with `tc-vm --checked`; all other cases
use ordinary `tc-vm`.

These fixtures are version-controlled test sources. Generated artifacts and
measurement reports belong under `.tmp/`, not in this directory.
