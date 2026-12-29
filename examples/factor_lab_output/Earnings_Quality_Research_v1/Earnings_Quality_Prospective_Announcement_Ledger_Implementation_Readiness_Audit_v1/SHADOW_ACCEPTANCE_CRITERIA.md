# Shadow Acceptance Criteria

包：`Earnings_Quality_Prospective_Announcement_Ledger_Implementation_Readiness_Audit_v1`  
性质：**独立 Shadow 采集验收设计门槛**  
本轮：**不跑生产 Shadow**；`production_collection_authorized=false`  
硬结论：**未经真实采集周期完整性验证，不得标 `PIT_READY`**

## 1. Shadow 定义

Shadow = 在**非生产账本**（隔离库 / 临时对象前缀 / `mode=SHADOW`）上，按与生产相同的采集与归档协议运行一段**真实日历周期**，用于验证完整性与延迟，**不**向研究 PIT 导出、不计算因子。

授权阶梯（均非本轮）：

| 模式 | 写入目标 | 所需授权 |
|---|---|---|
| DRY_RUN | 无持久或仅本地假数据 | collection_dry_run |
| SHADOW | 隔离持久化 | shadow_collection（另授） |
| PRODUCTION | 生产 ledger | `production_collection_authorized=true` |

## 2. 验收维度与门槛（设计冻结）

下列阈值为**设计初值**；首个真实 Shadow 周期后允许在专包中重标定，但**不得**在无数据时宣称已通过。

### 2.1 应采 vs 实采（Coverage）

| 指标 | 定义 | 设计门槛（Shadow PASS） |
|---|---|---|
| `expected_n` | 授权宇宙 × 窗口内应披露类型（定期报告等）期望集 | — |
| `observed_n` | Shadow 账本 `INGESTED`+`OBSERVED_WITH_RAW` | — |
| `coverage_rate` | `observed_n / expected_n` | ≥ **0.95**（窗口结束后 + 监管截止缓冲） |
| `miss_suspect_open` | 仍打开的 `MISS_SUSPECT` | = **0**（或已文档化豁免清单） |

豁免须逐条书面：停牌超长、已退市且无披露义务等；禁止用 EM NOTICE 对齐关闭缺口。

### 2.2 first_seen 延迟分布

| 指标 | 定义 | 设计门槛 |
|---|---|---|
| `delay_verified_p50/p95` | `first_seen_at - announcement_timestamp`（仅 TIMESTAMP_VERIFIED） | p95 阈值实施时标定；首周期须**报告分布**，不可伪造 |
| `delay_date_only` | 不计算伪墙钟延迟 | 标记 `UNVERIFIABLE`；另报「相对 NextTradingClose 的滞后」 |
| `backfill_violation_n` | `first_seen_at` 早于真实观察或被回改 | **0** |

### 2.3 来源故障率

| 指标 | 定义 | 设计门槛 |
|---|---|---|
| `source_fail_rate` | 失败 poll / 尝试 poll | 单源日故障率 < **5%**（或连续失败 < 3 周期且已恢复） |
| `auth_denied_n` | 未授权却试图 PRODUCTION | **0**（硬熔断） |

### 2.4 重复率

| 指标 | 定义 | 设计门槛 |
|---|---|---|
| `duplicate_rate` | `DUPLICATE` 观测 / 总观测 | 信息性；**异常尖峰**须解释 |
| `silent_overwrite_n` | 就地覆盖旧事件 | **0** |

### 2.5 类型不可识别率

| 指标 | 定义 | 设计门槛 |
|---|---|---|
| `type_unknown_rate` | 映射为 `OTHER_DISCLOSURE` 或解析失败 / 定期报告候选 | < **2%**（对期望定期报告集） |

### 2.6 原文缺失率

| 指标 | 定义 | 设计门槛 |
|---|---|---|
| `raw_missing_rate` | 宣称 INGESTED 但无归档 | **0** |
| `metadata_only_pit_attempt_n` | METADATA_ONLY 进入 visible | **0** |

### 2.7 哈希失败率

| 指标 | 定义 | 设计门槛 |
|---|---|---|
| `hash_mismatch_n` | 声明 hash ≠ 文件字节 | **0** |
| `hash_recompute_fail_rate` | 抽检重算失败 | **0** |

### 2.8 修订链断裂率

| 指标 | 定义 | 设计门槛 |
|---|---|---|
| `revision_break_rate` | `revision_of` 悬空 / 跨 period 误链 / 单调性破坏 | **0** 硬错误 |
| `orphan_correction_open` | 未裁决孤儿更正 | 允许存在但须全数 `QUARANTINED/CONFLICT`；**不得**当 FIRST |

## 3. Shadow Gate 状态机

```
SHADOW_NOT_RUN  →（授权并完成 ≥1 完整披露窗口周期）→
SHADOW_METRICS_REPORTED →（全部硬门槛满足）→ SHADOW_PASS
                              ↘ 任一硬门槛失败 → SHADOW_FAIL
```

| 状态 | 可否标 `PIT_READY` | 可否 `production_collection` |
|---|---|---|
| `SHADOW_NOT_RUN`（本轮） | **否** | **否**（仍 false） |
| `SHADOW_FAIL` | **否** | **否** |
| `SHADOW_PASS` | **仍否**（另需 PIT 导出 Gate） | 仅必要非充分 |

**明确：Shadow PASS ≠ PIT_READY。**  
`PIT_READY` 另需：PIT 回放复现测试通过、时间语义护栏、与因子导出授权等（见上游 IMPLEMENTATION_PLAN D4+）。

## 4. 最小真实采集周期

设计要求至少覆盖：

1. 不少于 **1 个**完整定期报告高峰窗（或连续 **20** 个交易日含至少一次季报/年报密集披露，以先到且有期望集为准）；
2. 至少一次跨源交叉（CNINFO + 对应交易所）；
3. 至少一次修订/更正或模拟注入修订链路测试。

本轮：**未运行** → `SHADOW_NOT_RUN`。

## 5. 与本审计 Gate 的关系

- 本文件齐备 → 满足「Shadow 验收标准已定义」。
- 因未跑真实周期 → **不得**在 `gate.json` 写 `PIT_READY`。
- 总审计可因源侧 UNVERIFIED + Shadow 未跑判 **CONDITIONAL**。

## 6. 禁止事项

- 用合成假延迟「刷」过门槛后宣称 PIT_READY
- 用 EM NOTICE 覆盖率替代应采期望集
- 生产库与 Shadow 库混写
- Paper / Live
