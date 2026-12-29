# DataWarehouse_Reorg_Phase3B_Registry_Update_v1 冻结规格

状态：只制定执行规格，不写 Registry。  
Paper=NO，Live=NO，Forward 不改。  
PHASE3A = PASS / FROZEN  
PHASE3B_REGISTRY_WRITE=NOT_AUTHORIZED  
DISK_WRITE=NOT_AUTHORIZED（数据文件、别名、脚本、Qlib bin 一律不改）

## 前置事实

- Phase 2 COMMITTED / PASS，不重跑
- Phase 3A 只读验收 PASS，不重跑
- 当前 Registry 仍是 Phase 1 复制件
- 已记录 4 条路径差异，尚未修复
- datasets.json 仍缺完整登记字段
- 399101 日频 PIT 仍为 FAIL

## 范围

Phase 3B 只更新 Registry 与必要登记元数据。允许在获得单独写盘授权后修改：

- datasets.json
- path_aliases.json
- source / schema / coverage / lineage / quality / unavailable 等登记文件

禁止：

- 修改数据文件
- 修改路径别名的实际指向
- 修改研究脚本
- 修改 Qlib bin
- 修改 Forward
- 增量、去重、备份
- 把 `_parquet_cache` 升级为集合竞价权威源
- 把 399101 日频 PIT 改判为 PASS
- 用 Registry 字段补造 publish_time / available_time

## 必须写入的登记原则

1. 路径以 Phase 2 实际解析目标为准，分列 planned_path、actual_path、legacy_alias
2. 22 个数据集补齐：dataset_id、dataset_path、source、data_layer、purchased_end、available_end、update_method、adjustment_method、pit_status、schema_version、checksum、limitations
3. ETF QFQ / HFQ 保留复权版本和 asof=2026-12-11
4. 集合竞价必须分开登记：
   - 权威年文件，末日 2026-11-30，3335108 行
   - `_parquet_cache`，末日 2026-12-11，470130 行，非权威
   - CSV 归档，末日 2026-12-11
5. 指数成分与权重分开登记
6. 缺失与不可用必须写成明确状态，不得留白
7. Registry 是资产目录，不是资格认证书
8. 日期字段必须分开：purchased_end、available_end、verified_end；文件最新日期不等于已验证覆盖日期
9. data_status 与 pit_status 分开登记
10. 集合竞价权威等级固定为：年度 Parquet = PRIMARY；`_parquet_cache` = DERIVED_CACHE；CSV = ARCHIVE
11. 写入后必须重新解析 JSON，检查 22 个数据集完整性、四项路径差异、别名解析目标未变化；任一硬闸门失败则恢复 Registry 原状态，且不得借回滚修改数据文件

## 事务要求

- 先保存原始 Registry 快照
- 输出字段级变更清单
- 记录修改前后 SHA256
- 失败则恢复快照，不改数据文件

## Gate

- P3B-G01 Phase 3A 仍为 PASS，且不重跑
- P3B-G02 只改 Registry，数据文件与别名指向不变
- P3B-G03 四条路径差异按实际状态更正
- P3B-G04 22 个数据集字段齐全，缺证据标不可验证
- P3B-G05 集合竞价权威 / 缓存 / CSV 三分开
- P3B-G06 PIT 与不可用状态不得自动升级
- P3B-G07 原始快照、字段级差异、前后 SHA256 齐全
- P3B-G08 研究脚本、Qlib 引擎、Forward 不变
- P3B-G09 不进入增量、去重、备份

硬闸门：P3B-G01、P3B-G02、P3B-G06、P3B-G08。

未获写盘授权前，不修改任何 Registry 文件。
