"""Command-line interface.

  translit-dedup demo [--n 1000] [--seed 42] [--out out] [--compare] [--no-softtfidf]
      Generate synthetic registries, run the pipeline and print the evaluation.
      --compare also runs the baseline without the normalizer's rules.
      --no-softtfidf scores the full name with Levenshtein only (the Unit 4 matcher).

  translit-dedup run REGISTRY_A.csv REGISTRY_B.csv [--out out] [--truth truth.csv]
      Run the pipeline on two partner files (and evaluate if a truth file is given).

  translit-dedup review RUN_FOLDER [--port 8765] [--no-browser]
      Start the local review service for the gray-zone pairs of a run (FR-06).

  translit-dedup review-stats RUN_FOLDER [--truth truth.csv]
      Decisions so far, time per decision (NFR-02) and, with a truth file, how often
      the caseworker agreed with the ground truth. The review page never shows the
      ground truth, so it cannot influence the decisions being measured.

  translit-dedup bench [--sizes 2500 5000 10000 25000] [--seed 42] [--out out/bench] [--isolate]
      Accuracy, runtime, throughput and peak memory for several registry sizes.

  translit-dedup calibrate [--n 2000] [--seed 7] [--out out/calibrate]
      Precision, recall, F1 and review workload for a grid of thresholds.

  translit-dedup verify-log AUDIT_LOG.jsonl
      Check the hash chain of an audit log (exit code 1 if it was altered).

demo and run take --upper/--lower; every command reads translit-dedup.toml and the
TRANSLIT_DEDUP_* environment variables (see config.py). --config names another file.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, audit, bench, config, generator, pipeline
from .evaluator import FPR_GAP_LIMIT, RECALL_GAP_LIMIT, Metrics, evaluate_run, read_truth


def _print_run(result: pipeline.PipelineResult, title: str) -> None:
    ia, ib, b, r = result.ingest_a, result.ingest_b, result.blocking, result.routing
    print(f"\n=== {title} (run {result.run_id}) ===")
    print(f"Ingestion   A: {len(ia.accepted)} accepted, {len(ia.quarantined)} quarantined | "
          f"B: {len(ib.accepted)} accepted, {len(ib.quarantined)} quarantined | "
          f"{ia.sanitized_cells + ib.sanitized_cells} formula cells sanitized")
    print(f"Blocking    {len(b.pairs):,} candidate pairs instead of {b.possible_pairs:,} "
          f"({b.reduction_ratio:.2%} of comparisons avoided)")
    non_matches = len(b.pairs) - len(r.matches) - len(r.review)
    print(f"Routing     {len(r.matches)} auto-matches | {len(r.review)} for human review | "
          f"{non_matches} non-matches")
    print(f"Runtime     {result.seconds:.2f} s   Outputs in: {result.out_dir}")
    if (result.out_dir / "matches_pseudonymized.csv").exists():
        print("Privacy     matches_pseudonymized.csv written with keyed pseudonyms (NFR-05)")
    print(f"Matcher     full name scored with {result.full_name_method}")


def _print_metrics(m: Metrics) -> None:
    print(f"Evaluation  {m.true_pairs} true duplicate pairs")
    print(f"  blocking recall          {m.blocking_recall:.2%}")
    print(f"  auto-match precision     {m.precision:.2%}")
    print(f"  auto-match recall        {m.recall:.2%}")
    print(f"  auto-match F1            {m.f1:.3f}")
    print(f"  true pairs sent to review {m.true_pairs_in_review} of {m.review_pairs} review pairs")
    print(f"  recall if review is correct {m.recall_if_review_correct:.2%}")
    for variant, value in m.recall_by_variant.items():
        print(f"  auto-match recall [{variant}] {value:.2%}")
    print(f"  false positives          {m.false_positives} auto-matches that are not true pairs")
    print(f"  false-positive rate      {m.fpr_all:.6%} of all non-matching pairs, "
          f"{m.fpr_candidates:.4%} after blocking (Objective 2 limit 1.0%)")
    if m.recall_gap is not None:
        print(f"  recall parity            gap {m.recall_gap:.2%} between variant types "
              f"(limit {RECALL_GAP_LIMIT:.0%})")
    if m.fpr_gap is not None:
        groups = ", ".join(f"{g} {v:.4%}" for g, v in m.fpr_by_group.items())
        print(f"  FPR parity               {groups}; gap {m.fpr_gap:.4%} "
              f"(limit {FPR_GAP_LIMIT:.0%})")
    checks = m.objective2()
    print("  Objective 2              " + ", ".join(
        f"{name} {'met' if ok else 'NOT met'}" for name, ok in checks.items()))


def _thresholds(args: argparse.Namespace) -> config.Settings:
    return args.settings.with_overrides(upper=args.upper, lower=args.lower)


def _demo(args: argparse.Namespace) -> int:
    settings = _thresholds(args)
    data_dir = Path(args.out) / "data"
    path_a, path_b, path_truth = generator.write_dataset(data_dir, n=args.n, seed=args.seed)
    print(f"Synthetic data: {path_a.name}, {path_b.name}, {path_truth.name} in {data_dir}")
    print(f"Thresholds  auto-match >= {settings.upper}, review >= {settings.lower}")
    truth = read_truth(path_truth)
    modes = [("With transliteration normalizer", True, "normalized")]
    if args.compare:
        modes.insert(0, ("Baseline: no normalization rules", False, "baseline"))
    for title, apply_rules, sub in modes:
        result = pipeline.run(path_a, path_b, Path(args.out) / sub, apply_rules=apply_rules,
                              upper=settings.upper, lower=settings.lower,
                              use_softtfidf=not args.no_softtfidf,
                              pseudonym_key=settings.pseudonym_key)
        _print_run(result, title)
        _print_metrics(evaluate_run(result, truth))
    return 0


def _run(args: argparse.Namespace) -> int:
    settings = _thresholds(args)
    result = pipeline.run(args.registry_a, args.registry_b, args.out,
                          upper=settings.upper, lower=settings.lower,
                          pseudonym_key=settings.pseudonym_key)
    _print_run(result, "Linkage run")
    if args.truth:
        _print_metrics(evaluate_run(result, read_truth(args.truth)))
    return 0


def _review(args: argparse.Namespace) -> int:  # pragma: no cover - starts a real server
    from .api import serve

    serve(args.run_folder, args.settings.with_overrides(port=args.port),
          open_browser=not args.no_browser)
    return 0


def _review_stats(args: argparse.Namespace) -> int:
    from .store import ReviewStore

    db = Path(args.run_folder) / "review.db"
    if not db.is_file():
        raise ValueError(f"no review.db in {args.run_folder}: start the review service first")
    store = ReviewStore(db)
    try:
        s = store.stats(read_truth(args.truth) if args.truth else None)
    finally:
        store.close()
    print(f"Review decisions in {args.run_folder}")
    print(f"  decided                {s['decided']} of {s['total']} ({s['pending']} pending)")
    print(f"  confirmed as same person {s['confirmed_matches']}")
    if s["decided"]:
        print(f"  time per decision      mean {s['mean_seconds']:.2f} s, "
              f"median {s['median_seconds']:.2f} s (NFR-02 target: under 15 s)")
    if "reviewer_accuracy" in s and s["decided"]:
        print(f"  agreement with truth   {s['reviewer_accuracy']:.2%} "
              f"({s['false_merges']} false merges, {s['missed_duplicates']} missed duplicates)")
    return 0


def _bench(args: argparse.Namespace) -> int:
    how = ("each size in its own process" if args.isolate
           else "sizes run one after another in this process")
    sizes = ", ".join(str(n) for n in sorted(args.sizes))
    print(f"Benchmark: sizes {sizes} (records in registry A), seed {args.seed}; {how}")
    rows = bench.bench(tuple(args.sizes), args.seed, args.out, isolate=args.isolate)
    print(f"\n{'A+B records':>11} {'pairs':>10} {'avoided':>8} {'runtime':>8} {'rec/s':>7} "
          f"{'peak MB':>8} {'blk rec':>8} {'prec':>7} {'recall':>7} {'F1':>6} {'review':>7}")
    for r in rows:
        peak = f"{r['peak_memory_mb']:.0f}" if r["peak_memory_mb"] is not None else "n/a"
        print(f"{r['combined_records']:>11,} {r['candidate_pairs']:>10,} "
              f"{r['comparisons_avoided']:>8.2%} {r['seconds']:>7.2f}s "
              f"{r['records_per_second']:>7,} {peak:>8} {r['blocking_recall']:>8.2%} "
              f"{r['precision']:>7.2%} {r['recall']:>7.2%} {r['f1']:>6.3f} {r['review_pairs']:>7,}")
    print("\nObjective 2: false positives, false-positive rate (FPR) and parity gaps")
    print(f"{'A+B records':>11} {'false pos':>9} {'FPR all pairs':>14} {'FPR blocked':>12} "
          f"{'recall gap':>11} {'FPR gap':>9}")
    for r in rows:
        print(f"{r['combined_records']:>11,} {r['false_positives']:>9} {r['fpr_all']:>14.6%} "
              f"{r['fpr_candidates']:>12.4%} {r['recall_gap']:>11.2%} {r['fpr_gap']:>9.4%}")
    print(f"Limits: FPR 1.0%, recall gap {RECALL_GAP_LIMIT:.0%}, FPR gap {FPR_GAP_LIMIT:.0%}")
    print(f"\nSaved to {Path(args.out) / 'bench.csv'}")
    return 0


def _bench_one(args: argparse.Namespace) -> int:
    print(json.dumps(bench.measure(args.n, args.seed, args.out)))
    return 0


def _calibrate(args: argparse.Namespace) -> int:
    current = (args.settings.upper, args.settings.lower)
    print(f"Calibration on {args.n} records (seed {args.seed}); * marks the current thresholds")
    rows = bench.calibrate(args.n, args.seed, args.out)
    print(f"\n  {'upper':>6} {'lower':>6} {'precision':>10} {'recall':>8} {'F1':>6} "
          f"{'review':>7} {'true in review':>15}")
    for r in rows:
        mark = "*" if (r["upper"], r["lower"]) == current else " "
        print(f"{mark} {r['upper']:>6.2f} {r['lower']:>6.2f} {r['precision']:>10.2%} "
              f"{r['recall']:>8.2%} {r['f1']:>6.3f} {r['review_pairs']:>7} "
              f"{r['true_pairs_in_review']:>15}")
    best = max(rows, key=lambda r: (r["f1"], -r["review_pairs"]))
    print(f"\nHighest F1: upper {best['upper']:.2f}, lower {best['lower']:.2f} "
          f"(F1 {best['f1']:.3f}, {best['review_pairs']} pairs to review)")
    print(f"Saved to {Path(args.out) / 'calibration.csv'}")
    return 0


def _verify_log(args: argparse.Namespace) -> int:
    check = audit.verify(args.log)
    if check.ok:
        print(f"Audit log intact: {check.entries} entries, hash chain verified ({args.log})")
        return 0
    print(f"Audit log ALTERED at line {check.first_bad_line}: {check.reason} "
          f"({check.entries} entries verified before it)")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="translit-dedup",
                                     description="Transliteration-aware beneficiary deduplication")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", help="settings file (default: translit-dedup.toml, if present)")
    # bench-one is an internal helper of bench --isolate, so it is left out of the help.
    public = "demo,run,review,review-stats,bench,calibrate,verify-log"
    sub = parser.add_subparsers(dest="command", required=True, metavar="{" + public + "}")

    def thresholds(p: argparse.ArgumentParser) -> None:
        p.add_argument("--upper", type=float, help="auto-match threshold (default 0.92)")
        p.add_argument("--lower", type=float, help="human-review threshold (default 0.75)")

    demo = sub.add_parser("demo", help="generate synthetic registries and run the pipeline")
    demo.add_argument("--n", type=int, default=1000, help="records in registry A (default 1000)")
    demo.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    demo.add_argument("--out", default="out", help="output folder (default out)")
    demo.add_argument("--compare", action="store_true",
                      help="also run the baseline without normalization rules")
    demo.add_argument("--no-softtfidf", action="store_true",
                      help="score the full name with Levenshtein only (Unit 4 matcher)")
    thresholds(demo)
    demo.set_defaults(func=_demo)

    run = sub.add_parser("run", help="link two partner registries")
    run.add_argument("registry_a")
    run.add_argument("registry_b")
    run.add_argument("--out", default="out")
    run.add_argument("--truth", help="ground-truth CSV for evaluation (optional)")
    thresholds(run)
    run.set_defaults(func=_run)

    review = sub.add_parser("review", help="start the local review service for a run folder")
    review.add_argument("run_folder", help="the --out folder of a run (holds review_queue.csv)")
    review.add_argument("--port", type=int, help="port on 127.0.0.1 (default 8765)")
    review.add_argument("--no-browser", action="store_true", help="do not open a browser")
    review.set_defaults(func=_review)

    rstats = sub.add_parser("review-stats", help="decisions and time per decision of a review")
    rstats.add_argument("run_folder")
    rstats.add_argument("--truth", help="ground-truth CSV, to measure reviewer agreement")
    rstats.set_defaults(func=_review_stats)

    bench_p = sub.add_parser("bench", help="accuracy, runtime and memory for several sizes")
    bench_p.add_argument("--sizes", type=int, nargs="+", default=list(bench.DEFAULT_SIZES),
                         help="records in registry A (default 2500 5000 10000 25000)")
    bench_p.add_argument("--seed", type=int, default=42)
    bench_p.add_argument("--out", default="out/bench")
    bench_p.add_argument("--isolate", action="store_true",
                         help="one process per size: exact per-size memory, but Windows may "
                              "run these background processes more slowly")
    bench_p.set_defaults(func=_bench)

    one = sub.add_parser("bench-one")
    one.add_argument("--n", type=int, required=True)
    one.add_argument("--seed", type=int, default=42)
    one.add_argument("--out", required=True)
    one.set_defaults(func=_bench_one)

    cal = sub.add_parser("calibrate", help="compare thresholds on a separate synthetic dataset")
    cal.add_argument("--n", type=int, default=2000)
    cal.add_argument("--seed", type=int, default=7)
    cal.add_argument("--out", default="out/calibrate")
    cal.set_defaults(func=_calibrate)

    verify = sub.add_parser("verify-log", help="check the hash chain of an audit log")
    verify.add_argument("log")
    verify.set_defaults(func=_verify_log)

    args = parser.parse_args(argv)
    try:
        args.settings = config.load(args.config)
        return args.func(args)
    except FileNotFoundError as exc:
        # Unit 7 system testing: "[Errno 2] No such file or directory" is Python's wording,
        # not the user's, so missing files get a plain message with the folder searched.
        print(f"Error: file or folder not found: {exc.filename}. Check the name and path; "
              f"relative paths start from {Path.cwd()}", file=sys.stderr)
        return 1
    except PermissionError as exc:
        print(f"Error: cannot open {exc.filename}. If it is open in another program such as "
              f"Excel, close it and try again.", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
