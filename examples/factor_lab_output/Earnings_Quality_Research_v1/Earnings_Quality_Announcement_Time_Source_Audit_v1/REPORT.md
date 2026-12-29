# Earnings_Quality_Announcement_Time_Source_Audit_v1

## 状态

- status: `DIAGNOSIS_COMPLETE`
- Paper: NO / Live: NO
- factor_recompute_authorized: false
- 未修改 Spec / Materialization / EP Forward / available_time / PIT

## Gate 标准（本包）

| 项 | 定义 |
|---|---|
| DIAGNOSIS_COMPLETE | 源数据可读；A–D 均有证据；逐条样本已落盘；Materialization 核心哈希未改 |
| BLOCKED | 无法读取 announce / obs 等关键源 |
| PASS | **不适用**（本包不宣称映射已修复） |

## 裁决 A–D

| 码 | 分类 |
|---|---|
| A | `ANNOUNCEMENT_FIELD_MAPPING_INVALID` |
| B | `AVAILABLE_TIME_SEMANTICS_INVALID` |
| C | `NOT_RECOVERABLE` |
| D | `SOURCE_MAPPING_ROOT_CAUSE_CONFIRMED` |

## 关键数字

- 危机日 2010-05-05 accruals 覆盖: 0.0766666666666666
- 2009FY r0 lag 中位: 455.0
- 2009FY r0 lag>365 占比: 0.951015531660693
- TTM_GAP 对照组成对: gap_n=1469 lag中位=454.0 / ok_n=18 lag中位=85.0
- publish≡available 率: 1.0
- 样本明细行数: 424
- Materialization 核心哈希未改: True

## 字段来源链摘要

1. EM 报表 `NOTICE_DATE` / `UPDATE_DATE` → `EmNoticeAnnounceAdapter`：NOTICE→r0，UPDATE>NOTICE→r1；date-only→UTC16。
2. CSMAR 仅补充 `差错更正披露日期`→r1（`csmar_correct_declare`）；**无首发公告日**。
3. staging `announce.parquet`：`publish_time ≡ available_time`。
4. Materialization `attach_announce` 按 (instrument, period, revision) 挂接；as-of 门控=`available_time`。

独立首发公告日：本地 announcement_ledger 空；CSMAR 无该字段 → **UNVERIFIABLE**（禁止用 publish_time 推断真值）。

## 异常定位结论

- 拒绝：报告期误当公告日；单纯时区/UTC16 解释；仅修订日污染 r0。
- 确认：EM `NOTICE_DATE` 对 2010 年前（及部分后续）历史期**语义上不是可靠首发披露日**，导致 available_time 系统性偏晚（2009FY 中位≈450 日），在 KT=2010-05-05 使 2009Q2–Q4 不可见 → TTM_GAP。
- 2010 年后 FY r0 中位 lag 回落至约 100–120 日（断崖证据）。

## 修复方案

见 `fix_proposal.md`（**仅方案，本包未执行**）。

## 产物

- `run_earnings_quality_announcement_time_source_audit_v1.py`
- `gate.json`
- `REPORT.md`
- `field_lineage.json`
- `sample_case_detail.csv`
- `announce_lag_stats.json`
- `announce_lag_by_year.csv`
- `time_anomaly_hypotheses.json`
- `materialization_hash_check.json`
- `fix_proposal.md`
- `CHATGPT_RELAY.md`
- `WORKER_RETURN.json`
- `announce_lag_by_industry.csv`
- `announce_lag_by_size.csv`
