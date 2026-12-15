"""Command-line interface.

  translit-dedup demo [--n 1000] [--seed 42] [--out out] [--compare] [--no-softtfidf]
      Generate synthetic registries, run the pipeline and print the evaluation.
      --compare also runs the baseline without the normalizer's rules.
      --no-softtfidf scores the full name with Levenshtein only (the Unit 4 matcher).

  translit-dedup run REGISTRY_A.csv REGISTRY_B.csv [--out out] [--truth truth.csv]
      Run the pipeline on two partner files (and evaluate if a truth file is given).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, generator, pipeline
from .evaluator import Metrics, evaluate, read_truth


def _accepted_ids(result: pipeline.PipelineResult) -> tuple[set[str], set[str]]:
    return ({r["record_id"] for r in result.ingest_a.accepted},
            {r["record_id"] for r in result.ingest_b.accepted})


def _print_run(result: pipeline.PipelineResult, title: str) -> None:
    ia, ib, b, r = result.ingest_a, result.ingest_b, result.blocking, result.routing
    print(f"\n=== {title} (run {result.run_id}) ===")
    print(f"Ingestion   A: {len(ia.accepted)} accepted, {len(ia.quarantined)} quarantined | "
          f"B: {len(ib.accepted)} accepted, {len(ib.quarantined)} quarantined | "
          f"{ia.sanitized_cells + ib.sanitized_cells} formula cells sanitized")
    print(f"Blocking    {len(b.pairs):,} candidate pairs instead of {b.possible_pairs:,} "
          f"({b.reduction_ratio:.2%} of comparisons avoided)")
    print(f"Routing     {len(r.matches)} auto-matches | {len(r.review)} for human review | "
          f"{len(r.non_matches)} non-matches")
    print(f"Runtime     {result.seconds:.2f} s   Outputs in: {result.out_dir}")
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


def _demo(args: argparse.Namespace) -> int:
    data_dir = Path(args.out) / "data"
    path_a, path_b, path_truth = generator.write_dataset(data_dir, n=args.n, seed=args.seed)
    print(f"Synthetic data: {path_a.name}, {path_b.name}, {path_truth.name} in {data_dir}")
    truth = read_truth(path_truth)
    modes = [("With transliteration normalizer", True, "normalized")]
    if args.compare:
        modes.insert(0, ("Baseline: no normalization rules", False, "baseline"))
    for title, apply_rules, sub in modes:
        result = pipeline.run(path_a, path_b, Path(args.out) / sub, apply_rules=apply_rules,
                              use_softtfidf=not args.no_softtfidf)
        _print_run(result, title)
        _print_metrics(evaluate(truth, result.blocking.pairs, result.routing,
                                *_accepted_ids(result)))
    return 0


def _run(args: argparse.Namespace) -> int:
    result = pipeline.run(args.registry_a, args.registry_b, args.out)
    _print_run(result, "Linkage run")
    if args.truth:
        _print_metrics(evaluate(read_truth(args.truth), result.blocking.pairs, result.routing,
                                *_accepted_ids(result)))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="translit-dedup",
                                     description="Transliteration-aware beneficiary deduplication")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="generate synthetic registries and run the pipeline")
    demo.add_argument("--n", type=int, default=1000, help="records in registry A (default 1000)")
    demo.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    demo.add_argument("--out", default="out", help="output folder (default out)")
    demo.add_argument("--compare", action="store_true",
                      help="also run the baseline without normalization rules")
    demo.add_argument("--no-softtfidf", action="store_true",
                      help="score the full name with Levenshtein only (Unit 4 matcher)")
    demo.set_defaults(func=_demo)

    run = sub.add_parser("run", help="link two partner registries")
    run.add_argument("registry_a")
    run.add_argument("registry_b")
    run.add_argument("--out", default="out")
    run.add_argument("--truth", help="ground-truth CSV for evaluation (optional)")
    run.set_defaults(func=_run)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
