# Earnings_Quality_Prospective_Announcement_Ledger_v1

## 状态

- **status**: `DESIGN_COMPLETE`
- Paper: **NO** / Live: **NO**
- `ledger_architecture_design_authorized`: true
- `production_collection_authorized`: **false**
- `factor_calculation_authorized`: false
- 未执行生产采集；未重物化；未算 IC/训练/回测；未改 Spec / Materialization / available_time / Forward

## 上游裁决（写入本包）

| 项 | 结论 |
|---|---|
| Spec | `FROZEN` |
| Materialization | `FAIL`；语义补充 `BLOCKED_BY_UNRECOVERABLE_HISTORICAL_ANNOUNCEMENT_TIME`；**不改判为 Alpha FAIL** |
| Source Audit | `DIAGNOSIS_COMPLETE` |
| Recovery Feasibility | `DIAGNOSIS_COMPLETE` |
| 方案 C | **接受**：终止当前历史 PIT 因子研究路径 |
| 方案 D | **设计**：独立前瞻公告时间采集账本（本包） |
| 四因子历史研究 | `BLOCKED_PIT_DATA`；定义保留；**禁止转入 IC** |

## 本包做了什么

端到端**采集架构设计与审计文档**（D0），不接入因子计算、不写生产账本。

### 设计交付清单

1. **数据表结构** — `SCHEMA.md` / `schema.json`  
   必填字段：instrument, report_period, announcement_type, source, announcement_date, announcement_timestamp, first_seen_at, captured_at, source_document_id, document_hash, revision_of, ingestion_status；明确首发/修订/更正链。
2. **时间语义协议** — `TIME_SEMANTICS.md`  
   官方公告日期 / 官方时间戳 / 系统首次观察 / 本地采集 / 报告期五类分离；日期不得冒充时间戳；不可验证 → `UNVERIFIABLE`；禁止混成单一 `available_time`。
3. **前瞻 PIT 协议** — `PIT_PROTOCOL.md`  
   仅 `INGESTED` + 原始证据 + `first_seen_at ≤ KT`；禁止修订回填、禁止由报告期/入库时间推断首发。
4. **采集架构** — `COLLECTION_ARCHITECTURE.md`  
   定时采集、漏采检测、失败重试、重复识别、修订追踪、原文归档、SHA256、来源监控、完整性审计。
5. **监控与异常** — `MONITORING_AND_EXCEPTIONS.md`
6. **测试方案** — `TEST_PLAN.md`（首发修订、重复冲突、单调性、hash、漏采、延迟、PIT 回放）
7. **保留策略** — `RETENTION_POLICY.md`
8. **实施计划与 Gate** — `IMPLEMENTATION_PLAN.md`（明示 production 未授权）
9. **可选骨架** — `skeletons/ledger_dry_run_skeleton.py`（dry-run / 拒绝生产写入）

## Materialization 哈希

- 核心文件：`core_mismatch_n=0`，**未改**
- 非核心漂移：仅 `WORKER_RETURN.json` / `_run_log.txt`（与上游审计一致）
- 本包未写入 Materialization 目录

## Gate 标准（本包）

| 状态 | 定义 |
|---|---|
| `DESIGN_COMPLETE` | 协议文档齐全；字段/时间语义无混用；授权位正确；哈希未改；未生产采集 |
| `BLOCKED` | 无法完成设计 |
| Alpha/IC `PASS` | **不适用** |

## 关键约束摘要

- 接受 **C** / 设计 **D**
- `production_collection_authorized=false`
- Paper/Live=NO
- 历史四因子 = BLOCKED_PIT_DATA，不进 IC
- worker 不自行 AI Relay

## 阻塞

- 无（设计完成）。生产采集与因子接入等待后续显式授权。
