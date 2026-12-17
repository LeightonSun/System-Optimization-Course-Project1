#!/usr/bin/env python3
"""Prepare a held-back corpus from the eight other LLVM documentation trees."""

from __future__ import annotations

import argparse
import csv
import io
import json
import subprocess
import tarfile
from pathlib import Path

from scripts.revision import REV as REVISION

# llvm/docs and clang/docs were used during development. Do not sample them.
TREES = ("bolt", "clang-tools-extra", "flang", "libcxx", "lld", "lldb", "mlir", "openmp")


def materialize(repo, out):
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Use an empty directory")
    sources = {}
    docs = [f"{name}/docs" for name in TREES]
    listing = subprocess.check_output(
        ["git", "-C", repo, "ls-tree", "-r", "-z", "--name-only", REVISION, "--", *docs]
    )
    selected = [p.decode() for p in listing.split(b"\0") if p.endswith(b".md")]
    if not selected or any(s.split("/")[0] not in TREES for s in selected):
        raise ValueError("Incomplete documentation snapshot")
    # Restrict archive extraction to regular Markdown documents. Nothing
    # from the input repository is executed or written to the checkout.
    raw = subprocess.check_output(
        ["git", "-C", repo, "archive", "--format=tar", REVISION, "--", *selected]
    )
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        for member in archive:
            if not member.isfile() or not member.size:
                continue
            if member.name not in selected:
                raise ValueError(member.name)
            sources[member.name] = archive.extractfile(member).read()
    if {p.split("/")[0] for p in sources} != set(TREES):
        raise ValueError("Missing project")
    with (out / "files.csv").open("w", encoding="utf-8", newline="") as fp:
        w = csv.writer(fp, lineterminator="\n")
        w.writerow(["path", "bytes"])
        for name in sorted(sources):
            w.writerow([name, len(sources[name])])
    text = b"\n\n".join(sources[k].rstrip(b"\n") for k in sorted(sources)) + b"\n"
    if b"\0" in text:
        raise ValueError("Cannot treat binary files as text")
    (out / "documents.md").write_bytes(text)
    # Same per-line representation as in the main json-c-pairs task.
    records = [[len(line), len(line.split())] for line in text[:-1].split(b"\n")]
    (out / "documents.json").write_bytes(
        json.dumps(records, separators=(",", ":")).encode("ascii") + b"\n"
    )
    print(len(sources), "documents", len(text), "bytes", len(records), "lines", out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo", type=Path, help="A local Git repository containing the fixed revision")
    p.add_argument("out", type=Path)
    args = p.parse_args()
    materialize(args.repo.resolve(), args.out.resolve())


if __name__ == "__main__":
    main()
