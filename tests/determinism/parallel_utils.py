"""Small ordered parallel helper for subprocess-heavy determinism checks."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor


def run_ordered(items, worker, jobs: int = 1):
    if jobs < 1:
        raise ValueError("jobs must be positive")
    if jobs == 1 or len(items) < 2:
        return [worker(item) for item in items]
    with ThreadPoolExecutor(max_workers=min(jobs, len(items))) as pool:
        return list(pool.map(worker, items))
