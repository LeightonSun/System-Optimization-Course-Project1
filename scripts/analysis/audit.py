#!/usr/bin/env python3
"""Reconstruct verification totals, block order, effects and confidence intervals."""

from __future__ import annotations

import csv
import json
import random
import statistics as stats
from collections import defaultdict

from scripts.analysis.selection import classify, timing_summary
from scripts.benchmark.measure import RESAMPLES, SEED, summarize
from scripts.common import require
from scripts.revision import check_report
from scripts.verification.bolt import OPTIONS, REV
from scripts.workloads.catalog import (
    DOCUMENTS,
    HITS,
    TASKS,
    TIMED,
    inputs_for,
    keys,
    select,
    task,
)

BASE_FLAGS = {"no-profile", "disabled", "zero-limit", "small"}
HIT_FLAGS = BASE_FLAGS | {"explicit-off", "skip", "legacy-size", "legacy-no"}
VARIANTS = ("stock", "plain", "off00", "hot01")


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as fp:
        values = list(csv.DictReader(fp))
    require(
        values and all(None not in r and None not in r.values() for r in values), f"Bad CSV {path}"
    )
    return values


def obj(path):
    return json.loads(path.read_text(encoding="utf-8"))


def keyed(path, fields=("case",)):
    items = rows(path)
    table = {(r[fields[0]] if len(fields) == 1 else tuple(r[f] for f in fields)): r for r in items}
    require(len(items) == len(table), f"Duplicate {fields} in {path}")
    return table


def check_matrix(root, summary, names, hits, timed, mpfr=False):
    matrix = keyed(root / "matrix.csv")
    tasks = matrix if mpfr else keyed(root / "tasks.csv")
    require(list(matrix) == list(tasks) == names, "Incomplete case list or unexpected order")
    correct = keyed(root / "correctness.csv", ("case", "variant", "split"))
    compatible = keyed(root / "compatibility.csv", ("case", "config"))
    leaves = keyed(root / "leaves.csv", ("case", "callee")) if hits else {}
    require({k for k, _ in leaves} == hits, "Leaf case mismatch")
    flags = 0
    for key, t in tasks.items():
        cc, name = key.split("-", 1)
        job = task(key)
        hit = key in hits
        if not mpfr:
            require(
                (t["title"], t["app"], t["inputs"], int(t["timed"]))
                == (job.title, job.app, " ".join(inputs_for(name)), int(key in timed)),
                f"Task {key}",
            )
        for split in inputs_for(name):
            results = {correct[key, tag, split]["result"] for tag in VARIANTS}
            require(
                len(results) == 1
                and all(results)
                and (split != "jq.test" or results == {"550/550"}),
                f"Check {key}/{split}",
            )
        a = matrix[key]
        require(
            all(a[f] == "1" for f in ("off_equal", "note_code_equal", "warnings_equal")),
            f"Controls {key}",
        )
        require(
            int(a["on_equal"]) == int(not hit) and int(a["checks"]) == 4 * len(inputs_for(name)),
            f"ELF equality {key}",
        )
        options = HIT_FLAGS if hit or name.startswith(("bc", "jq-")) else BASE_FLAGS
        flags += len(options)
        require(
            len(options) == int(a["compatibility"])
            and all(compatible[key, c]["identical"] == "1" for c in options),
            f"Option comparison {key}",
        )
        related = [row for (k, _), row in leaves.items() if k == key]
        require(
            [r["callee"] for r in related] == (a["selected"].split("|") if hit else []),
            f"Callee list {key}",
        )
        for r in related:
            sites = int(r["sites_removed"])
            cost = int(r["cost"])
            require(
                int(r["sites_before"]) - int(r["sites_after"]) == sites > 0
                and int(r["sites_after"]) >= 0,
                f"Static call count {key}",
            )
            require(
                sites <= cost <= 8 * sites and cost % sites == 0 and int(r["training_calls"]) > 0,
                f"Cost {key}",
            )
        for field, leaf in (
            ("sites", "sites_removed"),
            ("calls", "training_calls"),
            ("charge", "cost"),
        ):
            require(sum(int(r[leaf]) for r in related) == int(a[field]), f"Incorrect {field} {key}")
        require(
            int(a["charge"]) <= int(a["budget"]) and 256 <= int(a["budget"]) <= 1024,
            f"Budget {key}",
        )
        require(
            int(a["ins_removed"]) > 0
            if hit
            else int(a["ins_removed"]) == int(a["text_delta"]) == 0,
            f"Code effects {key}",
        )
    require(flags == len(compatible) == summary["compatibility"], "Wrong compatibility count")
    require(
        len(correct)
        == sum(4 * len(inputs_for(task(k).key)) for k in names)
        == summary["checks" if mpfr else "correctness"],
        "Incomplete functional checks",
    )
    if mpfr:
        require(summary["combinations"] == summary["unchanged"] == len(names), "MPFR cases")
    else:
        require(
            summary["matrix"] == len(names)
            and summary["leaves"] == len(leaves)
            and summary["changed"] == len(hits),
            "Summary",
        )
        check_training(root, leaves)


def batch(root, name, seed, expected):
    path = root / name
    plan = obj(path / "plan.json")
    split = "extra" if name.endswith("cross") else "holdout"
    count = plan["pairs"]
    require(
        plan["seed"] == seed and plan["revision"] == REV and plan["cpu"] in plan["allowed_cpus"],
        f"Plan {path}",
    )
    require(
        count >= 2
        and count % 2 == 0
        and plan["resamples"] == (RESAMPLES if count >= 40 else 0)
        and plan["warmup_per_variant"] == (2 if count >= 40 else 1),
        f"Sample count {path}",
    )
    require(
        plan["stdout_checked"] == (name != "overhead")
        and plan.get("reference", "stock") == (name if name in ("old04", "old08") else "stock")
        and plan["candidate"] == "hot01"
        and plan["optimizer"] == (name == "overhead")
        and plan["tasks"] == [[k, split] for k in expected],
        f"Unverified commands in {path}",
    )
    raw = rows(path / "raw.csv")
    totals = keyed(path / "timing.csv")
    require(len(raw) == len(expected) * count and list(totals) == expected, f"Missing rows {path}")
    # Replay the entire randomization, including order across workloads.
    rng = random.Random(seed)
    trials = defaultdict(list)
    stream = iter(raw)
    for block in range(count // 2):
        order = expected.copy()
        rng.shuffle(order)
        for key in order:
            first = rng.randrange(2)
            for j in range(2):
                r = next(stream)
                require(
                    (r["case"], r["split"], int(r["block"]), int(r["pair"]), r["order"])
                    == (key, split, block + 1, 2 * block + 1 + j, ("AB", "BA")[first ^ j]),
                    f"Sequence {path}/{key}",
                )
                for tag in ("stock", "on"):
                    require(
                        int(r[tag + "_ns"]) > 0
                        and int(r[tag + "_cpu_ns"]) > 0
                        and int(r[tag + "_rss"]) >= 0
                        and int(r[tag + "_involuntary"]) >= 0,
                        f"Counter {path}/{key}",
                    )
                trials[key].append(r)
    for i, key in enumerate(expected):
        data = trials[key]
        got = totals[key]
        predicted = summarize(data, len(expected), seed + 93 + i)
        require(
            {k: str(v) for k, v in predicted.items()} == got,
            f"Bootstrap disagreement {path}/{key}",
        )
    print(f"{root.name}/{name}: {len(raw):,} pairs on CPU {plan['cpu']} verified", flush=True)
    return totals, len(raw)


def check_training(root, leaves):
    train = keyed(root / "training.csv", ("case", "callee"))
    require(
        {k for k, r in train.items() if r["decision"] == "selected"} == set(leaves), "Heat coverage"
    )
    for item, r in train.items():
        total = int(r["input_instructions"])
        fee = int(r["charge_per_site"])
        h = int(r["calls"])
        e = int(r["entries"])
        writes = int(r["memory_store"])
        divisor = 500 if fee > 5 or writes else 1000
        require(r["entry_marker"] in ("0", "1"), f"Missing entry metadata {item}")
        if r["entry_marker"] == "1" and h == e:
            divisor //= 2
        threshold = (total + divisor - 1) // divisor
        require(
            0 < threshold == int(r["min_calls"])
            and 0 < h <= e
            and writes in (0, 1)
            and 1 <= fee <= 8
            and round(1e6 * h / total, 3) == float(r["calls_per_million"])
            and round(h / threshold, 5) == float(r["heat_ratio"])
            and round(100 * h / e, 4) == float(r["coverage_pct"]),
            f"Heat {item}",
        )
        decision = "heat" if h < threshold else "coverage" if 2 * h < e else "budget"
        peak = int(r["wide_entry_peak"])
        require(0 <= peak <= h, f"Entry traffic {item}")
        if decision == "budget" and 2 * peak >= e:
            decision = "wide_entry"
        if item in leaves:
            leaf = leaves[item]
            require(
                int(leaf["training_calls"]) == h
                and fee * int(leaf["sites_removed"]) == int(leaf["cost"])
                and decision == "budget",
                f"Selected {item}",
            )
            decision = "selected"
        require(decision == r["decision"], f"Decision {item}")


def check_counts(path, hits, repeats):
    raw = keyed(path / "ir-raw.csv", ("case", "trial"))
    totals = keyed(path / "ir.csv")
    require(len(raw) == repeats * len(hits) and set(totals) == hits, "Counter coverage")
    for k, r in totals.items():
        a, b = [
            stats.median(int(raw[k, str(t)][tag]) for t in range(1, repeats + 1))
            for tag in ("stock", "hot01")
        ]
        require(
            a > 0
            and b > 0
            and int(r["repeats"]) == repeats
            and float(r["stock_ir"]) == a
            and float(r["on_ir"]) == b
            and float(r["reduction_pct"]) == round(100 * (1 - b / a), 5),
            f"Instruction count {k}",
        )


def audit(root):
    meta = check_report(root)
    summary = obj(root / "summary.json")
    mode = meta["mode"]
    require(
        mode in ("run", "verify", "quick", "documents")
        and meta["options"] == OPTIONS
        and meta["seed"] == SEED,
        "Experiment configuration",
    )
    names = (
        keys() if mode in ("run", "verify") else select(DOCUMENTS if mode == "documents" else TIMED)
    )
    hits = set(names) & HITS
    require(meta["cases"] == names, "Case matrix")
    timed = (
        [
            k
            for k in (names if meta["all_hits"] or mode == "documents" else select(TIMED))
            if k in hits
        ]
        if mode != "verify"
        else []
    )
    require(meta["timed"] == timed, "Timing cohort")
    check_matrix(root, summary, names, hits, timed)
    if mode in ("run", "verify"):
        for name, count, field in [
            ("options", 32, "byte_equal"),
            ("policy", 40, "exhaustive_match"),
            ("exceptions", 8, "matched"),
            ("threaded", 24, "output_check"),
        ]:
            records = rows(root / (name + ".csv"))
            require(len(records) == count and all(r[field] == "1" for r in records), name)
        mp = root / "mpfr"
        require(check_report(mp)["frozen"] == meta["frozen"], "Profile mode")
        mp_cases = keys([t for t in TASKS if t.app == "gawk"])
        check_matrix(mp, obj(mp / "summary.json"), mp_cases, set(), [], mpfr=True)
        require(len(rows(mp / "versions.csv")) == 4, "gawk build options")
    decisions = []
    if timed:
        batches = {"primary": SEED}
        if mode != "documents":
            batches["cross"] = SEED + 100
        if meta["compare"]:
            batches.update(old04=SEED + 11, old08=SEED + 12)
            alternatives = keyed(root / "alternatives.csv", ("case", "policy"))
            require(
                set(alternatives) == {(k, t) for k in timed for t in ("old04", "old08")}
                and all(r["combination_equal"] == "1" for r in alternatives.values()),
                "Comparison coverage",
            )
        if meta["overhead"]:
            batches["overhead"] = SEED + 21
        require(
            {d.parent.name for d in root.glob("*/plan.json")} == set(batches),
            "Missing or extra batches",
        )
        for name, seed in batches.items():
            totals, count = batch(root, name, seed, timed)
            require(count == meta["pairs"] * len(timed), "Pair count")
            if name in ("primary", "cross"):
                decision = classify(list(totals.values()), timed)
                require(summary[name] == decision, f"Verdicts {name}")
                decisions.append(decision)
        check_counts(root / "counters", set(timed), meta["repeats"])
    expected = timing_summary(decisions)
    require(summary["performance_pass"] is expected["performance_pass"], "Performance classification")
    # Older exports contain only performance_pass. Audit stays read-only.
    if "timing_gate" in summary or "performance_counts" in summary:
        for field in ("timing_gate", "performance_counts"):
            require(field in summary and summary[field] == expected[field], f"Mismatch: {field}")
    summary.update(expected)
    print(
        f"Audit PASS. {len(names)} cases, {len(hits)} changed, {len(names) - len(hits)} unchanged."
    )
    return summary
