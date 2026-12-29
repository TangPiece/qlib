# COST_V1_CA Implementation Report

- package: `COST_V1_CA`
- version_tag: `COST_V1_CA`
- cost_v1_ca_verdict: **BLOCKED**
- paper: `false` / live: `false`
- forward_untouched: `True`
- pit_corporate_action_data_available: `False`

## 目标

在冻结 COST_V1（佣金/印花税/整手/先卖后买）之上新增公司行为层，版本号 COST_V1_CA，与旧账本并存。

## 代码路径

- 旁路模块：`/Users/900game/Desktop/ai/alphalens/alphalens/examples/portfolio_share_ledger_cost_v1_ca.py`
- COST_V1 SSOT（只读复用）：`/Users/900game/Desktop/ai/alphalens/alphalens/examples/portfolio_share_ledger.py`
- 本包测试入口：`/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/LightGBM_Model_Research_v1/COST_V1_CA/run_cost_v1_ca_tests.py`
- 输出目录：`/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/LightGBM_Model_Research_v1/COST_V1_CA`

## 公司行为层设计

| 项 | 规则 |
|---|---|
| 现金分红 entitlement | **权益登记日收盘持仓** |
| 现金入账日 | 事件字段 `cash_credit_date`（派息日），可与除权日不同 |
| 禁止项 | 不得在除权日对「当前持仓」一律发钱 |
| 送转/拆股 | `ex_date` 开盘前 `shares = floor(shares * share_ratio)` |
| 费用 | CA 分录 commission/stamp=0；买卖仍走 COST_V1 `order_cost` |
| 分录 | `trades` / `ca_cash` / `ca_shares` / `daily` 分表 |

## 数据摸底

- cn_data：`/Users/900game/.qlib/qlib_data/cn_data`
- 抽样 instruments：`500`
- 事件 bin 命中：`{"cash_dividend.day.bin": 0, "dividend.day.bin": 0, "bonus_ratio.day.bin": 0, "stock_dividend.day.bin": 0, "split_ratio.day.bin": 0, "ex_div.day.bin": 0, "record_date.day.bin": 0, "div_cash.day.bin": 0}`
- 代理字段（样本）：`['dividend_yield', 'factor']`
- 结论：cn_data/features 仅有 dividend_yield / factor 等代理字段，缺少登记日/除权日/每股派息/送转比例事件表；不得用 factor 或 dividend_yield 静默伪造 CA 日历

### 候选数据源（未接入，未伪造）

- **exchange_cninfo_or_sse_szse**：巨潮/上交所/深交所分红送转公告：登记日、除权日、派息日、每股派息、送转比例
- **vendor_akshare_tushare_baostock**：AkShare/Tushare/Baostock 分红接口（需校验 PIT 可用时点与字段完整性）
- **quantdinger_canonical_corporate_action**：QuantDinger canonical corporate_action parquet（本地未落盘）
- **fund_cn_cash_dividend_staging**：fund_cn catalog 的 cash_dividend staging（当前仅落地 dividend_yield，无事件日）

## 未做事项（边界）

- 未修改 `portfolio_share_ledger.py` / 已冻结 Qlib_Model_Trading_Qualification_v1 ledger
- 未改 EP Forward journal/meta
- 未做 LightGBM 训练 / P3 正式交易资格 / Paper / Live
- 未调用 AI Relay
- 真实市场 CA 抽样：因数据缺口 **BLOCKED**

## 阻塞与根因

- verdict=`BLOCKED`
- 根因：本地缺少可追溯 PIT 公司行为事件日历；合成用例仅验证逻辑，不能替代真实数据验收

