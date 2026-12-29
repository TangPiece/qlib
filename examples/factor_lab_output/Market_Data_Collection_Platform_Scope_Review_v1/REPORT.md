# Market_Data_Collection_Platform_Scope_Review_v1

状态：SCOPE_REVIEW_COMPLETED_PENDING_INDEPENDENT_REVIEW  
授权级别：READ_ONLY_SCOPE_AUDIT_ONLY  
Paper=NO，Live=NO  
Phase 4：NOT_AUTHORIZED  
Collector_Runtime：NOT_AUTHORIZED  
真实 API 请求：0  
新数据采集：0  
Webhook 发送：0  
increment 目录：未创建  
Registry / DataWarehouse / Qlib / Forward：未写入  
Phase 1 round1：未扩大  
399101 日频 PIT：FAIL  
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT  
2026-12-14 至 2026-12-25 缺口：永久保留，未回补

## 结论

只读盘点已完成，等待独立评审。后续采集范围仍未冻结。当前没有任何目标数据集具备已实现的自动更新或手动更新入口。

ChatGPT 要求重点检查的三项事实：

1. A 档持续采集渠道：本轮未做真实源探测。指数调整公告/生效日事件表本地不存在。财报本地有报告期、公告日、修订标记，但官方公告自动访问仍为 UNVERIFIED，修订版本还原未证明。ETF 净值/份额有购买表，但无公布时间，独立表末日 2026-11-09。
2. B 档：ETF 复权因子与集合竞价本地有购买覆盖，但权威末日落后且版本敏感。行业历史成分/权重仅部分存在于指数快照，无公布时间。宏观、期货、期权本地缺失；能否按需补取还是历史会丢失，本轮未验证。
3. 行业指数日线：不能覆盖完整行业分类。申万完整体系缺失，中信完整缺失，中证/国证/深证仅有部分行业或行业类指数，且多条已停更。

## 本地覆盖要点

- 交易日历：Qlib 日历 2000-01-04 至 2026-12-25，6539 日；仓库 calendars 目录为空。
- 指数日线：732 只，末日 2026-12-25；其中末日仍为 2026-12-25 的 554 只；仅 SH/SZ 后缀。
- 指数成分：698 只，431 个 asof，1991-04-30 至 2026-12-11；字段仅 asof_date / index_code / code。
- 指数权重：728 只，263 个 asof，2005-04-29 至 2026-12-11；source_date 末日 2026-11-30；source_date 不等于 asof_date 的行 505497。
- 399101：254 个 asof，末日 2026-12-11 / 956 只。
- 名称含“行业”的指数日线 28 只，其中 24 只仍更新到 2026-12-25；4 只停更。这 28 只均有成分和权重快照，但仍是 MONTHLY_ASOF_NO_PUBLISH_TIME。
- 申万：名称含“申万”4 只，不是完整申万行业体系；无 801 / SI 代码。
- 中信：0。
- 中证行业类：000928-000937 中 5 只仍更新、5 只停在 2020-04-22；全指行业类 10 只中 6 只仍更新，工业/电信/公用于 2020-04-22 停更，消费于 2021-02-05 停更。
- 利润表：5891 文件 / 247888 行；报告期 2014-03-31 至 2026-09-30；公告日 2014-04-09 至 2026-10-30；公告日空值 0。
- 资产负债表 239392 行，现金流量表 5890 文件 / 247502 行，三表行数不一致。
- 披露账本：247888 行，原始披露日空值 0。
- fund_announce：581550 行，available_max 2026-11-14；publish_time 与 available_time 全表相等；修订标记 True 245931。
- fund_pit metrics/by_year：10966794 行，available_max 2026-06-06，report_period_end max 2026-03-31，落后于公告表。
- A 股日线购买面板：2000-01-04 至 2026-11-12；2026 购买行停牌/涨跌停/股本空值 0。增量协议不允许用 OHLCV 增量回填这些列。
- security_master：5582，当前主数据；ST 计数仅为当前截面。
- name_changes：13749，变更日最大 2026-10-29，公告日最大 2026-10-22。
- ETF 原始日线：2850 只，2010-01-04 至 2026-12-11。Qlib cn_data 无 ETF 日线 OHLCV。
- ETF 净值份额：2788 只，2001-08-29 至 2026-11-09，无 publish/available。
- ETF 复权因子独立表：至 2026-10-23。
- ETF 集合竞价权威年文件：至 2026-11-30。
- 宏观 / 期货 / 期权：本地无目录。
- 独立股本目录：空。
- increment 目录：不存在。

## 时间字段

- 报告期不能替代公告日。
- 公告日期目前多为日期精度，不是完整 available_time。
- asof_date 不是公布日。
- source_date 不是完整 PIT。
- 生效日无本地事件表。
- retrieved_at 本轮无新采集；既有规则仍是取得时间不得冒充官方公布时间。

## 更新可行性

- 当前自动更新：全部 NOT_IMPLEMENTED。
- 当前手动更新：全部 NOT_IMPLEMENTED。
- 399101 即使未来授权，也不能绕过 16:30 / 16:50 / 17:10。
- Phase 1 round1 仍只允许 index_daily、etf_raw_ohlc、astock_ohlcv，且 increment 目录尚不存在。
- Webhook：只审查设计需求；成功与失败都应通知、发送失败不得改采集结果、密钥不得写入报告。本轮未发送。

## 交付清单

- DATASET_CATALOG.json / DATASET_CATALOG.md
- SOURCE_COVERAGE_AUDIT.json / SOURCE_COVERAGE_AUDIT.md
- UPDATE_FEASIBILITY_MATRIX.json / UPDATE_FEASIBILITY_MATRIX.md
- PIT_TIME_FIELD_AUDIT.json / PIT_TIME_FIELD_AUDIT.md
- INDUSTRY_INDEX_TAXONOMY_AUDIT.json
- PRIORITY_AB_INDUSTRY.md
- UNAVAILABLE_PAID_MANUAL.md
- FIRST_BATCH_BLOCKERS.md
- UNVERIFIED.md
- LIMITATIONS.md
- audit_facts.json / audit_facts_supplement.json
- fingerprint_before.json / fingerprint_after.json
- file_manifest_sha256.json
- gate.json
- CHATGPT_RELAY.md

## 保护区指纹

改后与改前及既有基线一致：

- DataWarehouse 95226 files，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- index_members d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Qlib calendar e3e92e2aed82a82379450f97cb0c3aa607b4c7d54feee0e6c6313e74e3a78572，末日 2026-12-25
- registry 五文件、DATA_CATALOG.md / DATA_CATALOG.json 未变
- increment 目录仍不存在

本包完成后停止，等待独立评审。
