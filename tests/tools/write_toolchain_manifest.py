#!/usr/bin/env python3
"""Write the configure-time test toolchain manifest."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--print-path", action="store_true")
    parser.add_argument("entries", nargs="*", metavar="NAME=PATH")
    args = parser.parse_args()

    tools: dict[str, str] = {}
    for entry in args.entries:
        if "=" not in entry:
            parser.error(f"invalid toolchain entry: {entry!r}")
        name, value = entry.split("=", 1)
        if not re.fullmatch(r"[A-Za-z0-9_.+-]+", name) or not value:
            parser.error(f"invalid toolchain entry: {entry!r}")
        if name in tools:
            parser.error(f"duplicate toolchain entry: {name}")
        tools[name] = value

    args.output.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"schema": 1, "tools": tools},
                         indent=2, sort_keys=True) + "\n"
    descriptor, temporary = tempfile.mkstemp(prefix=args.output.name + ".",
                                             dir=args.output.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(temporary, args.output)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise

    if args.print_path:
        directories = []
        seen = set()
        for value in tools.values():
            directory = str(Path(value).parent)
            if directory not in seen:
                seen.add(directory)
                directories.append(directory)
        print(os.pathsep.join(directories))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except OSError as error:
        print(f"toolchain manifest: {error}", file=sys.stderr)
        raise SystemExit(1)
