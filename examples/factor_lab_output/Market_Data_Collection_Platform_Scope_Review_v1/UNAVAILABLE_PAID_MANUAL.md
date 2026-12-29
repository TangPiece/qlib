# 不可获取、需付费、需人工维护清单

不能确认的项记 UNKNOWN，不猜测。

## 本地缺失或明确不可自动获得

| 项 | 状态 | 说明 |
|---|---|---|
| index_adjustment_announce_events | UNAVAILABLE | 无本地事件表 |
| index_adjustment_effective_events | UNAVAILABLE | 无本地事件表 |
| industry_index_daily_sw 完整体系 | UNAVAILABLE | 无 801/SI |
| industry_index_daily_citic | UNAVAILABLE | 无中信行业指数 |
| macro_vintages | UNAVAILABLE | 无宏观目录 |
| index_futures_daily | UNAVAILABLE | 无期货目录 |
| options_daily | UNAVAILABLE | 无期权目录 |
| astock_st_history | UNAVAILABLE | 无独立历史 ST 表 |
| fund_cn/share_capital | UNAVAILABLE | 空目录 |
| warehouse calendars | UNAVAILABLE | 目录存在但 0 文件 |
| index_members 月度续期源 | unavailable_auto | 既有 registry |
| index_weights 月度续期源 | unavailable_auto | 既有 registry |
| ETF 净值/份额/复权/竞价购买口径续期 | unavailable_auto | 既有 registry |
| CSMAR 835 列自动等价源 | unavailable_auto | 既有 registry |
| 399101 历史调样文件 | 既有探测不可稳定获得 | “样本历史调样文件不存在” |
| 399101 日频 PIT | FAIL | 不得修补 |
| 2026-12-14 至 2026-12-25 成分缺口 | 永久保留 | 不得回补 |
| 分钟线 | deleted_local | 需要时提醒重新下载 |
| L2 raw | missing | 不可从本地 raw 重建 |

## 需付费或额外授权

| 项 | 状态 |
|---|---|
| CSMAR | 本地为已购 VIP 原始/宽表；未来刷新是否仍需付费 = UNKNOWN |
| 申万完整行业指数/成分 | 是否需付费或授权 = UNKNOWN，本轮未验证 |
| 中信完整行业指数/成分 | 是否需付费或授权 = UNKNOWN，本轮未验证 |
| CNINFO / 交易所公告自动访问 | 合规与官方 API = UNVERIFIED |
| 其他商业源 | UNKNOWN |

## 需人工维护或当前只能人工处理

| 项 | 状态 |
|---|---|
| 全部目标数据集的自动更新 | 当前 NOT_IMPLEMENTED |
| 全部目标数据集的手动更新 | 当前 NOT_IMPLEMENTED |
| 399101 | 即使未来授权，也不能用通用手动更新绕过 16:30 / 16:50 / 17:10 |
| Webhook | 仅设计需求；本轮未读密钥、未发送 |
| 购买底仓更正 | 必须走 corrections 审批，禁止覆盖 base |
| ETF 竞价 cache / CSV | 只能人工区分，不得按最新日期升权威源 |
