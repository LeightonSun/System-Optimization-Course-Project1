"""Validate and stage the entire workload catalog for a network-free image."""

import shutil
import subprocess
import sys
from pathlib import Path

from scripts.common import require, write
from scripts.workloads.catalog import TASKS, inputs_for, keys, task


def collect(src, dest):
    data = src / "data"
    manifest = []
    copied = set()
    for flavor, tasks, sub in [
        ("default", TASKS, Path(".")),
        ("mpfr", [t for t in TASKS if t.app == "gawk"], Path("mpfr")),
    ]:
        for case in keys(tasks):
            cc, job = case.split("-", 1)
            app = task(case).app
            exe = (Path("bin") if flavor == "default" else sub) / cc / app
            profile = sub / "profiles" / (case + ".fdata")
            for rel in (exe, profile):
                if rel in copied:
                    continue
                path = data / rel
                require(path.is_file() and not path.is_symlink() and path.stat().st_size, path)
                if rel == exe:
                    info = subprocess.check_output(["readelf", "-SW", path], text=True)
                    require(
                        ".symtab" in info and ".rela.text" in info,
                        f"Missing symbols or relocations: {path}",
                    )
                target = dest / "data" / rel
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(path, target)
                target.chmod(0o755 if rel == exe else 0o644)
                copied.add(rel)
            manifest.append(
                dict(
                    case=case,
                    flavor=flavor,
                    program=str(exe),
                    bytes=(data / exe).stat().st_size,
                    profile=str(profile),
                    inputs=" ".join(inputs_for(job)),
                )
            )
    write(dest / "data/manifest.csv", manifest)
    for name in [
        "fonts",
        "plots",
        "licenses",
        "sources/packages",
        *("data/" + k for k in ("inputs", "work", "suite", "include", "jq", "documents", "tools")),
    ]:
        shutil.copytree(
            src / name,
            dest / name,
            symlinks=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    for archive in (src / "sources").iterdir():
        if archive.is_file() and not archive.is_symlink():
            shutil.copyfile(archive, dest / "sources" / archive.name)
    print(f"Collected {len(manifest)} cases, {len(copied) - len(manifest)} binaries")


if __name__ == "__main__":
    collect(*map(Path, sys.argv[1:]))
