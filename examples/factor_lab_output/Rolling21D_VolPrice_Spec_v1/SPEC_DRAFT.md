# Rolling21D_VolPrice_Spec_v1 — 规格草案（Cursor 侧，未冻结）

> 状态：**DRAFT / 待 ChatGPT 裁决**。本轮只写规格与只读数据事实；未训练、未计算 IC、未分层、未回测。  
> Paper=NO，Live=NO；EP Forward 未改（文件指纹前后一致）。  
> 数据事实：[`DATA_FACTS.json`](DATA_FACTS.json)（由 [`data_facts_v1.py`](data_facts_v1.py) 生成，无填补）。  
> 遵守：`alphalens/docs/research/trading_research_protocol_v1.md`（COST_V1、CSI300 PIT、IS/OOS 切分、T+1 Open）。

## 1. 研究问题

用 T 日收盘后可得的最近 21 个交易日量价行为，预测 T+1 开盘买入、T+21 收盘卖出的横截面收益。
对照两条路线：

- 实验 A：21 日窗口滚动统计汇总特征（每股每日 1 行）。
- 实验 B：保留 21 日逐日序列（每股每日 21×N 矩阵）。

核心问题：21 日成交行为的「累计统计」与「变化过程」哪个携带预测信息，时序结构是否带来增量。

## 2. 时点与标签

| 项 | 定义 |
|---|---|
| Universe | CSI300 PIT（`~/.qlib/qlib_data/cn_data/instruments/csi300.txt` + `qb.load_point_in_time_mask`） |
| 交易日历 | `qlib.data.D.calendar`；禁止自写日期加减 |
| IS | 2017-01-03 ~ 2022-12-30（1459 个交易日） |
| OOS | 2023-01-03 ~ 数据末日 2026-12-18（960 个交易日；标签成熟的最后信号日 2026-11-19，共 939 天） |
| 信号时点 | T Close 之后 |
| 特征窗口 | T-20 ~ T，共 21 个交易日，含 T 当日完整数据；不得使用 T+1 任何数据 |
| 入场 | T+1 Open |
| 出场 | T+21 Close（H=21，协议预注册主 horizon） |
| 标签 | `Ref($close, -21) / Ref($open, -1) - 1`（研究用复权价） |
| 交易价格 | raw = `to_raw_price(adj, factor)`（仅后续交易阶段使用） |

## 3. 实验 A 候选特征（滚动统计）

| 名称 | Qlib 表达式 | 维度 |
|---|---|---|
| AMT_SUM21 | `Sum($amount, 21)` | 成交额 |
| AMT_MEAN21 | `Mean($amount, 21)` | 成交额 |
| AMT_STD21 | `Std($amount, 21)` | 成交额 |
| AMT_MAX21 | `Max($amount, 21)` | 成交额 |
| AMT_MIN21 | `Min($amount, 21)` | 成交额 |
| VOL_SUM21 | `Sum($volume, 21)` | 成交量 |
| VOL_MEAN21 | `Mean($volume, 21)` | 成交量 |
| VOL_STD21 | `Std($volume, 21)` | 成交量 |
| VOL_MAX21 | `Max($volume, 21)` | 成交量 |
| VOL_MIN21 | `Min($volume, 21)` | 成交量 |
| RET21 | `$close / Ref($close, 20) - 1` | 价格 |
| RVOL21 | `Std($close / Ref($close, 1) - 1, 21)` | 价格波动 |
| TURN_MEAN21 | 待定（见第 7 节） | 换手率 |

说明：

- 成交额总和只代表交易活跃度，不代表资金净流入。
- AMT_SUM21 与 AMT_MEAN21 在窗口完整时只差常数倍，二者横截面排序相同；VOL 同理。
- 候选模型：Ridge、LightGBM（是否训练、训练哪个，待裁决）。

## 4. 实验 B 候选设计（逐日序列，仅设计不实现）

- Dataset：`qlib.contrib.data.dataset.MTSDatasetH`，`seq_len=21`（[`qlib/contrib/data/dataset.py`](../../../qlib/contrib/data/dataset.py)）。
- 每日输入列：`$open, $high, $low, $close, $volume, $amount`（截面或时序归一化方式待定）。
- 候选模型：LSTM、GRU、TCN。
- 与实验 A 使用相同的 Universe、标签、切分与评价口径。

## 5. 切分与泄漏控制

- 时间顺序切分，禁止随机切分。
- 标签覆盖 T+1 ~ T+21，相邻样本标签区间高度重叠：训练 / 验证 / OOS 三段之间至少 Purge / Embargo 21 个交易日。
- 禁止根据 OOS 结果修改切分、H、特征集或模型超参。

## 6. 可交易性

- T+1 开盘停牌，或 T+1 一字涨停的股票，不能假设按开盘价买入。
- 这一规则用于后续组合与交易阶段（LEAN 只消费 Qlib Signal Snapshot），本轮不做回测。

## 7. 数据事实（摘自 DATA_FACTS.json）

| 项 | IS | OOS |
|---|---|---|
| PIT 在册「股票×日」格数 | 437,700 | 288,000 |
| `$open/$close/$volume/$amount` 覆盖率（四者相同） | 0.98393 | 0.99870 |
| 有行但值为 NaN（停牌） | 7,024 | 276 |
| 无行情行 | 10 | 98 |
| `$volume == 0` | 0 | 0 |
| 21 日窗口 21 天全有效比例 | 0.97217 | 0.99665 |
| 21 日窗口有效天数 < 15 的比例 | 0.01711 | 0.00172 |
| T+1 开盘停牌比例 | 0.00060 | 0.00011 |
| T+1 一字涨停比例 | 0.00022 | 0.00013 |
| T+1 一字跌停比例 | 0.00061 | 0.000056 |
| T+1 开盘跳空 ≥ 9.5% 比例（诊断） | 0.00053 | 0.00158 |
| 标签可算比例 | 0.97890 | 0.99753（截至 2026-11-19） |
| 每截面有效标签股票数 均值 / 最小 | 293.7 / 271 | 299.3 / 296 |
| 标签 均值 / 中位数 | 0.00483 / -0.00461 | 0.00366 / -0.00641 |
| 标签 P1 / P99 | -0.2355 / 0.3477 | -0.2266 / 0.3933 |

字段：

- 行情字段：`open/high/low/close/volume/amount/vwap/factor/change/adjclose`。
- 财务字段 30 个（`pe_ttm/pb/ps_ttm/pcf/roe/...`），以及 100 个 L2 字段。
- **无交易换手率字段，也无流通股本 / 总股本字段**。`asset_turnover` 是财务口径的总资产周转率，不是交易换手率。

## 8. 待定项（交 ChatGPT 裁决）

1. 换手率维度的口径：本地没有换手率与股本字段。
2. 成交额与价格字段的 IS 覆盖率为 0.98393，缺失主要是停牌造成的「有行但 NaN」。Data Gate 的覆盖率是否把停牌格计入分母，尚未定义。
3. 特征窗口：本草案取 T-20 ~ T（21 天）；原始描述中 T-21 ~ T 为 22 天，需最终确认。
4. 实验 A 的模型选择与是否训练；实验 B 是否启动。
5. 21 日窗口内有缺失时（IS 2.8% 的样本不足 21 天）的处理：保留 Qlib 滚动算子的原生结果，还是要求窗口完整。

## 9. 本轮产物

| 文件 | 说明 |
|---|---|
| `data_facts_v1.py` | 只读数据事实统计脚本 |
| `DATA_FACTS.json` | 数据事实 |
| `SPEC_DRAFT.md` | 本文件 |
| `CHATGPT_RELAY.md` | 发给 ChatGPT 的正文（无路径、无菜单） |
