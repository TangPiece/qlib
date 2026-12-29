# Source Verification Matrix

包：`Earnings_Quality_Prospective_Announcement_Ledger_Implementation_Readiness_Audit_v1`  
范围：巨潮资讯 / 上交所 / 深交所 / 北交所 — **只读可达性 + 设计能力矩阵**  
授权：`production_collection_authorized=false`；禁止生产入库

## 0. 方法论硬约束

1. **网站能打开 ≠ 可靠事件流**。首页 HTTP 200 仅证明网络可达，不证明：类型覆盖完整、首发/修订可识别、原文可归档、频率合规、PIT 可用。
2. 本轮允许只读可达性探测；**禁止**写入生产账本 / 对象存储。
3. 单元格取值：
   - `PASS`：本轮有直接证据
   - `PARTIAL`：部分证据 / 需授权后验证
   - `FAIL`：本轮探测失败或明确不可用
   - `UNVERIFIED`：设计假设，无本轮证据；**不得**当作生产就绪
4. 上游 Recovery 将 CNINFO/交易所标为外部候选 `POTENTIALLY_RECOVERABLE_IF_ACQUIRED_NOT_LOCAL`；本矩阵服务**前瞻采集**设计，不宣称可恢复历史 Materialization。

## 1. 本轮只读探测摘要

证据文件：`evidence/source_reachability_probe.json`（机器可读副本见 `source_verification_matrix.json`）

| 探测 ID | 源 | 结果 | 解读 |
|---|---|---|---|
| CNINFO_HOME | 巨潮 | HTTP 200 | 首页可达 |
| CNINFO_API_HINT | 巨潮 query | HEAD → HTTP 500 | **接口契约未验证**；不可因首页可达认定查询 API 可用 |
| SSE_HOME / SSE_DISCLOSURE | 上交所 | HTTP 200 | 首页与披露页可达 |
| SZSE_HOME / SZSE_DISCLOSURE | 深交所 | HTTP 200 | 首页与披露页可达 |
| BSE_HOME / BSE_DISCLOSURE | 北交所 | HTTP 200 | 首页与披露页可达 |

**结论标签**：`REACHABILITY_ONLY` — 不足以支撑 `PRODUCTION_COLLECTION_READY` 或 `PIT_READY`。

## 2. 验证矩阵（设计 + 本轮证据）

### 2.1 巨潮资讯（CNINFO）

| 维度 | 设计预期 | 本轮结论 | 证据 / 缺口 |
|---|---|---|---|
| 实际可访问性 | 官网 + 公告查询/下载通道 | **PARTIAL** | 首页 200；`hisAnnouncement/query` HEAD 500 → API 未证实 |
| 采集方式（设计） | 列表轮询 + 正文/PDF 拉取；adapter=`CNINFO` | **UNVERIFIED**（实现未跑） | 禁止本轮生产拉取入库 |
| 公告类型覆盖 | 定期报告 / 预告 / 快报 / 更正补充等可映射到 schema enum | **UNVERIFIED** | 需授权 dry-run 抽样目录与类型码表 |
| 首发/修订识别 | 标题关键词 + 多条记录时间序；更正另发 | **UNVERIFIED** | 规则见 `EVENT_IDENTITY_AND_REVISION_RULES.md`；能力待抽检 |
| 历史文件与原始响应保存 | 内容寻址 SHA256 归档；保留 HTTP 元数据 | **设计 PASS / 执行 UNVERIFIED** | 架构已有；本轮未写归档 |
| 访问频率 / 条款 / 合规 | 须遵守站点 ToS；限速；禁止滥用 | **UNVERIFIED** | 需人工确认 ToS 与是否需授权/许可；设计建议保守限速 |
| 可靠事件流？ | 否，仅凭可达性 | **否** | 明确：**不可**因网站打开认定可靠事件流 |

### 2.2 上交所（SSE）

| 维度 | 设计预期 | 本轮结论 | 证据 / 缺口 |
|---|---|---|---|
| 实际可访问性 | 官网 + 披露公告页 | **PARTIAL** | 首页/披露页 200；结构化 API/下载协议未证实 |
| 采集方式 | HTML/公开接口适配器；可能需分页与证券过滤 | **UNVERIFIED** | dry-run 待授权 |
| 公告类型覆盖 | 映射 `PERIODIC_REPORT` 等 | **UNVERIFIED** | 交易所分类与 schema 对齐表未冻结 |
| 首发/修订识别 | 更正/补充另条；链路由 identity 规则 | **UNVERIFIED** | 待抽检 |
| 原文与响应保存 | PDF/附件 + 响应头哈希 | **设计 PASS / 执行 UNVERIFIED** | |
| 频率 / ToS / 合规 | 遵守交易所网站声明 | **UNVERIFIED** | 人工确认 |
| 可靠事件流？ | 否 | **否** | 可达 ≠ 事件流 |

### 2.3 深交所（SZSE）

| 维度 | 设计预期 | 本轮结论 | 证据 / 缺口 |
|---|---|---|---|
| 实际可访问性 | 官网 + 披露公告页 | **PARTIAL** | 200 |
| 采集方式 | 独立 SZSE adapter | **UNVERIFIED** | |
| 公告类型覆盖 | 同 schema 映射 | **UNVERIFIED** | |
| 首发/修订识别 | 同 identity 规则 | **UNVERIFIED** | |
| 原文保存 | SHA256 归档 | **设计 PASS / 执行 UNVERIFIED** | |
| 频率 / ToS / 合规 | 遵守深交所声明 | **UNVERIFIED** | |
| 可靠事件流？ | 否 | **否** | |

### 2.4 北交所（BSE）

| 维度 | 设计预期 | 本轮结论 | 证据 / 缺口 |
|---|---|---|---|
| 实际可访问性 | 官网 + 公告页 | **PARTIAL** | 200；页面路径可能变更，需监控 |
| 采集方式 | BSE adapter；宇宙可能小于沪深 | **UNVERIFIED** | CSI300 覆盖有限，仍须独立适配 |
| 公告类型覆盖 | 同 schema | **UNVERIFIED** | |
| 首发/修订识别 | 同规则 | **UNVERIFIED** | |
| 原文保存 | 同归档策略 | **设计 PASS / 执行 UNVERIFIED** | |
| 频率 / ToS / 合规 | 遵守北交所声明 | **UNVERIFIED** | |
| 可靠事件流？ | 否 | **否** | |

## 3. 跨源汇总

| 源 | 可达性 | 事件流就绪 | 类型覆盖已证 | 修订识别已证 | 原文归档已证 | 合规确认 | 可作生产主源？ |
|---|---|---|---|---|---|---|---|
| CNINFO | PARTIAL | **否** | 否 | 否 | 否 | 否 | **否**（本轮） |
| SSE | PARTIAL | **否** | 否 | 否 | 否 | 否 | **否** |
| SZSE | PARTIAL | **否** | 否 | 否 | 否 | 否 | **否** |
| BSE | PARTIAL | **否** | 否 | 否 | 否 | 否 | **否** |

## 4. 实施前冻结建议（非生产授权）

1. **主源候选顺序（设计）**：CNINFO（全市场聚合）→ 交易所源作交叉验证；冲突按 identity 规则，不静默择优。
2. **禁止**：将东财 EM NOTICE 写入本账本冒充独立首发；旁路对照表仅 `COMPARE_ONLY`。
3. **D1 dry-run 最低验证包**（须另授权）：每源 ≥1 次列表抽样 + ≥1 次正文哈希演练（写入**临时**目录，非生产 ledger）。
4. **合规门闩**：ToS / robots / 商业许可未确认前，`production_collection_authorized` 保持 false。

## 5. 与 Gate 的关系

- 本矩阵**不**升级为 `PIT_READY`。
- 本矩阵**不**授权生产采集。
- 源侧大量 `UNVERIFIED` → 总审计倾向 **CONDITIONAL**（可进入受控 dry-run 设计实现，不可进入生产入库）。
