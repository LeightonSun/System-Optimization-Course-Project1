"""Small shared utilities. Everything runs under a fresh output directory."""

import csv
import json
import os
import shlex
import subprocess
from pathlib import Path

LAB = Path(os.environ.get("BOLT_LAB", "/opt/data")).resolve()
TS = LAB / "suite/selected/MultiSource/Benchmarks"
FLAGS = [
    "--no-threads",
    "--reorder-blocks=ext-tsp",
    "--tsp-threshold=10",
    "--reorder-functions=cdsort",
    "--split-functions",
    "--split-all-cold",
    "--split-eh",
]
ENV = {
    k: v
    for k, v in os.environ.items()
    if k
    not in (
        "LUA_PATH",
        "LUA_CPATH",
        "BZIP2",
        "BZIP",
        "ZSTD_CLEVEL",
        "ZSTD_NBTHREADS",
        "CPATH",
        "C_INCLUDE_PATH",
        "BC_ENV_ARGS",
        "BC_LINE_LENGTH",
        "GZIP",
        "POSIXLY_CORRECT",
    )
}
ENV.update(LC_ALL="C", TZ="UTC", PYTHONDONTWRITEBYTECODE="1")


def require(ok, why):
    if not ok:
        raise RuntimeError(str(why))


def equal_files(a, b):
    """Compare actual file bytes, never timestamps or cached summaries."""
    if a.stat().st_size != b.stat().st_size:
        return False
    with a.open("rb") as left, b.open("rb") as right:
        while True:
            block = left.read(1 << 20)
            if right.read(1 << 20) != block:
                return False
            if not block:
                return True


def stamp(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]


def save(path, data):
    tmp = path.with_name(path.name + ".partial")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


def load(path):
    return (
        path.read_text(encoding="utf-8").strip()
        if path.suffix != ".json"
        else json.loads(path.read_text(encoding="utf-8"))
    )


def write(path, rows):
    require(rows, f"No data for {path}")
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def run(dest, tag, args, cwd=None, input_file=None, output=None, timeout=420, *, expected_status=0):
    dest.mkdir(exist_ok=True, parents=True)
    cwd = cwd or dest
    out = output or dest / (tag + ".log")
    err = dest / (tag + ".err")
    command = list(map(str, args))
    with (dest / "commands.txt").open("a") as log:
        stdin = f" < {shlex.quote(str(input_file))}" if input_file else ""
        print(
            f"cd {shlex.quote(str(cwd))} && {shlex.join(command)}{stdin} > {shlex.quote(str(out))} 2> {shlex.quote(str(err))}",
            file=log,
        )
    with (
        out.open("wb") as stdout,
        err.open("wb") as stderr,
        Path(input_file or os.devnull).open("rb") as src,
    ):
        p = subprocess.run(
            command, stdin=src, stdout=stdout, stderr=stderr, cwd=cwd, env=ENV, timeout=timeout
        )
    if p.returncode != expected_status:
        raise RuntimeError(
            f"{dest.name}/{tag} exited {p.returncode}: {err.read_text(errors='replace')[-750:]}"
        )
    return out
