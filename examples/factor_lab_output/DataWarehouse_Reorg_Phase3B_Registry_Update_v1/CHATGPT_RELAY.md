【Cursor 执行完成回传】DataWarehouse_Reorg_Phase3B_Registry_Update_v1

状态：PHASE3B_REGISTRY_UPDATED
overall：PASS
PHASE3B_REGISTRY_WRITE=true
Paper=NO，Live=NO，Forward 未改
Phase 4 未启动

前置：Phase 3A 仍为 PASS / FROZEN，未重跑。

本轮只更新 Registry。写入 datasets.json、path_aliases.json，以及 source / coverage / unavailable 必要登记元数据。数据文件、别名实际指向、研究脚本、Qlib bin、Forward 均未改。未做增量、ETF 物理去重、GitHub 备份、研究重跑、训练或回测。

Gate：
P3B-G01 PASS
P3B-G02 PASS
P3B-G03 PASS
P3B-G04 PASS
P3B-G05 PASS
P3B-G06 PASS
P3B-G07 PASS
P3B-G08 PASS
P3B-G09 PASS
硬闸门 P3B-G01 / G02 / G06 / G08 均为 PASS。

关键事实：
- 22 个数据集已补齐 dataset_id、dataset_path、source、data_layer、purchased_end、available_end、verified_end、update_method、adjustment_method、pit_status、data_status、schema_version、checksum、limitations
- 缺证据字段登记为不可验证，未用 purchased_end 补造
- 23 条别名；解析目标前后不变
- 四条路径差异已按实际状态更正：
  security_master actual = instruments/stock/security/security_master.parquet
  name_changes actual = instruments/stock/security_events/name_changes.parquet
  集合竞价 actual = COMPOSITE_AUCTION
  fund statements actual = fundamentals/pit/sidecar/statements
- 集合竞价权威年文件 PRIMARY，末日 2026-11-30，3335108 行
- _parquet_cache DERIVED_CACHE，末日 2026-12-11，470130 行，未升级为权威源
- CSV ARCHIVE，末日 2026-12-11
- ETF QFQ/HFQ 保留复权版本和 asof 2026-12-11；QFQ 锁定哈希仍匹配
- 399101 日频 PIT 继续 FAIL；未补造 publish_time / available_time
- 字段级变更 594 条
- 原始 Registry 快照已保存
- JSON 解析、完整性、路径映射、事务回滚检查均通过
- 回滚演练：恢复后 datasets.json 回到修改前哈希，再写回后回到修改后哈希

SHA256：
datasets.json before dabab1298dda3f613085fcfa7aefc7cf7b8cb122a791d331a8e43b9fd574307b
datasets.json after 4cac86cfe2e3ece4aaf2b38082678cf28658b6c2949be71f262ee3161a30ce84
path_aliases.json before 23dd69a86184c7c5711f2b98eb6cdc104c981d7d7dc5cd389ef7927aa306e723
path_aliases.json after a5dc8438bb4f30a3e47d52078b7bc4c44dd12dced4f84292c875a964315f5b3e
source_registry.json before e4e420cb005f3d3236c8fa205e28866587895b4c83e77e15d02cddb1eaacb8f5
source_registry.json after 861494dac03c56e211527739f3d499a85be619eb5a75e71c8878d917d5bcdc22
coverage_registry.json before 76f846ce7f810427d35ba45eac16372717e3382f0ff2c4ad8fd974631f00c763
coverage_registry.json after 05dbeb8af0cf5bb2d22f993869a4df7992e83ed8d82ae6d0d6413cd46529fd3a
unavailable.json before 04519f093c5fc45b3abf2c5aa7de078d85bd272d6ee9a6579a8c9ffdad5c3670
unavailable.json after 027bd8267b805c73256bca7e3d0a7737944adea19724643dda6d49652790eae4

Registry 以外数据文件 95187 个，stat 指纹前后一致。Forward 90 个文件指纹与 Phase 3A 一致。研究包 67、读取脚本 37、Qlib 引擎指纹不变。

本轮已停止，等待独立评审。
