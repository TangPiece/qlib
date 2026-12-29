# PIT_AMOUNT_AUDIT_01

## Gate
- status: FAIL
- gate: DATA_AUDIT_AMOUNT
- veto_triggered: true
- Paper: NO；Live: NO
- forward_untouched: true
- announcement_alignment: UNVERIFIED（不参与通过）
- 执行价格覆盖率不参与本包通过。IS 0.9839296321681517，OOS 0.9986973180076628。

## 候选
- 名称: LOW_AMOUNT_21D_TOP10_EW
- 表达式: `-1 * Mean($amount, 21)`
- 方向: 高分做多（高分 = 21 日成交额更低）
- 本包未计算 IC，未跑回测。

## 关键数字
- $amount 存在: True
- $amount 覆盖率 IS/OOS: 0.9839296321681517 / 0.9986973180076628
- 分母含停牌: true
- 每日成分数 min/max: 300 / 300
- 成分规则例外: 0
- 无法解析行数: 0
- 数据末端: 2026-12-15
- future_function_exception_count: 0

## 否决
- amount.is覆盖率低于0.99:0.9839296321681517
