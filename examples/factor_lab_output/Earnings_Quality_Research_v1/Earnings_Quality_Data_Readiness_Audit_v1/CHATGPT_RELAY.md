【Cursor 执行完成回传】Earnings_Quality_Data_Readiness_Audit_v1

母项目：Earnings_Quality_Research_v1
Gate status：DATA_READY
Paper=NO；Live=NO；training_authorized=false；backtest_authorized=false；parameter_search_authorized=false
本包仅数据可行性审计，未计算收益/IC/分层，未训练，未回测。

三维度可计算性：
- 应计质量（accruals_ratio）：READY；CSI300均值有限值覆盖=0.9933332500000001
- 现金盈利质量（ocf_to_net_profit）：READY；CSI300均值有限值覆盖=0.9933332500000001
- 盈利持续性（net_profit_yoy | earnings_volatility | custom_AR1(ΔE)）：READY；CSI300均值有限值覆盖=0.9591665

关键数字：
- available_time 非空率：1.0
- publish≡available 率：1.0
- CSI300 核心三因子最小有限值覆盖：0.93
- CSI300 覆盖检查：PASS

PIT 约束事实：存在 available_time（公告日历；date-only 保守对齐）；禁止用报告期直接替代；禁止用最新财报倒推历史可用时点。
墙钟精度：publish 与 available 高度一致 → asof PIT 可用，事件驱动精确时点不可证。

Forward / Quant_Model_Research_v2 / 2027 / Ridge CLOSED：指纹对照未改。
勿重跑已结案 Ridge / 已 CLOSED 包；不沿用 Ridge 失败路径。
