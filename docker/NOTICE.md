# 离线实验材料

镜像用于在 x86-64 Linux 下复核本项目。课程补丁放在 /opt/course/patches，两个版本的工具和插桩运行库在 /opt/tools。程序与数据在 /opt/data。保留上游作者的版权和许可声明。镜像中 /opt/licenses、/opt/sources、/usr/share/doc 和各程序目录可查相应材料。部分数据集有各自的使用条件，公开再分发前需逐项核对。

| 材料 | 版本和上游项目 |
| --- | --- |
| LLVM、BOLT | [llvm-project eee0abf5](https://github.com/llvm/llvm-project/tree/eee0abf536fefda38ead09e8007de1382aed70e3) |
| bc、Fhourstones、GSM、G.721、treeadd、pcompress2 | [LLVM test-suite 选定目录](https://github.com/llvm/llvm-test-suite/tree/d2ab372c302d400d6eb6ba9b03f57861a4f82180/MultiSource/Benchmarks)，相关源码在 /opt/data/suite/selected |
| jq | [jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2)，含内置 Oniguruma，测试来自同版 tests |
| JSON | [simdjson 的 jsonexamples](https://github.com/simdjson/simdjson/tree/dd4e5a671850655a81bb073a1d46a5f0574ea31b/jsonexamples)，citm_catalog、twitter 和 recipe_book |
| Lua 及负载 | [Lua 5.4.9](https://www.lua.org/ftp/) 和 [Are We Fast Yet](https://github.com/smarr/are-we-fast-yet/tree/6270e30a5157f878bbd32ab5d423eb35a8e56f36/benchmarks/Lua) |
| 编译与数据库 | [TinyCC 0.9.27](https://download.savannah.gnu.org/releases/tinycc/)、[SQLite 3.50.4](https://www.sqlite.org/2025/sqlite-amalgamation-3500400.zip) 和 speedtest1 |
| 压缩 | [bzip2 1.0.8](https://sourceware.org/bzip2/)、[Zstandard 1.5.7](https://github.com/facebook/zstd/releases/tag/v1.5.7)、[Silesia 语料](https://sun.aei.polsl.pl/~sdeor/index.php?page=silesia) |
| 系统与计数器 | [Ubuntu Base 24.04](https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/)、Ubuntu noble 的 Python、binutils、glibc 开发文件与调试符号、[Valgrind 的 Cachegrind](https://valgrind.org/docs/manual/cg-manual.html) |

使用固定的编译产物和输入可以让对照双方处理同一份机器码。留出输入不参与 BOLT 的训练。镜像无需网络、硬件性能计数器或特权运行。额外的源码归档用于追溯负载版本，镜像只提供运行和测试环境。


## 程序源包和绘图依赖

被测 ELF 统一位于 `/opt/data/bin/<编译器>/`，MPFR 变体位于 `/opt/data/mpfr/<编译器>/`。程序、训练计数与测试场景的映射见镜像内的 `/opt/data/manifest.csv`。通过 Debian 获取的源包位于 `/opt/sources/packages`，见[源包路径](../scripts/build/sources.txt)。路径使用 [Debian pool/main](https://deb.debian.org/debian/pool/main/) 的相对路径。包名中的 `orig` 指原始归档，未使用发行版预编译的被测程序。

| 用途 | 程序或上游 |
| --- | --- |
| 文本和脚本 | GNU gawk 5.3.2、grep 3.12、sed 4.9、Bash 5.3、mawk 1.3.4.20250131 |
| 算术 | GNU bc 与 dc 1.07.1。LLVM test-suite bc 使用单独的源码和构建 |
| 解析和文档转换 | json-c 0.19+ds 的 json_parse、Jansson 2.14、YAJL 2.1.0、cmark 0.30.2、libxml2 2.15.4+dfsg、libxslt 1.1.45、qpdf 12.4.3、libjpeg-turbo 3.1.3、Graphviz 16.1.2 |
| JavaScript | MuJS 1.3.11、QuickJS 2025.04.26、Duktape 2.7.0，输入选自 [Octane](https://github.com/chromium/octane/tree/570ad1ccfe86e3eecba0636c8f932ac08edec517)。只运行固定工作量及自检，无 Octane 总分 |
| 编码与压缩 | FLAC 1.5.0+ds、LAME 4.1+dfsg、Brotli 1.2.1、gzip 1.14、LZ4 1.10.0 |
| 其他程序和输入 | [LLVM test-suite 的 qbsort](https://github.com/llvm/llvm-test-suite/tree/d2ab372c302d400d6eb6ba9b03f57861a4f82180/MultiSource/Benchmarks/McCat/01-qbsort)、LLVM 与 Clang 文档、LLVM CodeGen 源码、[同一快照中另外八个子项目的 Markdown 文档](../scripts/build/documents.py)、[CPython 的编辑距离示例](https://github.com/python/cpython/blob/v3.13.5/Lib/test/levenshtein_examples.json)、[Natural Earth 5.1.2](https://github.com/nvkelso/natural-earth-vector/tree/v5.1.2/geojson) 的陆地、海洋和湖泊坐标，见[数据说明](https://www.naturalearthdata.com/about/terms-of-use/) |
| 构建对照 | gawk 5.3.2 与 [GNU MPFR](https://www.mpfr.org/) 4.2.1、[GMP](https://gmplib.org/) 6.3.0，使用 Ubuntu 24.04 的 libmpfr6 和 libgmp10 动态库，许可证见镜像内对应软件包的版权文件 |
| 绘图 | Python 3.12，Matplotlib 3.10.3，NumPy 2.5.5 及关联模块。包信息位于 `/opt/plots/*.dist-info`。字体为文泉驿正黑 0.9.45，使用 Ubuntu 的 fonts-wqy-zenhei 包，版权说明在 `/opt/licenses/wqy-zenhei.txt` |

各测试任务的程序、参数和输入文件见[任务清单](../scripts/workloads/catalog.py)。部分任务需要单独生成输入，具体步骤见[输入准备脚本](../scripts/workloads/fixtures.py)。除程序归档外，保留 Octane 源包、qbsort 源码和输入、CPython 示例与许可证、ISO Codes 和 shared-mime-info 版权文件。实验镜像是离线复核载体，修改或公开分发材料前请核对各上游项目附带的许可。
