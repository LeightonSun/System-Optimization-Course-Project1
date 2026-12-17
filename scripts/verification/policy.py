"""Cross-check the actual selector against exhaustive search in tiny real ELFs."""

import random
import re

from scripts.common import equal_files, require, run, write
from scripts.verification.bolt import ENABLE, NEW, STOCK, sites

# x86-64 instruction bytes before RET and the resulting charge per 5-byte call.
BODIES = {
    1: ["movl %edi, %eax"],
    5: ["movabsq $0x11223344556677, %rax"],
    6: ["movq 288(%rdi), %rdx", "addq $1, %rdx"],
    7: ["movabsq $0x11223344556677, %rax", "incl %eax"],
    8: ["movabsq $0x11223344556677, %rax", "addq %rdi, %rax"],
}


def fixture(folder, data):
    asm, counts = [".text"], []

    def function(name, body, entries):
        asm.extend(
            [
                f".globl {name}",
                f".type {name},@function",
                name + ":",
                *body,
                "ret",
                f".size {name}, .-{name}",
            ]
        )
        counts.append(f"0 [unknown] 0 1 {name} 0 0 {entries}")

    ins = 0
    for i, (n, freq, charge) in enumerate(data):
        name = "_start" if not i else f"worker{i}"
        function(name, [f"call leaf{i}"] * n, freq)
        ins += (n + 1) * freq
    for i, (n, freq, charge) in enumerate(data):
        body = BODIES[charge]
        function(f"leaf{i}", body, n * freq)
        ins += (1 + len(body)) * n * freq
    (folder / "model.s").write_text("\n".join(asm) + "\n")
    (folder / "model.fdata").write_text("\n".join(counts) + "\n")
    run(folder, "assemble", ["as", "--64", "model.s", "-o", "model.o"])
    run(folder, "link", ["ld", "--emit-relocs", "-o", "model", "model.o"])
    return ins


def reference(data, ins):
    best = (0, 0, 0)
    for mask in range(1, 1 << len(data)):
        picked = [row for i, row in enumerate(data) if mask & (1 << i)]
        cost = sum(n * size for n, freq, size in picked)
        if cost > 256 or any(
            n * freq * (500 if size > 5 else 1000) < ins for n, freq, size in picked
        ):
            continue
        calls = sum(n * freq for n, freq, size in picked)
        # Lower mask drops the last-in-address-order callee first on a tie.
        best = max(best, (calls, -cost, -mask))
    calls, negcost, negmask = best
    mask = -negmask
    return {
        f"leaf{i}": (n * freq, n * size)
        for i, (n, freq, size) in enumerate(data)
        if mask & (1 << i)
    }


def precedence(root, folder):
    """Both orders of every explicit inliner option must retain stock behavior."""
    configs = [
        "--inline-ap",
        "--inline-ap=0",
        "--inline-all",
        "--inline-all=0",
        "--inline-small-functions",
        "--inline-small-functions=0",
        "--inline-small-functions-bytes=8",
        "--force-inline=leaf1",
        "--skip-inline=leaf0",
        "--no-inline",
        "--no-inline=0",
        "--inline-limit=0",
        "--inline-limit=1",
        "--inline-max-iters=0",
        "--inline-ignore-cfi=1",
        "--inline-ignore-leaf-cfi=0",
    ]
    rows = []
    for i, flag in enumerate(configs):
        base = [
            "model",
            "--data=model.fdata",
            "--no-threads",
            "--lite=0",
            "--bolt-info=0",
            "-v=1",
            "-o",
        ]
        run(folder, f"old{i}", [STOCK, *base, "upstream", flag])
        for order, flags in [("first", [ENABLE, flag]), ("last", [flag, ENABLE])]:
            log = run(folder, f"new{i}-{order}", [NEW, *base, "patched", *flags])
            require(
                "explicit inlining options take precedence" in log.read_text(),
                f"New option active under {flag}",
            )
            require(
                equal_files(folder / "upstream", folder / "patched"),
                f"Legacy option changed: {flag} {order}",
            )
            rows.append(dict(option=flag, new_option_position=order, byte_equal=1))
    write(root / "options.csv", rows)
    print(f"Precedence PASS. {len(rows)} explicit option and order checks.")


def policy(root, total=40):
    work = root / "policy"
    work.mkdir()
    rng = random.Random(20261216)
    rows = []
    special = [
        [(32, 100, 8), (16, 150, 8), (16, 130, 8), (33, 300, 8), (16, 130, 8)],
        [(32, 100, 8), (32, 100, 7)],  # prefer smaller cost
        [(32, 100, 8), (32, 100, 8)],  # then prefer earlier address
        [(1, 1, 1), (40, 200, 8)],  # no eligible group
        [(2, 100, 5), (3, 100, 1)],  # all fit
        [(1, 1, 5), (1, 1, 6), (2, 1, 6), (1, 245, 1)],  # 998 instructions
        [(1, 1, 5), (1, 1, 6), (2, 1, 6), (1, 246, 1)],  # 1002 instructions
    ]
    for index in range(total):
        data = (
            special[index]
            if index < len(special)
            else [
                (rng.randint(1, 40), rng.choice([1, 10, 20, 40, 80, 160]), rng.choice(list(BODIES)))
                for _ in range(rng.randint(4, 10))
            ]
        )
        folder = work / f"case-{index:02}"
        folder.mkdir()
        ins = fixture(folder, data)
        expected = reference(data, ins)
        log = run(
            folder,
            "opt",
            [
                NEW,
                "model",
                "--data=model.fdata",
                ENABLE,
                "-v=1",
                "--no-threads",
                "--lite=0",
                "--dyno-stats",
                "--bolt-info=0",
                "-o",
                "result",
            ],
        )
        output = log.read_text()
        raw = re.findall(r"hot leaf (leaf\d+), calls (\d+), estimated cost (\d+)", output)
        actual = {name: (int(freq), int(cost)) for name, freq, cost in raw}
        require(
            actual == expected and len(raw) == len(actual),
            f"Policy case {index}: {data} actual={actual}, expected={expected}",
        )
        counted = re.search(r"^\s*(\d+)\s*:\s*executed instructions", output, re.M)
        require(counted and int(counted[1]) == ins, f"Incorrect source model in {folder}")
        remaining = {
            f"leaf{i}": (0 if f"leaf{i}" in expected else n)
            for i, (n, freq, size) in enumerate(data)
        }
        require(
            sites(folder / "result", remaining) == remaining,
            f"Partial or incorrect inlining in case {index}",
        )
        rows.append(
            dict(
                fixture=index,
                groups=len(data),
                subsets=1 << len(data),
                accepted=len(actual),
                calls=sum(item[0] for item in actual.values()),
                cost=sum(item[1] for item in actual.values()),
                exhaustive_match=1,
            )
        )
    if total >= 5:
        precedence(root, work / "case-04")
    write(root / "policy.csv", rows)
    print(f"Selection PASS. {total} ELF fixtures, {sum(r['subsets'] for r in rows)} subsets.")
