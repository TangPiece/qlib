【Cursor 执行完成回传】Market_Data_Source_Qualification_v1

状态：SOURCE_QUALIFICATION_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_SOURCE_QUALIFICATION_ONLY
数据源资格：NOT_PASSED
历史 PIT 资格：NOT_PASSED
后续采集范围冻结：否
开发授权：否
采集授权：否
Collector_Runtime：NOT_AUTHORIZED
真实 API 请求：0
真实数据下载：0
Webhook 发送：0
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

审查范围仅 P0 与行业指数日线。每个候选源分别给出 DATA_ACCESS 与 HISTORICAL_PIT。官方文档存在不等于资格通过。需实时接口或授权才能核验的项记 UNKNOWN，本轮未绕过。

P0-A：
- 本地无调整公告事件表，无生效日事件表
- 中证 FAQ：官网披露调整信息；生效日前可查拟生效样本；免费公开最新一期样本列表、上月末权重、近五年点位；部分指数不能下载权重；商业数据需联系市场服务部
- 中证官方附件给出 2026 年定期调整名单，附件未写生效日
- 国证官方公告：2026-11-27 发布，2026-12-14 实施
- 中证 2026-12-11 收市后生效目前主要来自媒体转载；官方 HTML 本轮超时
- 公告/生效：DATA_ACCESS=UNKNOWN，HISTORICAL_PIT=UNKNOWN
- 成分 698 只 / 431 asof，至 2026-12-11，无 publish/available；HISTORICAL_PIT=NOT_PIT_QUALIFIED
- 权重 728 只；source_date 不等于 asof 共 505497 行；HISTORICAL_PIT=NOT_PIT_QUALIFIED
- 399101 既有探测未重跑；历史日期返回当前截面；调样文件不存在

P0-B：
- 利润表 247888；资产负债表 239392；现金流量表 247502
- 披露账本：资产负债表缺 8496，现金流量表缺 386；与三表键差异一致
- fund_announce 581550 行；publish_time 与 available_time 全表相等，来自适配器赋值，纯日期映射 UTC 16:00
- 修订 True 245931 = em_notice r1 231284 + csmar_correct_declare r1 14647
- em_notice r1 来自 UPDATE_DATE>NOTICE_DATE，不是已证明的官方更正版本库
- 既有审计：独立首发披露日 UNVERIFIABLE
- fund_pit available_max 2026-06-06，report_period_end max 2026-03-31；HISTORICAL_PIT=NOT_PIT_QUALIFIED
- CNINFO/SSE/SZSE/BSE 自动访问既有结论仍为 UNVERIFIED

P0-C：
- 历史 ST 无独立表；当前截面不能回填；HISTORICAL_PIT=NOT_PIT_QUALIFIED
- 巨潮公开风险警示公告样本：公告日 2026-08-01，停牌日 2026-08-03，实施起始日 2026-08-04
- 停牌/股本在购买日线至 2026-11-12，无独立公告时钟
- name_changes 区分变更日与公告日，覆盖完整性未独立核验
- 退市完整事件链 UNKNOWN

P0-D：
- 证监会规则：开放式基金不晚于开放日次日披露开放日净值
- 本地净值/份额 2788 只，至 2026-11-09；无 publish/available
- 上交所 ETF 规模页存在；本轮未取得可用历史表，未调用数据接口
- HISTORICAL_PIT：etf_nav 与 etf_share 均为 NOT_PIT_QUALIFIED
- 2026-11-09 之后更新渠道 UNKNOWN

P0-E：
- 本地无 801/SI/CI；名称含行业 28 只，不能代表完整体系
- 申万 2021 版一级 31 / 二级 134 / 三级 346；官网有分类下载页；本地无完整体系；DATA_ACCESS=UNKNOWN
- 中信官方页称一二三级行业系列指数 484 条；本地 0；DATA_ACCESS=UNKNOWN
- 中证/全指行业类指数部分停更；行业日线与行业成分/权重分开判定
- 行业成分/权重 HISTORICAL_PIT=NOT_PIT_QUALIFIED

自动更新与手动更新全部未实现。第三方接口不能单独证明官方资格。付费条款多数 UNKNOWN。

没有任何 P0 数据集获得可进入采集或开发的双重资格。本包完成后停止。

改后指纹与改前及既有基线一致：
- DataWarehouse 95226 files，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- index_members d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Qlib calendar 末日 2026-12-25
勿重跑已完成的范围盘点与 399101 既有探测。
