【Cursor 执行完成回传】Market_Data_Collection_Platform_Scope_Review_v1

状态：SCOPE_REVIEW_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_SCOPE_AUDIT_ONLY
后续采集范围冻结：否
开发授权：否
采集授权：否
Collector_Runtime：NOT_AUTHORIZED
真实 API 请求：0
新数据采集：0
Webhook 发送：0
Scheduler 安装：否
increment 目录创建：否
Registry / DataWarehouse / Qlib 写入：否
Phase 1 round1 扩大：否
Phase 4：NOT_AUTHORIZED
Paper=NO
Live=NO
Forward：UNTOUCHED
399101 日频 PIT：FAIL
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
2026-12-14 至 2026-12-25 共 10 个交易日缺口：未回补

盘点范围：A 档时点关键数据、B 档历史版本敏感数据、行业指数日线；行业日线与行业成分/权重分开登记。目录数据集 36 项。不能确认的字段记 UNKNOWN 或 UNAVAILABLE。

A 档关键事实：
- 交易日历：引擎日历 2000-01-04 至 2026-12-25，6539 日；仓库日历目录存在但 0 文件；无会话时刻表
- 指数成分：698 只，431 个 asof，1991-04-30 至 2026-12-11；字段仅 asof_date/index_code/code；无 publish_time/available_time
- 指数权重：728 只，263 个 asof，至 2026-12-11；source_date 末日 2026-11-30；source_date 不等于 asof_date 共 505497 行
- 指数调整公布日/生效日事件表：本地不存在
- 利润表 5891 文件 / 247888 行；报告期至 2026-09-30；公告日至 2026-10-30；公告日空值 0
- 资产负债表 239392 行；现金流量表 5890 文件 / 247502 行；三表行数不一致
- 披露账本 247888 行；原始披露日空值 0；无 available_time
- fund_announce 581550 行，至 2026-11-14；publish_time 与 available_time 全表相等；修订标记 True 245931
- fund_pit metrics/by_year 10966794 行，available_max 2026-06-06，report_period_end max 2026-03-31，落后于公告表
- 财报官方源 CNINFO/SSE/SZSE/BSE 自动访问与合规：既有结论仍为 UNVERIFIED
- 停牌/股本：存在于购买日线至 2026-11-12；无独立事件时钟；增量不可回填非 OHLCV 列
- 历史 ST：无独立表；security_master 特别处理仅为当前截面
- 退市：security_master 含退市日，已退市 342，未知 17；完整事件链未独立核验
- 历史简称：name_changes 13749 行，变更日最大 2026-10-29，公告日最大 2026-10-22
- ETF 净值/份额：2788 只，至 2026-11-09；无 publish/available
- 399101：254 个 asof，末日 2026-12-11 / 956 只；本包未修补

B 档关键事实：
- ETF 复权因子独立表至 2026-10-23；其后仅日线内嵌因子
- ETF 集合竞价权威年文件至 2026-11-30；cache/CSV 不得升权威源
- 行业历史成分/权重：名称含“行业”的 28 只指数均有快照，但仍无公布时间；申万/中信完整行业成分权重本地不存在
- 宏观、股指期货、期权：本地无目录；可否按需补取或存在版本丢失，本轮未验证

行业指数日线：
- 本地指数日线 732 只，仅 SH/SZ；无 801/SI/CI
- 名称含“行业”28 只，其中 24 只更新到 2026-12-25；4 只停更
- 名称含“申万”4 只，不是完整申万一级/二级/三级体系
- 中信 0
- 中证 000928-000937：5 只仍更新，5 只停在 2020-04-22
- 全指行业类：工业/电信/公用于 2020-04-22 停更，消费于 2021-02-05 停更
- 结论：不能覆盖完整申万/中信/中证行业分类体系
- 行业指数日线不是行业历史成分

更新可行性：
- 当前自动更新：全部未实现
- 当前手动更新：全部未实现
- 自动与手动分开评估，不能互相替代
- 399101 既有时刻 16:30/16:50/17:10 未被本包修改
- Phase 1 round1 仍仅 index_daily、etf_raw_ohlc、astock_ohlcv
- Webhook 只审查设计需求：成功失败均需通知、发送失败不得改采集结果、密钥不入报告；本轮未读密钥、未发送

ChatGPT 指定三项检查结果：
- A 档持续采集渠道：本轮未验证；调整公告、财报修订、ETF 份额公布时间均无已证实持续渠道
- B 档：复权/竞价有购买覆盖但版本敏感；宏观/期货/期权本地缺失且补取或丢失风险未验证
- 行业指数日线：不能覆盖完整分类体系

改后指纹与改前及既有基线一致：
- DataWarehouse 95226 files，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- index_members d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Qlib calendar 末日 2026-12-25
本包完成后停止。
