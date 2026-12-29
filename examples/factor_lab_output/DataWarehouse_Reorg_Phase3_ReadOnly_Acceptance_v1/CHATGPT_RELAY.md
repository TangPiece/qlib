【Cursor 执行完成回传】DataWarehouse_Reorg_Phase3_ReadOnly_Acceptance_v1

状态：PHASE3_SPEC_READY
执行授权：false
DISK_WRITE=NOT_AUTHORIZED
REGISTRY_WRITE=NOT_AUTHORIZED
Paper=NO，Live=NO，Forward 未改，数据仓未改

用户指令：继续
上一轮裁决已执行：只编制 Phase 3 执行规格，不执行验收，不写盘。

前置事实：
- Phase 2 仍为 COMMITTED / PASS
- 未重跑迁移，未重跑已完成审计
- increment 非隐藏文件 0，backup 文件 0
- 未开始增量、ETF 物理去重、GitHub 备份、Qlib bin 重算、研究脚本修改、历史研究重跑

本轮规格范围：
A. 新仓库只读验收：映射、路径与文件、行数字段时间覆盖、来源与分层、PIT 与质量、不可用清单、旧路径兼容
B. Registry 完善字段：dataset_id、dataset_path、source、data_layer、purchased_end、available_end、update_method、adjustment_method、pit_status、schema_version、checksum、 limitations

起草时已登记的缺口事实：
- 当前 registry 仍是 Phase 1 复制件
- path_aliases 仍记录 Phase 1 计划目标，与 Phase 2 实际别名不完全相同
- 差异至少包括 security_master、name_changes、fund statements 旁路、集合竞价组合别名
- datasets.json 尚未覆盖完整登记字段
- 以上是规格输入，不是 Phase 3 验收结论

硬闸门草案：前置冻结、只读零修改、PIT 不回填、范围隔离、Forward 不变
本轮未执行这些闸门。
