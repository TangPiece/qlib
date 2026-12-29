# 限制项

- 授权级别：READ_ONLY_EVIDENCE_GAP_CLOSURE_ONLY。
- 真实 API 请求 0；真实数据下载 0；未调用中证 queryAnnouncementById、上交所 query.sse.com.cn 或其他数据接口。
- 官方网页或样本 PDF 存在，不得升级为 QUALIFIED，也不得升级为 PIT_QUALIFIED。
- retrieved_at、附件文件名时间戳、适配器 UTC 16:00 都不是官方 publish_time。
- 媒体转载未用作本次中证生效日的主证据；主证据是中证官网正文。
- 当前快照、最新附件、最新净值/份额页都不是历史版本库。
- 深交所投资者网站由浏览器打开；静态抓取曾断开。上交所 ETF 规模页静态抓取只返回外壳，正文由浏览器读取。
- 证监会基金电子披露首页本轮抓取超时。
- 399101 既有探测未重跑。
- 行业指数日线不在本包范围。
- 399101 历史口径仍为 MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT。
- 2026-12-14 至 2026-12-25 共 10 个交易日缺口未回补。
- Phase 1 round1 仍仅 index_daily、etf_raw_ohlc、astock_ohlcv。
- Paper=NO，Live=NO，Forward 未改。
- Webhook 未发送。
- 本包完成后停止，不进入开发或采集。
