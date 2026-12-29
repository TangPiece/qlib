# Turning Point Label Spec v1

冻结来源：ChatGPT Phase 0 裁决。阈值一次性冻结，禁止搜索。

## 历史趋势

`Trend_t,21 = Close_t / Close_t-21 - 1`

- Trend > 0：此前上涨
- Trend < 0：此前下跌
- Trend = 0：无明确历史趋势
- 不足 21 个交易日：不参与拐点标签

## 波动率

`r_t = ln(Close_t / Close_t-1)`

`sigma_21,t = Std(r_t-20 ... r_t)`，窗口 21，ddof=1

`B_t = 1.5 * sigma_21,t`

只用 T 日及之前数据。

## REVERSAL_CANDIDATE

观察未来 k=1..21：

- 此前上涨且 `Close_t+k / Close_t - 1 <= -B_t` → 下跌反转候选
- 此前下跌且 `Close_t+k / Close_t - 1 >= B_t` → 上涨反转候选

记录首次触发日与距离 T 的交易日数。

## REVERSAL_CONFIRMED

首次触发之后再观察 5 个交易日，至少 3 日收盘仍处于反转阈值之外，则为确认；否则为 `REVERSAL_UNCONFIRMED`。

确认是事后标签。必须分别记录：T、首次触发日、确认日、标签可用日。

确认窗尚未结束：`PENDING_CONFIRMATION`，不得记为未发生反转。
