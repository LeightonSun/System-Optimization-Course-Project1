"""Paired elapsed-time measurements. No calibration runs are retained as samples."""

from __future__ import annotations

import csv
import math
import os
import platform
import random
import shlex
import statistics as stats
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from scripts.common import ENV, load, read, require, save, stamp, write
from scripts.verification.bolt import (
    ENABLE,
    NEW,
    OPTIONS,
    REV,
    STOCK,
    TOOLROOT,
    program,
)
from scripts.workloads.catalog import binary

SEED = 20411218
RESAMPLES = 20000


def metadata():
    cpuinfo = Path("/proc/cpuinfo").read_text().splitlines()
    model = next((r.split(":", 1)[1].strip() for r in cpuinfo if r.startswith("model name")), "?")
    return dict(
        revision=REV,
        system=platform.platform(),
        python=platform.python_version(),
        model=model,
        allowed_cpus=sorted(os.sched_getaffinity(0)),
        utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        clock="clock_gettime(CLOCK_MONOTONIC) + wait4, time-one.c",
    )


@contextmanager
def pinned(cpu):
    allowed = os.sched_getaffinity(0)
    if cpu is None:
        cpu = sorted(allowed)[min(2, len(allowed) - 1)]
    require(cpu in allowed, f"CPU {cpu} unavailable. Choose from {sorted(allowed)}")
    try:
        os.sched_setaffinity(0, {cpu})
        require(os.sched_getaffinity(0) == {cpu}, "Affinity request failed")
        yield cpu
    finally:
        os.sched_setaffinity(0, allowed)


def run_one(invocation):
    """The native timer reports child wall ns, CPU ns, peak KiB and preemptions."""
    cwd, cmd, stdin = invocation
    timer = TOOLROOT / "fixtures/time-one"
    with open(stdin or os.devnull, "rb") as source:
        proc = subprocess.run(
            [timer, *cmd],
            env=ENV,
            cwd=cwd,
            stdin=source,
            capture_output=True,
            text=True,
            timeout=435,
        )
    require(proc.returncode == 0, f"{proc.stderr.strip()} {shlex.join(map(str, cmd))}")
    fields = tuple(map(int, proc.stdout.split()))
    require(len(fields) == 4 and fields[0] > 0 and min(fields) >= 0, "Invalid timer output")
    return fields


def rewrite_pair(folder, split):
    cc, job = folder.name.split("-", 1)
    note = load(folder / "verified.json")
    data = folder / "train.fdata"
    app = binary(cc, job)
    require(
        note["input"] == stamp(app) and note["profile"] == stamp(data),
        f"Inputs changed since verification: {folder.name}",
    )
    require(split in note["references"], "Unverified input")
    pairs = []
    for tag, tool in (("stock", STOCK), ("hot01", NEW)):
        program(folder, tag)
        flags = [opt for opt in OPTIONS if opt != "--dyno-stats"]
        if tag == "hot01":
            flags.append(ENABLE)
        cmd = [tool, app, *flags, f"--data={data}", "-o", folder / "rewrite-test"]
        pairs.append((folder, cmd, None))
    return pairs


def snapshot(plans):
    watched = set()
    for pair in plans.values():
        for cwd, args, stdin in pair:
            if stdin:
                watched.add(stdin)
            for arg in args:
                if isinstance(arg, Path) and arg.name not in ("generated.o", "rewrite-test"):
                    watched.add(arg)
                elif isinstance(arg, str) and arg.startswith("--data="):
                    watched.add(Path(arg[7:]))
                elif isinstance(arg, str) and not arg.startswith("-") and (cwd / arg).is_file():
                    watched.add(cwd / arg)
    return {path: stamp(path) for path in watched}


def interval(values, family, seed):
    # Resample entire ABBA or BAAB blocks to preserve within-block dependence.
    rng = random.Random(seed)
    grouped = list(zip(values[::2], values[1::2]))
    draws = sorted(
        stats.median(x for p in rng.choices(grouped, k=len(grouped)) for x in p)
        for _ in range(RESAMPLES)
    )
    edge = math.floor(RESAMPLES * 0.025 / family)
    return draws[edge], draws[-1 - edge]


def summarize(rows, family, seed):
    pairs = len(rows)
    require(pairs >= 2 and pairs % 2 == 0, "Missing paired trials")
    require(all(int(r["pair"]) == i + 1 for i, r in enumerate(rows)), "Bad pair index")
    require(
        all({a["order"], b["order"]} == {"AB", "BA"} for a, b in zip(rows[::2], rows[1::2])),
        "Order imbalance",
    )

    def deltas(key):
        return [100 * (1 - int(r["on_" + key]) / int(r["stock_" + key])) for r in rows]

    def med(key):
        return stats.median(int(r[key]) for r in rows)

    d = deltas("ns")
    m = stats.median(d)
    lo, hi, label = "", "", "exploratory"
    if pairs >= 40:
        low, high = interval(d, family, seed)
        lo, hi = round(low, 4), round(high, 4)
        label = "faster" if low > 0 else "slower" if high < 0 else "inconclusive"
        if low > -1:
            label += "/within-1%"
        elif high < -1:
            label += "/regression"
        else:
            label += "/unresolved"
    return dict(
        case=rows[0]["case"],
        split=rows[0]["split"],
        pairs=pairs,
        stock_ms=round(med("stock_ns") / 1e6, 4),
        on_ms=round(med("on_ns") / 1e6, 4),
        gain_pct=round(m, 4),
        lo_pct=lo,
        hi_pct=hi,
        wins=sum(x > 0 for x in d),
        cpu_gain_pct=round(stats.median(deltas("cpu_ns")), 4),
        stock_rss_kib=med("stock_rss"),
        on_rss_kib=med("on_rss"),
        verdict=label,
    )


def analyze(path):
    meta = load(path / "plan.json")
    grouped = {(key, split): [] for key, split in meta["tasks"]}
    for row in read(path / "raw.csv"):
        grouped[(row["case"], row["split"])].append(row)
    require(all(len(v) == meta["pairs"] for v in grouped.values()), "Partial timing results")
    require(meta["resamples"] in (0, RESAMPLES), "Use a matching bootstrap count")
    stats_rows = []
    for i, rows in enumerate(grouped.values()):
        result = summarize(rows, len(grouped), meta["seed"] + 93 + i)
        stats_rows.append(result)
        ci = (
            f" [{result['lo_pct']:+.2f}, {result['hi_pct']:+.2f}]" if result["lo_pct"] != "" else ""
        )
        print(
            f"{result['case']:<21} {result['split']:<9} {result['gain_pct']:+6.2f}%"
            f"{ci}  {result['verdict']}",
            flush=True,
        )
    write(path / "timing.csv", stats_rows)
    return stats_rows


def measure(
    root,
    out,
    tasks,
    pairs,
    cpu=None,
    seed=SEED,
    overhead=False,
    candidate="hot01",
    *,
    invocations=None,
    reference="stock",
):
    require(not overhead or candidate == "hot01", "Unsupported optimizer comparison")
    require(2 <= pairs <= 10000 and pairs % 2 == 0, "Pairs must be even, 2..10000")
    require(tasks and len(set(tasks)) == len(tasks), "Missing or duplicate task")
    meta = metadata()
    out.mkdir()
    rng = random.Random(seed)
    if invocations is None:
        require(overhead and reference == "stock", "Missing checked invocations")
        plans = {key: rewrite_pair(root / key[0], key[1]) for key in tasks}
    else:
        require(not overhead and candidate == "hot01", "Invalid custom measurement type")
        require(reference in ("stock", "old04", "old08"), "Invalid reference")
        require(set(invocations) == set(tasks), "Task/command mismatch")
        plans = invocations
    before = snapshot(plans)
    warmups = 2 if pairs >= 40 else 1
    with pinned(cpu) as actual:
        print(
            f"Timing {len(tasks)} workloads, {pairs} pairs each, CPU {actual}, "
            f"seed {seed}, candidate={candidate}, optimizer={overhead}.",
            flush=True,
        )
        save(
            out / "plan.json",
            dict(
                meta,
                cpu=actual,
                pairs=pairs,
                tasks=tasks,
                seed=seed,
                warmup_per_variant=warmups,
                optimizer=overhead,
                candidate=candidate,
                reference=reference,
                stdout_checked=all(
                    cmd[0] == "--expect-stdout" for pair in plans.values() for _, cmd, _ in pair
                ),
                resamples=RESAMPLES if pairs >= 40 else 0,
            ),
        )
        with (out / "commands.txt").open("w") as log:
            for item, pair in plans.items():
                for cwd, args, stdin in pair:
                    print(
                        "cd",
                        shlex.quote(str(cwd)),
                        "&&",
                        shlex.join(map(str, [TOOLROOT / "fixtures/time-one", *args])),
                        "<",
                        shlex.quote(str(stdin or os.devnull)),
                        file=log,
                    )
        with (out / "raw.csv").open("x", newline="", buffering=1) as file:
            names = ["case", "split", "block", "pair", "order"]
            names += [
                tag + "_" + k
                for tag in ("stock", "on")
                for k in ("ns", "cpu_ns", "rss", "involuntary")
            ]
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(names)
            for key in tasks:
                for rep in range(warmups):
                    for i in (rep % 2, 1 - rep % 2):
                        run_one(plans[key][i])
            for block in range(pairs // 2):
                order = list(tasks)
                rng.shuffle(order)
                for key in order:
                    first = rng.randrange(2)
                    for j in range(2):
                        a = first ^ j
                        both = {}
                        for i in (a, 1 - a):
                            both[i] = run_one(plans[key][i])
                        writer.writerow(
                            [
                                *key,
                                block + 1,
                                block * 2 + j + 1,
                                ("AB", "BA")[a],
                                *both[0],
                                *both[1],
                            ]
                        )
                if (block + 1) % 10 == 0:
                    print(f"  {2 * (block + 1)}/{pairs} pairs per workload", flush=True)
    require(before == snapshot(plans), "Files changed during timing")
    if overhead:
        for key in tasks:
            (root / key[0] / "rewrite-test").unlink()
    return analyze(out)
