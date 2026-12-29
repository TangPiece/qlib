# 定点修复测试报告

- 包名：Index_399101_Collector_Development_v1_Targeted_Fix_v1
- 测试数：17
- PASS：17
- FAIL：0
- BLOCKED：0
- 真实接口请求：0
- 新数据抓取：0
- 原 T01–T28 重跑：否

| ID | 目的 | 结果 |
|---|---|---|
| FIX-01-01 | capture 根直接位于保护区 | PASS |
| FIX-01-02 | capture 根符号链接指向保护区 | PASS |
| FIX-01-03 | 初始化时路径组件被替换 | PASS |
| FIX-01-04 | 并发路径替换 | PASS |
| FIX-01-05 | 初始化拒绝后保护区指纹不变 | PASS |
| FIX-01-06 | 正常独立目录仍可初始化和写入 | PASS |
| FIX-02-01 | SUCCESS_CAPTURED 后残留 tmp 并 recover | PASS |
| FIX-02-02 | 残留 tmp 清理成功 | PASS |
| FIX-02-03 | 清理 tmp 失败 | PASS |
| FIX-02-04 | RAW 已提交但 MANIFEST 未提交 | PASS |
| FIX-02-05 | 只有 TMP_RAW | PASS |
| FIX-02-06 | MANIFEST/PARSED 未完整成功 | PASS |
| FIX-02-07 | 哈希不一致 | PASS |
| FIX-02-08 | DUPLICATE 独立 raw | PASS |
| FIX-03-01 | 磁盘仍不可写时恢复 | PASS |
| FIX-03-02 | 磁盘恢复可写后恢复 | PASS |
| FIX-03-03 | 连续三日无成功暂停规则 | PASS |

完整逐项 actual 见 `TEST_REPORT_TARGETED_FIX.json`。执行日志见 `TEST_RUN.log`。
