"""Workloads and expected decisions. These checks never guide the optimizer."""

from dataclasses import dataclass

from scripts.common import LAB, require


@dataclass(frozen=True)
class Task:
    key: str
    app: str
    title: str
    args: tuple[str, ...]
    suffix: str | None
    expect: str = ""
    fixture: bool = False


GCC = "gcc"
CLANG = "clang"
BOTH = "gcc clang"
COMPILERS = (GCC, CLANG)
JQ_FILTERS = {"jq-aggregate": "reduce .. as $item ({}; .[$item|type] += 1)", "jq-format": "."}

TASKS = (
    Task("jq-aggregate", "jq", "类型聚合", ("-cS", JQ_FILTERS["jq-aggregate"]), None, BOTH, True),
    Task("jq-format", "jq", "格式化", ("-cS", "."), None, CLANG, True),
    Task("bc", "bc", "素数计算", (), "primes.b", BOTH, True),
    Task("bc-sqrt", "bc", "平方根计算", (), None, fixture=True),
    Task("fhour", "fhour", "四子棋搜索", (), None, fixture=True),
    Task("gsm", "gsm", "GSM 音频编码", (), None, fixture=True),
    Task("g721", "g721", "G.721 编码", (), None, fixture=True),
    Task("treeadd", "treeadd", "二叉树求和", (), None, fixture=True),
    Task("pcompress", "pcompress", "数据压缩", (), None, fixture=True),
    Task("lua-richards", "lua", "Richards 调度", (), None, fixture=True),
    Task("lua-json", "lua", "JSON 解析", (), None, fixture=True),
    Task("sqlite", "speedtest1", "SQLite 查询", (), None, fixture=True),
    Task("tcc", "tcc", "编译 C 源码", (), None, fixture=True),
    Task("zstd-c", "zstd", "压缩", (), None, fixture=True),
    Task("zstd-d", "zstd", "解压", (), None, fixture=True),
    Task("bzip2-c", "bzip2", "压缩", (), None, fixture=True),
    Task("bzip2-d", "bzip2", "解压", (), None, fixture=True),
    Task(
        "gawk-sum",
        "gawk",
        "汇总字段长度",
        ("{ for(i=1; i<=NF; i++) n+=length($i) } END {print n}",),
        "txt",
        GCC,
    ),
    Task("grep-words", "grep", "提取英文单词", ("-Eo", "[[:alpha:]]+"), "txt", ""),
    Task("sed-lines", "sed", "筛选大写字母开头的行", ("-n", "-E", "/^[A-Z]/p"), "txt", CLANG),
    Task("json-c-pairs", "json-c", "解析每行的统计数组", ("-N", "-s"), "pairs", CLANG),
    Task("cmark-llvm", "cmark", "渲染 LLVM 文档为 HTML", (), "llvm", CLANG),
    Task("gawk", "gawk", "统计单词频率", ("-f", "words.awk"), "txt", ""),
    Task(
        "gawk-freq",
        "gawk",
        "统计不同字段数",
        ("{for(i=1;i<=NF;i++) count[$i]++} END {print length(count)}",),
        "txt",
        GCC,
    ),
    Task("gawk-uniq", "gawk", "按首次出现顺序去重", ("!seen[$0]++",), "txt", ""),
    Task(
        "grep-space",
        "grep",
        "统计含空白字符的行",
        ("-Ec", "[[:space:]]"),
        "txt",
        "",
    ),
    Task(
        "grep-num-lines",
        "grep",
        "输出带行号的匹配行",
        ("-n", "-E", "[a-z]"),
        "txt",
        "",
    ),
    Task("sed-empty", "sed", "删除空行", ("/^$/d",), "txt", CLANG),
    Task(
        "sed-clean",
        "sed",
        "删除空行及缩进行",
        ("-e", "/^$/d", "-e", "/^[[:space:]]/d"),
        "txt",
        CLANG,
    ),
    Task(
        "sed-keep",
        "sed",
        "保留含空白字符的行",
        ("-n", "/[[:space:]]/p"),
        "txt",
        CLANG,
    ),
    Task("json-c-tokens", "json-c", "解析分词数组", ("-N", "-s"), "tokens", CLANG),
    Task(
        "cmark-llvm-xml",
        "cmark",
        "输出 LLVM 文档语法树",
        ("-t", "xml"),
        "llvm",
        CLANG,
    ),
    Task("cmark-smart-llvm", "cmark", "渲染智能标点", ("--smart",), "llvm", CLANG),
    Task("gnu-bc-amort", "gnu-bc", "逐月计算贷款余额", (), "amort", GCC),
    Task("gnu-bc-poly", "gnu-bc", "整数多项式求和", (), "bcpoly", BOTH),
    Task("gnu-bc-primes", "gnu-bc", "枚举素数", (), "bcprimes", BOTH),
    Task("gnu-bc-fib", "gnu-bc", "大整数递推", (), "bcfib2"),
    Task("json-c-geo", "json-c", "解析地图坐标", ("-N", "-s"), "geo", CLANG),
    Task(
        "json-c-editpairs",
        "json-c",
        "解析编辑距离样本",
        ("-N", "-s"),
        "editpairs",
        CLANG,
    ),
    Task("gnu-bc-sum", "gnu-bc", "汇总文本行长", (), "bcsum"),
    Task("dc", "dc", "逆波兰式行长平方和", (), "dc"),
    Task("cmark-llvm-common", "cmark", "转换为 CommonMark", ("-t", "commonmark"), "llvm"),
    Task("json-c", "json-c", "解析混合 JSON 对象", ("-N", "-s"), "json"),
    Task(
        "grep",
        "grep",
        "统计复杂正则匹配行",
        ("-Eic", "([a-z]{3,}ing|[a-z]{3,}ed)[[:space:]]"),
        "txt",
    ),
    Task(
        "sed", "sed", "多模式正则替换", ("-E", "s/[[:alpha:]]{5,}/[&]/g; s/[[:space:]]+/ /g"), "txt"
    ),
    Task("mawk", "mawk", "统计单词频率", ("-f", "words.awk"), "txt"),
    Task("jansson", "jansson", "解析与重编码 JSON", ("--env",), "json"),
    Task("yajl", "yajl", "格式化 JSON", (), "json"),
    Task("libxml2", "libxml2", "格式化 XML", ("--format", "-"), "xml"),
    Task("brotli", "brotli", "文本压缩", ("-q", "5", "-c"), "txt"),
    Task("gzip", "gzip", "文本压缩", ("-n", "-c", "-6"), "txt"),
    Task("lz4", "lz4", "文本压缩", ("-z", "-c", "-q"), "txt"),
    Task("mujs", "mujs", "执行 Octane 脚本", ("{split}.js",), None),
    Task("quickjs", "quickjs", "执行 Octane 脚本", ("{split}.js",), None),
    Task("duktape", "duktape", "执行 Octane 脚本", ("{split}.js",), None),
    Task("bash", "bash", "逐行匹配及累计", ("lines.sh",), "sh.txt"),
    Task("flac", "flac", "无损音频编码", ("-s", "-c", "{split}.wav"), None),
    Task("lame", "lame", "MP3 音频编码", ("--silent", "-", "-"), "wav"),
    Task("qbsort", "qbsort", "函数指针比较排序", ("1000",), "sort"),
    Task("qpdf", "qpdf", "导出 PDF 对象为 JSON", ("--json", "{split}.pdf"), None),
    Task("libxslt", "libxslt", "按属性排序变换 XML", ("--nonet", "names.xsl", "{split}.xml"), None),
    Task("graphviz", "graphviz", "有向图布局", ("-Kdot", "-Tplain", "{split}.dot"), None),
)
JOBS = {t.key: t for t in TASKS}
SPLITS = ("train", "holdout", "extra")

# A task is an operation. The two bc implementations use separate binaries.
TIMED = (
    "jq-aggregate",
    "jq-format",
    "bc",
    "gawk-sum",
    "sed-empty",
    "json-c-geo",
    "cmark-llvm-xml",
    "gnu-bc-amort",
)
DOCUMENTS = ("gawk-sum", "grep-words", "sed-lines", "json-c-pairs", "cmark-llvm")
THREAD_TESTS = ("jq-aggregate", "jq-format", "bc", "bc-sqrt")


def keys(tasks=TASKS):
    return [cc + "-" + t.key for t in tasks for cc in COMPILERS]


def select(names):
    return keys([JOBS[n] for n in names])


def task(case):
    return JOBS[case.split("-", 1)[1]]


def binary(cc, job):
    require(cc in COMPILERS, "Unknown compiler")
    return LAB / "bin" / cc / JOBS[job].app


def inputs_for(job):
    if not JOBS[job].fixture:
        return SPLITS
    return ("train", "holdout") + {
        "bc": ("extra", "sqrt"),
        "jq-aggregate": ("extra", "jq.test"),
        "jq-format": ("extra", "jq.test"),
        "gsm": ("standard",),
        "g721": ("standard",),
        "fhour": ("extra",),
    }.get(job, ())


HITS = {cc + "-" + t.key for t in TASKS for cc in t.expect.split()}
require(
    len(TASKS) == len(JOBS) == 62 and len(HITS) == 23 and set(HITS) <= set(keys()),
    "Invalid catalog",
)
require(len(set(select(TIMED)) & HITS) == 10, "Invalid benchmark selection")


# Line-at-a-time filters need complete, line-dense records. A short input
# dominated by startup is a poor test of the actual matching and output.
LINE_FILTERS = frozenset(
    {"grep-space", "grep-num-lines", "sed-lines", "sed-empty", "sed-clean", "sed-keep"}
)


def input_suffix(t, split):
    if t.key == "bc" and split != "train":
        return split + ".b"
    return "lines" if t.key in LINE_FILTERS and split != "train" else t.suffix
