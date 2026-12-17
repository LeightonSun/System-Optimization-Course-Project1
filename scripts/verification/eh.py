"""Safety check on two independently compiled Linux C++ exception-handling fixtures."""

from scripts.common import equal_files, load, require, run, write
from scripts.verification.bolt import ENABLE, NEW, OPTIONS, STOCK, TOOLROOT, sites


def oracle(n):
    total = caught = 0
    for x in range(n):
        total = ((total ^ (x * 5 + 7)) + x * 3 + 1) & 0xFFFFFFFF
        if (x & 1023) == 7:
            total ^= x + 9
            caught += 1
    return f"{total} {caught}"


def eh_test(root):
    rows = []
    for family in ("gcc", "clang"):
        w = root / (family + "-eh")
        w.mkdir()
        app = TOOLROOT / "fixtures" / (family + "-eh")
        require(
            app.is_file(), f"Build fixtures with bash scripts/verification/eh/build.sh {app.parent}"
        )
        profile = w / "eh.fdata"
        lib = STOCK.parents[1] / "lib/libbolt_rt_instr.a"
        run(
            w,
            "instrument",
            [
                STOCK,
                app,
                "--instrument",
                "--no-threads",
                f"--runtime-instrumentation-lib={lib}",
                f"--instrumentation-file={profile}",
                "-o",
                w / "train",
            ],
        )
        require(
            load(run(w, "training", [w / "train", "40000"])) == oracle(40000),
            "Instrumented C++ exception test failed",
        )
        for tag, tool, opts in (("stock", STOCK, []), ("plain", NEW, []), ("hot01", NEW, [ENABLE])):
            run(w, tag, [tool, app, *OPTIONS, "-v=1", f"--data={profile}", *opts, "-o", w / tag])
        require(equal_files(w / "stock", w / "plain"), "Default C++ fixture changed")
        names = ["hot_step", "protected_step", "raise_value"]
        before, after = [sites(w / tag, names) for tag in ("stock", "hot01")]
        require(
            before["hot_step"] > 0
            and after["hot_step"] == 0
            and all(before[k] == after[k] > 0 for k in names[1:]),
            f"Unexpected EH decision {family} before={before} after={after}",
        )
        for n in (0, 8, 40000, 130009):
            expected = oracle(n)
            for tag, exe in (("original", app), ("stock", w / "stock"), ("hot01", w / "hot01")):
                got = load(run(w, f"check-{tag}-{n}", [exe, str(n)]))
                require(got == expected, f"Wrong EH result on {family}/{tag}, n={n}: {got}")
            rows.append(
                dict(
                    compiler=family,
                    iterations=n,
                    result=expected,
                    expanded=before["hot_step"],
                    protected_calls=after["protected_step"],
                    throws_kept=after["raise_value"],
                    matched=1,
                )
            )
    write(root / "exceptions.csv", rows)
    print("Exception handling PASS. Both compilers, 4 inputs each, protected calls retained.")
