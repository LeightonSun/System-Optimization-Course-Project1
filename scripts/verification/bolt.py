"""Common invariants for the real BOLT test. Standard library only (Python >=3.11)."""

from __future__ import annotations

import os
import re
import struct
import subprocess
import sys
from pathlib import Path

from scripts.common import (
    ENV,
    FLAGS,
    equal_files,
    load,
    require,
    run,
    stamp,
)
from scripts.revision import REV as REV
from scripts.workloads.catalog import binary

TOOLROOT = Path(os.environ.get("BOLT_TOOLROOT", "/opt/tools"))
STOCK = Path(os.environ.get("BOLT_STOCK", TOOLROOT / "official/bin/llvm-bolt")).resolve()
NEW = Path(os.environ.get("BOLT_NEW", TOOLROOT / "build/bin/llvm-bolt")).resolve()
OPTIONS = [*FLAGS, "--bolt-info=0", "--dyno-stats"]
ENABLE = "--inline-hot-leaves"


def preflight():
    require(
        sys.platform == "linux" and os.uname().machine == "x86_64",
        "Use native x86-64 Linux or the supplied linux/amd64 Docker image",
    )
    for tool, enabled in [(STOCK, False), (NEW, True)]:
        require(tool.is_file(), f"Missing {tool}. See README.md or run the Docker image.")
        v = subprocess.check_output([tool, "--version"], env=ENV, text=True)
        require(
            f"BOLT revision {REV}" in v.splitlines(),
            f"Wrong revision for {tool} (expected {REV}): {v}",
        )
        help_text = subprocess.check_output([tool, "--help"], env=ENV, text=True)
        require((ENABLE in help_text) == enabled, f"Wrong tool role: {tool}")
    require(not equal_files(STOCK, NEW), "Control and treatment tools are identical")


def sections(path):
    """Compare names, addresses, flags and all file-backed executable bytes."""
    data = path.read_bytes()
    require(data[:6] == b"\x7fELF\x02\x01", f"Expected little-endian ELF64: {path}")
    (off,) = struct.unpack_from("<Q", data, 40)
    size, n, names = struct.unpack_from("<HHH", data, 58)
    require(n and size >= 64 and 0 < names < n, f"Bad section table: {path}")
    (table,) = struct.unpack_from("<Q", data, off + names * size + 24)
    parts = []
    text = hot = 0
    for i in range(n):
        name, kind, flags, addr, start, length = struct.unpack_from("<IIQQQQ", data, off + i * size)
        if not (flags & 4) or kind == 8:
            continue
        key = data[table + name : data.index(b"\0", table + name)]
        require(start + length <= len(data), "Truncated ELF section")
        parts.append((key, addr, length, flags, data[start : start + length]))
        if key.startswith(b".text"):
            text += length
        if key == b".text":
            hot += length
    require(hot > 0, f"No .text in {path}")
    return parts, text, hot


def sites(path, targets):
    # Only direct calls, never a tail jmp or an indirect call. objdump receives
    # the exact timed ELF. Reject decoration such as foo@plt and foo+offset.
    dump = subprocess.check_output(["objdump", "-dw", path], text=True, env=ENV, errors="replace")
    # BOLT appends /N and sometimes (*N) to local names. Objdump uses the
    # original ELF spelling. Keep the BOLT name in the result table.
    spellings = {name: re.sub(r"/\d+(?:\(\*\d+\))?$", "", name) for name in targets}
    require(len(set(spellings.values())) == len(targets), "Ambiguous local callee names")
    return {
        name: len(
            re.findall(r"\bcallq?\s+[a-fA-F0-9]+\s+<" + re.escape(symbol) + r">\s*$", dump, re.M)
        )
        for name, symbol in spellings.items()
    }


def program(folder, tag):
    note = load(folder / "verified.json")
    exe = folder / tag
    require(note["variants"][tag]["stamp"] == stamp(exe), f"{exe} has changed")
    return exe


def make(folder, tag, tool, data, options=(), baseline=OPTIONS, detailed=False, *, source=None):
    app = source if source is not None else binary(*folder.name.split("-", 1))
    exe = folder / tag
    cmd = [tool, app, *baseline, *options]
    if data is not None:
        cmd.append(f"--data={data}")
    if detailed:
        cmd.append("-v=1")
    run(folder, tag, [*cmd, "-o", exe])
    log = (folder / (tag + ".log")).read_text()
    errors = (folder / (tag + ".err")).read_text(errors="replace")
    require(
        not re.search(
            r"BOLT-ERROR|[1-9]\d* functions? .*stale profile|invalid profile data detected",
            log + errors,
        ),
        f"Profile or optimizer error in {folder.name}/{tag}",
    )
    require(
        REV in log and "enabling relocation mode" in log,
        f"Not a relocated build with revision {REV}",
    )
    _, text, hot = sections(exe)
    info = dict(text=text, hot=hot, stamp=stamp(exe))
    stats = re.search(r"inlined (\d+) calls at (\d+) call sites in (\d+) iteration", log)
    info.update(
        calls=int(stats[1]) if stats else 0,
        sites=int(stats[2]) if stats else 0,
        iters=int(stats[3]) if stats else 0,
    )
    if data is not None and "--dyno-stats" in baseline:
        for label, field in [("executed instructions", "ins"), ("all function calls", "dyn_calls")]:
            vals = re.findall(r"^\s*(\d+)\s*:\s*" + label + r"\b", log, re.M)
            require(len(vals) >= 2, f"No DynoStats for {folder.name}/{tag}")
            info["input_" + field], info[field] = int(vals[0]), int(vals[-1])
    info["leaves"] = re.findall(
        r"^BOLT-INFO: hot leaf (.*?), calls (\d+), estimated cost (\d+)$", log, re.M
    )
    info["warnings"] = [
        x
        for x in (log + errors).splitlines()
        if "BOLT-WARNING" in x or "could not be optimized" in x or "was ignored" in x
    ]
    return info
