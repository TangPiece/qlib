# CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1

## 包性质
- 相对 V2 仅把 C2 改为 MA5/MA60；V1/V2 FAIL 包未改写
- 主方案仍为 M1；C2 只报告，不替换主方案
- 研究回测候选，不是实盘授权
- Paper=NO；Live=NO；Forward 未改
- Gate: FAIL checks={'D0': True, 'G1': True, 'G2': True, 'G3': False, 'G4': True, 'FORWARD': True}

## D0 数据门
- 前复权 510300 覆盖 2012-05-28 ~ 2026-12-11
- 冻结窗日历日数 2414；缺失 0；可交易比例 1.0

## 冻结窗口与执行
- IS 2017-01-03~2022-12-30；OOS 2023-01-03~2026-12-11；FULL 2017-01-03~2026-12-11
- 只交易 510300.SH，允许现金，现金收益 0
- T 收盘信号，T+1 开盘；整手 100；佣金 0.03% 最低 5 元；滑点 0.05%；无印花税
- 窗口首日开盘执行窗口前一交易日收盘信号

## 主方案 M1 OOS 100k vs B0
- M1 annual_return=-0.019496 max_drawdown=-0.147850 sharpe=-0.141160 trades=54 target_changes=54
- B0 annual_return=0.030978 max_drawdown=-0.225461
- B1 annual_return=0.006854 max_drawdown=-0.248039
- M1 excess_vs_b0=-0.050474 excess_vs_b1=-0.026350

## 对照与只报告项
- M1: IS100k ann=-0.005056；OOS100k ann=-0.019496 mdd=-0.147850 sharpe=-0.141160 trades=54 cash=0.625905；OOS200k ann=-0.019425
- C1: IS100k ann=-0.011215；OOS100k ann=-0.019496 mdd=-0.147850 sharpe=-0.141160 trades=54 cash=0.625905；OOS200k ann=-0.019425
- C2: IS100k ann=-0.002267；OOS100k ann=0.061531 mdd=-0.138767 sharpe=0.520269 trades=34 cash=0.522214；OOS200k ann=0.061640
- C3: IS100k ann=0.063154；OOS100k ann=0.031007 mdd=-0.171527 sharpe=0.279359 trades=36 cash=0.407671；OOS200k ann=0.031071
- B0 OOS100k ann=0.030978 mdd=-0.225461
- B1 OOS ann=0.006854 mdd=-0.248039

## 缺口与边界
- 对照优于主方案也只报告，不替换主方案
- 本包不授权 Paper/Live，不改原股票 OOS
- V1 untouched=True；V2 untouched=True；replay_ok=True
