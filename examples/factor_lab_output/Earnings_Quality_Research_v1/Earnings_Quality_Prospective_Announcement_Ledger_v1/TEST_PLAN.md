# 验证 / 测试方案

包：`Earnings_Quality_Prospective_Announcement_Ledger_v1`  
范围：架构验收测试设计；**本轮不跑生产采集、不算因子**

## 1. 测试分层

| 层 | 目的 | 本轮 |
|---|---|---|
| 单元 | 时间语义 / 去重 / 修订链接纯函数 | 可写伪代码用例 |
| 契约 | schema 校验器拒绝混用字段 | 设计必含 |
| 集成（dry-run） | 模拟源 → 不写生产库 | 仅授权后 |
| PIT 回放 | 给定 KT 复现 visible 集 | 设计必含；执行待授权 |
| 运维演练 | 漏采、重试、源宕机 | 待生产授权 |

## 2. 必测场景

### 2.1 首发 / 修订区分

| ID | 步骤 | 期望 |
|---|---|---|
| T-FR-01 | 先入库 FIRST，再入库同 period 更正 | 第二行 `revision_of` 指向第一；角色 CORRECTION |
| T-FR-02 | 仅更正、无 FIRST | `CONFLICT` 或显式 `ORPHAN_CORRECTION` 策略（选定后冻结） |
| T-FR-03 | 就地 UPDATE 旧行 | **必须失败** |

### 2.2 重复与冲突

| ID | 步骤 | 期望 |
|---|---|---|
| T-DD-01 | 同 document_hash 再采 | DUPLICATE；不新增 FIRST |
| T-DD-02 | 同逻辑键不同 hash | 进入修订或 CONFLICT，不静默覆盖 |
| T-DD-03 | 两源官方日期不一致 | CONFLICT；official 不自动择优伪造 |

### 2.3 `first_seen_at` 单调性

| ID | 步骤 | 期望 |
|---|---|---|
| T-FS-01 | 修订链 first_seen 递减 | 拒绝 |
| T-FS-02 | 迁移重写 captured_at | first_seen_at 不变 |
| T-FS-03 | 试图回改已提交 first_seen_at | 拒绝 + FIRST_SEEN_REGRESSION |

### 2.4 `document_hash` 一致性

| ID | 步骤 | 期望 |
|---|---|---|
| T-H-01 | event.hash ≠ 文件字节 hash | 拒绝 |
| T-H-02 | INGESTED 无归档 | 不得保持 INGESTED |
| T-H-03 | 同 hash 不同字节（碰撞/篡改） | P0 事故路径 |

### 2.5 漏采率

| ID | 步骤 | 期望 |
|---|---|---|
| T-M-01 | 注入期望日历缺观测 | MISS_SUSPECT |
| T-M-02 | 补采后关闭嫌疑 | 指标回落；first_seen=补采观测时 |

### 2.6 采集延迟分布

| ID | 步骤 | 期望 |
|---|---|---|
| T-L-01 | VERIFIED 墙钟样本 | 可计算 delay 分位数 |
| T-L-02 | DATE_ONLY / UNVERIFIABLE | delay=`UNVERIFIABLE`，不伪造 |

### 2.7 PIT 回放可复现性

| ID | 步骤 | 期望 |
|---|---|---|
| T-PIT-01 | 固定账本快照 + KT 列表两次回放 | visible event_id 集合一致 |
| T-PIT-02 | KT 早于修订 first_seen | 不可见修订行 |
| T-PIT-03 | 仅 METADATA_ONLY | 不可见 |
| T-PIT-04 | 用 report_period / captured_at 开门控 | **必须失败**（协议测试） |

### 2.8 时间语义护栏

| ID | 步骤 | 期望 |
|---|---|---|
| T-TS-01 | 将 date 写成 timestamp UTC16 并标 TIMESTAMP_VERIFIED | 拒绝 |
| T-TS-02 | 混成单列 available_time 导出无标签 | 契约失败 |

## 3. 通过标准（实施 Gate 用）

- 上述 P0 类用例 100% 通过方可申请 `production_collection_authorized`。
- 本设计包 Gate = `DESIGN_COMPLETE`：**不要求**执行上述测试，但文档必须覆盖。

## 4. 禁止的「测试」

- 重物化四因子 / IC / 回测当作本包验收。
- 修改 Materialization 或 Spec 以「验证」设计。
