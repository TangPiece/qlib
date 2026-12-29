# H00300 Data Integrity Report

- phase: `P0_Final_Dividend_Resolution`
- pass_close_integrity: **True**
- pass_open_integrity: **False**
- filled_from_SH000300: `False`

## 覆盖

- 要求窗：['2017-01-03', '2026-12-04']
- 官方原始：['2004-12-31', '2026-12-04']
- 日历日数：2409
- close 缺失：0；open 缺失：2064
- open 有限日数：345
- 异常跳变数：0
- Qlib 读回 close 缺失：0

## Open 政策

中证 API 对 H00300 的 open 在研究窗大量为 null（仅 2021-09~2023-02 零星有值）；禁止用 SH000300 填充；正式标签基准腿改用官方 Close 同偏移

官方 H00300 日频 SSOT 为收盘点位；Open 不完整且不可由 SH000300 严格推出；故 H00300_TR_H = Close[t+1+H]/Close[t+1]-1；个股仍用复权 Open 同偏移

## 写入

- features: `/Users/900game/.qlib/qlib_data/cn_data/features/h00300`
- SH000300 untouched dir exists: True
- instruments: appended `H00300	2004-12-31	2026-12-04`
