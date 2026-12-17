"""Task invocation and deterministic result checks, independent of variant selection."""

import json
import math
import re
import shutil
from collections import Counter
from pathlib import Path

from scripts.common import LAB, TS, equal_files, require, run
from scripts.workloads.catalog import JQ_FILTERS, binary

COMMANDS = ["lua-richards", "lua-json", "sqlite", "tcc", "zstd-c", "zstd-d", "bzip2-c", "bzip2-d"]


def workload(cc, case, binary, split, folder, verify=False):
    train = split == "train"
    cwd = folder
    if case == "tcc":
        source = LAB / "work" / ("sqlite3.c" if train else "bzip2-1.0.8/compress.c")
        args = [
            "-B" + str(LAB / "include" / cc / "tcc-0.9.27"),
            "-I/usr/include/x86_64-linux-gnu",
            "-c",
            source,
            "-o",
            folder / "generated.o",
        ]
    elif case.startswith("lua-"):
        cwd = LAB / "suite/benchmarks/Lua"
        name = "Json" if case == "lua-json" else "Richards"
        args = [
            "-E",
            "harness.lua",
            name if train else "DeltaBlue",
            "1",
            "100" if train else "12000",
        ]
    elif case == "sqlite":
        args = [
            "--memdb",
            "--testset",
            "main" if train else "cte,orm",
            "--size",
            "50" if train else "25",
        ]
        if verify:
            args.append("--verify")
    else:
        zstd = case.startswith("zstd")
        compress = case.endswith("-c")
        args = ["--single-thread", "--no-asyncio", "-q"] if zstd else []
        if compress:
            args += ["-3" if zstd else "-9", "-c", LAB / "inputs" / (split + ".bin")]
        else:
            args += ["-dc", folder / (split + ".packed")]
    return cwd, [binary, *args]


def args_for(folder, cc, job, exe, split, verify=True):
    """Return a working directory, command and optional stdin file."""
    if job in JQ_FILTERS:
        ids = {
            "train": ("citm_catalog.json", 2),
            "holdout": ("twitter.json", 8),
            "extra": ("recipe_book.json", 192),
        }
        name, reps = ids[split]
        query = JQ_FILTERS[job]
        path = LAB / "jq/jsonexamples" / name
        return folder, [exe, "-cS", query, *([path] * reps)], None
    if job in COMMANDS:
        wd, cmd = workload(cc, job, exe, split, folder, verify=verify)
        return wd, cmd, None
    return suite_args(folder, job, exe, split)


def prepare_task(folder, cc, job):
    if job in JQ_FILTERS:
        return
    if job in COMMANDS:
        if job.endswith("-d") and job.startswith(("bzip2-", "zstd-")):
            app = binary(cc, job)
            for split in ("train", "holdout"):
                cwd, args = workload(cc, job[:-1] + "c", app, split, folder)
                run(folder, "encode-" + split, args, cwd, output=folder / (split + ".packed"))
        return
    prepare_suite(folder, job)


def kinds(value):
    labels = {
        dict: "object",
        list: "array",
        float: "number",
        int: "number",
        str: "string",
        type(None): "null",
        bool: "boolean",
    }
    yield labels[type(value)]
    if isinstance(value, (dict, list)):
        for child in value.values() if isinstance(value, dict) else value:
            yield from kinds(child)


def evaluate(folder, cc, job, exe, split, tag, instrument=False, prefix=()):
    """Compare with an independent oracle where possible and the unmodified input.

    For non-deterministic wall-time reports check the program's own verifier.
    For deterministic programs keep one reference and compare bytes in chunks.
    """
    checking = not (job == "sqlite" and instrument and split == "train")
    wd, args, inp = args_for(folder, cc, job, exe, split, checking)
    dest = folder / "checks"
    out = run(dest, tag, [*prefix, *args], wd, inp)
    if job == "sqlite":
        if not checking:
            require("TOTAL" in out.read_text(), "SQLite training incomplete")
            return "training only"
        check = re.findall(r"^Verification Hash: ([1-9]\d* [0-9a-f]+)$", out.read_text(), re.M)
        require(len(check) == 1, "SQLite verification failed")
        return check[0]
    if job.startswith("lua-"):
        result = out.read_text()
        require(
            args[3] + ": iterations=1 average:" in result and "Total Runtime:" in result,
            "AWFY failed",
        )
        return "AWFY harness PASS " + args[3]
    if job == "tcc":
        out = folder / "generated.o"
        require(out.stat().st_size > 1024, "Empty object")
    elif job in JQ_FILTERS:
        lines = out.read_bytes().splitlines()
        require(len(lines) == len(args) - 3 and len(set(lines)) == 1, "Incomplete jq results")
        actual = json.loads(lines[0])
        src = json.loads(Path(args[3]).read_bytes())
        expected = dict(Counter(kinds(src))) if job == "jq-aggregate" else src
        require(actual == expected, "jq differs from independent Python evaluation")
    elif job in COMMANDS:
        require(out.stat().st_size > 0, "Empty compression result")
        if job.endswith("-d"):
            require(equal_files(out, LAB / "inputs" / (split + ".bin")), "Decompression failure")
    else:
        suite_result(folder, job, split, out, dest / (tag + ".err"))
    expected = dest / (split + ".reference")
    size = out.stat().st_size
    if tag == "original-" + split:
        require(not expected.exists(), "Reused oracle")
        out.replace(expected)
    else:
        require(equal_files(out, expected), f"{folder.name}/{tag} differs from the original")
        out.unlink()
    return f"{size} bytes"


TS_DIR = {
    "bc-sqrt": "Ptrdist/bc",
    "fhour": "Fhourstones",
    "gsm": "MiBench/telecomm-gsm",
    "g721": "mediabench/g721",
    "bc": "Ptrdist/bc",
    "treeadd": "Olden/treeadd",
    "pcompress": "FreeBench/pcompress2",
}


def prepare_suite(folder, job):
    where = TS / TS_DIR[job]
    if job == "bc-sqrt":
        text = (where / "sqrt.b").read_text()
        require(text.count("a<500") == 1, "Bad input")
        for split, limit in (("train", 12500), ("holdout", 25000)):
            (folder / (split + ".b")).write_text(text.replace("a<500", f"a<{limit}"))
    elif job == "fhour":
        # Other published opening positions from LLVM test-suite Fhourstones-3.1/inputs.
        (folder / "holdout.board").write_text("45461667\n35333571\n")
        (folder / "extra.board").write_text("4443333777\n")
    elif job == "gsm":
        original = (where / "large.au").read_bytes()
        off = int.from_bytes(original[4:8], "big")
        require(original[:4] == b".snd" and off >= 24, "Audio header")
        raw = original[off:]
        cut = (len(raw) // 320) * 160
        for split, pcm in [("train", raw[:cut]), ("holdout", raw[cut:])]:
            (folder / (split + ".au")).write_bytes(
                original[:8] + len(pcm).to_bytes(4, "big") + original[12:off] + pcm
            )
    elif job == "g721":
        raw = (where / "data/clinton.pcm").read_bytes()
        cut = (len(raw) // 8) * 4
        (folder / "train.pcm").write_bytes(raw[:cut])
        (folder / "holdout.pcm").write_bytes(raw[cut:])
    elif job == "bc":
        txt = (where / "primes.b").read_text()
        require(txt.count("limit = 2047;") == 1, "Prime limit")
        (folder / "holdout.b").write_text(txt.replace("limit = 2047;", "limit = 4093;"))
        (folder / "extra.b").write_text(
            txt.replace("limit = 2047;", "limit = 3079;").replace("timeloop < 30", "timeloop < 45")
        )
        sqrt = (where / "sqrt.b").read_text()
        require(sqrt.count("a<500") == 1, "Square root limit")
        (folder / "sqrt.b").write_text(sqrt.replace("a<500", "a<25000"))
    elif job == "pcompress":
        shutil.copyfile(where / "test.in", folder / "test.in")
        data = (where / "ref.in").read_bytes()
        (folder / "other.in").write_bytes(data[-131072:])
        require(
            (folder / "test.in").read_bytes() not in (folder / "other.in").read_bytes(),
            "Input overlap",
        )


def suite_args(folder, job, exe, split):
    where = TS / TS_DIR[job]
    if job == "bc-sqrt":
        return folder, [exe], folder / (split + ".b")
    if job == "fhour":
        return folder, [exe], where / "input" if split == "train" else folder / (split + ".board")
    if job == "gsm":
        return (
            folder,
            [
                exe,
                "-fps",
                "-c",
                where / "large.au" if split == "standard" else folder / (split + ".au"),
            ],
            None,
        )
    if job == "g721":
        return (
            folder,
            [exe, "-4", "-l"],
            where / "data/clinton.pcm" if split == "standard" else folder / (split + ".pcm"),
        )
    if job == "bc":
        return folder, [exe], where / "primes.b" if split == "train" else folder / (split + ".b")
    if job == "treeadd":
        return folder, [exe, "20" if split == "train" else "22"], None
    if job == "pcompress":
        return folder, [exe, "test.in" if split == "train" else "other.in"], None
    raise KeyError(job)


def suite_result(folder, job, split, out, stderr):
    import hashlib

    where = TS / TS_DIR[job]
    data = out.read_bytes()
    require(data, "No output")
    if job in ("bc", "bc-sqrt"):
        if split == "sqrt" or job == "bc-sqrt":
            val = math.isqrt((12499 if split == "train" else 24999) * 10**40)
            require(data == f"{val // 10**20}.{val % 10**20:020d}\n".encode(), "Square root oracle")
            return
        top = {"train": 2047, "holdout": 4093, "extra": 3079}[split]
        loops = 45 if split == "extra" else 30
        primes = [v for v in range(2, top + 1) if all(v % d for d in range(2, math.isqrt(v) + 1))]
        lines = [f"prime {idx} = {val}\n" for idx, val in enumerate(primes, 1)]
        require(data == "".join(lines[:2] + lines[2:] * loops).encode(), "Prime table oracle")
    expected = None
    ref = data + b"exit 0\n"
    if job == "fhour":
        require(b"score =" in data and b" pos / " in data, "Missing game result")
        if split == "train":
            expected = where / "fhourstones.reference_output"
    elif job in ("gsm", "g721"):
        if split == "standard":
            expected = where / (
                "telecomm-gsm.reference_output"
                if job == "gsm"
                else "g721encode/encode.reference_output.little-endian"
            )
    elif job == "treeadd":
        expected = where / (
            "treeadd.reference_output.small" if split == "train" else "treeadd.reference_output"
        )
    elif job == "bc":
        if split == "train":
            expected = where / "bc.reference_output"
        require(b"prime 1 = 2" in data and b"prime 2 = 3" in data, "Missing prime table")
    elif job == "pcompress":
        require(
            data == (folder / ("test.in" if split == "train" else "other.in")).read_bytes(),
            "Wrong decompressed bytes",
        )
        if split == "train":
            expected = where / "pcompress2.reference_output"
            ref = b"Compile date: today\nCompiler switches: \n" + ref
            require(
                b"Compile date: today\nCompiler switches: \n" in stderr.read_bytes(),
                "Build reference",
            )
    if expected:
        check = expected.read_bytes()
        if job in ("gsm", "bc"):
            # MD5 is required by the test-suite reference output format only.
            ref = hashlib.md5(ref, usedforsecurity=False).hexdigest().encode() + b"\n"
        require(ref == check, f"{job} {split}: differs from test-suite reference")
    return


def check_suite(folder, cc, exe, tag):
    home = LAB / "jq" / cc
    log = run(
        folder / "checks",
        "jq-test-" + tag,
        [exe, "-L", home / "tests/modules", "--run-tests", "tests/jq.test"],
        home,
    )
    r = re.search(r"(\d+) of (\d+) tests passed", log.read_text(errors="replace"))
    require(r and r.groups() == ("550", "550"), f"jq.test failed on {folder.name}/{tag}")
    return "550/550"
