【Cursor 执行完成回传】DataWarehouse_Reorg_Phase3B_Registry_Update_v1_Rollback_Evidence_Audit

状态：ROLLBACK_EVIDENCE_AUDIT_COMPLETE
overall：PASS_WITH_LIMITATIONS
只读审计：是
Registry 未重写
Phase 3B 未重跑
Paper=NO，Live=NO，Forward 未改
Phase 4 未启动

五个 Registry 文件哈希对照：
datasets.json
  snapshot_before / before = dabab1298dda3f613085fcfa7aefc7cf7b8cb122a791d331a8e43b9fd574307b
  live / after = 4cac86cfe2e3ece4aaf2b38082678cf28658b6c2949be71f262ee3161a30ce84
path_aliases.json
  snapshot_before / before = 23dd69a86184c7c5711f2b98eb6cdc104c981d7d7dc5cd389ef7927aa306e723
  live / after = a5dc8438bb4f30a3e47d52078b7bc4c44dd12dced4f84292c875a964315f5b3e
source_registry.json
  snapshot_before / before = e4e420cb005f3d3236c8fa205e28866587895b4c83e77e15d02cddb1eaacb8f5
  live / after = 861494dac03c56e211527739f3d499a85be619eb5a75e71c8878d917d5bcdc22
coverage_registry.json
  snapshot_before / before = 76f846ce7f810427d35ba45eac16372717e3382f0ff2c4ad8fd974631f00c763
  live / after = 05dbeb8af0cf5bb2d22f993869a4df7992e83ed8d82ae6d0d6413cd46529fd3a
unavailable.json
  snapshot_before / before = 04519f093c5fc45b3abf2c5aa7de078d85bd272d6ee9a6579a8c9ffdad5c3670
  live / after = 027bd8267b805c73256bca7e3d0a7737944adea19724643dda6d49652790eae4

当前五个文件 SHA256 与 Phase 3B 报告 after 值一致。
当前 live Registry 15 个文件整体哈希与 after 记录一致。
其余 10 个未授权登记文件哈希与 before 一致。

回滚机制：恢复函数按整个 Registry 目录快照逐文件复制，覆盖 15 个登记文件，因此覆盖全部五个写入文件。失败路径也是恢复整目录快照。

原回滚演练实际覆盖：
本次审计未重跑演练。
原演练判定条件是整个 Registry 15 文件哈希图分别等于 before 和 after，因此判定覆盖五个文件，不是只比较 datasets.json。
但原产物 rollback_check 只摘录了 datasets.json 哈希，Phase 3B 回传也只写了 datasets.json。本次只读审计补齐五文件对照，不把只读对照表述为重新实测五文件回滚演练。

五文件事务恢复原子性：NOT_VERIFIED
原因：恢复是顺序文件复制，没有文件系统事务日志。原演练最终全量哈希匹配，不能证明中断场景下的原子恢复。

Gate：
RBA-G01 PASS
RBA-G02 PASS
RBA-G03 PASS
RBA-G04 PASS
RBA-G05 PASS
RBA-G06 NOT_VERIFIED
RBA-G07 PASS
RBA-G08 PASS

本轮已停止，等待独立评审。
