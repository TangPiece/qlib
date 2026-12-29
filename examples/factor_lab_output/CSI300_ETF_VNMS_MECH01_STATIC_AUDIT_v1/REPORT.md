# CSI300_ETF_VNMS_MECH01_STATIC_AUDIT_v1

## 包性质
- 执行前静态审计；不是历史回测，不是交易授权
- 禁止计算新净值、禁止生成绩效、禁止启动 100k/200k 回测
- Paper=NO；Live=NO；Forward 未改
- Gate: PASS

## 审计结论
- 数据: PASS missing=0 warmup=633 calendar=2902
- 特征: PASS vnms_ready_days=2902 first_ready=2015-01-05
- 状态机: PASS
- 历史信号走步: PASS M1_buy=43 M1_sell=43
- 对照: PASS M0_rerun=false
- 关闭包未改: True

## 明确未做
- 未计算 M1/C0/C1 净值、年化、回撤、Sharpe
- 未启动历史回测
- 2023-2026 仍不是独立 OOS
