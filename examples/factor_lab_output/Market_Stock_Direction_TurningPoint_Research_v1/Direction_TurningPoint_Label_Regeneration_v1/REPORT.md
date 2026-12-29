# Direction_TurningPoint_Label_Regeneration_v1

- 总 Gate：**PASS**
- 父包 Phase 0 当前仍为 CONDITIONAL；本包建议：PASS
- Phase 1 授权：false
- Paper=NO；Live=NO
- Forward 未改：true
- 父包旧标签/方向标签未改：true
- 公式：`sigma=Std(logret,21,ddof=1)*sqrt(21); B=1.5*sigma`
- 数据末日：2026-12-17

## 新标签

- 市场新标签条数：2418
- 个股新标签条数：725400；有效 T 收盘：717992；已计算 barrier：711962

## R01 公式核验

- 代码含 sqrt(21)：True
- 市场手工核对不一致：0
- 个股抽样不一致：0

## R03 覆盖率

- 市场趋势/波动/候选：1.0 / 1.0 / 1.0
- 个股趋势/波动/候选（有效 T 收盘，候选分母排除右删失）：0.9963230788086775 / 0.9916015777334566 / 0.9915276860607253
- 确认窗可观察 市场/个股：1.0 / 0.9998065103573868
- 右删失 市场/个股：21 / 6262

## 状态分布

- 市场：{'NO_CANDIDATE': 2115, 'REVERSAL_CONFIRMED': 188, 'REVERSAL_UNCONFIRMED': 94, 'PENDING_CANDIDATE_WINDOW': 21}
- 个股有效收盘：{'NO_CANDIDATE': 614232, 'UNDETERMINED': 6030, 'REVERSAL_CONFIRMED': 57873, 'REVERSAL_UNCONFIRMED': 29970, 'NO_CLEAR_TREND': 3608, 'PENDING_CONFIRMATION': 17, 'PENDING_CANDIDATE_WINDOW': 6262}

## R05 新旧差异

- 市场状态变化：1279；触发日变化：1446
- 个股状态变化：387924；触发日变化：441850
- 变化原因：FORMULA_SQRT21：新阈值放大 sqrt(21) 倍，候选更难触发；不视为数据错误

## R04 / R06

- 时间对齐失败 市场/个股：0 / 0
- 复现：{'reread_market_status_mismatch': 0, 'reread_stock_status_mismatch': 0, 'regen_market_mismatch': 0, 'regen_stock_sample_mismatch': 0, 'pass': True}

## 失败 / 条件原因

- FAIL：无
- CONDITIONAL：无

本包即使 PASS，也不得自行把父包 Phase 0 改判为 PASS，也不得启动 Phase 1。
