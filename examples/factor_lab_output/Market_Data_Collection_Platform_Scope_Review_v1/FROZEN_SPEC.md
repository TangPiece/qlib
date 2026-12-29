# Market_Data_Collection_Platform_Scope_Review_v1 冻结规格

授权来源：ChatGPT「【执行授权】Market_Data_Collection_Platform_Scope_Review_v1」。  
授权级别：READ_ONLY_SCOPE_AUDIT_ONLY。  
本包只做只读盘点与数据源可行性审查，不构成开发、采集或 Runtime 授权。

Paper=NO，Live=NO，Forward 不改。  
Phase 4：NOT_AUTHORIZED。  
Collector_Runtime：NOT_AUTHORIZED。

## 盘点目标

围绕待确认目标范围，建立数据集目录，并逐项审查现有底仓、历史覆盖、数据来源及未来更新可行性。

### A档：时点关键数据

- 全部指数历史成分、历史权重
- 指数调整公告、调整公布日、调整生效日
- 财报三大报表、报告期、公告日、修订事件
- 财务 PIT 及实际可用时间
- 股票历史停复牌、ST、退市状态
- 股票历史简称、历史股本
- ETF 历史净值、历史份额
- 交易日历及关键时间信息

### B档：历史版本敏感数据

- ETF 复权因子
- ETF 集合竞价
- 行业历史成分、历史权重
- 宏观历史观测及发布版本
- 股指期货历史数据
- 期权历史数据

### 第一批重点增加

- 全部可获取的行业指数日线
- 申万、中信及其他可获取行业分类体系分别登记
- 行业指数日线与行业历史成分、权重分开盘点

## 每个数据集必须输出

dataset_id、数据定义和字段清单、当前本地文件及 SSOT 位置、购买历史起止日期、最新数据日期、历史记录数量及覆盖缺口、数据源名称与官方/非官方属性、是否能重新下载完整历史、是否存在历史修订及版本还原能力、是否具备 publish_time / available_time 证据、是否支持自动更新、是否支持手动更新、更新频率/更新时间和交易日历依赖、是否需要付费或额外授权、PIT 资格判断、当前限制和建议优先级。

不能确认的字段填写 UNKNOWN 或 UNAVAILABLE，不得猜测。

## 重点审查规则

- 区分报告期、公告日、公布日、生效日、asof_date、source_date、available_time 和 retrieved_at
- 不得将当前截面冒充历史 PIT
- 不得将数据取得时间冒充官方公布时间
- 不得因为历史行情可以下载，就推断历史成分和财报版本也可以恢复
- 对 399101 既有 PIT 缺陷和历史缺口单独记录，不得试图修补
- 区分历史购买覆盖与未来增量更新能力
- 对自动更新和手动更新分别评估
- 对 Webhook 只审查设计需求，不读取、输出或测试密钥，不发送消息

## 严格禁止

- 不请求真实 API
- 不采集任何新数据
- 不安装或启动 Scheduler、Collector Runtime
- 不发送 Webhook
- 不创建 increment 目录
- 不写入 Registry、DataWarehouse、Qlib、Forward
- 不修改任何冻结协议
- 不扩大 Phase 1 round1
- 不回补历史缺口
- 不修改 399101 Collector 代码
- 不执行回测、Paper 或 Live

## 既有冻结状态保持

- Phase 1 round1 仅允许 index_daily、etf_raw_ohlc、astock_ohlcv
- round1 排除 fund_factors_daily、etf_nav_share、etf_auction、etf_adj_factor_purchased_refresh、l2_daily_factors、index_members、index_weights、csmar
- 399101 历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- 399101 日频 PIT：FAIL
- 2026-12-14 至 2026-12-25 共 10 个交易日缺口永久保留
- 后续采集范围尚未冻结

## 最终状态

SCOPE_REVIEW_COMPLETED_PENDING_INDEPENDENT_REVIEW

完成后停止，等待独立评审。
