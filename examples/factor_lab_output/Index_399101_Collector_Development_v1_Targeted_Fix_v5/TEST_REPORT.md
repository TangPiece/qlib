# Targeted Fix v5 测试报告

- 测试数：16
- PASS：16
- FAIL：0
- BLOCKED：0
- 真实接口请求：0
- 新数据抓取：0
- 原 T01–T28 重跑：否
- v1 / v2 / v3 / v4 定点测试重跑：否
- 原始 stdout 已保存
- stderr 为空
- exit code：0
- runtime_ms：1399
- FIX-01 隔离结论：NOT_PROVEN

逐项结果见测试 JSON。V5-01-05 记录：写入过程中根被移入保护区后，检测到移动前已写入 32 字节；随后停止继续写并清理本次新建文件，最终残留大小 0。该窗口不能证明零写入。
