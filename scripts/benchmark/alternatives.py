"""Comparison with two *separate* upstream policies, outside the main gate."""

from scripts.benchmark.measure import measure
from scripts.common import equal_files, load, require, save, write
from scripts.verification.bolt import ENABLE, NEW, STOCK, make


def alternatives(root, pairs, cpu, seed, *, suite, selected):
    # Same training profile, identical existing layout options. The first policy
    # is stock --inline-small-functions. The second uses an 8-byte site cap and
    # one pass with profile adjustment, without the new group filter or budget.
    policies = {
        "old04": ["--inline-small-functions"],
        "old08": [
            "--inline-small-functions",
            "--inline-small-functions-bytes=8",
            "--inline-max-iters=1",
            "--inline-ignore-leaf-cfi=0",
            "--inline-ap",
        ],
    }
    cases = selected
    checked = suite.checked
    summary, checks = [], []
    for key in cases:
        folder = root / key
        cc, job = key.split("-", 1)
        note = load(folder / "verified.json")
        ref = note["variants"]["stock"]
        app = suite.binary(cc, job)
        for tag, args in policies.items():
            info = make(folder, tag, STOCK, folder / "train.fdata", args, detailed=True, source=app)
            make(
                folder,
                "combo",
                NEW,
                folder / "train.fdata",
                [ENABLE, *args],
                detailed=True,
                source=app,
            )
            require(
                equal_files(folder / tag, folder / "combo"), f"Legacy output changed: {key}/{tag}"
            )
            (folder / "combo").unlink()
            checks.extend(checked(folder, cc, job, folder / tag, tag, note["references"]))
            note["variants"][tag] = info
            summary.append(
                dict(
                    case=key,
                    policy=tag,
                    flags=" ".join(args),
                    combination_equal=1,
                    sites=info["sites"],
                    calls=info["calls"],
                    text_delta=info["text"] - ref["text"],
                    estimated_instructions_removed=ref["ins"] - info["ins"],
                )
            )
        save(folder / "verified.json", note)
    write(root / "alternatives.csv", summary)
    write(root / "alternative-checks.csv", checks)
    print(f"Alternatives PASS. {len(summary)} configurations, {len(checks)} output checks.")
    for offset, tag in enumerate(policies):
        # Direct comparison: the stock tool uses this named upstream
        # inlining policy. The other executable uses the new option alone.
        targets = [(k, "holdout") for k in cases]
        custom = {(k, s): suite.pair(root / k, s, reference=tag) for k, s in targets}
        measure(
            root,
            root / tag,
            targets,
            pairs or 192,
            cpu,
            seed + 11 + offset,
            invocations=custom,
            reference=tag,
        )
