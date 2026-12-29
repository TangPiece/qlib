# Index_399101_Collector_Development_v1_Targeted_Fix_v4

## 结论

定点修复 v4 与新增 Fixture 测试已完成，等待独立代码审查。  
状态：TARGETED_FIX_V4_COMPLETED_PENDING_INDEPENDENT_REVIEW  
开发验收：未自行标记 PASS  
Collector_Runtime：NOT_AUTHORIZED  
真实接口请求次数：0  
新数据抓取次数：0  
Scheduler_Installed：FALSE  
Long_Running_Process：NOT_STARTED  
PROCESS_LEVEL_RECOVERY：NOT_VERIFIED  
Clock reliability：NOT_VERIFIED  
Paper=NO，Live=NO  
Phase 4：NOT_AUTHORIZED  
Forward：UNTOUCHED，90 文件，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713  
Registry / index_members / DATA_CATALOG / Qlib calendar / DataWarehouse 全树 / Qlib cn_data 全树 / 冻结包：UNCHANGED  
399101 日频 PIT：FAIL  
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT  
原 T01–T28：未重跑  
v1 十七项定点测试：未重跑  
v2 三十三项定点测试：未重跑  
v3 三十二项定点测试：未重跑

## 授权

- 授权级别：LOCAL_CODE_FIX_AND_NEW_FIXTURE_TESTS_ONLY
- 依据：Targeted Fix v3 独立审查 REVISE

## 修复摘要

- FIX-01：audit_exporter 存在性与枚举改走 Guard.exists_nofollow / listdir_nofollow。根路径与已打开 fd 的 inode 不一致时返回 ROOT_PATH_FD_MISMATCH，且不向替换路径写 deny 日志。exists_nofollow 改用 _open_existing_dirfd，缺失父目录不 mkdir。write/append/read/listdir/replace/unlink 在相对打开前再次复核根身份。
- FIX-02：recover/trigger 始终 scan_all_trade_dates。current_trade_date 为空时仍扫描遗留未完成事务与损坏日志。中间记录删除、重排、重复、空日志、磁盘非法转移、seq 缺口、prev_status 不匹配、checksum 不匹配均进入 TX_CORRUPT，不发请求、不覆盖原日志。
- FIX-03：current_trade_date 必须是真实 YYYY-MM-DD。attempt_no 限制 0..3，consecutive_no_success 限制 0..3。day_final 及四个日映射校验内部结构。paused 与 status 必须一致。异常状态 STATE_CORRUPT，不恢复、不请求、不覆盖原状态文件。

## 测试

新增定点测试 26/26 PASS。真实请求 0。静态检查 PASS。

## 改前指纹说明

首次改前 DataWarehouse 全树指纹因 walk 未做全局 files.sort()，记为非规范哈希 fd1e0c9a33afe2cbea8b81c52e36e2f7a4a594823a41a4524213b59b51a95ab0，文件数仍为 95226。随后用与 v2/v3 相同的规范方法复核：collect files、files.sort()、relpath+NUL+bytes+newline，得到 95226 文件、e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05。qlib/data 在 v3 完成后无 mtime 变化。改前指纹已按规范哈希回写；数据文件未被改写。

## 未解决问题

- PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED
- Clock reliability 仍 NOT_VERIFIED
- 不宣称操作系统竞态为零
- 本轮未实现真实 Fetcher 网络与超时
- V4-01-01 实际拒绝原因为 PROTECTED_PATH
- TEST_RUN.log 由测试报告摘要重建

本包完成后停止。
