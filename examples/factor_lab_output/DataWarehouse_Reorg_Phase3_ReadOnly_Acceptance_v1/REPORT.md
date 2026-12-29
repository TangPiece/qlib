# DataWarehouse_Reorg_Phase3_ReadOnly_Acceptance_v1

状态：PHASE3_SPEC_READY  
执行：未授权，未开始  
Paper=NO，Live=NO，Forward 未改，数据仓未改

## 本轮做了什么

用户指令为“继续”。ChatGPT 判定：Phase 2 已完成，不应重复迁移；“继续”只进入 Phase 3 规划，不授权写盘。

本轮只起草 `DataWarehouse_Reorg_Phase3_ReadOnly_Acceptance_v1` 执行规格。没有做只读验收跑数，没有改 registry，没有增量，没有去重，没有备份。

## 规格要点

1. 先只读验收新仓库
2. 再形成 Registry 完善方案
3. 产物先留在本包，不直接写入数据仓
4. 计划映射、实际别名、磁盘现状必须分列
5. PIT、完整性、可读性、派生属性分开判定

## 起草时已看到的登记缺口

当前数据仓 registry 仍是 Phase 1 复制件。`path_aliases.json` 仍记录 Phase 1 计划目标，与 Phase 2 实际别名不完全相同，涉及证券主数据、更名事件、基金 statements 旁路，以及集合竞价组合别名。

`datasets.json` 目前只有部分数据集的 id、target、purchased_end，尚未覆盖完整登记字段。

这些只是规格输入事实，不是 Phase 3 验收结论。

## 仍禁止

增量更新、ETF 物理去重、GitHub 备份、Qlib bin 重算、研究脚本修改、历史研究重跑、399101 回填、Forward 修改。
