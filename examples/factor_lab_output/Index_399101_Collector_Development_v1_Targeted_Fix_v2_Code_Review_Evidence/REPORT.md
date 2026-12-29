# Index_399101_Collector_Development_v1_Targeted_Fix_v2_Code_Review_Evidence

## 结论

只读审查材料已提交。  
状态：TARGETED_FIX_V2_CODE_REVIEW_EVIDENCE_SUBMITTED  
开发验收：未自行标记 PASS  
本包未改源码，未改测试，未重跑 33 项 V2 测试，未重跑 v1 十七项，未重跑原 T01–T28。  
Collector_Runtime：NOT_AUTHORIZED  
真实接口请求：0  
新数据抓取：0  
Scheduler_Installed：FALSE  
Long_Running_Process：NOT_STARTED  
PROCESS_LEVEL_RECOVERY：NOT_VERIFIED  
Clock reliability：NOT_VERIFIED  
Paper=NO，Live=NO  
Phase 4：NOT_AUTHORIZED  
Forward：未改  
399101 日频 PIT：FAIL  
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT

## 只读核验

- 当前源码 29 个文件 SHA256 与 Targeted Fix v2 完成后哈希一致
- 历史定点测试仍为 33 PASS / 0 FAIL / 0 BLOCKED
- 原 T01–T28 报告哈希未变

## 代码审查中确认的事实与未收口项

1. FIX-01：写入、读取、unlink、state replace 已走目录 fd 与相对路径；F_GETPATH 失败拒绝且不回退 dest.resolve()。初始化身份检查仍靠 Path.resolve。V2-01-04 未覆盖 O_EXCL 之后 F_GETPATH 失败的空文件残留。V2-01-05 历史结果 denied=False，仅证明 Registry 未变。
2. FIX-02：实际提交顺序是 RAW → PARSED → MANIFEST → SUCCESS。RAW_WITHOUT_MANIFEST 后 recover 将 REQUESTING 收口为 INCOMPLETE，后续 slot 在未解决事务且无成功快照时不请求。事务日志无逐条校验，半行损坏未映射 STATE_CORRUPT。RAW_TEMP_WRITTEN 未在成功路径记录。
3. FIX-03：paused=true 且原因缺失/null/空/未知时 resume fail-closed；JSON 损坏走 STATE_CORRUPT。paused 字段缺失会被默认 False，V2-03-05 未穷尽缺字段组合。

本包完成后停止。
