"""Check the source revision used by the tools, the image and the reports."""

import json
import os
import re
from pathlib import Path


def expected_revision(pin, host=None):
    """An optional host pin must match the pin bundled in an offline image."""
    rev = pin.read_text(encoding="ascii").strip()
    if not re.fullmatch("[0-9a-f]{40}", rev):
        raise ValueError(f"Expected a full LLVM commit in {pin}")
    if host is not None and rev != host:
        raise ValueError(f"LLVM revision mismatch. Image {rev}, launcher {host!r}")
    return rev


REV = expected_revision(
    Path(__file__).resolve().parents[1] / "llvm-revision.txt",
    os.environ.get("BOLT_EXPECTED_REV"),
)


def check_metadata(path):
    meta = json.loads(path.read_text(encoding="utf-8-sig"))
    if meta.get("revision") != REV:
        raise ValueError(
            f"Wrong LLVM revision in {path}. Expected {REV}, got {meta.get('revision')!r}"
        )
    return meta


def check_report(folder):
    """Reject mixed runs, even if only one batch was copied from a different build."""
    run = check_metadata(folder / "run.json")
    for plan in sorted(folder.glob("*/plan.json")):
        check_metadata(plan)
    return run
