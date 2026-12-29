# PIT `effective_available_at` Formalization

包：`Earnings_Quality_Prospective_Announcement_Source_Identity_Readiness_v1`  
实现：`pit_effective_available_at.py`  
测试：`run_pit_boundary_tests.py` → `evidence/pit_boundary_test_results.json`  
上游对照：`PIT_TIME_SEMANTICS_V2.md`（只读；本文件按 **ChatGPT 本轮公式** 形式化，二者差异见 §6）

## 0. 语义边界（冻结）

1. `effective_available_at` 是**研究截面可用时间**（as-of 门控），**不是**对官方发布时间的重新解释。  
2. 禁止用本字段覆盖 `announcement_date` / `announcement_timestamp` / `first_seen_at` / `captured_at`。  
3. 禁止静默映射为历史 Spec / Materialization 的 `available_time`。  
4. 使用**对应交易所交易日历**（实现优先 Qlib `D.calendar`；测试可注入迷你日历）。  
5. A 股规范收盘：`Close(T) = Asia/Shanghai 当日 15:00:00`（半日市 **UNVERIFIED**，需日历扩展）。

## 1. 公共算子

记交易日集合 \(\mathcal{T}\)（升序）。

\[
\mathrm{Close}(T) = T\text{ 的交易所收盘墙钟}
\]

\[
\mathrm{FirstTradingCloseNotBefore}(L)
  = \min\{\mathrm{Close}(T) \mid T\in\mathcal{T},\ \mathrm{Close}(T)\ge L\}
\]

若集合为空 → `effective_available_at = NULL`。

\[
\mathrm{NextTradingDay}(D) = \min\{T\in\mathcal{T}\mid T > D\}
\]

\[
\mathrm{NextTradingClose}(D) = \mathrm{Close}(\mathrm{NextTradingDay}(D))
\]

## 2. 前置条件

```
if not (INGESTED AND OBSERVED_WITH_RAW AND raw_archive_ok):
    effective_available_at = NULL
    # 事件在任意 KT 不可见
```

## 3. ChatGPT 本轮公式

### 3.1 DATE_ONLY

条件：`official_time_quality = DATE_ONLY`，`announcement_date = D`，`announcement_timestamp = null`。

\[
L = \max\bigl(\mathrm{NextTradingClose}(D),\ first\_seen\_at\bigr)
\]

\[
effective\_available\_at = \mathrm{FirstTradingCloseNotBefore}(L)
\]

推论：

- **禁止**公告日 \(D\) 当日收盘截面使用（日历下界至少为下一交易日收盘）。  
- 若 `first_seen_at` 晚于该下界，则以观测为准（补采不回填）。  
- 最终值对齐到交易日收盘，便于与日频研究截面一致。

### 3.2 TIMESTAMP_VERIFIED

条件：`official_time_quality = TIMESTAMP_VERIFIED`，官方可信墙钟 \(T_{off}=announcement\_timestamp\) 非空。

\[
L = \max\bigl(T_{off},\ first\_seen\_at\bigr)
\]

\[
effective\_available\_at = \mathrm{FirstTradingCloseNotBefore}(L)
\]

推论：

- 官方时间戳与 `first_seen_at` **均完整保留**作审计；门控取 max 后再对齐收盘。  
- 盘中观测且 \(L\le\) 当日收盘 → 可在**当日收盘**截面首次可用。  
- 收盘后 / 非交易日观测 → 对齐随后交易日收盘。

### 3.3 UNVERIFIABLE / ABSENT

\[
L = first\_seen\_at,\quad
effective\_available\_at = \mathrm{FirstTradingCloseNotBefore}(L)
\]

不伪造官方时间。

## 4. 可见性谓词

对决策时刻 \(KT\)（通常为某交易日收盘）：

```
visible(event, KT) :=
  INGESTED
  AND OBSERVED_WITH_RAW
  AND raw_ok
  AND not unresolved QUARANTINE/CONFLICT
  AND effective_available_at is not NULL
  AND effective_available_at <= KT
```

## 5. 边界用例（已测）

| 用例 | 分支 | 期望要点 | 结果 |
|---|---|---|---|
| 同日盘中观察 | DATE_ONLY | 不可用当日收盘；下一交易日收盘 | PASS |
| 周五公告 + 周六观察 | DATE_ONLY | 对齐下周一收盘 | PASS |
| 补采晚于公告日 | DATE_ONLY | `first_seen` 主导，收盘后对齐下一交易日 | PASS |
| 同日收盘后观察 | DATE_ONLY | 仍禁止当日收盘 | PASS |
| 盘中官方+观察 | TIMESTAMP_VERIFIED | 对齐当日收盘 | PASS |
| 收盘后官方+观察 | TIMESTAMP_VERIFIED | 对齐下一交易日收盘 | PASS |
| 晚观察主导 | TIMESTAMP_VERIFIED | max 后对齐 | PASS |
| 周末观察 | TIMESTAMP_VERIFIED | 对齐随后交易日收盘 | PASS |
| 无原文 | — | NULL | PASS |

详见 `evidence/pit_boundary_test_results.json`（10/10 PASS）。

## 6. 与上游 PIT_TIME_SEMANTICS_V2 的差异（事实）

| 分支 | V2（上游审计） | 本包（ChatGPT 本轮） |
|---|---|---|
| TIMESTAMP_VERIFIED | `effective_available_at = first_seen_at`（不对齐收盘） | `FirstTradingCloseNotBefore(max(official_ts, first_seen_at))` |
| DATE_ONLY | `max(first_seen_at, NextTradingClose(D))`（结果可为非收盘时刻若 fs 更晚） | 同上 L，再 **强制** `FirstTradingCloseNotBefore(L)` |
| 共同点 | 禁止 DATE_ONLY 当日收盘；禁止回填；官方字段不覆盖 | 同左 |

本包**不修改**上游 V2 文件；实施时以本轮 ChatGPT 公式为准，除非后续裁决改写。

## 7. 未授权

- 不标 `PIT_READY`  
- 不改 `available_time` / Spec / Materialization  
- 不跑 Shadow / 生产采集；不算因子  
