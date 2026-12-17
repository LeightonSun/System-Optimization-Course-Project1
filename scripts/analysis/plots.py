"""Figures for a two-column manuscript. All plotted points come from this run."""

import os

import matplotlib

matplotlib.use("Agg")
import numpy as np
from matplotlib import font_manager
from matplotlib import pyplot as plt
from matplotlib.ticker import MaxNLocator

from scripts.common import read, require
from scripts.workloads.catalog import task

BLUE, ORANGE = "#00679A", "#A74400"
NAMES = {
    "jq-aggregate": "jq 类型聚合",
    "jq-format": "jq 格式化",
    "bc": "bc 素数",
    "sed-empty": "sed 删除空行",
    "gawk-sum": "gawk 字段统计",
    "json-c-geo": "json-c 坐标解析",
    "gnu-bc-amort": "GNU bc 贷款摊还",
    "cmark-llvm-xml": "cmark 输出 XML",
    "sed-lines": "sed 大写行",
    "json-c-pairs": "json-c 统计数组",
    "cmark-llvm": "cmark 输出 HTML",
    "gawk-freq": "gawk 不同字段",
    "sed-clean": "sed 过滤缩进",
    "sed-keep": "sed 筛选空白",
    "json-c-tokens": "json-c 分词数组",
    "cmark-smart-llvm": "cmark 智能标点",
    "gnu-bc-poly": "GNU bc 多项式",
    "gnu-bc-primes": "GNU bc 枚举素数",
    "json-c-editpairs": "json-c 编辑距离",
}


def label(case):
    cc, name = case.split("-", 1)
    t = task(case)
    short = NAMES.get(name, t.app + " " + t.title)
    return short + ("  (GCC)" if cc == "gcc" else "  (Clang)")


def theme():
    font = os.environ.get("BOLT_PLOT_FONT")
    if font:
        font_manager.fontManager.addfont(font)
        zh = font_manager.FontProperties(fname=font).get_name()
    else:
        fonts = {f.name for f in font_manager.fontManager.ttflist}
        zh = next(
            (
                s
                for s in ("Microsoft YaHei", "Noto Sans CJK SC", "WenQuanYi Zen Hei", "SimHei")
                if s in fonts
            ),
            None,
        )
    require(zh, "Configure BOLT_PLOT_FONT with a CJK font")
    plt.rcParams.update(
        {
            "font.family": ["DejaVu Sans", zh],
            "font.size": 9,
            "axes.linewidth": 0.7,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "xtick.major.size": 3,
            "ytick.major.size": 3,
            "xtick.major.width": 0.7,
            "ytick.major.width": 0.7,
            "legend.frameon": False,
            "axes.labelpad": 5,
            "axes.axisbelow": True,
            "axes.unicode_minus": True,
        }
    )


def draw(root, meta):
    theme()
    out = root / "figures"
    out.mkdir(exist_ok=True)
    captions = []

    def finish(fig, name, caption):
        dest = out / (name + ".png")
        temp = out / (name + ".partial")
        try:
            fig.savefig(
                temp, dpi=300, format="png", facecolor="white", bbox_inches="tight", pad_inches=0.09
            )
            temp.replace(dest)
        finally:
            plt.close(fig)
        captions.append((dest.name, caption))

    def table(name):
        return {r["case"]: r for r in read(root / name)}

    def axis(cases, height=0.33):
        fig, ax = plt.subplots(figsize=(7.08, max(2.2, 0.84 + len(cases) * height)))
        fig.subplots_adjust(left=0.33, right=0.98, bottom=0.15, top=0.94)
        y = np.arange(len(cases))[::-1]
        ax.set_yticks(y, [label(k) for k in cases])
        ax.tick_params(axis="y", length=2.4, pad=5)
        ax.set_ylim(-0.6, len(y) - 0.4)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=7))
        return fig, ax, y

    def zero(ax):
        ax.axvline(0, color="#454545", linestyle=(0, (3, 2)), lw=0.8, zorder=0)

    matrix = table("matrix.csv")
    cases = meta["timed"]
    changed = [k for k, r in matrix.items() if int(r["sites"])]
    if cases:
        batches = [("primary", "留出输入", "o", BLUE, BLUE, 0.15)]
        if meta["mode"] != "documents":
            batches.append(("cross", "迁移输入", "s", ORANGE, "white", -0.15))
        fig, ax, y = axis(cases, 0.39)
        zero(ax)
        ci = meta["pairs"] >= 40
        for name, desc, marker, color, face, shift in batches:
            data = table(name + "/timing.csv")

            def points(field):
                return np.array([float(data[k][field]) for k in cases])

            mid = points("gain_pct")
            error = [mid - points("lo_pct"), points("hi_pct") - mid] if ci else None
            ax.errorbar(
                mid,
                y + (shift if len(batches) > 1 else 0),
                xerr=error,
                color=color,
                fmt=marker,
                ms=4.2,
                mfc=face,
                mec=color,
                mew=1,
                elinewidth=1.05,
                capsize=2.3,
                label=desc,
            )
        ax.margins(x=0.085)
        ax.set_xlabel("相对官方 BOLT 的配对耗时降幅 (%)")
        ax.legend(
            ncol=2,
            loc="lower center",
            bbox_to_anchor=(0.5, 1.006),
            columnspacing=2.4,
            handletextpad=0.5,
        )
        note = (
            "误差线为各输入批次内经 Bonferroni 校正的 95% 同时置信区间。"
            if ci
            else "配对数不足 40，只展示中位数，不作显著性推断。"
        )
        finish(fig, "01-runtime", "配对耗时降幅。点为中位数，虚线为零变化。" + note)
        ir = table("counters/ir.csv")
        fig, ax, y = axis(cases)
        values = [float(ir[k]["reduction_pct"]) for k in cases]
        ax.barh(y, values, height=0.53, color=BLUE)
        ax.axvline(0, color="#333333", lw=0.7)
        ax.grid(axis="x", lw=0.45, color="#dcdcdc")
        ax.set_xlabel("留出输入的动态指令降幅 (%)")
        finish(
            fig,
            "02-instructions",
            "Cachegrind 记录的动态指令数 Ir。每个版本各次计数取中位数后计算降幅，正值表示指令减少。",
        )
    fig, ax, y = axis(changed, 0.29)
    values = np.array([int(matrix[k]["text_delta"]) for k in changed])
    ax.barh(y, values, height=0.54, color=[BLUE if v >= 0 else ORANGE for v in values])
    ax.axvline(0, color="black", lw=0.7)
    ax.grid(axis="x", lw=0.45, color="#dedede")
    ax.set_xlabel("代码段大小变化 (字节)")
    finish(
        fig,
        "03-size",
        "所有触发组合中名称以 .text 开头的可执行节合计变化。以开启选项后的字节数减去官方版本，负值表示缩小。",
    )
    training = read(root / "training.csv")
    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    ax.set_xscale("log")
    ax.set_ylim(-5, 105)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.axvline(1, ls="--", color="#555555", lw=0.8)
    ax.axhline(50, ls="--", color="#555555", lw=0.8)
    for decision, desc, marker, color in [
        ("heat", "热度不足", "o", "#878787"),
        ("coverage", "覆盖不足", "s", ORANGE),
        ("wide_entry", "长入口限制", "^", "#7B3294"),
        ("budget", "预算未选中", "D", "#007552"),
        ("selected", "已内联", "*", BLUE),
    ]:
        samples = [r for r in training if r["decision"] == decision]
        if not samples:
            continue
        ax.scatter(
            [int(r["calls"]) / int(r["min_calls"]) for r in samples],
            [float(r["coverage_pct"]) for r in samples],
            marker=marker,
            s=52 if decision == "selected" else 19,
            lw=0.8,
            edgecolor=color,
            facecolor=color if decision == "selected" else "none",
            alpha=1 if decision == "selected" else 0.78,
            label=f"{desc} ({len(samples)})",
        )
    ax.set_ylabel("直接调用覆盖率 (%)")
    ax.set_xlabel("训练调用次数 / 最低调用次数（对数刻度）")
    ax.legend(
        ncol=2 if len(ax.get_legend_handles_labels()[0]) == 4 else 3,
        fontsize=8.2,
        loc="lower center",
        bbox_to_anchor=(0.50, 1.02),
        handletextpad=0.2,
        columnspacing=1.0,
    )
    finish(
        fig,
        "04-selection",
        "训练阶段候选组的筛选。虚线表示相对热度达到 1 和直接调用覆盖率达到 50%。图例为组数，坐标重合时点会叠加。",
    )
    jobs = list(dict.fromkeys(task(k).key for k in changed))
    data = np.array(
        [[int(matrix[cc + "-" + job]["sites"]) for cc in ("gcc", "clang")] for job in jobs]
    )
    fig, ax = plt.subplots(figsize=(4.1, 0.32 * len(jobs) + 0.48))
    mesh = ax.imshow(
        np.log1p(data), cmap="Blues", aspect="auto", vmin=0, vmax=np.log1p(data.max()) * 1.12
    )
    ax.set_yticks(range(len(jobs)), [NAMES[j] for j in jobs])
    ax.set_xticks([0, 1], ["GCC", "Clang"])
    ax.xaxis.tick_top()
    ax.tick_params(length=0, pad=6)
    for s in ax.spines.values():
        s.set_visible(False)
    for (i, j), v in np.ndenumerate(data):
        ax.text(
            j,
            i,
            str(v),
            va="center",
            ha="center",
            color="white" if mesh.norm(np.log1p(v)) > 0.59 else "#101820",
        )
    finish(
        fig,
        "05-compilers",
        "至少一种编译器触发优化的任务。格内为反汇编确认消失的静态调用点数，颜色按 ln(1 + 调用点数) 映射，0 表示未触发。",
    )
    if cases:
        raw = read(root / "primary/raw.csv")
        fig, ax, y = axis(cases)
        zero(ax)
        for order, color, shift, marker in [("AB", BLUE, 0.15, "o"), ("BA", ORANGE, -0.15, "s")]:
            for i, k in enumerate(cases):
                values = [
                    100 * (1 - int(r["on_ns"]) / int(r["stock_ns"]))
                    for r in raw
                    if r["case"] == k and r["order"] == order
                ]
                low, mid, high = np.percentile(values, [25, 50, 75])
                ax.plot([low, high], [y[i] + shift] * 2, lw=1.25, color=color)
                ax.plot(
                    mid,
                    y[i] + shift,
                    marker=marker,
                    ms=4,
                    mec=color,
                    mfc=color if order == "AB" else "white",
                    ls="none",
                    label=order if not i else None,
                )
        ax.set_xlabel("按执行顺序分组的配对耗时降幅 (%)")
        ax.legend(ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.01), handletextpad=0.3)
        finish(
            fig,
            "06-order",
            "留出输入的执行顺序检查。A 为官方版本，B 为开启优化的版本。点为中位数，线段为四分位区间，反映样本离散程度。",
        )
    return captions
