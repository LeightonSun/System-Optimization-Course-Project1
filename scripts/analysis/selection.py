"""Derive the selection trace from BOLT and classify paired timings."""

import re

from scripts.common import load, read, require, write
from scripts.workloads.catalog import task


def classify(rows, hits):
    # A block-bootstrap interval below zero is a slowdown even if it is
    # smaller than the one-percent noninferiority margin.
    changed = [r for r in rows if r["case"] in hits]
    if not changed or any(r["lo_pct"] == "" for r in changed):
        return None
    faster = [r["case"] for r in changed if r["verdict"].startswith("faster/")]
    slower = [r["case"] for r in changed if r["verdict"].startswith("slower/")]
    unclear = [r["case"] for r in changed if r["case"] not in faster + slower]
    missing = [r["case"] for r in changed if not r["verdict"].endswith("/within-1%")]
    return dict(
        faster=faster,
        slower=slower,
        inconclusive=unclear,
        not_within_1pct=missing,
        faster_programs=sorted({task(k).app for k in faster}),
        noninferior=not (slower or missing),
    )


def timing_summary(batches):
    """Classify primary and optional transfer results, counting each case/input once."""
    if not batches or any(batch is None for batch in batches):
        return dict(timing_gate=None, performance_pass=None, performance_counts=None)

    faster = slower = within = unresolved = 0
    for batch in batches:
        faster += len(batch["faster"])
        slower += len(batch["slower"])
        # Significant slowdowns take precedence even inside the 1% margin.
        unclear = set(batch["inconclusive"])
        outside = set(batch["not_within_1pct"])
        within += len(unclear - outside)
        unresolved += len(unclear & outside)

    if slower:
        gate = "FAIL"
    elif not batches[0]["faster"] or unresolved:
        gate = "INCONCLUSIVE"
    else:
        gate = "PASS"
    return dict(
        timing_gate=gate,
        performance_pass=gate == "PASS",
        performance_counts=dict(
            speedup=faster, within_tolerance=within, inconclusive=unresolved, regression=slower
        ),
    )


def training_table(root):
    """Join emitted threshold diagnostics to direct CALL counts and input Ir."""
    trace = re.compile(
        r"^BOLT-INFO: leaf threshold (.*?), calls (\d+), minimum (\d+), "
        r"site cost (\d+), memory store ([01]), entries (\d+), entry marker ([01]), wide entry peak (\d+)$",
        re.M,
    )
    matched = {(r["case"], r["callee"]): r for r in read(root / "leaves.csv")}
    details = []
    for case in read(root / "matrix.csv"):
        key = case["case"]
        note = load(root / key / "verified.json")
        a, b = (note["variants"][k] for k in ("stock", "hot01"))
        total = a["input_ins"]
        require(total == b["input_ins"] and total > 0, f"Training inputs: {key}")
        log = (root / key / "hot01.log").read_text()
        for name, h, minimum, fee, store, entries, marker, peak in trace.findall(log):
            calls, required, cost, writes, e = map(int, (h, minimum, fee, store, entries))
            divisor = 500 if cost > 5 or writes else 1000
            if int(marker) and calls == e:
                divisor //= 2
            require(
                0 <= int(peak) <= calls
                and 0 < calls <= e
                and 1 <= cost <= 8
                and required == (total + divisor - 1) // divisor,
                f"Gate mismatch: {key}/{name}",
            )
            decision = "heat" if calls < required else "coverage" if 2 * calls < e else "budget"
            if decision == "budget" and 2 * int(peak) >= e:
                decision = "wide_entry"
            leaf = matched.pop((key, name), None)
            if leaf:
                require(
                    decision == "budget"
                    and int(leaf["training_calls"]) == calls
                    and int(leaf["cost"]) == int(leaf["sites_removed"]) * cost,
                    f"Selection mismatch: {key}/{name}",
                )
                decision = "selected"
            details.append(
                dict(
                    case=key,
                    callee=name,
                    input_instructions=total,
                    calls=calls,
                    charge_per_site=cost,
                    memory_store=writes,
                    entry_marker=int(marker),
                    wide_entry_peak=int(peak),
                    min_calls=required,
                    entries=e,
                    coverage_pct=round(100 * calls / e, 4),
                    calls_per_million=round(1e6 * calls / total, 3),
                    heat_ratio=round(calls / required, 5),
                    decision=decision,
                )
            )
    require(not matched, f"Missing heat diagnostics: {sorted(matched)}")
    write(root / "training.csv", details)
