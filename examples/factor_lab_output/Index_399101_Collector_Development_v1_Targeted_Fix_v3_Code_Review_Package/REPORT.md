# Index_399101_Collector_Development_v1_Targeted_Fix_v3_Code_Review_Package

## 结论

只读审查材料已整理。  
状态：TARGETED_FIX_V3_CODE_REVIEW_PACKAGE_SUBMITTED_PENDING_INDEPENDENT_REVIEW  
开发验收：未自行标记 PASS  
本包未改源码，未改测试，未重跑 32 项 V3 测试，未重跑 v2 三十三项，未重跑 v1 十七项，未重跑原 T01–T28。  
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

- 当前源码 30 个文件 SHA256 与 Targeted Fix v3 完成后哈希一致
- 历史定点测试仍为 32 PASS / 0 FAIL / 0 BLOCKED / 0 NOT_RUN
- 原 T01–T28 报告哈希未变
- Registry / index_members / DATA_CATALOG / Qlib calendar / Forward / 冻结包：现场复核未变
- DataWarehouse / Qlib cn_data 全树：本包未重算，沿用 v3 完成后指纹

## 代码审查中确认的事实与未收口项

1. FIX-01：操作前用根 fd 的 inode 与 F_GETPATH 真实路径复核。根目录移入保护区后写/追加/读/replace/unlink 历史结果为 ROOT_MOVED_TO_PROTECTED。O_EXCL 后身份失败按同一 inode 清理。list_capture_ids 与 detect_incomplete 走 Guard.listdir_nofollow。V3-01-02 leftover 检查非递归。exists_nofollow 可能 mkdir。不宣称零竞态。
2. FIX-02：日志含 v/seq/prev_status/sha256。解析检查截断、JSON、checksum、连续 seq、prev_status、转移表、重复键。半行/非法 JSON/checksum 错误的历史 recover/trigger 为 TX_CORRUPT 且 requested=false、raws=[]、fetches=0。未测中间记录删除、重排、重复记录。checksum 不是哈希链。
3. FIX-03：必要字段缺失或类型错误进入 STATE_CORRUPT，paused 缺失不再默认 False。损坏文件不覆盖。异常状态下 resume/trigger 历史 requested=false。未校验 paused 与 status 一致性、日期格式、day_final 内部值。V3-03 异常用例未记录 raw/manifest/fetches。

本包完成后停止。
