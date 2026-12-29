# CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1

## 包性质
- 历史探索包；已关闭 ETF 包未改写
- 2023-01-03~2026-12-11 为已观察回顾窗，不是独立 OOS
- 即使历史 Gate 通过，也只是历史候选，待独立验证
- Paper=NO；Live=NO；Forward 未改
- Gate: FAIL checks={'D0': True, 'G1': True, 'G2': True, 'G3': False, 'G4': True, 'FORWARD': True}；G5=NOT_MET

## D0 数据门
- 前复权 510300 覆盖 2012-05-28 ~ 2026-12-11
- 冻结窗日历日数 2414；缺失 0；可交易比例 1.0

## 冻结窗口与执行
- 历史探索窗 2017-01-03~2022-12-30；已观察回顾窗 2023-01-03~2026-12-11；FULL 2017-01-03~2026-12-11
- 主方案 M1：MA20/MA60 + MA200 + 均线背离过滤 + 10% 回撤止损
- 只交易 510300.SH，允许现金，现金收益 0
- T 收盘信号，T+1 开盘；整手 100；佣金 0.03% 最低 5 元；滑点 0.05%；无印花税
- 窗口首日开盘执行窗口前一交易日收盘信号

## 主方案 M1 已观察回顾窗 100k vs B0
- M1 annual_return=-0.011797 max_drawdown=-0.128462 sharpe=-0.077635 trades=50 target_changes=50
- B0 annual_return=0.030978 max_drawdown=-0.225461
- B1 annual_return=0.006854 max_drawdown=-0.248039
- M1 excess_vs_b0=-0.042775 excess_vs_b1=-0.018651

## 对照与只报告项
- M1: IS100k ann=-0.011569；OOS100k ann=-0.011797 mdd=-0.128462 sharpe=-0.077635 trades=50 cash=0.676046；OOS200k ann=-0.011743
- C1: IS100k ann=-0.004487；OOS100k ann=-0.023879 mdd=-0.250389 sharpe=-0.149316 trades=24 cash=0.576002；OOS200k ann=-0.023852
- C2: IS100k ann=0.013059；OOS100k ann=0.021916 mdd=-0.206765 sharpe=0.222606 trades=28 cash=0.491563；OOS200k ann=0.021907
- C3: IS100k ann=0.049426；OOS100k ann=-0.002401 mdd=-0.195685 sharpe=0.039654 trades=32 cash=0.467329；OOS200k ann=-0.002569
- B0 OOS100k ann=0.030978 mdd=-0.225461
- B1 OOS ann=0.006854 mdd=-0.248039

## 缺口与边界
- 对照优于主方案也只报告，不替换主方案
- 本包不授权 Paper/Live，不改原股票 OOS
- G5 独立验证门本轮无法满足
- V1 untouched=True；V2 untouched=True；MA560 untouched=True；replay_ok=True
