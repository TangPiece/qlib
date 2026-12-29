# 保护区指纹说明

本包只读复核，未改保护区数据。

已复核且与 Targeted Fix 前后基线一致：
- Registry 五文件
- index_members
- DATA_CATALOG.md / DATA_CATALOG.json
- Qlib calendar
- Forward 90 文件
- 冻结研究包

DataWarehouse 全树哈希、Qlib bin 全树哈希在 Targeted Fix 开始前未记录，因此不能用前后全树哈希对账。未为补哈希去复制或重算保护区。

辅助事实，不能替代全树哈希：
- Registry、index_members、DATA_CATALOG、calendar 的 mtime 均早于 Targeted Fix 开始时刻
- Qlib cn_data 文件最大 mtime 为 2026-12-26T04:17:35Z，早于本次修复
- registry / instruments / DATA_CATALOG 在修复开始后无新增 mtime 文件

上述 mtime 只能说明这些路径在修复窗口内未见更新痕迹，不能证明整个 DataWarehouse 或全部 Qlib bin 的字节级未变。
