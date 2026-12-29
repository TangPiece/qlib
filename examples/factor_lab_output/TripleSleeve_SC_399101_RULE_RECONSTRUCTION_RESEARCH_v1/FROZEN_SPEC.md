# TripleSleeve_SC_399101_RULE_RECONSTRUCTION_RESEARCH_v1 冻结规格

状态：已冻结。Paper=NO。Live=NO。不改 EP Forward。不搜参。不回测。不改已关闭包。

本包只回答：现有本地数据能否按 399101 编制规则重建研究窗内每个交易日的成分集合。  
月度快照只作观测对照，不得 last-asof 前向填成日频 PIT，不得写入正式 PIT 库或 Qlib instruments。

## 上游约束

- `TripleSleeve_WH_ETF_SC_HIST_v1` 总裁决 FAIL；白马/ETF 结果保留，不重跑。
- `TripleSleeve_SC_PIT_DATA_QUALIFICATION_v1` 已 FAIL；勿重跑该审计。
- 小市值宇宙必须是 399101 PIT。禁止全部 002 / 中证1000 / 当前成分回填。
- 请求区间：`2021-10-15` ~ `2026-12-24`。缺口不填补。

## 编制规则（对照，不作自动 PASS）

国证编制方案：样本空间为深交所原中小板全部股票；无定期调样；新股上市后第十一个交易日纳入；终止上市自进入退市整理期的第一个交易日起剔除。两板合并日 `2021-04-06`，代码不变。003 属于原中小板。

「上市后第十一个交易日」同时核两种读法，以快照交叉验证记录，不预先挑更好看的一种当正式规则：
- `after_11`：上市日之后第 11 个交易日
- `from_list_11`：上市日起算（含上市日）第 11 个交易日

剔除日官方字段本地若不存在，不得用退市日冒充退市整理期首日。简称含「退」只作诊断代理。

## 允许的本地证据

- 国证编制方案 PDF（资格包已落盘证据）
- `security_master`：上市日 / 退市日 / 上市状态 / 代码
- `name_changes`：简称变更
- Qlib 交易日历
- 指数包 399101 月度 `index_members` 快照

## Gate

- `rule_text`：编制方案含纳入/剔除条文，否则 FAIL
- `listing_events`：原中小板上市日完整且无占位日期，否则 FAIL
- `delist_arrangement_official`：存在可追溯的退市整理期首日官方记录，否则 FAIL
- `snapshot_crosscheck`：研究窗每个快照日，规则重建集合与快照完全一致，否则 FAIL
- `pit_399101`：以上皆可且每个交易日可还原，否则 FAIL
- `reconstruction_authorized`：仅当 `pit_399101=PASS` 才可能为 true；本包默认 false
- `smallcap_backtest`：NOT_AUTHORIZED
- `forward_untouched`：Forward 哈希前后一致

任一核心项 FAIL，则不得把重建结果升级为正式宇宙，不得开小市值回测。
