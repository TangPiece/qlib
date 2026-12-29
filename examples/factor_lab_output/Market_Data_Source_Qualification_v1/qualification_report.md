# Market_Data_Source_Qualification_v1

状态：SOURCE_QUALIFICATION_COMPLETED_PENDING_INDEPENDENT_REVIEW  
授权级别：READ_ONLY_SOURCE_QUALIFICATION_ONLY  
数据源资格：NOT_PASSED  
历史 PIT 资格：NOT_PASSED  
Paper=NO，Live=NO  
Phase 4：NOT_AUTHORIZED  
Collector_Runtime：NOT_AUTHORIZED  
真实 API 请求：0  
真实数据下载：0  
新数据采集：0  
Webhook 发送：0  
Scheduler 安装：否  
increment 目录创建：否  
Registry / DataWarehouse / Qlib / Forward：未写入  
Phase 1 round1：未扩大  
399101 日频 PIT：FAIL  
历史口径：MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT  
2026-12-14 至 2026-12-25 缺口：未回补

## 结论

本轮只做只读资格审查。没有任何 P0 数据集同时满足数据访问资格通过和历史 PIT 资格通过。官方文档或公开页面只能证明渠道存在，不能代替下载完整性、自动化许可或版本还原。

数据访问方面：中证官网 FAQ 写明免费公开最新一期样本列表、上月末权重和近五年点位，因此当前公开查询可记 QUALIFIED_WITH_LIMITATIONS；完整历史、批量下载和商业使用仍 UNKNOWN。其余需要实时接口或授权才能核验的官方源，访问资格记 UNKNOWN。本地购买表可读，只证明本地覆盖。

历史 PIT 方面：指数成分/权重、399101、财报公告时钟、修订版本、历史 ST、ETF 净值/份额均 NOT_PIT_QUALIFIED。指数调整公告/生效日因本地无事件表且全历史归档未验证，记 UNKNOWN。行业指数日线与行业成分/权重分开判定；本地 28 只名称含行业的指数不能代表完整申万/中信/中证体系。

## 审查范围

仅 P0 与行业指数日线：

- P0-A 指数调整事件与历史成分权重
- P0-B 财务公告与修订版本
- P0-C 历史证券状态与事件
- P0-D ETF 净值与份额
- P0-E 行业指数日线

时间字段分开登记：report_period、announce/publish、effective、asof_date、source_date、available_time、retrieved_at、nav_date、share_date。retrieved_at 本轮无新采集。

## ChatGPT 指定三项

### 1. 指数调整公告日与生效日

- 本地无调整公告事件表，也无生效日事件表。
- 中证 FAQ：官网披露样本调整信息；生效日前可查拟生效样本；调整在生效日当天统一生效。
- 中证官方附件给出 2026 年定期调整名单；附件本身未写生效日。
- 国证官方公告：2026-11-27 发布，2026-12-14 实施深证成指等样本定期调整。公告日与生效日分离。
- 中证 2026-12-11 收市后生效目前主要来自媒体转载公告；官方 HTML 本轮抓取超时。
- 因此公告/生效事件的访问资格和历史 PIT 均为 UNKNOWN，不得由 asof_date 反推。

### 2. 财务公告、修订标记与三表行数

- 利润表 247888 行 / 5891 代码；资产负债表 239392 / 5891；现金流量表 247502 / 5890。
- 键重叠：income 不含 balance 8496；income 不含 cashflow 386；balance 不含 income 0；cashflow 不含 income 0。
- 披露账本：利润表有 247888；资产负债表有 239392 / 缺 8496；现金流量表有 247502 / 缺 386。行数差异与账本缺表标记一致，不是静默填补。
- fund_announce 581550 行，publish_time 与 available_time 全表相等。
- 相等来自写入逻辑：适配器把 available_time 设为 publish_time；纯日期映射到 UTC 16:00。
- 修订标记 True 合计 245931 = em_notice r1 231284 + csmar_correct_declare r1 14647。
- em_notice r1 来自 UPDATE_DATE > NOTICE_DATE，不是已证明的官方更正版本库。
- 既有审计：EM NOTICE_DATE 对 2010 年前历史期不是可靠首发披露日；独立首发披露日 UNVERIFIABLE。
- fund_pit metrics/by_year 10966794 行，available_max 2026-06-06，report_period_end max 2026-03-31。因时钟继承不合格公告映射，HISTORICAL_PIT=NOT_PIT_QUALIFIED。
- CNINFO/SSE/SZSE/BSE 自动访问既有结论仍为 UNVERIFIED。巨潮公告商业授权需向数据营销部申请。

### 3. ETF 净值/份额首次公布时间

- 证监会《公开募集证券投资基金信息披露管理办法》第十四条：开放式基金不晚于每个开放日的次日披露开放日基金份额净值。净值日期与披露日分离。
- 本地净值/份额表 2788 只，至 2026-11-09；字段仅 ts_code、trade_date、unit_nav、accum_nav、share、scale；无 publish/available。
- 上交所存在 ETF 规模/份额页面；本轮页面抓取未返回可用历史表，未调用数据接口。
- 份额首次公布时间、深市对称渠道、2026-11-09 之后更新渠道均 UNKNOWN。
- HISTORICAL_PIT：etf_nav 与 etf_share 均为 NOT_PIT_QUALIFIED。不得把 nav_date 或 share_date 当成公布日。

## 分项资格

| 数据集 | DATA_ACCESS | HISTORICAL_PIT |
|---|---|---|
| 指数调整公告事件 | UNKNOWN | UNKNOWN |
| 指数调整生效事件 | UNKNOWN | UNKNOWN |
| 指数成分 | QUALIFIED_WITH_LIMITATIONS | NOT_PIT_QUALIFIED |
| 指数权重 | QUALIFIED_WITH_LIMITATIONS | NOT_PIT_QUALIFIED |
| 399101 成分 | QUALIFIED_WITH_LIMITATIONS | NOT_PIT_QUALIFIED |
| 购买三表与公告日 | UNKNOWN（官方自动访问） | NOT_PIT_QUALIFIED |
| fund_announce | QUALIFIED_WITH_LIMITATIONS（本地表） | NOT_PIT_QUALIFIED |
| 财务修订事件 | UNKNOWN | NOT_PIT_QUALIFIED |
| fund_pit | QUALIFIED_WITH_LIMITATIONS（本地表） | NOT_PIT_QUALIFIED |
| 历史 ST/停复牌/退市/简称/股本 | UNKNOWN（官方事件库） | ST 为 NOT_PIT；停牌/简称/股本为 WITH_LIMITATIONS；退市 UNKNOWN |
| ETF 净值 | UNKNOWN | NOT_PIT_QUALIFIED |
| ETF 份额 | UNKNOWN | NOT_PIT_QUALIFIED |
| 申万行业日线 | UNKNOWN | UNKNOWN |
| 中信行业日线 | UNKNOWN | UNKNOWN |
| 中证/国证/深证行业类日线 | QUALIFIED_WITH_LIMITATIONS（本地部分覆盖） | WITH_LIMITATIONS（仅部分行情历史） |
| 行业成分/权重 | UNKNOWN | NOT_PIT_QUALIFIED |

399101 既有探测未重跑：detail 可取当前名单；带历史日期仍返回当前截面；历史调样文件不存在。不得用当前 956 只名单回填。

## 行业指数

- 本地指数日线 732 只，仅 SH/SZ；无 801/SI/CI。
- 名称含“行业”28 只，其中 24 只更新到 2026-12-25。
- 申万官方 2021 版一级 31、二级 134、三级 346；官网有行业分类下载页；本地无完整申万体系。
- 中信官方页称一二三级行业系列指数 484 条；本地 0。
- 中证 FAQ 写明行业分类结果可查询下载；本地中证/全指行业类指数部分停更。
- 行业日线不是行业历史成分。

## 更新、费用与授权

- 自动更新：全部未实现；自动化许可大多 UNKNOWN / UNVERIFIED。
- 手动更新：全部未实现；部分官网页面可人工查阅，不等于已建立手动更新入口。
- 中证商业数据产品需联系市场服务部；部分指数权重不提供下载。
- 巨潮公告商业授权需申请；研究用途自动采集许可本轮仍 UNKNOWN。
- 申万/中信完整历史授权与费用未验证。
- 第三方接口只能作线索，不能单独证明官方资格。

## 当前可执行范围

本轮结束后，没有任何 P0 数据集获得可进入采集或开发的双重资格。后续采集范围仍未冻结。

## 交付清单

- source_qualification_matrix.csv
- source_evidence_register.csv
- pit_qualification_matrix.csv
- industry_index_catalog.csv
- unresolved_questions.md
- qualification_report.md
- local_recon_facts.json
- fingerprint_before.json / fingerprint_after.json
- file_manifest_sha256.json

改后指纹与改前及既有基线一致：DataWarehouse 95226 文件，Qlib cn_data 1037939 文件，Forward 90 文件，日历末日 2026-12-25。本包完成后停止，等待独立评审。
