# 原规格与修订稿 DIFF

对照对象：`Index_399101_Collector_Development_Spec_v1` 原文，combined SHA256 `88b9fa41d920040b941e6670a55ae685d5b963cf965d100dea36331ad7823749`。  
原文文件未改。本 DIFF 只记录修订稿新增或收紧的规则。

## 1. Scheduler

| 项 | 原规格 | 修订稿 |
|---|---|---|
| 状态转移表 | 仅列状态名，要求覆盖执行规格状态机 | 给出完整转移表 |
| 16:30 成功后 | 未写明后续时刻是否请求 | 16:50 / 17:10 不得再请求 |
| 重试条件 | 仅写最多 3 次 | 仅前次未取得有效成功快照才进入下一重试时刻 |
| 重启 | 未写 | 恢复 StateStore，不得重置当日请求次数 |
| 重复触发 | 风险矩阵只要求新 capture_id | 同一 slot+attempt 幂等跳过 |
| 错过时刻 | 漏跑补失败记录 | 不得在非固定时刻补造成功采集 |
| 跨日 | 未写次数重置 | 新交易日重置 attempt_no；上日无记录补失败 |
| 暂停计数 | 写“连续 3 日无成功” | 明确 `DAY_FAILED` 与 `DAY_ANOMALY` 都计入 |
| 恢复 | 须另记事件 | 恢复事件字段化，且不得自动恢复 |

## 2. EvidenceWriter

| 项 | 原规格 | 修订稿 |
|---|---|---|
| capture_id | 只要求文件名包含 capture_id | 冻结公式 `399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>` |
| 提交 | 先落盘 raw 再解析 | temp -> fsync -> SHA256 -> 最终 raw -> manifest -> parsed |
| 半文件 | 未写 | 给出识别规则，半文件不得记成功 |
| manifest 未完成 | 未写 | 不得登记成功 |
| DUPLICATE | 状态清单无此状态 | 同日不同名单全部保留，记 DUPLICATE |
| 磁盘失败 | 失败并告警 | 保持不回退旧名单，并与暂停条件对齐 |

## 3. ClockChecker

| 项 | 原规格 | 修订稿 |
|---|---|---|
| 三态 | 仅列出 SYNCED/UNSYNCED/UNKNOWN | 给出判定依据 |
| UNKNOWN | 未写 B 阻断 | 与 UNSYNCED 同等不得用于 B |
| 状态缺失 | 未写 | 不得用于 B |
| request_finished_at | 接口未强制 | 必须记录 |
| 检测方法 | 未写 | 必须记录方法和原始结果；不得把 UNKNOWN 写成 SYNCED |

## 4. IsolationGuard

| 项 | 原规格 | 修订稿 |
|---|---|---|
| 写入口 | 原则性禁止旁路 | 列出全部写入口必须过 Guard |
| `..` / 符号链接 | 未写 | 规范化 + 真实路径检查 |
| 保护区 | Registry/Qlib/index_members/Forward/冻结包 | 明确含 Qlib 日历和购买仓，范围不缩小 |
| 越权日志 | 未写字段 | 固定事件字段和 deny_reason |

## 5. 接口与架构

| 项 | 原规格 | 修订稿 |
|---|---|---|
| Validator.decision | 无 DELAYED / DUPLICATE | 补齐，与 T03 / T20 一致 |
| Alerter | 仅模块表出现 | 补正式接口契约 |
| 架构图 | 无成功后停请求、无 PAUSED 回边细节 | 同步修订 |

## 6. 测试

| 项 | 原规格 | 修订稿 |
|---|---|---|
| 用例 | T01–T16，输入未单列 | 保留 T01–T16，补固定输入/条件，新增 T17–T28 |
| 执行 | 未执行 | 仍全部 NOT_RUN |

## 7. 未改变的冻结口径

- 主源参数、40 秒、每日最多 3 次、16:30/16:50/17:10
- 历史月频口径与日频 PIT FAIL
- A 阶段结论上限 `TASK_RECORD_AND_EVIDENCE_MANAGEMENT_PASS`
- 成功快照日数为 0 时 A3=`N/A`
- 不授权开发、启动、接口请求、Phase 4
