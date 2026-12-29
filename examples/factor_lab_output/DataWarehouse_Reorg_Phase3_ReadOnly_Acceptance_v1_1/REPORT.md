# DataWarehouse_Reorg_Phase3_ReadOnly_Acceptance_v1.1

状态：PHASE3A_ACCEPTANCE_PASS  
Phase 3B：未授权，未开始  
Paper=NO，Live=NO，Forward 未改  
数据仓未改，Registry 未改

## 授权

用户指令“执行”。ChatGPT 确认该指令构成 Phase 3A 只读验收授权。本轮只做只读扫描、对账和报告，不写 Registry，不进入 3B。

## 验收结果

- P3-G01 PASS：Phase 2 仍为 COMMITTED，复制 47585
- P3-G02 PASS：新路径物理文件 47585 / 47585，缺失 0
- P3-G03 PASS：23 条 legacy alias 均可解析到 Phase 2 实际目标，归档原件存在
- P3-G04 PASS：22 个数据集路径、字段、行数、时间覆盖已核对
- P3-G05 PASS：来源与 raw/base/derived/archive 分层分开登记
- P3-G06 PASS：399101 日频 PIT 仍为 FAIL；末日 asof 2026-12-11，成分 956；成分表无 publish_time / available_time
- P3-G07 PASS：不可用清单 19 项保留；L2 raw 仍仅有 `.DS_Store`
- P3-G08 PASS：研究包、脚本、引擎、Market Watch、Forward、Registry 指纹验收前后一致
- P3-G09 PASS：37 个脚本哈希不变，硬编码路径可打开，Qlib 日历仍到 2026-12-25
- P3-G10 PASS：Forward 90 文件哈希不变
- P3-G11 PASS：increment 0，backup 0

硬闸门全部 PASS，总体 PASS。

## 关键覆盖

- A 股 daily：2000-01-04 ~ 2026-11-12，17841503 行，24 列
- ETF raw / qfq / hfq：末日 2026-12-11，各 3355574 行
- ETF 独立复权因子：末日 2026-10-23
- ETF NAV：末日 2026-11-09
- 集合竞价权威年文件：末日 2026-11-30，3335108 行
- 集合竞价 `_parquet_cache`：末日 2026-12-11，470130 行，在 Phase 1 清单内，但不是 parquet 权威源
- 集合竞价按日 CSV 归档：末日 2026-12-11
- 指数日线末日 2026-12-25
- 指数成分 / 权重末日 2026-12-11
- 基金日频因子末日 2026-11-13
- L2 日频因子末日 2026-12-23
- ETF 前复权锁定哈希不变

## Registry 差异

当前 Registry 仍是 Phase 1 复制件。与 Phase 2 实际状态不一致的有 4 条，只记录不修复：

1. security_master：计划/登记路径与实际路径不同
2. name_changes：计划/登记路径与实际路径不同
3. 集合竞价：登记为单一路径，实际为组合别名
4. fund statements：计划旁路与实际 sidecar 路径不同

`datasets.json` 仍缺完整登记字段。这些差异留给 Phase 3B，且 3B 仍未授权。

## 未做事项

未修改 Registry、数据文件、别名、脚本、Qlib bin。未增量、未去重、未备份、未重跑历史研究。
