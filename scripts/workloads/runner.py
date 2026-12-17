"""Shared executable, verification, and timing interfaces for all tasks."""

from pathlib import Path

from scripts.common import LAB, equal_files, load, require, run, stamp
from scripts.verification.bolt import program
from scripts.workloads import fixtures
from scripts.workloads.catalog import (
    COMPILERS,
    DOCUMENTS,
    HITS,
    JOBS,
    SPLITS,
    input_suffix,
)
from scripts.workloads.oracles import oracle


class Suite:
    splits = SPLITS

    def __init__(self, home=None):
        self.home = Path(home or LAB).resolve()
        self.inputs = self.home / "inputs"
        self.profiles = self.home / "profiles"
        self.hits = HITS

    def binary(self, cc, job):
        require(cc in COMPILERS, "Unrecognized compiler")
        return self.home / "bin" / cc / JOBS[job].app

    def invocation(self, job, exe, split):
        require(split in self.splits, "Unknown input split")
        t = JOBS[job]
        args = [a.replace("{split}", split) for a in t.args]
        suffix = input_suffix(t, split)
        stdin = (self.inputs / f"{split}.{suffix}") if suffix else None
        return self.inputs, [exe, *args], stdin

    def evaluate(self, folder, cc, job, exe, split, tag, instrument=False, prefix=()):
        if split == "jq.test":
            return fixtures.check_suite(folder, cc, exe, tag)
        if JOBS[job].fixture:
            return fixtures.evaluate(folder, cc, job, exe, split, tag, instrument, prefix)
        cwd, args, stdin = self.invocation(job, exe, split)
        checks = folder / "checks"
        # grep documents status 1 for an empty match set. Reymont has no
        # matching English suffixes. python_text also requires the exact count.
        status = int(job == "grep" and split == "extra")
        path = run(checks, tag, [*prefix, *args], cwd, stdin, expected_status=status)
        reference = checks / ("original-" + split + ".log")
        if tag == "original-" + split:
            check = oracle(JOBS[job], split, stdin, path)
            (checks / (split + ".check")).write_text(check)
        else:
            require(equal_files(reference, path), f"Output mismatch in {folder.name}/{tag}")
            check = (checks / (split + ".check")).read_text()
            path.unlink()
        return f"{check} ({reference.stat().st_size} B, exit {status})"

    def checked(self, folder, cc, job, exe, tag, refs):
        rows = []
        for split, want in refs.items():
            got = self.evaluate(folder, cc, job, exe, split, tag + "-" + split)
            require(want == got, f"Check mismatch in {folder.name}/{tag}/{split}")
            rows.append(dict(case=folder.name, variant=tag, split=split, result=got))
        return rows

    def pair(self, folder, split, *, reference="stock"):
        cc, job = folder.name.split("-", 1)
        meta = load(folder / "verified.json")
        require(
            meta["input"] == stamp(self.binary(cc, job))
            and meta["profile"] == stamp(folder / "train.fdata"),
            "Program or profile changed",
        )
        require(
            split in meta["references"] and split != "train",
            "Timing requires an independently checked non-training input",
        )
        ref = (
            folder
            / "checks"
            / (f"{split}.reference" if JOBS[job].fixture else f"original-{split}.log")
        )
        require(ref.stat().st_size > 0, "No reference output")
        invocations = []
        require(reference in ("stock", "old04", "old08"), "Unexpected reference executable")
        for tag in (reference, "hot01"):
            exe = program(folder, tag)
            if JOBS[job].fixture:
                cwd, args, stdin = fixtures.args_for(folder, cc, job, exe, split)
            else:
                cwd, args, stdin = self.invocation(job, exe, split)
            invocations.append((cwd, ["--expect-stdout", ref, *args], stdin))
        return invocations


def document_input(task):
    require(task.key in DOCUMENTS, f"Not a document test: {task.key}")
    return "documents.json" if task.app == "json-c" else "documents.md"


class DocumentSuite(Suite):
    """Retain initial profiles and invocations. Replace only the held-out file."""

    def invocation(self, job, exe, split):
        cwd, args, stdin = super().invocation(job, exe, split)
        if split == "holdout":
            require(stdin is not None and len(args) > 0, "Expected a text filter")
            stdin = self.home / "documents" / document_input(JOBS[job])
        return cwd, args, stdin
