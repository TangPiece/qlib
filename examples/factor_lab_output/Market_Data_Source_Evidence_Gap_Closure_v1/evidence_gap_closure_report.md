# Market_Data_Source_Evidence_Gap_Closure_v1

状态：`EVIDENCE_GAP_CLOSURE_COMPLETED_PENDING_INDEPENDENT_REVIEW`  
授权级别：`READ_ONLY_EVIDENCE_GAP_CLOSURE_ONLY`  
范围：仅 P0-A / P0-B / P0-D。行业指数日线不纳入。  
Paper=NO，Live=NO，Forward 未改。

本包不把任何数据域升级为 QUALIFIED。缺口判定只使用 VERIFIED / PARTIALLY_VERIFIED / UNVERIFIABLE / NO_RELIABLE_SOURCE。

## 域结论

| 域 | DATA_ACCESS_STATUS | HISTORICAL_PIT_STATUS | EVIDENCE_COMPLETENESS | REMAINING_BLOCKERS |
|---|---|---|---|---|
| P0-A 指数调整事件 | PUBLIC_NOTICES_OBSERVED_AUTOMATION_UNVERIFIED | NOT_PIT_QUALIFIED | PARTIALLY_VERIFIED | 日内时钟、事件权重、全历史归档、本地 asof 非 PIT |
| P0-B 财务公告与修订 | PUBLIC_DISCLOSURE_SAMPLE_OBSERVED_AUTOMATION_UNVERIFIED | NOT_PIT_QUALIFIED | PARTIALLY_VERIFIED | 全市场首发时钟、版本库、ToS、缺失原因 |
| P0-D ETF 净值与份额 | PUBLIC_PAGES_OBSERVED_DOWNLOAD_NOT_AUTHORIZED | NOT_PIT_QUALIFIED | PARTIALLY_VERIFIED | 首次可得时刻、历史修订、本地无公布字段、更新流程未授权 |

## 1. 哪些官方事件证据已核验

- 中证 2026 年定期调整：官方正文发布时间 2026-11-27，来源中证指数有限公司；写明沪深300、中证500、中证1000、中证A50、中证A100、中证A500 等指数样本于 **2026-12-11 收市后生效**。沪深300 更换 30 只，中证500 更换 50 只，中证1000 更换 100 只。
- 国证 2026 年定期调整：官方 PDF 与新闻列表均为 2026-11-27 发布，决定于 **2026-12-14** 对深证成指、创业板指、深证100、创业板50 实施样本股定期调整。
- 龙洲股份 002682：官方首发年报日期 2026-04-24，更正公告与更正后年报日期 2026-04-30。
- 深交所投资者网站当前页：份额/规模日期 2026-12-25，最新净值日期 2026-12-24。

上述核验只覆盖已打开的官方样本，不覆盖全市场全历史。

## 2. 哪些历史版本可以还原

- 官方原文层面：002682 首发年报 PDF 与更正后年报 PDF 目前仍可分别打开，首发营业收入 2,447,023,224.46，更正后 2,391,042,024.46。
- 中证/国证本次调整名单：官方附件或公告 PDF 当前可打开，能看到该次调入调出名单。
- 本地仓库层面：002682 的 2025 年报 statements 只保留 revision=1 更正后数字，首发科目不能从本地表还原。本地成分末日停在 2026-12-11，且该日沪深300 仍是调整前 300 只。

因此：个别官方 PDF 当前仍可对照，不等于仓库已具备可检索历史版本库。

## 3. 哪些首次披露时间可以独立验证

- 可独立验证的仅是已打开的官方样本：002682 首发 2026-04-24、更正 2026-04-30；中证/国证本次调整公告日 2026-11-27。
- 这些官方时间目前都是日期级，没有独立核到时分秒。
- 本地 `fund_announce` 对该样本的日期与官方日期一致，但全表 581550 行 `publish_time==available_time`，且由日期映射到 UTC 16:00。适配器时间戳不能证明 PIT。
- 全市场独立首发披露日继续 UNVERIFIABLE。

## 4. 哪些数据目前只有当前快照

- 中证 FAQ：官网免费公开最新一期股票指数样本列表、截至上月末权重、近五年点位。
- 上交所/深交所 ETF 份额页：本轮看到的是 2026-12-25 当前清算后份额；深交所同页最新净值日期为 2026-12-24。
- 本地 ETF 净值/份额表停在 2026-11-09，字段只有 trade_date，没有公布时间。
- 本地指数成分为月度附近 asof 快照，不是带首次可得时间的事件库。

## 5. 哪些历史值存在但不能证明 PIT

- 本地 index_members / index_weights：有历史 asof 值，无 publish/available；weights 的 source_date 与 asof 不一致共 505497 行。
- 本地 ETF 净值/份额：2001–2026 购买表有历史 unit_nav/share/scale，末日 2026-11-09，但不能证明这些值在 trade_date 当时已公布、已可得。
- 本地财务三表与 fund_announce：有报告期、购买口径公告日和修订标记，但不能用报告期或适配器时间代替官方首发/可得时刻。
- 本地 002682 更正后科目与官方更正后数字一致，只能证明当前仓库值接近更正后版本，不能证明研究时点当时看到的是哪一版。

## 6. 哪些事项需要账号、付费或人工授权

- 中证 FAQ：商业数据产品需联系市场服务部；部分指数不能下载权重。
- 完整历史成分/权重、带首次可得时间的授权库：未知，可能需要签约。
- 巨潮/交易所自动访问、频率、原文保存、商业授权：仍 UNVERIFIED。
- 上交所/深交所页面虽有下载入口，本轮禁止下载，也未验证批量获取许可。
- 自动更新与手动更新均未实现，也未授权验证。

## 7. 哪些问题仍未解决

见 `unresolved_blockers.md`。核心仍是：

- 公告/净值/份额的日内首次可得时刻；
- 历史版本库；
- 本地表缺少官方时钟字段；
- 399101 日频 PIT 继续 FAIL；
- 10 个缺口交易日继续不回补。

## 关键对照数字

- CSI 官方公告：2026-11-27 发布，2026-12-11 收市后生效。
- CNI 官方公告：2026-11-27 发布，2026-12-14 实施。
- 本地 CSI300 asof 末日 2026-12-11：调入 30 只出现 0，调出 30 只仍全部在册。
- fund_announce 581550，publish==available 581550。
- 修订 True 245931 = em_notice r1 231284 + csmar_correct_declare r1 14647。
- 三表：income 247888 / balance 239392 / cashflow 247502；账本缺 8496 / 386。
- ETF 本地 2788 只，末日 2026-11-09。
- 官方当前页：深市规模日 2026-12-25，深市最新净值日 2026-12-24，沪市份额日 2026-12-25。

## 保护声明

REAL_API_REQUESTS=0  
REAL_DATA_DOWNLOADS=0  
DATA_CAPTURE=0  
WEBHOOK_SENT=0  
COLLECTOR_CODE_CHANGED=FALSE  
SCHEDULER_INSTALLED=FALSE  
COLLECTOR_RUNTIME=NOT_AUTHORIZED  
REGISTRY_WRITE=FALSE  
DATAWAREHOUSE_WRITE=FALSE  
QLIB_WRITE=FALSE  
FORWARD=UNTOUCHED  
PHASE1_ROUND1_EXPANSION=FALSE  
PHASE4=NOT_AUTHORIZED  
PAPER=NO  
LIVE=NO  
399101_DAILY_PIT=FAIL  
399101_HISTORICAL_STATUS=MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT  
2026-12-14 至 2026-12-25 共 10 个交易日缺口未回补。

本包完成后停止，等待独立复核。不进入开发或采集。
