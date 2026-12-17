"""Produce all control binaries from one uninstrumented original per case."""

import shutil
from concurrent.futures import ThreadPoolExecutor

from scripts.common import equal_files, load, require, run, save, stamp, write
from scripts.verification.bolt import (
    ENABLE,
    NEW,
    OPTIONS,
    STOCK,
    make,
    sections,
    sites,
)
from scripts.workloads.catalog import JOBS, inputs_for
from scripts.workloads.fixtures import prepare_task


def collect(folder, app, cc, job, expected, frozen, suite):
    profile = folder / "train.fdata"
    require(not profile.exists(), "Reused profile path")
    if frozen:
        store = suite.profiles
        shutil.copyfile(store / (folder.name + ".fdata"), profile)
    else:
        inst = folder / "training-only"
        runtime = STOCK.parents[1] / "lib/libbolt_rt_instr.a"
        require(runtime.is_file(), f"Missing instrumentation runtime {runtime}")
        run(
            folder,
            "instrument",
            [
                STOCK,
                app,
                "--instrument",
                "--no-threads",
                f"--runtime-instrumentation-lib={runtime}",
                f"--instrumentation-file={profile}",
                "-o",
                inst,
            ],
        )
        got = suite.evaluate(folder, cc, job, inst, "train", "instrumented", instrument=True)
        require(
            got == expected or (job == "sqlite" and got == "training only"),
            "Instrumented output differs",
        )
        inst.unlink()
    require(profile.is_file() and profile.stat().st_size > 0, "No instrumentation data")
    return profile


def check_options(folder, profile, extra, *, source=None):
    """Old options take priority. Check emitted bytes, not just pass messages."""
    tests = {
        "no-profile": ([], None),
        "disabled": (["--no-inline"], profile),
        "zero-limit": (["--inline-limit=0"], profile),
        "small": (["--inline-small-functions"], profile),
    }
    if extra:
        tests.update(
            {
                "explicit-off": (["--inline-small-functions=false"], profile),
                "skip": (["--skip-inline=unused"], profile),
                "legacy-size": (
                    [
                        "--inline-small-functions",
                        "--inline-small-functions-bytes=8",
                        "--inline-max-iters=1",
                        "--inline-ignore-leaf-cfi=0",
                        "--inline-ap",
                    ],
                    profile,
                ),
                "legacy-no": (["--inline-small-functions", "--no-inline"], profile),
            }
        )
    rows = []
    for name, (args, data) in tests.items():
        a, b = name + "-ref", name + "-new"
        make(folder, a, STOCK, data, args, source=source)
        make(folder, b, NEW, data, [ENABLE, *args], source=source)
        require(equal_files(folder / a, folder / b), f"{folder.name} changed under {name}")
        rows.append(dict(case=folder.name, config=name, identical=1))
        (folder / a).unlink()
        (folder / b).unlink()
    return rows


def exercise(folder, frozen, suite):
    folder.mkdir()
    cc, job = folder.name.split("-", 1)
    app = suite.binary(cc, job)
    if JOBS[job].fixture:
        prepare_task(folder, cc, job)
    app_stamp = stamp(app)
    refs = {
        split: suite.evaluate(folder, cc, job, app, split, "original-" + split)
        for split in inputs_for(job)
    }

    profile = collect(folder, app, cc, job, refs["train"], frozen, suite)
    original_profile = profile.read_bytes()
    variants = {}
    checks = []
    for name, tool, args in [
        ("stock", STOCK, []),
        ("plain", NEW, []),
        ("off00", NEW, [ENABLE + "=0"]),
        ("hot01", NEW, [ENABLE]),
    ]:
        info = make(folder, name, tool, profile, args, detailed=True, source=app)
        variants[name] = info
        require(
            app_stamp == stamp(app) and profile.read_bytes() == original_profile,
            f"Inputs changed for {folder.name}/{name}",
        )
        if name in ("plain", "off00"):
            require(
                equal_files(folder / "stock", folder / name), f"Off-path change: {folder}/{name}"
            )
        checks.extend(suite.checked(folder, cc, job, folder / name, name, refs))

    ref, exp = variants["stock"], variants["hot01"]
    hit = bool(exp["sites"])
    require(hit == (folder.name in suite.hits), f"{folder.name}: unexpected selection: {exp}")
    require(
        ref["sites"] == 0
        and ref["input_ins"] == exp["input_ins"]
        and ref["input_dyn_calls"] == exp["input_dyn_calls"],
        "Different starting point",
    )
    same = equal_files(folder / "stock", folder / "hot01")
    require(same == (not hit), f"Unexpected executable change in {folder.name}")
    targets = [r[0] for r in exp["leaves"]]
    require(len(set(targets)) == len(targets), "Duplicate selected target")
    budget = max(256, min(1024, sections(app)[2] // 512))
    cost = sum(int(r[2]) for r in exp["leaves"])
    require(cost <= budget, "Budget exceeded")
    for key in ("plain", "off00", "hot01"):
        require(
            sorted(variants[key]["warnings"]) == sorted(ref["warnings"]),
            f"Different BOLT diagnostics in {folder.name}/{key}",
        )
    detail = []
    if hit:
        require(
            exp["iters"] == 1 and exp["calls"] == sum(int(r[1]) for r in exp["leaves"]),
            "Expanded count differs from selected count",
        )
        require(
            ref["dyn_calls"] - exp["dyn_calls"] == exp["calls"],
            f"Dynamic calls do not reconcile in {folder.name}",
        )
        before, after = [sites(folder / name, targets) for name in ("stock", "hot01")]
        require(
            sum(before.values()) - sum(after.values()) == exp["sites"],
            f"Disassembly does not match the inliner: {folder.name} {before} {after}",
        )
        require(all(before[t] > after[t] for t in targets), "Target did not change")
        require(exp["ins"] < ref["ins"], "No estimated instruction reduction")
        for target, frequency, fee in exp["leaves"]:
            detail.append(
                dict(
                    case=folder.name,
                    callee=target,
                    training_calls=int(frequency),
                    cost=int(fee),
                    sites_before=before[target],
                    sites_after=after[target],
                    sites_removed=before[target] - after[target],
                )
            )
    else:
        require(not targets and cost == exp["calls"] == 0, "False positive diagnostics")

    # Restore ordinary BOLT notes, remove -v and --dyno-stats. The command lines
    # differ by design. All executable sections must still match the timed ELF.
    prod = [arg for arg in OPTIONS if arg not in ["--bolt-info=0", "--dyno-stats"]]
    for key, tool, args in [("stock", STOCK, []), ("hot01", NEW, [ENABLE])]:
        make(folder, "with-note", tool, profile, args, baseline=prod, source=app)
        require(
            sections(folder / "with-note")[0] == sections(folder / key)[0],
            f"Diagnostics affected generated code for {folder.name}/{key}",
        )
        (folder / "with-note").unlink()

    compatibility = check_options(folder, profile, hit or job.startswith(("bc", "jq-")), source=app)
    require(profile.read_bytes() == original_profile and app_stamp == stamp(app), "Input drift")
    row = dict(
        case=folder.name,
        selected="|".join(targets),
        sites=exp["sites"],
        calls=exp["calls"],
        charge=cost,
        budget=budget,
        text_base=ref["text"],
        text_delta=exp["text"] - ref["text"],
        ins_base=ref["ins"],
        ins_removed=ref["ins"] - exp["ins"],
        off_equal=1,
        on_equal=int(same),
        note_code_equal=1,
        warnings_equal=1,
        checks=len(checks),
        compatibility=len(compatibility),
    )
    save(
        folder / "verified.json",
        dict(
            variants=variants, references=refs, summary=row, input=app_stamp, profile=stamp(profile)
        ),
    )
    print(
        f"PASS {folder.name:<21} sites={exp['sites']:<4} calls={exp['calls']:<10} "
        f"text={row['text_delta']:+5} B  {'unchanged' if same else row['selected']}",
        flush=True,
    )
    diagnostics = [dict(case=folder.name, message=msg) for msg in ref["warnings"]]
    return row, checks, compatibility, detail, diagnostics


def matrix(output, cases, workers, frozen, *, suite):
    rows, checks, compat, leaves, diagnostics = [], [], [], [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(exercise, output / key, frozen, suite) for key in cases]
        for future in futures:
            summary, tests, configs, records, messages = future.result()
            leaves.extend(records)
            diagnostics.extend(messages)
            rows.append(summary)
            checks.extend(tests)
            compat.extend(configs)
    write(output / "matrix.csv", rows)
    write(output / "correctness.csv", checks)
    if leaves:
        write(output / "leaves.csv", leaves)
    if diagnostics:
        write(output / "diagnostics.csv", diagnostics)
    if compat:
        write(output / "compatibility.csv", compat)
    print(
        f"Verified {len(rows)} cases, {len(checks)} result checks and "
        f"{len(compat)} legacy/no-profile comparisons.",
        flush=True,
    )


def threaded(root, cases, suite):
    """Use the ordinary worker pool separately from the deterministic timing setup."""
    table = []
    flags = ["--thread-count=4", *[x for x in OPTIONS if x != "--no-threads"]]
    for key in cases:
        folder = root / key
        cc, job = key.split("-", 1)
        note = load(folder / "verified.json")
        for tag, tool, options, serial in [
            ("poolA", STOCK, [], "stock"),
            ("poolB", NEW, [], "plain"),
            ("poolC", NEW, [ENABLE], "hot01"),
        ]:
            info = make(
                folder, tag, tool, folder / "train.fdata", options, baseline=flags, detailed=True
            )
            require(
                info["sites"] == note["variants"][serial]["sites"], f"Threaded selection: {key}"
            )
            if tag == "poolB" or (tag == "poolC" and key not in suite.hits):
                require(
                    sections(folder / "poolA")[0] == sections(folder / tag)[0],
                    f"Unexpected threaded code change: {key}/{tag}",
                )
            suite.checked(
                folder, cc, job, folder / tag, tag, {"holdout": note["references"]["holdout"]}
            )
            same = sections(folder / tag)[0] == sections(folder / serial)[0]
            table.append(
                dict(
                    case=key,
                    variant=serial,
                    threads=4,
                    sites=info["sites"],
                    serial_code_equal=int(same),
                    output_check=1,
                )
            )
        for tag in ["poolA", "poolB", "poolC"]:
            (folder / tag).unlink()
    write(root / "threaded.csv", table)
    print(f"Threaded verification PASS. {len(table)} outputs checked with 4 BOLT threads.")
