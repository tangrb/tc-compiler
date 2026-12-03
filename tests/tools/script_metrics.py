"""Optional observational metrics for subprocess-heavy test scripts."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time


class ScriptMetrics:
    def __init__(self, name: str):
        self.name = name
        self.enabled = os.environ.get("TC_TEST_METRICS") == "1"
        self.started = time.monotonic()
        self.subprocesses = 0
        self._lock = threading.Lock()

    def run(self, command, **kwargs):
        with self._lock:
            self.subprocesses += 1
        return subprocess.run(command, **kwargs)

    def finish(self) -> None:
        if not self.enabled:
            return
        elapsed = time.monotonic() - self.started
        print(f"TEST-METRICS {self.name} seconds={elapsed:.3f} "
              f"subprocesses={self.subprocesses}", file=sys.stderr)
