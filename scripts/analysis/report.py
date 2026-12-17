"""Render a standalone report after cross-checking the exported evidence."""

from scripts.analysis.plots import draw, label
from scripts.common import load, read


def render(root, s):
    meta = load(root / "run.json")
    captions = draw(root, meta)
    modes = {
        "run": "完整矩阵与性能测量",
        "quick": "快速流程检查",
        "documents": "独立文档输入",
        "verify": "完整正确性验证",
    }
    rows = read(root / "matrix.csv")
    lines = [
        "# BOLT 热叶函数内联实验",
        "",
        f"**{modes[meta['mode']]}**　{meta['utc']}",
        "",
        f"LLVM 提交 `{meta['revision']}`，CPU 为 {meta['model']}。训练方式为"
        + ("读取固定插桩记录。" if meta["frozen"] else "在本次运行中重新插桩采集。"),
        "",
        "## 正确性与触发范围",
        "",
        f"共验证 {s['matrix']} 个编译器与任务组合。{s['changed']} 个触发内联，"
        f"{s['matrix'] - s['changed']} 个在开启选项后与官方 BOLT 的整个 ELF 逐字节一致。"
        f"通过 {s['correctness']} 次功能检查、{s['compatibility']} 次选项兼容性比较。"
        f"触发的组合合计移除 {sum(int(r['sites']) for r in rows)} 个静态调用点，同一程序在不同任务下分别计数。",
        "",
        "[任务](tasks.csv) · [机器码变化](matrix.csv) · [功能检查](correctness.csv) · [选项对照](compatibility.csv) · [选择记录](training.csv) · [内联目标](leaves.csv)",
    ]
    if (root / "mpfr").exists():
        mp = load(root / "mpfr/summary.json")
        lines += [
            "",
            f"另有 {mp['combinations']} 个启用 MPFR 的 gawk 构建对照，"
            f"{mp['unchanged']} 个产物完全一致，通过 {mp['checks']} 次功能检查与 {mp['compatibility']} 次兼容性比较。"
            "上述对照单独计数。",
            "",
            "[构建对照](mpfr/report.md) · [异常路径](exceptions.csv) · [多线程](threaded.csv) · [预算枚举](policy.csv) · [选项优先级](options.csv)",
        ]
    if meta["timed"]:
        n = len(meta["timed"])
        gate = {
            None: "样本不足，未判定",
            "PASS": "PASS（通过）",
            "INCONCLUSIVE": "INCONCLUSIVE（证据不足）",
            "FAIL": "FAIL（发现显著回退）",
        }[s["timing_gate"]]
        lines += [
            "",
            "## 配对耗时",
            "",
            f"性能判据 **{gate}**。每批 {n} 个组合，每个组合 {meta['pairs']} 对。"
            "降幅为逐对计算的 100 × (1 − 开启耗时 / 基线耗时) 的中位数。正值表示耗时缩短。"
            "基线与开启两列为各自耗时的中位数，单位为毫秒。",
        ]
        counts = s["performance_counts"]
        if counts is not None:
            lines += [
                "",
                f"按任务、编译器和评测输入分别统计，共 {sum(counts.values())} 项。"
                f"其中 {counts['speedup']} 项显著加速，{counts['within_tolerance']} 项未显著加速但符合 1% 容差，"
                f"{counts['inconclusive']} 项证据不足，{counts['regression']} 项显著回退。",
                "",
                "若任一区间上界小于 0，判为 FAIL。其余情况下，留出输入至少一项显著加速且所有区间下界都高于 −1%，"
                "判为 PASS。否则判为 INCONCLUSIVE。仅统计正式评测输入，额外的策略对照和重写耗时另列。",
            ]
            for batch, title in (("primary", "留出输入"), ("cross", "迁移输入")):
                decision = s.get(batch)
                if not decision:
                    continue
                for case in decision["slower"]:
                    lines += ["", f"{title}中，{label(case)} 的耗时显著增加。"]
                for case in decision["inconclusive"]:
                    if case in decision["not_within_1pct"]:
                        lines += ["", f"{title}中，{label(case)} 尚不能排除达到 1% 的回退。"]
            if not s["primary"]["faster"]:
                lines += ["", "留出输入没有观察到显著加速。"]
            lines += [
                "",
                "每次对完整的 ABBA 或 BAAB 块进行有放回抽样，重复 20,000 次。各批次分别作 Bonferroni 校正，报告族置信水平 95% 的区间。",
            ]
        else:
            lines += ["", "每项不足 40 对，仅验证流程，表中不提供区间或显著性结论。"]
        for name, title in [
            ("primary", "留出输入"),
            ("cross", "迁移输入"),
            ("old04", "对照基线为上游小函数内联"),
            ("old08", "对照基线为上游 8 字节策略"),
            ("overhead", "BOLT 重写耗时"),
        ]:
            path = root / name / "timing.csv"
            if not path.exists():
                continue
            lines += [
                "",
                "### " + title,
                "",
                f"[原始测量]({name}/raw.csv) · [统计量]({name}/timing.csv) · [实验配置]({name}/plan.json)",
                "",
                "| 任务与编译器 | 基线 (ms) | 开启 (ms) | 降幅 (%) | 区间 (%) | 判定 |",
                "| --- | ---: | ---: | ---: | ---: | --- |",
            ]
            for r in read(path):
                ci = (
                    "—"
                    if not r["lo_pct"]
                    else f"[{float(r['lo_pct']):+.3f}, {float(r['hi_pct']):+.3f}]"
                )
                category = r["verdict"].split("/")[0]
                verdict = {
                    "faster": "显著加速",
                    "slower": "显著回退",
                    "exploratory": "未判定",
                    "inconclusive": (
                        "符合 1% 容差" if r["verdict"].endswith("/within-1%") else "证据不足"
                    ),
                }[category]
                lines.append(
                    f"| {label(r['case'])} | {float(r['stock_ms']):.3f} | {float(r['on_ms']):.3f} | {float(r['gain_pct']):+.3f} | {ci} | {verdict} |"
                )
        lines += [
            "",
            f"指令数由 Cachegrind 单独采集，每个版本 {meta['repeats']} 次，模拟器运行时间不参与计时。"
            " [原始计数](counters/ir-raw.csv) · [指令变化](counters/ir.csv)",
        ]
    lines += ["", "## 实验图表"]
    for i, (file, caption) in enumerate(captions, 1):
        lines += ["", f"![图 {i}](figures/{file})", "", f"**图 {i}**　{caption}"]
    dest = root / "report.md"
    temp = dest.with_suffix(".tmp")
    temp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temp.replace(dest)
    print(f"Report: {dest} ({len(captions)} PNG figures)")
