# CSI300_ETF_MA_MECH04_2015_2026_FROZEN_V1

## 包性质
- 冻结规格 SPEC-510300-MA-MECH-04；1 主方案 M0 + 7 对照 C1-C7，不增删
- 只交易 510300.SH；允许空仓现金，现金收益 0
- 使用“偏离”不是“背离”；偏离只是机制之一
- 评估窗 2015-01-05~2026-12-11 整窗只作历史评估，不宣称独立 OOS
- 2023-01-03~2026-12-11 已被此前 510300 研究观察，不得写成独立 OOS
- 冻结规格未写初始资金。执行口径：主判 100,000 元；200,000 元只报告
- Paper=NO；Live=NO；Forward 未改
- Gate: FAIL checks={'D0': True, 'G-P1': False, 'G-P2': False, 'G-P3': False, 'G-P4': False, 'FORWARD': True, 'NO_STOP': False, 'CLOSED_UNTOUCHED': True, 'NO_LOOKAHEAD': True, 'EXEC_CLEAN': True}；G5=NOT_MET；independent_oos=false；tradable=False
- 即使通过也只是历史候选，不是独立 OOS，不是实盘授权

## D0 数据门
- 前复权 510300 覆盖 2012-05-28 ~ 2026-12-11
- 冻结窗日历日数 2902；有效交易日 2902；缺失 0
- 预热有效交易日 633；收盘缺失比例 0.0

## 冻结窗口与执行
- 评估窗 2015-01-05~2026-12-11
- T 收盘信号，T+1 开盘成交；不补仓；卖出全部持仓
- 买入无法成交则信号作废不追单；卖出无法成交则继续持仓，次日重新评估
- 卖出成交后 5 个交易日内不生成买入信号，从卖出成交日起算（含成交日）
- 整手 100；买价=开盘×(1+0.05%)；卖价=开盘×(1-0.05%)；佣金 0.03% 最低 5 元；无印花税
- 涨跌停 LIMIT_PCT=0.10，PRICE_TICK=0.001
- 经验分位数：升序第 ceil(p×n) 个值；窗口截至 T-1 过去 756 个有效交易日；样本不足 504 则对应规则不触发/不生成新信号
- B0：评估窗首个交易日开盘买入，之后不卖出、不补仓，期末按收盘估值，不扣期末卖出费用
- B1 沪深300 指数只报告
- 评估窗从现金起步，不执行窗外信号
- Native LEAN 无法吞入锁定前复权 parquet，使用专用账本；前复权不再除 Qlib $factor

## 主方案 M0 100k vs B0
- M0 annual_return=-0.053267 vol=0.137792 sharpe=-0.327691 max_drawdown=-0.650070 calmar=-0.081941
- M0 annual_turnover=9.523966 roundtrips=53 hold_ratio=0.430737 cash_ratio=0.569263
- B0 annual_return=0.028210 vol=0.223273 sharpe=0.228148 max_drawdown=-0.453632 calmar=0.062188
- B1 annual_return=0.007964 vol=0.214140 sharpe=0.144703 max_drawdown=-0.466961
- G-P1 年化>B0: False；G-P2 |MDD|<|B0|: False；G-P3 夏普>B0: False；G-P4 回合 3~30: False
- M0 200k 只报告: ann=-0.053435 mdd=-0.650816 sharpe=-0.328312
- stop_reasons: ['M0 完整买卖回合 53 > 30']

## 全方案 100k / 200k
- M0 100k: ann=-0.053267 vol=0.137792 sharpe=-0.327691 mdd=-0.650070 calmar=-0.081941 turnover=9.523966 roundtrips=53 hold=0.430737 cash=0.569263 signals=106 unfilled=0
  M0 200k 只报告: ann=-0.053435 mdd=-0.650816 sharpe=-0.328312 roundtrips=53 turnover=9.535880
- C1 100k: ann=-0.007983 vol=0.121458 sharpe=-0.004981 mdd=-0.362029 calmar=-0.022052 turnover=4.302129 roundtrips=25 hold=0.430393 cash=0.569607 signals=50 unfilled=0
  C1 200k 只报告: ann=-0.008001 mdd=-0.362337 sharpe=-0.005031 roundtrips=25 turnover=4.305870
- C2 100k: ann=-0.015339 vol=0.044477 sharpe=-0.325224 mdd=-0.165209 calmar=-0.092845 turnover=3.646128 roundtrips=21 hold=0.091316 cash=0.908684 signals=42 unfilled=0
  C2 200k 只报告: ann=-0.015356 mdd=-0.165381 sharpe=-0.324890 roundtrips=21 turnover=3.651134
- C3 100k: ann=-0.016097 vol=0.096713 sharpe=-0.118948 mdd=-0.474793 calmar=-0.033903 turnover=6.039197 roundtrips=35 hold=0.228119 cash=0.771881 signals=70 unfilled=0
  C3 200k 只报告: ann=-0.016129 mdd=-0.475100 sharpe=-0.119041 roundtrips=35 turnover=6.046931
- C4 100k: ann=-0.001684 vol=0.012964 sharpe=-0.123603 mdd=-0.036058 calmar=-0.046712 turnover=0.523572 roundtrips=3 hold=0.004824 cash=0.995176 signals=6 unfilled=0
  C4 200k 只报告: ann=-0.001684 mdd=-0.036058 sharpe=-0.123603 roundtrips=3 turnover=0.523572
- C5 100k: ann=-0.001855 vol=0.135513 sharpe=0.054320 mdd=-0.417435 calmar=-0.004444 turnover=3.032769 roundtrips=18 hold=0.521365 cash=0.478635 signals=36 unfilled=0
  C5 200k 只报告: ann=-0.001865 mdd=-0.417826 sharpe=0.054337 roundtrips=18 turnover=3.036352
- C6 100k: ann=0.045265 vol=0.109829 sharpe=0.458294 mdd=-0.169563 calmar=0.266953 turnover=1.607903 roundtrips=9 hold=0.292212 cash=0.707788 signals=18 unfilled=0
  C6 200k 只报告: ann=0.045340 mdd=-0.169576 sharpe=0.458488 roundtrips=9 turnover=1.608890
- C7 100k: ann=0.001328 vol=0.104113 sharpe=0.065238 mdd=-0.262928 calmar=0.005052 turnover=1.564569 roundtrips=9 hold=0.285665 cash=0.714335 signals=18 unfilled=0
  C7 200k 只报告: ann=0.001322 mdd=-0.263129 sharpe=0.065213 roundtrips=9 turnover=1.566002
- B0 100k: ann=0.028210 vol=0.223273 sharpe=0.228148 mdd=-0.453632 calmar=0.062188 turnover=0.070159 roundtrips=0 hold=1.000000 cash=0.000000
- B0 200k 只报告: ann=0.028247 mdd=-0.454083 sharpe=0.228289
- B1: ann=0.007964 vol=0.214140 sharpe=0.144703 mdd=-0.466961 calmar=0.017056 turnover=0 roundtrips=0 hold=1 cash=0

## 缺口与边界
- 对照只报告，即使优于 M0 也不得替换主方案
- 本包不授权 Paper/Live，不改原股票 OOS，不改 EP Forward
- G5/独立验证本轮 NOT_MET
- 已关闭包 untouched={'v1': True, 'v2': True, 'ma560': True, 'ma_filter': True, 'ma_div': True}；old_scripts_untouched=True
- lookahead_reasons=[]；exec_issues=[]
