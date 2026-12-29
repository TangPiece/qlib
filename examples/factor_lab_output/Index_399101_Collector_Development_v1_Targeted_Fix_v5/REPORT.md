# Index_399101_Collector_Development_v1_Targeted_Fix_v5

## 结论

定点修复 v5 与新增 Fixture 测试已完成，等待独立代码审查。  
状态：TARGETED_FIX_V5_COMPLETED_PENDING_INDEPENDENT_REVIEW  
开发验收：未自行标记 PASS  
FIX-01 隔离结论：NOT_PROVEN  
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
v1 / v2 / v3 / v4 定点测试：未重跑  
FIX-02 / transaction_store.py：未改

## 授权

- 授权级别：LOCAL_CODE_FIX_AND_NEW_FIXTURE_TESTS_ONLY
- 范围：仅 FIX-01 与 FIX-03

## 修复摘要

- FIX-01：先提交安全模型。根移入保护区后，拒绝路径只记内存事件，不再沿 dirfd 写 deny 日志。打开前、打开后、写后、fsync 后复核。写入按段复核。新建文件核验失败时按同一 inode 清理。替换失败时清理本次 tmp。不把额外检查等同于消除 TOCTOU。
- FIX-03：paused=false 且 status=STATE_CORRUPT/TX_CORRUPT 判损坏。paused=true 的损坏状态可保留，但 recover/resume/trigger/Scheduler 一律阻断。save 拒绝覆盖损坏证据。resume 扫描事务日志。

## 测试

新增定点测试 16/16 PASS。真实请求 0。静态检查 PASS。原始 stdout 已保存，exit code 0，runtime_ms 1399。

V5-01-01：根移入保护区后 write/append/replace/unlink_tmp/unlink_probe/listdir/audit 均为 ROOT_MOVED_TO_PROTECTED；保护区无新增文件。  
V5-01-02：根被换成指向保护区的符号链接，ROOT_PATH_FD_MISMATCH，保护区无新增文件。  
V5-01-03：check-then-open 窗口移动后拒绝，未创建 window_open.txt。  
V5-01-04：open-then-write 窗口移动后拒绝，最终无残留业务文件。  
V5-01-05：write-in-progress 窗口移动后，检测前已写入 32 字节；随后停止并清理，最终残留 0。隔离结论 NOT_PROVEN。  
V5-01-06：replace 窗口移动后拒绝，state.json 未出现，tmp 已清理。  
V5-01-07：unlink 窗口移动后拒绝，原 tmp 仍在。  
V5-01-08：并发移动后拒绝，最终无 concurrent.txt 残留；隔离结论 NOT_PROVEN。  
V5-03-01/02：paused=false 的 STATE_CORRUPT/TX_CORRUPT 在 load 被拒绝，load_error=STATE_CORRUPT:CORRUPT_STATUS_UNPAUSED；recover/resume/trigger/Scheduler 阻断；fetches=0；原状态 SHA256 不变。  
V5-03-03/04：paused=true 的损坏状态 load_error 为空，但全入口仍阻断，原状态 SHA256 不变。  
V5-03-05：损坏事务日志 recover/resume/trigger 均为 TX_CORRUPT；原状态与原事务日志 SHA256 不变。

## 未解决问题

- FIX-01 不能证明窗口内零写入
- PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED
- Clock reliability 仍 NOT_VERIFIED
- 真实 Fetcher 未实现
- calendar_reader / inspect 仍 Path.exists

本包完成后停止。
