# PIT_TURNOVER_AUDIT_01

## Gate
- status: FAIL
- gate: DATA_AUDIT
- veto_triggered: true
- Paper: NO；Live: NO
- forward_untouched: true
- announcement_alignment: UNVERIFIED（不参与通过）

## 候选
- 名称: LOW_VOL_21D_TOP10_EW
- 表达式: `-1 * Std($adjclose / Ref($adjclose, 1) - 1, 21)`
- 方向: 高分做多（高分 = 21 日收益波动更低）
- 低换手候选已放弃。本包未计算 IC，未跑回测。

## 关键数字
- 数据末端: 2026-12-15
- 成分无法解析行数: 0
- 每日成分数 min/max: 300 / 300
- IS 交易日 1459，成分数 300–300
- OOS 交易日 957，成分数 300–300
- 成分规则例外: 0
- $adjclose 覆盖率 IS/OOS: 0.9839296321681517 / 0.9986973180076628
- raw_open 覆盖率 IS/OOS: 0.9839296321681517 / 0.9986973180076628
- raw_close 覆盖率 IS/OOS: 0.9839296321681517 / 0.9986973180076628
- future_function_exception_count: 0

## 否决
- adjclose.is覆盖率低于0.99:0.9839296321681517
- raw_open.is覆盖率低于0.99:0.9839296321681517
- raw_close.is覆盖率低于0.99:0.9839296321681517
