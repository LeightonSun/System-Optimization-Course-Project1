# LLVM BOLT 热点叶函数内联实验复现

## 1. 准备运行环境

使用 x86-64 计算机，按操作系统启动 Docker。

- **Windows** 启动 Docker Desktop，确认使用 Linux 容器。
- **Linux 或 WSL** 确认当前终端可以访问运行中的 Linux Docker 引擎。

从 [GitHub Releases](https://github.com/LeightonSun/System-Optimization-Course-Project1/releases) 下载同一发布页下的 `Source code (zip)` 和 `bolt-hot-leaves-linux-amd64.tar.gz`。解压源码，在与 `test.cmd` 同级的位置新建 `build` 目录，将镜像压缩包原样放入其中，无需解压。

```text
System-Optimization-Course-Project1/
├── build/
│   └── bolt-hot-leaves-linux-amd64.tar.gz
├── llvm-revision.txt
├── test.cmd
└── test-docker.sh
```

镜像压缩包未纳入 Git。若本机已有 `bolt-course/hot-leaves:eee0abf5` 镜像，可跳过放置压缩包的步骤。镜像内已包含原版和修改版 `llvm-bolt`、测试负载、训练数据及测试脚本，无需在宿主机安装 LLVM、Python 或 perf。

## 2. 运行完整实验

在项目根目录打开终端，按操作系统执行以下命令之一。

**Windows PowerShell**

```powershell
.\test.cmd
```

**Linux 或 WSL**

```bash
bash test-docker.sh
```

脚本会按需加载镜像，核对 LLVM 版本，在离线容器中完成正确性与兼容性检查、配对计时和动态指令统计，随后自动生成报告和图表。

完整实验默认使用镜像内的固定训练数据。每个计时组合在留出输入和迁移输入上各测量 192 对。为减少计时波动，建议接通电源并暂停其他高负载任务。

## 3. 查看实验结果

每次运行都会在 `results/` 下新建一个 `run-日期-时间-随机标识/` 目录。使用 Linux 的 root 用户启动时，结果保存在 `results/root-runs/` 下。实际输出位置以终端提示为准。

打开本次运行目录中的 **`report.md`** 查看实验结果。

| 文件或目录 | 内容 |
| --- | --- |
| `figures/` | 自动生成的六张 PNG 图表 |
| `correctness.csv`、`compatibility.csv` | 功能检查与选项兼容性结果 |
| `matrix.csv` | 各测试组合的内联情况和代码大小变化 |
| `primary/`、`cross/` | 留出输入和迁移输入的原始计时记录及统计结果 |
| `counters/ir.csv` | 动态指令计数 |
