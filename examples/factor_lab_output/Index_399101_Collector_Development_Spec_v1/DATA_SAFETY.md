# 数据安全及不可覆盖设计

## 保护区

以下位置对采集器为只读或不可访问：

- DataWarehouse Registry
- 已迁移 `index_members` 及购买仓原件
- Qlib bin 与交易日历
- Forward journal / meta
- 已冻结研究包

## 采集证据区

仅允许写入独立 capture 根目录。  
写前检查：

1. 路径必须位于 capture 根下
2. 目标文件不得已存在
3. 写入后立即计算并保存 SHA256
4. 复核失败则该次不得记成功

## 不可覆盖

- 禁止 `latest.json` 这类固定可覆盖文件名
- 禁止用新响应替换旧 raw
- 禁止人工复核改原始 status
- 重复采集只新增 `capture_id`

## 失败安全

磁盘不可写、哈希复核失败、路径越界：当日失败并告警，不回退到旧名单。
