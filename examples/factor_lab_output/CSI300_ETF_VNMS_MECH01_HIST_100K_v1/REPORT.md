# CSI300_ETF_VNMS_MECH01_HIST_100K_v1

## 包性质
- 100k 历史评估；200k 未跑
- 只交易 510300.SH；M0 只引用 MECH-04，不重跑
- 评估窗 2015-01-05~2026-12-11 不是独立 OOS
- Paper=NO；Live=NO；Forward 未改
- Gate: FAIL

## 100k 绝对结果
- M1: ann=-0.044868 mdd=-0.569712 sharpe=-0.238759 roundtrips=43 hold=0.447622 cost=4566.91 vnms_sells=17 trend_sells=26
- C0: ann=-0.016298 mdd=-0.517274 sharpe=-0.029975 roundtrips=27 hold=0.485183 cost=3652.50 vnms_sells=0 trend_sells=27
- C1: ann=-0.007983 mdd=-0.362029 sharpe=-0.004981 roundtrips=25 hold=0.430393 cost=3686.82 vnms_sells=0 trend_sells=25
- B0: ann=0.028210 mdd=-0.453632 sharpe=0.228148 roundtrips=0 hold=1.000000 cost=79.72 vnms_sells=0 trend_sells=0
- M0 引用: ann=-0.053267 mdd=-0.650070 sharpe=-0.327691 roundtrips=53

## 增量比较
- M1 vs C0: {'annual_not_worse': False, 'mdd_not_worse': False, 'sharpe_not_worse': False, 'at_least_one_improvement': False, 'pass': False, 'excess_annual_vs_ctrl': -0.02856947594827508}
- M1 vs C1: {'annual_not_worse': False, 'mdd_not_worse': False, 'sharpe_not_worse': False, 'at_least_one_improvement': False, 'pass': False, 'excess_annual_vs_ctrl': -0.03688452221761551}

## 成本归因 M1-C0
- extra_commission=342.9055
- extra_slippage=571.5035
- extra_cost=914.4090
- extra_roundtrips=16

## 偏离卖出事件
- n_events=17
- summary={'5': {'n': 17, 'mean': 0.01746092403439078, 'n_up': 13, 'n_down': 4, 'n_flat': 0}, '10': {'n': 17, 'mean': 0.01983009103640983, 'n_up': 11, 'n_down': 6, 'n_flat': 0}, '20': {'n': 17, 'mean': 0.014704856017479492, 'n_up': 9, 'n_down': 8, 'n_flat': 0}, '60': {'n': 17, 'mean': -0.0038044588882994936, 'n_up': 8, 'n_down': 9, 'n_flat': 0}}

## 分段收益（已观察历史，非独立 OOS）
- M1: {'2015-2016': -0.41150679970659987, '2017-2019': 0.06662937774512567, '2020-2022': 0.009702548145366308, '2023-2026': -0.06986891893148917}
- C0: {'2015-2016': -0.2124391000646868, '2017-2019': 0.09471950412681007, '2020-2022': -0.014187377122073519, '2023-2026': -0.026215758884254647}
- C1: {'2015-2016': -0.12978571946126827, '2017-2019': 0.14748943497809663, '2020-2022': -0.12921034407096987, '2023-2026': 0.0486695702299762}
- B0: {'2015-2016': -0.06487530155573529, '2017-2019': 0.2959162847539547, '2020-2022': -0.01067735855762364, '2023-2026': 0.12375270820538775}

## 对账
- B0 对齐 MECH-04: True
- C1 对齐 MECH-04: True
- 关闭包未改: True
- data_reasons=[]
- stop_reasons=['M1 完整买卖回合超过 30']
