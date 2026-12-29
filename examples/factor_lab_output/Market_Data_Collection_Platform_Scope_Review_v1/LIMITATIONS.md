# LIMITATIONS

- 本包是只读范围盘点，不是采集、不是开发、不是 PIT 资格通过。
- 本轮真实 API 请求 = 0，来源可行性大量保留 UNKNOWN / NOT_PROBED。
- 不得把历史行情可下载推断为历史成分、权重、财报版本也可恢复。
- 不得把当前截面写成历史 PIT。
- 不得把 retrieved_at 写成官方公布时间。
- 399101 既有缺陷与 10 日缺口只记录，不修补。
- 行业指数日线与行业历史成分/权重已分开登记；本地分类体系不完整。
- 自动更新与手动更新均未实现，不能假设其中一个可行就代表另一个可行。
- Webhook 只审查设计需求，未发送。
- Registry / DataWarehouse / Qlib / Forward 未写入。
- Phase 1 round1 未扩大。
- Paper=NO，Live=NO。
