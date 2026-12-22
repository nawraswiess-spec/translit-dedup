"""Evaluation harness for Unit 6: performance benchmark and threshold calibration.

bench
    For each registry size, generate synthetic data and run the whole pipeline.
    Reports accuracy (blocking recall, precision, recall, F1), runtime, throughput and
    peak memory, and writes them to bench.csv. The default sizes give combined
    registries of 5,000 to 50,000 records, the range named in NFR-04.

    The sizes run one after another in this process, smallest first. A first version
    ran each size in a child process, but Windows slows down background processes to
    save power: the same 20,000 records took 28.6 s in a child process and 9.8 s in
    the foreground on the i7-1165G7 test laptop. In one process, peak memory is the
    high-water mark so far; because memory grows with size and the sizes run in
    ascending order, it is the peak of the size just measured. --isolate still runs
    every size in a fresh process when an exact per-size memory reading matters more
    than the timing.

calibrate
    Scores one synthetic dataset once, then routes the same scores with a grid of
    thresholds and reports precision, recall, F1 and the human-review workload for
    each pair of thresholds (calibration.csv). It uses seed 7 by default, so the
    thresholds are not tuned on the seed-42 data used for the evaluation.
"""

from __future__ import annotations

import csv
import gc
import json
import subprocess
import sys
from pathlib import Path

from . import adjudicator, generator, pipeline
from .evaluator import evaluate, read_truth

DEFAULT_SIZES = (2500, 5000, 10000, 25000)
UPPER_GRID = (0.86, 0.88, 0.90, 0.92, 0.94, 0.96)
LOWER_GRID = (0.65, 0.70, 0.75, 0.80)


def peak_memory_mb() -> float | None:
    """Peak memory (resident set) of this process so far, in MB; None if unknown."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]

            counters = Counters()
            counters.cb = ctypes.sizeof(Counters)
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters),
                                                   wintypes.DWORD]
            if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(),
                                              ctypes.byref(counters), counters.cb):
                return None
            return round(counters.PeakWorkingSetSize / 2**20, 1)
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux reports kilobytes, macOS bytes.
        return round(peak / (2**20 if sys.platform == "darwin" else 2**10), 1)
    except Exception:  # an unknown platform: report n/a instead of failing the benchmark
        return None


def measure(n: int, seed: int, out_dir: str | Path) -> dict:
    """Generate one dataset of size n, link it, and return the measurements."""
    out = Path(out_dir)
    path_a, path_b, path_truth = generator.write_dataset(out / "data", n=n, seed=seed)
    result = pipeline.run(path_a, path_b, out / "run")
    accepted_a = {r["record_id"] for r in result.ingest_a.accepted}
    accepted_b = {r["record_id"] for r in result.ingest_b.accepted}
    m = evaluate(read_truth(path_truth), result.blocking.pairs, result.routing,
                 accepted_a, accepted_b)
    records = sum(len(x.accepted) + len(x.quarantined)
                  for x in (result.ingest_a, result.ingest_b))
    return {
        "records_a": n,
        "combined_records": records,
        "candidate_pairs": len(result.blocking.pairs),
        "comparisons_avoided": round(result.blocking.reduction_ratio, 4),
        "seconds": round(result.seconds, 2),
        "records_per_second": round(records / result.seconds) if result.seconds else None,
        "peak_memory_mb": peak_memory_mb(),
        "blocking_recall": m.blocking_recall,
        "precision": m.precision,
        "recall": m.recall,
        "f1": m.f1,
        "review_pairs": m.review_pairs,
    }


def bench(sizes: tuple[int, ...] = DEFAULT_SIZES, seed: int = 42,
          out_dir: str | Path = "out/bench", isolate: bool = False) -> list[dict]:
    """Measure every size, smallest first; isolate=True uses one process per size."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for n in sorted(sizes):
        if isolate:
            proc = subprocess.run(
                [sys.executable, "-m", "translit_dedup", "bench-one", "--n", str(n),
                 "--seed", str(seed), "--out", str(out / f"n{n}")],
                capture_output=True, text=True)
            if proc.returncode != 0:
                detail = (proc.stderr.strip().splitlines() or ["no error output"])[-1]
                raise ValueError(f"benchmark for {n} records failed: {detail}")
            rows.append(json.loads(proc.stdout.strip().splitlines()[-1]))
        else:
            rows.append(measure(n, seed, out / f"n{n}"))
            gc.collect()   # free the previous size before the next one starts
    _write_csv(rows, out / "bench.csv")
    return rows


def calibrate(n: int = 2000, seed: int = 7, out_dir: str | Path = "out/calibrate",
              uppers: tuple[float, ...] = UPPER_GRID,
              lowers: tuple[float, ...] = LOWER_GRID) -> list[dict]:
    """Route one set of scores with every threshold pair in the grid."""
    out = Path(out_dir)
    path_a, path_b, path_truth = generator.write_dataset(out / "data", n=n, seed=seed)
    # Score once with the lowest review threshold, so no grid point loses pairs to pruning.
    result = pipeline.run(path_a, path_b, out / "run", lower=min(lowers))
    truth = read_truth(path_truth)
    accepted_a = {r["record_id"] for r in result.ingest_a.accepted}
    accepted_b = {r["record_id"] for r in result.ingest_b.accepted}
    rows = []
    for upper in uppers:
        for lower in lowers:
            if lower > upper:
                continue
            routing = adjudicator.route(result.scored, upper, lower)
            m = evaluate(truth, result.blocking.pairs, routing, accepted_a, accepted_b)
            rows.append({"upper": upper, "lower": lower, "precision": m.precision,
                         "recall": m.recall, "f1": m.f1, "review_pairs": m.review_pairs,
                         "true_pairs_in_review": m.true_pairs_in_review,
                         "recall_if_review_correct": m.recall_if_review_correct})
    _write_csv(rows, out / "calibration.csv")
    return rows


def _write_csv(rows: list[dict], path: Path) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
