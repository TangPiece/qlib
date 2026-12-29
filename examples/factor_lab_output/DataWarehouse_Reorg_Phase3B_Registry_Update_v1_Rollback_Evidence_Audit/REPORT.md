# DataWarehouse_Reorg_Phase3B_Registry_Update_v1_Rollback_Evidence_Audit

状态：ROLLBACK_EVIDENCE_AUDIT_COMPLETE  
overall：PASS_WITH_LIMITATIONS  
只读审计，未重写 Registry，未重跑 Phase 3B  
Paper=NO，Live=NO，Forward 未改  
Phase 4：未启动

## 审计目的

补全 Phase 3B 事务回滚证据。不重新执行 Registry 写入，不重跑回滚演练。

## 五个 Registry 文件哈希对照

| 文件 | snapshot_before | before 记录 | snapshot_after / 当前 live | after 记录 | 当前是否等于 after |
|---|---|---|---|---|---|
| datasets.json | dabab1298dda3f613085fcfa7aefc7cf7b8cb122a791d331a8e43b9fd574307b | 同左 | 4cac86cfe2e3ece4aaf2b38082678cf28658b6c2949be71f262ee3161a30ce84 | 同左 | 是 |
| path_aliases.json | 23dd69a86184c7c5711f2b98eb6cdc104c981d7d7dc5cd389ef7927aa306e723 | 同左 | a5dc8438bb4f30a3e47d52078b7bc4c44dd12dced4f84292c875a964315f5b3e | 同左 | 是 |
| source_registry.json | e4e420cb005f3d3236c8fa205e28866587895b4c83e77e15d02cddb1eaacb8f5 | 同左 | 861494dac03c56e211527739f3d499a85be619eb5a75e71c8878d917d5bcdc22 | 同左 | 是 |
| coverage_registry.json | 76f846ce7f810427d35ba45eac16372717e3382f0ff2c4ad8fd974631f00c763 | 同左 | 05dbeb8af0cf5bb2d22f993869a4df7992e83ed8d82ae6d0d6413cd46529fd3a | 同左 | 是 |
| unavailable.json | 04519f093c5fc45b3abf2c5aa7de078d85bd272d6ee9a6579a8c9ffdad5c3670 | 同左 | 027bd8267b805c73256bca7e3d0a7737944adea19724643dda6d49652790eae4 | 同左 | 是 |

快照位置：Phase 3B 包内 `registry_snapshot_before/` 与 `registry_snapshot_after/`。  
当前 live Registry 共 15 个文件，整体哈希与 after 记录一致。其余 10 个未授权文件哈希与 before 一致。

## 回滚机制覆盖范围

Phase 3B 的恢复函数按整个 Registry 目录快照逐文件复制，覆盖全部 15 个登记文件，因此覆盖上述五个写入文件。失败路径也是恢复整目录快照，不是只恢复 datasets.json。

## 原回滚演练实际覆盖

原演练没有在本次审计中重跑。

原演练判定条件是：

- 恢复后，整个 Registry 15 文件哈希图必须等于 before
- 再写回后，整个 Registry 15 文件哈希图必须等于 after

因此演练判定本身覆盖了五个文件，不是只比较 datasets.json。  
但 `rollback_check.json` 产物只摘录了 datasets.json 的恢复/再写回哈希，Phase 3B 回传报告也只写了 datasets.json，造成“五文件回滚未逐条列出”的证据缺口。本次只读审计补齐了五文件 before/after/live/snapshot 对照。

不得把本次只读对照表述为“重新实测了五文件回滚演练”。

## 原子性

事务恢复原子性：**NOT_VERIFIED**。

原因：恢复过程是顺序 `shutil.copy2`，没有文件系统事务日志。若恢复中途中断，理论上可能留下部分文件已恢复、部分未恢复的状态。原演练最终完成且全量哈希匹配，只能证明那次演练跑完后状态一致，不能证明中断场景下的原子恢复。

## Gate

| Gate | 结论 |
|---|---|
| RBA-G01 Phase 3B 执行记录仍在 | PASS |
| RBA-G02 当前五文件等于 after SHA256 | PASS |
| RBA-G03 快照与 before/after 记录一致 | PASS |
| RBA-G04 回滚机制覆盖五文件 | PASS |
| RBA-G05 原演练覆盖范围已如实说明 | PASS |
| RBA-G06 五文件事务原子性 | NOT_VERIFIED |
| RBA-G07 Forward 未改 | PASS |
| RBA-G08 本审计未重写 Registry | PASS |

## 停止

补充审计已停止，等待独立评审。未启动 Phase 4。
