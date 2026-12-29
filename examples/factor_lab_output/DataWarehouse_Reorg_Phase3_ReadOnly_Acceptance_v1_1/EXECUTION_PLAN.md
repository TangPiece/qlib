# Phase 3A / 3B 执行方案

本文件是执行方案，不是执行记录。当前零写盘。

## 0. 当前授权

- Phase 3A 只读验收：未授权
- Phase 3B Registry 写入：未授权
- 数据仓写盘：未授权

本轮只提交规格供审查。

## 1. Phase 3A 只读验收顺序

1. 冻结 Phase 2 COMMITTED、Forward、研究指纹、引擎指纹、当前 registry 哈希
2. 扫描新仓库真实路径与物理文件
3. 解析全部 legacy alias，记录 planned_path / actual_path / legacy_alias / alias_type / resolved_target
4. 按数据集核对字段、行数、时间覆盖
5. 核对来源、分层、原始/派生属性
6. 原样继承 PIT 与不可用状态，禁止自动升级
7. 输出 Registry 差异报告
8. 复核验收前后指纹一致

3A 失败只记录 FAIL，不修目录，不改别名，不写 Registry。

## 2. Phase 3B 前置条件

必须同时满足：

- Phase 3A 总体 PASS
- 单独的 Registry 写盘授权
- 原始 Registry 快照已保存

3B 只更新 Registry，不改数据文件、别名、研究脚本、Qlib bin、Forward。

## 3. 明确不做

- 不按 Phase 1 计划路径回改 Phase 2 目录
- 不重跑 Phase 2 迁移
- 不启动增量、去重、备份
