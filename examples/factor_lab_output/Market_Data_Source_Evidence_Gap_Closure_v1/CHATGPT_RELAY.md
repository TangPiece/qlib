【Cursor 执行完成回传】Market_Data_Source_Evidence_Gap_Closure_v1

状态：EVIDENCE_GAP_CLOSURE_COMPLETED_PENDING_INDEPENDENT_REVIEW
授权级别：READ_ONLY_EVIDENCE_GAP_CLOSURE_ONLY
范围：仅 P0-A / P0-B / P0-D
行业指数日线：未纳入
任何数据域升级为 QUALIFIED：否
开发授权：否
采集授权：否
Collector_Runtime：NOT_AUTHORIZED
真实 API 请求：0
真实数据下载：0
DATA_CAPTURE：0
Webhook 发送：0
Collector 代码改动：否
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

缺口判定只使用 VERIFIED / PARTIALLY_VERIFIED / UNVERIFIABLE / NO_RELIABLE_SOURCE。官方网页存在未升级为资格通过。retrieved_at、附件文件名时间戳、适配器时间戳均未当作官方公布时刻。

P0-A：
- DATA_ACCESS_STATUS=PUBLIC_NOTICES_OBSERVED_AUTOMATION_UNVERIFIED
- HISTORICAL_PIT_STATUS=NOT_PIT_QUALIFIED
- EVIDENCE_COMPLETENESS=PARTIALLY_VERIFIED
- 中证官网正文已核验：2026-11-27 发布《关于沪深300、中证500、中证1000、中证A500等指数定期调整结果的公告》，写明于 2026-12-11 收市后生效；沪深300更换30只、中证500更换50只、中证1000更换100只
- 中证公告时刻只到日期，日内时钟 PARTIALLY_VERIFIED
- 中证官方附件给出调入调出名单，未给出事件权重
- 编制方案/调整规则写定期调整原则上为6月或12月第二个星期五的下一交易日；本次生效日以官方公告原文为准，未改写成 2026-12-14
- 国证官方公告：2026-11-27 发布，2026-12-14 实施深证成指、创业板指、深证100、创业板50定期调整
- 中证指数调样列表当前可见共 2231 条，发布日期到日；全历史正文完整性未验证
- 本地成分仅 asof_date/index_code/code；沪深300 asof 末日 2026-12-11 共300只，官方拟调入30只出现0，拟调出30只仍全部在册
- 历史成分/权重版本还原 UNVERIFIABLE

P0-B：
- DATA_ACCESS_STATUS=PUBLIC_DISCLOSURE_SAMPLE_OBSERVED_AUTOMATION_UNVERIFIED
- HISTORICAL_PIT_STATUS=NOT_PIT_QUALIFIED
- EVIDENCE_COMPLETENESS=PARTIALLY_VERIFIED
- 官方样本：龙洲股份 002682 于 2026-04-24 披露 2025 年报，营业收入 2447023224.46；2026-04-30 更正后营业收入 2391042024.46
- 本地 announce 该样本 r0=2026-04-24、r1=2026-04-30，日期与官方样本一致
- 本地 statements 该年报仅 revision=1 共21行，revenue=2391042024.46，首发科目未保留
- fund_announce 581550 行 publish_time 与 available_time 全表相等，来自适配器把纯日期映射到 UTC 16:00
- 修订 True 245931 = em_notice r1 231284 + csmar_correct_declare r1 14647
- 三表 247888 / 239392 / 247502；账本资产负债表缺 8496、现金流量表缺 386
- 全市场独立首发披露日仍 UNVERIFIABLE
- CNINFO/SSE/SZSE/BSE 自动访问仍 UNVERIFIED

P0-D：
- DATA_ACCESS_STATUS=PUBLIC_PAGES_OBSERVED_DOWNLOAD_NOT_AUTHORIZED
- HISTORICAL_PIT_STATUS=NOT_PIT_QUALIFIED
- EVIDENCE_COMPLETENESS=PARTIALLY_VERIFIED
- 证监会规则：开放式基金不晚于开放日次日披露开放日净值
- 深交所投资者网站当前页：规模日期 2026-12-25，最新净值日期 2026-12-24
- 深交所 ETF 规模页与上交所 ETF 规模页均注明当日清算后数据；上交所静态抓取只返回外壳，正文由公开页读取；未调用数据接口，未下载
- 本地净值/份额 2788 只，末日 2026-11-09，无 publish/available；share 空值 1778060
- 净值历史修订 UNVERIFIABLE
- 自动/手动更新文档 NO_RELIABLE_SOURCE

已核验的官方事件证据仅覆盖上述样本。个别官方 PDF 当前仍可区分首发与更正，仓库不能还原该样本首发科目。本地历史值存在，但不能证明 PIT。需要账号、付费或人工授权的事项仍包括中证商业数据、完整历史成分权重库、披露站点自动访问与批量下载许可。

改前与改后指纹均与既有基线一致：
- DataWarehouse 95226 files，e4efe2a244738bbe239408a1034978386231d90138dc37b991e033b2d7e67f05
- Qlib cn_data 1037939 files，3e7fb0048d9767c244c14cf999b365118b4e11cbe2549af875976acf1b35cc3b
- Forward 90 files，e71da253179dd2aafb415b6b7ebf19312f0824af6ea146a2c72bb373076e0713
- index_members d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6
- Qlib calendar 末日 2026-12-25
勿重跑已完成的范围盘点、399101 既有探测与数据源资格审计。
本包完成后停止。
