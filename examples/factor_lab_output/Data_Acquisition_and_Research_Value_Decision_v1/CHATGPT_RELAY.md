【Cursor 执行完成回传】Data_Acquisition_and_Research_Value_Decision_v1

状态：DECISION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_DATA_ACQUISITION_AND_RESEARCH_VALUE_DECISION_ONLY
包名：Data_Acquisition_and_Research_Value_Decision_v1（独立目录）

交付物：research_dependency_matrix.csv、pit_requirement_matrix.csv、data_source_cost_matrix.csv、purchase_priority_matrix.csv、non_pit_usable_datasets.csv、deferred_or_abandoned_datasets.csv、decision_report.md；另有 FROZEN_SPEC.md、REPORT.md、gate.json、LIMITATIONS.md、local_recon_facts.json、前后指纹和 SHA256 清单。

关键数字：
- 数据集 24；研究项目 15（必含 12 项，另加 399101 小市值、ETF 趋势与轮动、个股截面量价方向评分）
- 依赖关系 53 条；PIT 用途 41 条
- P0 0；P1 6；P2 6；DEFER 6；ABANDON 6
- 严格 PIT 数据集 12
- 非 PIT 可用数据集 19
- 费用 UNKNOWN 21；合同与使用限制 UNKNOWN 21；其余 3 项为本地派生

优先级：
- P0 为 0：没有来源被证实能提供可信公布时间和完整版本链，费用和合同未知。
- P1：指数调整公告/公布日/生效日；指数历史成分；财报首次披露版本；财报更正修订及版本链；历史 ST 状态；行业历史成分及权重。
- P2：指数历史权重；停复牌历史；历史股本及证券状态；退市及生命周期事件；ETF 复权因子；行业指数日线。
- DEFER：399101 历史成分；ETF 历史 NAV；ETF 历史份额；ETF 集合竞价；股指期货；期权。
- ABANDON（仅指放弃新增采购）：指数日线；ETF 原始 OHLCV；A 股原始 OHLCV；技术指标；市场广度指标；其他派生指标。
- 行业历史成分及权重 P1，行业指数日线 P2，分别结论。

只读补充事实：
- Qlib csi300 区间在 2026-12-14 与官方 30 进 30 出一致；2017 至 2026-11 的批量切换日均在月末，csi500/800/1000 同样，未与官方生效日核对。
- ETF 集合竞价表 3335108 行 source 全为 daily_open，量额全空，价格等于日线开盘价。
- ETF 净值止于 2026-11-09，份额止于 2026-10-15；2017 年份额非空 17.9%，2025 年 73.8%。
- fund_industry_map 每股 1 行；CSI300 申万一级区间覆盖 948/949，退出日为推断，无权重。
- 标准化报告期表 247888 行全部 pit_usable=True，其中 192147 行随次年同期刷新、18927 行异常更新。
- 退役归档含申万一级 31 只、ETF 净值 30 只、ETF 份额 26 只，已停用，非权威源。
- 未发现研究脚本使用指数权重、ETF 净值份额、ETF 集合竞价、股指期货或期权。

口径：每项数据集均有 ALLOWED_RESEARCH_USE 和 PROHIBITED_RESEARCH_USE；DATA_ACCESS 与 HISTORICAL_PIT 分开；ETF 份额变化不解释为真实资金流；行业指数日线不等于行业分类历史。

完整性检查：7 个必需交付物齐全，字段完整，无空单元格。
引用既有审计：是（Scope Review、Source Qualification、Evidence Gap Closure），未重跑。
真实 API/下载/采集：0
供应商联系/询价/采购/费用：0
代码/Registry/DataWarehouse/Qlib 修改：否
Scheduler/Runtime/Webhook：未操作
回测/训练：未运行
Phase 1 round1：未改；Phase 4：NOT_AUTHORIZED
Paper=NO；Live=NO；Forward 未改

保持结论：数据源资格 NOT_PASSED；历史 PIT NOT_PASSED；P0-A/B/D NOT_PIT_QUALIFIED；399101 日频 PIT FAIL；MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT；10 个交易日缺口未回补；无数据集升级为 QUALIFIED。
优先级不是采购授权。采购、开发、采集均未授权。

保护区指纹前后一致：
- DataWarehouse 95226 files e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files 3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
