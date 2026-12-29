# Index_399101_Collector_Development_v1_Targeted_Fix_v1

## 结论

定点修复与新增 Fixture 测试已完成，等待独立代码审查。  
状态：TARGETED_FIX_COMPLETED_PENDING_INDEPENDENT_REVIEW  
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
Forward：UNTOUCHED  
Registry / index_members / Data catalog / Qlib calendar / 冻结包：UNCHANGED  
399101 日频 PIT：FAIL  
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT  
原 T01–T28：未重跑，历史报告哈希未改

## 授权

- 授权级别：LOCAL_TARGETED_CODE_FIX_AND_FIXTURE_TEST_ONLY
- 原开发包审查：REVISE
- 本次只处理 FIX-01 / FIX-02 / FIX-03

## 修改文件

| 文件 | 修改前 SHA256 | 修改后 SHA256 |
|---|---|---|
| collector.py | 3fc2fcb8cb327b907c9cb9d8b50c01e58e332da6f3e67da1ebe748b2b692734d | ca5897187cf88d4823b820b422f1b81081a9ecde77dde69d9519b242764e46ff |
| evidence_writer.py | 083452ce09ded3f4b8ee4c1b9c58f9848090ffe6fe7b0b6a275a83dfaf809c87 | d1d3fbf9e00b746e41d0568babee3696b3300f19af2a81f1bdbd7bd9f743668c |
| isolation_guard.py | 33b8128bbf7f4fcb7843233751aee8cf354c635f5f7316768788ba8e1e036200 | e2f73d5966b12470a2dc38d5357c646641e04fce4c518123e8501b2b0eca7cf9 |
| state_store.py | f24c2e488aa289e74e5c0ae1fd46793828cc85dce5d684705e03b803c3a8c8a8 | 158e9c671836d5d3b493a6cafec18d5c01c08d29e6d3fc96193f084906f6f1fc |
| tests/run_targeted_fix_v1.py | （新增） | eade94416bd2b5ecbdcd5540c9220ac173460772ed0e2b4991f618f5f78a0e1e |

未改：fetcher.py、clock_checker.py、tests/run_t01_t28.py。

## 测试

新增定点测试 17/17 PASS。真实请求 0。原 T01–T28 未重跑。

## 保护区对账

- Registry datasets.json：4cac86cfe2e3ece4aaf2b38082678cf28658b6c2949be71f262ee3161a30ce84
- index_members：d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- DATA_CATALOG.md：ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
- Qlib calendar：e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
- Forward：90 文件，tree sha256 e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- 冻结研究包：全部未改
- DataWarehouse / Qlib bin 全树哈希：修复前未记录，标不可验证

## 交付

修复清单、前后哈希、逐文件差异、FIX 说明、新增测试与日志、写入入口审查、recover 说明、磁盘恢复说明、保护区对账、剩余限制均已落盘。

本包完成后停止，等待独立代码审查。不自动进入试运行。
