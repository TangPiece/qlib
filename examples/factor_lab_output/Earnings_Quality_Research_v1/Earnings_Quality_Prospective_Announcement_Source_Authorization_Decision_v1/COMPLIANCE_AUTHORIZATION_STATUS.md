# Compliance Authorization Status

包：`Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1`  
性质：来源 × 合规条款状态盘点（决策证据）  
规则：**无人工签署证据 → 保持 UNVERIFIED**；禁止假装已确认。  
引用上游：Source Identity Readiness `COMPLIANCE_HUMAN_CHECKLIST`；Implementation Readiness 源矩阵。

## 0. 授权位（本轮冻结观察）

| 授权位 | 值 |
|---|---|
| source_authorization_decision_evidence_authorized | true |
| shadow_collection_authorized | **false** |
| production_collection_authorized | **false** |
| collector_development_authorized | **false** |
| Paper / Live | NO / NO |

总闸门（继承上游并确认）：

| # | 检查项 | 状态 |
|---|---|---|
| G1 | Paper=NO、Live=NO | CONFIRMED（研究约束） |
| G2 | Shadow 本轮未执行且未授权 | CONFIRMED |
| G3 | 生产采集未授权 | CONFIRMED |
| G4 | 人工已确认全部候选源 ToS 允许研究采集 | **UNVERIFIED** |
| G5 | 已获必要商业/数据许可（若适用） | **UNVERIFIED** |

## 1. 来源 × 条款矩阵

状态枚举：`CONFIRMED` / `UNVERIFIED` / `BLOCKED`  
说明：本轮**未**新做人工 ToS 签署；可达性/探测 ≠ 合规许可。

| 来源 | 自动访问是否允许 | 访问频率限制 | 原始公告是否允许保存 | 是否允许长期研究归档 | 是否存在官方 API / 授权接口 |
|---|---|---|---|---|---|
| CNINFO（巨潮） | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED**（上游有列表 POST 部分观测；≠ 官方授权接口确认） |
| SSE（上交所） | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED**（公开页/查询可达 ≠ API 授权） |
| SZSE（深交所） | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED** |
| BSE（北交所，单独列出） | **UNVERIFIED**；反爬绕过 = **BLOCKED**（流程） | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED** | **UNVERIFIED**；披露列表上游 **FAIL** |

### 1.1 CNINFO 细项（对照上游 C1–C6）

| # | 条款 | 状态 | 备注 |
|---|---|---|---|
| C1 | 已阅读官网使用条款 / 法律声明全文 | UNVERIFIED | 本轮无人工签署 |
| C2 | 条款允许非商业研究自动化只读访问 | UNVERIFIED | |
| C3 | robots.txt / 反爬声明已审阅并遵守 | UNVERIFIED | 上游仅低频探测 |
| C4 | 访问频率上限已定义并获同意 | UNVERIFIED | |
| C5 | 禁止批量下载/再分发条款已核对 | UNVERIFIED | |
| C6 | 原始 PDF 归档是否触发额外许可 | UNVERIFIED | 上游 HEAD only，未归档 |

### 1.2 SSE 细项（S1–S4）

| # | 条款 | 状态 |
|---|---|---|
| S1 | 网站使用条款 / 免责声明已阅读 | UNVERIFIED |
| S2 | 自动化查询接口使用是否被允许 | UNVERIFIED |
| S3 | 频率与并发限制已确认 | UNVERIFIED |
| S4 | 数据再加工 / 对外展示限制已确认 | UNVERIFIED |

### 1.3 SZSE 细项（Z1–Z4）

| # | 条款 | 状态 |
|---|---|---|
| Z1 | 网站使用条款已阅读 | UNVERIFIED |
| Z2 | API/公告接口自动化访问许可 | UNVERIFIED |
| Z3 | 频率限制已确认 | UNVERIFIED |
| Z4 | 附件下载与本地归档许可 | UNVERIFIED |

### 1.4 BSE 细项（B1–B4）

| # | 条款 | 状态 | 备注 |
|---|---|---|---|
| B1 | 网站使用条款已阅读 | UNVERIFIED | 上游披露页不可靠 |
| B2 | 自动化访问许可 | UNVERIFIED | |
| B3 | 反爬/安全机制绕过政策 | **BLOCKED**（流程） | **禁止**未授权绕过；本轮未尝试绕过 |
| B4 | 频率与归档许可 | UNVERIFIED | |

## 2. 操作合规（采集实现前）

| # | 检查项 | 状态 |
|---|---|---|
| O1 | 采集 User-Agent / 联系方式可追溯 | UNVERIFIED |
| O2 | 指数退避与日配额已配置 | UNVERIFIED（禁止本轮实施生产采集） |
| O3 | 生产与 Shadow 存储隔离方案已审 | UNVERIFIED（设计有；Shadow/生产均未授权） |
| O4 | 禁止第三方 vendor 数据冒充交易所首发 | CONFIRMED（规则继承） |

## 3. 汇总

| 结论 | 事实 |
|---|---|
| 任一候选源关键 ToS/频率/归档项 | 均为 **UNVERIFIED**（BSE 反爬绕过为 BLOCKED） |
| 可否据此授权 Shadow / 生产采集 | **否** |
| 可否据此宣称「合规已人工确认」 | **否** |
| 签署栏 | 仍待合规/研究负责人填写（本轮空白） |

## 4. 本轮未做

- 未假装人工确认  
- 未写入生产公告账本  
- 未扩写/部署采集器  
- 未启动 Shadow  
