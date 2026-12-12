# 系统优化课程项目（一）｜LLVM BOLT

当前阶段：已确定源码基线，尚未实现优化或发布镜像，暂无性能结论。

## LLVM BOLT 源码基线

2026-12-12 核验的 [LLVM 官方 main 提交](https://github.com/llvm/llvm-project/commit/d00d93fff84ea4971ef9de063a098bb3d7260006)：

```text
d00d93fff84ea4971ef9de063a098bb3d7260006
```

编译对照版和应用补丁时均使用上述完整 LLVM 提交，不随 main 滚动更新。该版本中最近一次修改 `bolt/` 的提交是 [c54329ccfbece127b64f14c8f2f2fb6f01c5104e](https://github.com/llvm/llvm-project/commit/c54329ccfbece127b64f14c8f2f2fb6f01c5104e)，仅用于追溯 BOLT 目录的变更。

## 交付计划

| 交付物 | 验收方式 |
| --- | --- |
| `patches/` | 记录 LLVM 官方 main 的完整基准 SHA，验证补丁可应用、可编译，说明选项与默认行为。 |
| `docker/` | 提供含 llvm-bolt、测试负载和一键测试脚本的镜像，记录镜像摘要、启动命令、运行条件及预期输出。 |
| [设计文档](docs/design.md) | 说明问题、设计、实现、实验与局限，附原始结果及复现信息。 |

## 验证原则

同一输入二进制、同一份 profile、同一组已有优化选项下，对比官方基线、补丁关闭、补丁开启。原始程序仅作额外参照。逐负载检查输出和性能，不以平均收益掩盖单项回退。
