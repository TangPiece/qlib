# 实施计划与 Gate 标准

包：`Earnings_Quality_Prospective_Announcement_Ledger_v1`  
母项目：`Earnings_Quality_Research_v1`

## 1. 上游裁决（冻结写入）

| 项 | 裁决 |
|---|---|
| Spec | `FROZEN` |
| Materialization | `FAIL`；语义补充 `BLOCKED_BY_UNRECOVERABLE_HISTORICAL_ANNOUNCEMENT_TIME`；**不改判 Alpha FAIL** |
| Source Audit | `DIAGNOSIS_COMPLETE` |
| Recovery Feasibility | `DIAGNOSIS_COMPLETE`；推荐 **C**，并行 **D** |
| 本包态度 | **接受 C**；**设计 D**（前瞻账本） |
| 四因子历史研究 | `BLOCKED_PIT_DATA`；定义保留；**禁止转入 IC** |
| Paper / Live | **NO** |

## 2. 本包授权位

| 位 | 值 |
|---|---|
| `ledger_architecture_design_authorized` | **true** |
| `production_collection_authorized` | **false** |
| `factor_calculation_authorized` | **false** |
| rematerialize / ic / training / backtest / parameter_search / paper / live | **false** |

## 3. 分期实施（均需后续单独授权）

| 阶段 | 内容 | 前置授权 | Gate 名（建议） |
|---|---|---|---|
| D0 | 本包：架构与协议文档 | design=true | `DESIGN_COMPLETE`（本轮） |
| D1 | dry-run 采集器 + 内存/临时库 | collection_dry_run | `COLLECTOR_DRY_RUN_PASS` |
| D2 | 生产账本 + 原文归档 | **production_collection=true** | `PRODUCTION_COLLECTION_READY` |
| D3 | 监控与漏采闭环 | ops | `LEDGER_OPS_PASS` |
| D4 | 前瞻 PIT 导出适配（仍不改历史 available_time） | pit_export | `PROSPECTIVE_PIT_EXPORT_PASS` |
| D5 | 因子计算接入 | factor_calculation | 另包；非本包 |

**明确：D2+ 在 `production_collection_authorized=false` 时一律不得开工写入。**

## 4. 本轮 Gate 标准（D0）

### DESIGN_COMPLETE（本包目标）

- [x] SCHEMA + schema.json 含最小必填字段与修订关系
- [x] TIME_SEMANTICS 五类时间不混用；日期不冒充时间戳；UNVERIFIABLE 规则
- [x] PIT_PROTOCOL 观测+证据门控；禁止回填/推断
- [x] COLLECTION_ARCHITECTURE 定时/漏采/重试/去重/修订/归档/SHA256/监控
- [x] MONITORING_AND_EXCEPTIONS 异常码与处置
- [x] TEST_PLAN 覆盖首发修订、重复冲突、单调性、hash、漏采、延迟、回放
- [x] RETENTION_POLICY
- [x] IMPLEMENTATION_PLAN 含授权与后续 Gate
- [x] 上游裁决写入 gate/REPORT
- [x] Materialization 核心哈希未改
- [x] 未生产采集、未物化、未 IC、未 Paper/Live、未改 Spec/Forward
- [x] `production_collection_authorized=false` 明示

### BLOCKED

- 关键上游只读产物不可读，或无法完成无混用字段的设计

### 不适用

- `PASS` 作为 Alpha/IC 意义：**不适用**
- 本包不宣称历史 available_time 已修复

## 5. 后续 Gate 草标（非本轮执行）

### COLLECTOR_DRY_RUN_PASS

- dry-run 跑通适配器；零生产写入
- T-TS / T-DD / T-FR 单元通过

### PRODUCTION_COLLECTION_READY

- `production_collection_authorized=true` 已显式授予
- P0 测试 100% 通过
- 原文归档与 hash 审计就绪
- 授权快照写入每次 `ingestion_run`

## 6. 禁止事项（全程）

- 修改 available_time / Spec / Materialization / EP Forward / 受保护项目
- 重物化四因子、IC、训练、回测、搜参
- Paper / Live
- 擅自生产采集或 AI Relay（worker）

## 7. 交付清单映射

| 交付 | 文件 |
|---|---|
| 数据表结构 | `SCHEMA.md`, `schema.json` |
| 时间语义 | `TIME_SEMANTICS.md` |
| PIT 协议 | `PIT_PROTOCOL.md` |
| 采集架构 | `COLLECTION_ARCHITECTURE.md` |
| 监控异常 | `MONITORING_AND_EXCEPTIONS.md` |
| 测试方案 | `TEST_PLAN.md` |
| 保留策略 | `RETENTION_POLICY.md` |
| 实施与 Gate | `IMPLEMENTATION_PLAN.md`（本文） |
| 可选骨架 | `skeletons/`（dry-run only） |
