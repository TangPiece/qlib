# DataWarehouse_Reorg_Phase3B_Registry_Update_v1

状态：PHASE3B_REGISTRY_UPDATED  
overall：PASS  
Paper=NO，Live=NO，Forward 未改  
Phase 4：未启动

## 本轮做了什么

在 Phase 3A PASS / FROZEN 且获得 Registry 写盘授权后，只更新 Registry 登记文件。先保存原始 Registry 快照，再写入 22 个数据集完整字段、修正 4 条路径映射差异，并补齐数据来源、权威级别、分层、PIT 状态和限制说明。数据文件、别名实际指向、研究脚本、Qlib bin、Forward 均未改。

写入范围：

- `datasets.json`
- `path_aliases.json`
- 必要登记元数据：`source_registry.json`、`coverage_registry.json`、`unavailable.json`

未改：`schema_registry.json`、`lineage_registry.json`、`quality_checks.json`、`migration_registry.json`、`file_inventory_sha256.csv`、legacy catalog / metadata。

## Gate

| Gate | 结论 | 含义 |
|---|---|---|
| P3B-G01 | PASS | Phase 3A 仍为 PASS / FROZEN，未重跑 |
| P3B-G02 | PASS | 只改 Registry；数据文件 stat 指纹不变；别名解析目标不变 |
| P3B-G03 | PASS | 四条路径差异已按实际解析目标更正 |
| P3B-G04 | PASS | 22 个数据集必填字段齐全；缺证据标不可验证 |
| P3B-G05 | PASS | 集合竞价 PRIMARY / DERIVED_CACHE / ARCHIVE 三分开 |
| P3B-G06 | PASS | 399101 日频 PIT 继续 FAIL；未补造 publish_time / available_time |
| P3B-G07 | PASS | 原始快照、字段级差异、前后 SHA256 齐全 |
| P3B-G08 | PASS | 研究脚本、Qlib 引擎、Forward 指纹不变 |
| P3B-G09 | PASS | 未进入增量、去重、备份 |

硬闸门 P3B-G01 / G02 / G06 / G08 均为 PASS。JSON 解析、完整性、路径映射、事务回滚检查均通过。

## 关键数字

- 数据集：22
- 别名：23
- 字段级变更：594
- Registry 以外数据文件：95187，stat 指纹前后一致
- Forward 文件：90
- 研究包指纹：67
- 硬编码读取脚本：37
- ETF QFQ 锁定哈希仍匹配
- 集合竞价权威年文件：末日 2026-11-30，3335108 行，PRIMARY
- `_parquet_cache`：末日 2026-12-11，470130 行，DERIVED_CACHE
- CSV 归档：末日 2026-12-11，ARCHIVE
- 399101 日频 PIT：FAIL；asof 2026-12-11 / 956

## 四条路径映射更正

仅改 Registry 记录，不改别名指向：

1. security_master：planned `instruments/stock/security_master.parquet` → actual `instruments/stock/security/security_master.parquet`
2. name_changes：planned `instruments/stock/name_changes.parquet` → actual `instruments/stock/security_events/name_changes.parquet`
3. 集合竞价：planned `bars/etf/auction/base` → actual `COMPOSITE_AUCTION`
4. fund statements：planned `fundamentals/statements/staging` → actual `fundamentals/pit/sidecar/statements`

别名解析前后一致。

## SHA256

修改前：

- datasets.json `dabab1298dda3f613085fcfa7aefc7cf7b8cb122a791d331a8e43b9fd574307b`
- path_aliases.json `23dd69a86184c7c5711f2b98eb6cdc104c981d7d7dc5cd389ef7927aa306e723`
- source_registry.json `e4e420cb005f3d3236c8fa205e28866587895b4c83e77e15d02cddb1eaacb8f5`
- coverage_registry.json `76f846ce7f810427d35ba45eac16372717e3382f0ff2c4ad8fd974631f00c763`
- unavailable.json `04519f093c5fc45b3abf2c5aa7de078d85bd272d6ee9a6579a8c9ffdad5c3670`

修改后：

- datasets.json `4cac86cfe2e3ece4aaf2b38082678cf28658b6c2949be71f262ee3161a30ce84`
- path_aliases.json `a5dc8438bb4f30a3e47d52078b7bc4c44dd12dced4f84292c875a964315f5b3e`
- source_registry.json `861494dac03c56e211527739f3d499a85be619eb5a75e71c8878d917d5bcdc22`
- coverage_registry.json `05dbeb8af0cf5bb2d22f993869a4df7992e83ed8d82ae6d0d6413cd46529fd3a`
- unavailable.json `027bd8267b805c73256bca7e3d0a7737944adea19724643dda6d49652790eae4`

事务回滚检查：恢复快照后 datasets.json 回到修改前哈希；再写回后回到修改后哈希。

## 不可验证

以下日期字段因 Phase 3A 无扫描证据，登记为不可验证，未用 purchased_end 补造：

- security_master available/verified end
- name_changes available/verified end
- astock_statements purchased/available/verified end
- fund_pit purchased_end
- fund_statements_sidecar purchased/available/verified end
- csmar purchased/available/verified end
- power_yearbook purchased/available/verified end
- etf_auction_csv_archive row_count

## 证据文件

本包内：`gate.json`、`execution_summary.json`、`field_diff.json`、`registry_sha256_before.json`、`registry_sha256_after.json`、`registry_snapshot_before/`、`rollback_check.json`、`json_parse_check.json`、`completeness_check.json`、`path_mapping_check.json`、`alias_resolve_before.json`、`alias_resolve_after.json`、`fingerprint_before.json`、`fingerprint_after.json`、`data_stat_before.json`、`data_stat_after.json`、`key_reads_before.json`、`key_reads_after.json`。

## 停止条件

本轮已停止，等待独立评审。未进入 Phase 4。未做增量、ETF 物理去重、GitHub 备份、研究重跑、训练或回测。

## 独立评审冻结

ChatGPT 接受补充回滚证据审计后，将 Phase 3B 冻结为 PASS_WITH_LIMITATIONS。Registry 更新主体通过；回滚原子性保持 NOT_VERIFIED。Phase 4 未授权。
