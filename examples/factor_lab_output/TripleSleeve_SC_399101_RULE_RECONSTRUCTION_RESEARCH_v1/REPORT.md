# TripleSleeve_SC_399101_RULE_RECONSTRUCTION_RESEARCH_v1

Paper=NO，Live=NO。只做规则重建可行性研究，不回测。Forward 未改：True。

## 冻结规格摘要
- 目标：判断现有数据能否按编制规则重建 399101 日频成分
- 快照只作观测对照，禁止 last-asof 前向填充
- 不写正式 PIT，不改 Qlib instruments，不开小市值回测
- 请求区间：2021-10-15 ~ 2026-12-24

## 规则与事件
- 编制方案 PDF：True
- 纳入条文：新股上市，在上市后第十一个交易日纳入指数计算。
- 剔除条文：样本股终止上市，从其进入退市整理期的第一个交易日起，将其从指数计算中剔除。
- 原中小板证券：1019（002=977，003=42）
- 占位上市日：4 ['002257', '002525', '002710', '002720']
- 上市状态未知：4
- 官方退市整理期首日：False
- 已退市原中小板：54；简称含退代理覆盖 32

## 快照交叉
- 快照 asof 总数：254；研究窗 asof：64
- 最佳诊断模式：{'include_mode': 'from_list_11', 'remove_mode': 'tui_proxy', 'n_asof': 254, 'n_exact': 81, 'n_window_asof': 64, 'n_window_exact': 0, 'abs_diff_sum': 571}
- 研究窗完全一致快照数：0 / 64
- 研究窗平均多余/缺失：3.140625 / 0.0
- 研究窗每个快照都多出来的代码：['003041', '003042', '003043']

## 裁决
- rule_text: PASS
- listing_events: FAIL
- delist_arrangement_official: FAIL
- snapshot_crosscheck: FAIL
- pit_399101: FAIL
- reconstruction_authorized: False
- smallcap_backtest: NOT_AUTHORIZED
- verdict: FAIL
- 不授权 Paper/Live
