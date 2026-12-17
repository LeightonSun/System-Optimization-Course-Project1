"""Run the unified BOLT experiment or inspect a completed run."""

import argparse
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path

from scripts.analysis.selection import classify, timing_summary, training_table
from scripts.benchmark.alternatives import alternatives
from scripts.benchmark.counters import counters
from scripts.benchmark.measure import SEED, measure, metadata
from scripts.common import read, require, save, write
from scripts.verification.bolt import OPTIONS, preflight
from scripts.verification.eh import eh_test
from scripts.verification.matrix import matrix, threaded
from scripts.verification.mpfr import validate
from scripts.verification.policy import policy
from scripts.workloads.catalog import (
    DOCUMENTS,
    HITS,
    THREAD_TESTS,
    TIMED,
    inputs_for,
    keys,
    select,
    task,
)
from scripts.workloads.runner import DocumentSuite, Suite


def parse():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export", type=Path, default=Path(os.environ.get("BOLT_REPORTS", "results")))
    actions = p.add_subparsers(dest="action", required=True)
    for name, desc in [
        ("run", "Full correctness matrix and paired benchmarks"),
        ("quick", "Short end-to-end smoke test"),
        ("verify", "Full correctness matrix without timing"),
        ("documents", "Check a different set of held-out documents"),
    ]:
        sub = actions.add_parser(name, help=desc)
        sub.add_argument("--jobs", type=int, default=4)
        sub.add_argument(
            "--fresh", action="store_false", dest="frozen", help="Regenerate training profiles"
        )
        sub.set_defaults(
            pairs=0,
            repeats=0,
            cpu=None,
            all_hits=False,
            compare=False,
            overhead=False,
            strict=False,
        )
        if name != "verify":
            sub.add_argument("--cpu", type=int)
            sub.add_argument("--pairs", type=int, default=4 if name == "quick" else 192)
            sub.add_argument(
                "--repeats", type=int, default=1 if name == "quick" else 3, help="Cachegrind trials"
            )
            sub.add_argument(
                "--strict", action="store_true", help="Exit 2 if the timing gate is not passed"
            )
        if name == "run":
            sub.add_argument("--all-hits", action="store_true", help="Time all changed binaries")
            sub.add_argument(
                "--compare", action="store_true", help="Also time two upstream policies"
            )
            sub.add_argument("--overhead", action="store_true", help="Also time the optimizer")
    for name, desc in [
        ("audit", "Recompute statistics and validate exported evidence"),
        ("plot", "Validate and regenerate figures and report"),
    ]:
        sub = actions.add_parser(name, help=desc)
        sub.add_argument("run_id", nargs="?", help="Run directory name (latest by default)")
    return p.parse_args()


def experiment(root, opt):
    preflight()
    complete = opt.action in ("run", "verify")
    docs = opt.action == "documents"
    suite = DocumentSuite() if docs else Suite()
    cases = keys() if complete else select(DOCUMENTS if docs else TIMED)
    timed = (
        [k for k in (cases if docs or opt.all_hits else select(TIMED)) if k in HITS]
        if opt.pairs
        else []
    )
    save(
        root / "run.json",
        dict(
            metadata(),
            mode=opt.action,
            frozen=opt.frozen,
            options=OPTIONS,
            cases=cases,
            timed=timed,
            pairs=opt.pairs,
            repeats=opt.repeats,
            seed=SEED,
            all_hits=opt.all_hits,
            jobs=opt.jobs,
            compare=opt.compare,
            overhead=opt.overhead,
        ),
    )
    write(
        root / "tasks.csv",
        [
            dict(
                case=k,
                app=task(k).app,
                title=task(k).title,
                inputs=" ".join(inputs_for(task(k).key)),
                timed=int(k in timed),
            )
            for k in cases
        ],
    )
    print(f"Verifying {len(cases)} cases with {opt.jobs} workers.")
    matrix(root, cases, opt.jobs, opt.frozen, suite=suite)
    training_table(root)
    if complete:
        threaded(root, select(THREAD_TESTS), suite)
        policy(root)
        eh_test(root)
        validate(root / "mpfr", opt)
    summary = {}
    for name in ["matrix", "correctness", "compatibility", "leaves"]:
        summary[name] = len(read(root / (name + ".csv")))
    summary["changed"] = sum(int(row["sites"]) > 0 for row in read(root / "matrix.csv"))
    decisions = []
    if timed:
        for i, (batch, split) in enumerate([("primary", "holdout"), ("cross", "extra")]):
            pairs = [(k, split) for k in timed]
            commands = {(k, s): suite.pair(root / k, s) for k, s in pairs}
            rows = measure(
                root, root / batch, pairs, opt.pairs, opt.cpu, SEED + 100 * i, invocations=commands
            )
            summary[batch] = classify(rows, timed)
            decisions.append(summary[batch])
            if docs:
                break
        if opt.compare:
            alternatives(root, opt.pairs, opt.cpu, SEED, suite=suite, selected=timed)
        if opt.overhead:
            measure(
                root,
                root / "overhead",
                [(k, "holdout") for k in timed],
                opt.pairs,
                opt.cpu,
                SEED + 21,
                overhead=True,
            )
        counters(root, root / "counters", opt.jobs, opt.repeats, cases=timed, check=suite.evaluate)
    summary.update(timing_summary(decisions))
    save(root / "summary.json", summary)
    return summary


def export(root, dest):
    dest.mkdir(parents=True, exist_ok=True)
    # Unlike a private workspace, the exported report follows the normal
    # directory umask so that a WSL user can inspect Docker Desktop output.
    name = time.strftime("run-%Y%m%d-%H%M%S-", time.gmtime()) + secrets.token_hex(5)
    folder = dest / name
    folder.mkdir()
    for name in ("", "primary", "cross", "old04", "old08", "overhead", "counters", "mpfr"):
        src = root / name
        for f in src.glob("*"):
            if f.is_file() and f.suffix in (".csv", ".json", ".md") and f != root / "summary.json":
                (folder / name).mkdir(exist_ok=True)
                shutil.copyfile(f, folder / name / f.name)
    shutil.copyfile(root / "summary.json", folder / "summary.json")
    return folder


def print_summary(summary):
    # Only report these checks after the exported evidence has passed audit.
    print("Correctness: PASS")
    print("Compatibility: PASS")
    if summary["matrix"] > summary["changed"]:
        print("Non-triggering workloads: PASS")
    counts = summary["performance_counts"]
    if counts is not None:
        print("\nPerformance summary (case/input combinations):")
        print(f"  Significant speedup:    {counts['speedup']:3d}")
        print(f"  Within tolerance:       {counts['within_tolerance']:3d}")
        print(f"  Inconclusive:           {counts['inconclusive']:3d}")
        print(f"  Significant regression: {counts['regression']:3d}")
        for batch, split in (("primary", "holdout"), ("cross", "extra")):
            decision = summary.get(batch)
            if not decision:
                continue
            for case in decision["slower"]:
                print(f"  Regression: {case} ({split})")
            for case in decision["inconclusive"]:
                if case in decision["not_within_1pct"]:
                    print(f"  1% margin unresolved: {case} ({split})")
        if not summary["primary"]["faster"]:
            print("  No significant speedup on the primary input.")
    print("Timing gate:", summary["timing_gate"] or "not evaluated")


def main():
    opt = parse()
    if opt.action in ("plot", "audit"):
        folders = sorted(
            (
                d
                for d in opt.export.glob("run-*")
                if d.is_dir()
                and not d.is_symlink()
                and re.fullmatch(r"run-[\w-]+", d.name)
                and (d / "summary.json").is_file()
                and (not opt.run_id or d.name == opt.run_id)
            ),
            key=lambda d: (d / "summary.json").stat().st_mtime_ns,
        )
        require(folders, "No matching results. Run the experiment first.")
        folder = folders[-1]
    else:
        require(1 <= opt.jobs <= 32, "Use 1 to 32 workers")
        if opt.action != "verify":
            require(
                2 <= opt.pairs <= 10000 and not opt.pairs % 2 and opt.repeats > 0,
                "Use even pairs (2..10000) and positive repeats",
            )
        with tempfile.TemporaryDirectory(prefix="bolt-") as work:
            root = Path(work)
            experiment(root, opt)
            folder = export(root, opt.export)
    print("Evidence:", folder)
    from scripts.analysis.audit import audit

    summary = audit(folder)
    if opt.action != "audit":
        from scripts.analysis.report import render

        render(folder, summary)
        if opt.action == "plot":
            save(folder / "summary.json", summary)
    print_summary(summary)
    if getattr(opt, "strict", False) and summary["timing_gate"] != "PASS":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
