"""Measures the distance engine and the full pipeline on several data sizes.

    python benchmarks/benchmark.py          # writes benchmarks/results.md

Numbers depend on the machine; results.md records where they were measured.
"""
from __future__ import annotations

import copy
import logging
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.distance_calculator import haversine, haversine_matrix  # noqa: E402
from src.pipeline import run  # noqa: E402
from src.utils import load_config  # noqa: E402


def best_of(fn, repeat=3) -> float:
    times = []
    for _ in range(repeat):
        t = time.perf_counter()
        fn()
        times.append(time.perf_counter() - t)
    return min(times)


def main() -> None:
    logging.getLogger("depotflow").setLevel(logging.ERROR)
    rng = np.random.default_rng(0)
    lines = ["# Benchmark results", "",
             f"Measured on: {platform.platform()}, Python {platform.python_version()}, "
             f"{os.cpu_count()} CPU cores, NumPy {np.__version__}.", "",
             "## Distance matrix (Haversine)", "",
             "| Customers x depots | Vectorised NumPy | Python loop | Speed-up |", "| --- | --- | --- | --- |"]
    for n, m in [(1_000, 100), (5_000, 100), (20_000, 200), (100_000, 500)]:
        la, lo = rng.uniform(36, 60, n), rng.uniform(-9, 28, n)
        lb, lob = rng.uniform(36, 60, m), rng.uniform(-9, 28, m)
        vec = best_of(lambda: haversine_matrix(la, lo, lb, lob))
        if n * m <= 500_000:
            loop = best_of(lambda: [[haversine(la[i], lo[i], lb[j], lob[j]) for j in range(m)] for i in range(n)], 1)
            lines.append(f"| {n:,} x {m} | {vec * 1000:.1f} ms | {loop:.2f} s | {loop / vec:,.0f}x |")
        else:
            lines.append(f"| {n:,} x {m} | {vec * 1000:.1f} ms | not run | |")
        print(lines[-1])

    lines += ["", "## Full pipeline (read Excel, clean, validate, distances, three strategies)", "",
              "| Requests | Depots | Run time |", "| --- | --- | --- |"]
    config = load_config()
    for n in (1_000, 5_000, 20_000):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, str(ROOT / "generate_sample_data.py"), "--requests", str(n),
                            "--out", tmp], check=True, capture_output=True)
            paths = {"requests": Path(tmp) / "pickup_requests.xlsx", "depots": Path(tmp) / "depot_master.xlsx",
                     "inventory": Path(tmp) / "container_inventory.xlsx"}
            t = time.perf_counter()
            run(copy.deepcopy(config), paths, strategies=["nearest", "cost", "balanced"])
            elapsed = time.perf_counter() - t
        lines.append(f"| {n:,} | 100 | {elapsed:.1f} s |")
        print(lines[-1])

    lines += ["", "The pipeline time is dominated by reading the Excel files and by the per-request allocation loop, "
              "which has to run in order because every allocation changes the remaining stock."]
    (ROOT / "benchmarks" / "results.md").write_text("\n".join(lines) + "\n")
    print("written benchmarks/results.md")


if __name__ == "__main__":
    main()
