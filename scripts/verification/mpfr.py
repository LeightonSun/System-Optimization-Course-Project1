#!/usr/bin/env python3
"""Check an MPFR-enabled rebuild of gawk separately from the timed suite."""

import subprocess

from scripts.benchmark.measure import metadata
from scripts.common import ENV, read, require, save, write
from scripts.verification.bolt import preflight
from scripts.verification.matrix import matrix
from scripts.workloads.catalog import TASKS, keys
from scripts.workloads.runner import Suite


class MPFR(Suite):
    def __init__(self, base):
        super().__init__()
        self.variants = base.resolve() if base else self.home / "mpfr"
        self.profiles = self.variants / "profiles"
        self.hits = set()

    def binary(self, cc, job):
        return self.variants / cc / "gawk"


def validate(root, opt):
    root.mkdir()
    preflight()
    suite = MPFR(None)
    selected = keys([t for t in TASKS if t.app == "gawk"])
    versions = []
    for cc in ("gcc", "clang"):
        for name, exe in (
            ("primary", Suite().binary(cc, "gawk")),
            ("mpfr", suite.binary(cc, "gawk")),
        ):
            version = subprocess.check_output([exe, "--version"], text=True, env=ENV).splitlines()[
                0
            ]
            needed = subprocess.check_output(["readelf", "-d", exe], text=True, env=ENV)
            require(("libmpfr.so" in needed) == (name == "mpfr"), f"Bad MPFR linkage: {cc}/{name}")
            probe = subprocess.check_output(
                [exe, 'BEGIN { print ("mpfr_version" in PROCINFO) }'], text=True, env=ENV
            ).strip()
            require(probe == str(int(name == "mpfr")), f"gawk metadata: {cc}/{name}")
            versions.append(dict(compiler=cc, configuration=name, version=version, mpfr=probe))
    write(root / "versions.csv", versions)
    save(root / "run.json", dict(metadata(), mode="gawk-check", frozen=opt.frozen))
    matrix(root, selected, opt.jobs, opt.frozen, suite=suite)
    data = read(root / "matrix.csv")
    same = sum(int(r["on_equal"]) for r in data)
    info = dict(
        combinations=len(selected),
        unchanged=same,
        checks=len(read(root / "correctness.csv")),
        compatibility=len(read(root / "compatibility.csv")),
    )
    require(
        len(data) == len(selected)
        and same == len(selected)
        and info["checks"] == 12 * len(selected),
        "Incomplete MPFR check",
    )
    save(root / "summary.json", info)
    report = [
        "# GNU gawk 构建选项复核",
        "",
        f"在开启 MPFR 的构建上，{same} 个任务与编译器组合的开启选项产物与官方 BOLT 逐字节一致。",
        f"通过 {info['checks']} 项输出比较和 {info['compatibility']} 项已有选项对照。这批属于单独的构建敏感性检查，不计入主实验。",
        "",
        "[编译特征](versions.csv) · [对照结果](matrix.csv) · [输出检查](correctness.csv) · [兼容性](compatibility.csv)",
    ]
    (root / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("MPFR check PASS", info)
    return info
