# Index_399101_Collector_Development_v1_Targeted_Fix_v2

## 结论

定点修复 v2 与新增 Fixture 测试已完成，等待独立代码审查。  
状态：TARGETED_FIX_V2_COMPLETED_PENDING_INDEPENDENT_REVIEW  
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
Registry / index_members / DATA_CATALOG / Qlib calendar / DataWarehouse 全树 / Qlib cn_data 全树 / 冻结包：UNCHANGED  
399101 日频 PIT：FAIL  
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT  
原 T01–T28：未重跑  
v1 十七项定点测试：未重跑

## 授权

- 授权级别：LOCAL_TARGETED_CODE_FIX_AND_FIXTURE_TEST_ONLY
- 依据：Targeted Fix v1 独立审查 REVISE；FIX-01 REVISE；FIX-02 FAIL；FIX-03 FAIL

## 修改文件

| 文件 | 修改前 SHA256 | 修改后 SHA256 |
|---|---|---|
| collector.py | ca5897187cf88d4823b820b422f1b81081a9ecde77dde69d9519b242764e46ff | e212f8aa1973180e9e443971686ba851146b0e337d3ab507c566f96e24f7019e |
| evidence_writer.py | d1d3fbf9e00b746e41d0568babee3696b3300f19af2a81f1bdbd7bd9f743668c | b45b4491a84f8ff6ebc78659fddd3edb787cd941b0a0ac30f0f170b82ba796f1 |
| isolation_guard.py | e2f73d5966b12470a2dc38d5357c646641e04fce4c518123e8501b2b0eca7cf9 | 043b254fae95e75da0e2e2cbf41d9c84aa5420b8bfdb94a4baaec0083e55c36f |
| scheduler.py | 83e4a7d251141d61908eb44412beee353364b48c0c8125e2cc5e3863bafd914d | 6c37c05a663b763cfd750585d1b19a70c5145511e212431b9d6ebb6db53d4ee7 |
| state_store.py | 158e9c671836d5d3b493a6cafec18d5c01c08d29e6d3fc96193f084906f6f1fc | 64d217edd06a2c2e3c2cc6515787036cecdafdca614a9268b05d58507e51afd1 |
| tests/run_targeted_fix_v2.py | （新增） | 810604ec0bcadaae7139e2092c940d2e80e283eae731fadf6e6c6cf13106819c |
| transaction_store.py | （新增） | f4eb31c87d17052aa3259da84b15e0f157fc9cf42608095a2a89558552266cf2 |

## 测试

新增定点测试 33/33 PASS。

## 保护区对账

- Registry datasets.json：4cac86cfe2e3ece4aaf2b38082678cf28658b6c2949be71f262ee3161a30ce84
- index_members：d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- DATA_CATALOG.md：ea7a85733d574e446f5b58aa7276db1d18fe7030a7c5f5d638c46d252ffcc323
- Qlib calendar：e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572
- Forward：90 文件，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- DataWarehouse 全树：95226 文件，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 全树：1037939 文件，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b

本包完成后停止。
