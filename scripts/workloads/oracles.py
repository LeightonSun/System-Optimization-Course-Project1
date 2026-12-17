"""Independent reference checks for deterministic filters and interpreters."""

import gzip
import json
import re
from collections import Counter
from xml.etree import ElementTree

from scripts.common import require
from scripts.workloads.catalog import SPLITS


def lines(data):
    # GNU text utilities split on LF, including files with DOS line endings.
    require(data.endswith(b"\n"), "Expected a complete text record")
    return data[:-1].split(b"\n")


def number(value):
    return (str(value) + "\n").encode()


def python_text(key, data):
    if key == "gawk-sum":
        # Default AWK FS separates only on spaces, tabs and newline in C locale.
        return number(len(data.translate(None, b" \t\n")))
    if key == "gawk-freq":
        return number(len(set(re.findall(rb"[^ \t\n]+", data))))
    if key == "gawk-uniq":
        return b"".join(line + b"\n" for line in dict.fromkeys(lines(data)))
    if key in ("mawk", "gawk"):
        freqs = Counter(
            re.sub(rb"[^a-z]", b"", word) for word in re.findall(rb"[^ \t\n]+", data.lower())
        )
        freqs.pop(b"", None)
        maxval = max(freqs.values())
        best = min(k for k, v in freqs.items() if v == maxval)
        return b"%d %d %s %d\n" % (sum(freqs.values()), len(freqs), best, maxval)
    if key == "grep-words":
        return b"\n".join(re.findall(rb"[a-zA-Z]+", data)) + b"\n"
    if key == "grep-space":
        return number(sum(bool(re.search(rb"\s", v)) for v in lines(data)))
    if key == "grep-num-lines":
        return b"".join(
            b"%d:%s\n" % (n, v) for n, v in enumerate(lines(data), 1) if re.search(rb"[a-z]", v)
        )
    if key == "grep":
        regex = re.compile(rb"([a-z]{3,}ing|[a-z]{3,}ed)\s", re.I)
        return number(sum(bool(regex.search(v)) for v in lines(data)))
    if key == "sed":
        return b"".join(
            re.sub(rb"\s+", b" ", re.sub(rb"[A-Za-z]{5,}", rb"[\g<0>]", v)) + b"\n"
            for v in lines(data)
        )
    if key == "bash":
        selected = [v for v in lines(data) if b"ing" in v]
        return b"%d %d\n" % (len(selected), sum(map(len, selected)))
    patterns = {
        "sed-lines": rb"^[A-Z]",
        "sed-empty": rb"^.",
        "sed-clean": rb"^\S",
        "sed-keep": rb"\s",
    }
    match = re.compile(patterns[key]).search
    return b"".join(v + b"\n" for v in lines(data) if match(v))


def math_reference(job, split, src):
    i = SPLITS.index(split)
    if job in ("dc", "gnu-bc-sum"):
        lengths = [len(row) for row in src.with_suffix(".txt").read_bytes().splitlines()]
        if job == "dc":
            return number(sum(n * n for n in lengths))
        return number(sum(lengths))
    if job == "gnu-bc-primes":
        n = (3000, 18000, 16400)[i]
        prime = bytearray([1]) * n
        for k in range(2, 1 + int(n**0.5)):
            if prime[k]:
                for j in range(k * k, n, k):
                    prime[j] = 0
        return b"".join(number(k) for k in range(2, n) if prime[k])
    if job == "gnu-bc-poly":
        n = (15000, 200000, 160000)[i]
        return number(n * (n + 1) * (2 * n + 1) // 2 + n * (n + 1) + n)
    if job == "gnu-bc-fib":

        def fib(n):
            if n == 0:
                return 0, 1
            a, b = fib(n // 2)
            c, d = a * (2 * b - a), a * a + b * b
            return (d, c + d) if n & 1 else (c, d)

        return b"".join(number(fib((2800, 3600, 3150)[i] + q)[0]) for q in range((6, 36, 30)[i]))
    require(job == "gnu-bc-amort", "Unknown arithmetic task")
    # GNU bc keeps four fractional digits because the rate has scale 4.
    count, term, rate = ((60, 360, 45), (400, 300, 50), (360, 240, 40))[i]
    text = []
    for j in range(count):
        balance = (100000 + j * 10) * 10000
        for _ in range(term):
            balance = balance * (10000 + rate) // 10000 - 500 * 10000
        text.append(f"{balance // 10000}.{balance % 10000:04d}\n")
    return "".join(text).encode("ascii")


def oracle(task, split, src, result):
    require(result.stat().st_size > 0, f"Empty output for {task.key}/{split}")
    check = "original bytes"
    if task.app in ("gawk", "mawk", "grep", "sed", "bash"):
        require(
            python_text(task.key, src.read_bytes()) == result.read_bytes(),
            f"Python text reference mismatch for {task.key}/{split}",
        )
        check = "Python text + bytes"
    elif task.app in ("gnu-bc", "dc"):
        digits = result.read_bytes().replace(b"\\\n", b"")
        require(
            math_reference(task.key, split, src) == digits,
            f"Independent arithmetic check failed for {task.key}/{split}",
        )
        check = "Python arithmetic + bytes"
    elif task.app in ("json-c", "jansson", "yajl"):
        require(
            json.loads(src.read_bytes()) == json.loads(result.read_bytes()),
            f"JSON roundtrip failed for {task.key}/{split}",
        )
        check = "JSON roundtrip + bytes"
    elif task.app == "gzip":
        require(gzip.decompress(result.read_bytes()) == src.read_bytes(), "gzip roundtrip failed")
        check = "gzip roundtrip + bytes"
    elif task.app in ("mujs", "quickjs", "duktape"):
        mark = {"train": "Richards ok 2", "holdout": "DeltaBlue ok 6", "extra": "RayTrace ok 6"}[
            split
        ]
        require(result.read_text().strip() == mark, f"Octane failed for {task.key}/{split}")
        check = "Octane self-check + bytes"
    elif task.app == "libxml2" or task.key == "cmark-llvm-xml":
        ElementTree.parse(result)
        check = "well-formed XML + bytes"
    elif task.app == "qpdf":
        require("qpdf" in json.loads(result.read_bytes()), "Missing PDF object section")
        check = "PDF JSON envelope + bytes"
    elif task.app == "qbsort":
        # The listing contains the input, bubble sort and quicksort in that order.
        rows = [json.loads(row) for row in re.findall(rb"\[[0-9, ]+\]", result.read_bytes())]
        values = [json.loads(row) for row in src.read_bytes().splitlines() if row.strip()]
        require(len(values) * 3 == len(rows), "Incomplete qbsort output")
        for idx, row in enumerate(values):
            expected = sorted(row)
            require(
                rows[3 * idx + 1 : 3 * idx + 3] == [expected, expected], "Sorting result mismatch"
            )
        check = "Python sorted + bytes"
    elif task.app == "graphviz":
        blob = result.read_bytes()
        require(blob.startswith(b"graph ") and blob.rstrip().endswith(b"stop"), "Incomplete graph")
        check = "graph envelope + bytes"
    return check
