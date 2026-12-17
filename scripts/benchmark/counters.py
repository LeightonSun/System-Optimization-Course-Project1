"""Independent instruction counts. Never mix simulator times with elapsed runs."""

import os
import re
import statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from scripts.common import ENV, LAB, load, require, write
from scripts.verification.bolt import program


def count_case(root, out, key, repeats, check):
    folder = root / key
    cc, job = key.split("-", 1)
    reference = load(folder / "verified.json")["references"]["holdout"]
    runs = []
    for trial in range(1, repeats + 1):
        pair = {"case": key, "trial": trial}
        for tag in ["stock", "hot01"]:
            exe = program(folder, tag)
            name = f"{key}-{tag}-{trial}"
            cg = out / (name + ".cg")
            prefix = [
                VG / "bin/valgrind",
                "--tool=cachegrind",
                "--cache-sim=no",
                "--branch-sim=no",
                f"--cachegrind-out-file={cg}",
                f"--log-file={out / (name + '.log')}",
            ]
            actual = check(folder, cc, job, exe, "holdout", "cg-" + name, prefix=prefix)
            require(actual == reference, f"Wrong result under Cachegrind: {name}")
            events = re.findall(r"^events:\s*(.*?)\s*$", cg.read_text(errors="replace"), re.M)
            result = re.findall(r"^summary:\s*(\d+)\s*$", cg.read_text(errors="replace"), re.M)
            require(
                events == ["Ir"] and len(result) == 1 and int(result[0]) > 0,
                f"Unexpected Cachegrind format {cg}",
            )
            pair[tag] = int(result[0])
        runs.append(pair)
    a, b = [statistics.median(row[tag] for row in runs) for tag in ["stock", "hot01"]]
    diff = round(100 * (1 - b / a), 5)
    print(f"Ir {key:<21} {a} -> {b}  {diff:+.3f}%", flush=True)
    return runs, dict(case=key, repeats=repeats, stock_ir=a, on_ir=b, reduction_pct=diff)


VG = Path(os.environ.get("BOLT_VALGRIND", LAB / "tools/vg/usr"))


def counters(root, out, workers, repeats=3, *, cases, check):
    require((VG / "bin/valgrind").exists(), f"Missing Valgrind at {VG}")
    require(repeats >= 1, "At least one repeat")
    out.mkdir()
    records, summary = [], []
    old = ENV.get("VALGRIND_LIB")
    ENV["VALGRIND_LIB"] = str(VG / "libexec/valgrind")
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(count_case, root, out, key, repeats, check) for key in cases]
            for f in futures:
                rows, report = f.result()
                records.extend(rows)
                summary.append(report)
    finally:
        if old is None:
            del ENV["VALGRIND_LIB"]
        else:
            ENV["VALGRIND_LIB"] = old
    write(out / "ir-raw.csv", records)
    write(out / "ir.csv", summary)
