# CAT 项目关闭说明

1. 最终判定：`NOT_TRADABLE`
2. 关键失败指标：total_return=-0.48377685881707, annualized_return=-0.0828775334138403, max_drawdown=-0.6412643293011381, sharpe=-0.297627937227605, excess_total_return=-0.8806446536589764, rank_ic_mean=0.0092551586104256, icir=0.070766181322803, total_cost=181703.26094927895
3. 分年失败事实：见 cat_t2_yearly_attribution.csv。2019/2021/2022/2023/2024/2026 策略收益为负；2020/2025 为正但仍需对照基准。
4. 成本拖累与换手：total_cost=181703.26094927936, turnover=73.48762864380889, n_trades=3242
5. RankIC/ICIR：rank_ic_mean=0.0092551586104256, icir=0.070766181322803
6. 执行审计通过不等于可交易。T1 audit 全过，只说明规则执行完整。
7. 未调参、未重训、未重跑另一套规则。T2 只读。
8. 项目状态：`CLOSED_AS_FAILED`
9. 不再安排交易执行任务。Paper=NO，Live=NO。
