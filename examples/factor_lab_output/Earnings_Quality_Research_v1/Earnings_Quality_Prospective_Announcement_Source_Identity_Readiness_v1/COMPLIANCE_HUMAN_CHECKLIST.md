# Compliance Human Checklist

包：`Earnings_Quality_Prospective_Announcement_Source_Identity_Readiness_v1`  
性质：可勾选合规核验清单  
规则：**本轮无人确认条款文本 → 保持 UNVERIFIED**；不得假装已确认。  
本轮探测：只读；未生产采集；未写账本。

## 使用说明

- 状态枚举：`CONFIRMED` / `UNVERIFIED` / `BLOCKED`
- `CONFIRMED` 仅当人工阅读并签署对应条款/许可后由授权人勾选
- 任一源关键项非 `CONFIRMED` → `production_collection_authorized` 必须保持 false

## 总闸门

| # | 检查项 | 状态 | 备注 |
|---|---|---|---|
| G1 | 已明确 Paper=NO、Live=NO | CONFIRMED（研究约束） | 包内硬编码 |
| G2 | Shadow 采集本轮未执行且未授权 | CONFIRMED | shadow_collection_authorized=false |
| G3 | 生产采集未授权 | CONFIRMED | production_collection_authorized=false |
| G4 | 人工已确认全部四源 ToS 允许研究采集 | **UNVERIFIED** | 本轮无人工签署 |
| G5 | 已获必要商业/数据许可（若适用） | **UNVERIFIED** | |

## 巨潮资讯（CNINFO）

| # | 检查项 | 状态 | 证据/缺口 |
|---|---|---|---|
| C1 | 已阅读官网使用条款 / 法律声明全文 | **UNVERIFIED** | 未人工确认 |
| C2 | 条款允许非商业研究自动化只读访问 | **UNVERIFIED** | |
| C3 | robots.txt / 反爬声明已审阅并遵守 | **UNVERIFIED** | 本轮仅低频探测 |
| C4 | 访问频率上限已定义并获同意 | **UNVERIFIED** | 设计建议保守限速，未确认 |
| C5 | 禁止批量下载/再分发条款已核对 | **UNVERIFIED** | |
| C6 | 原始 PDF 归档是否触发额外许可 | **UNVERIFIED** | 本轮仅 HEAD，未归档 |

## 上交所（SSE）

| # | 检查项 | 状态 | 证据/缺口 |
|---|---|---|---|
| S1 | 网站使用条款 / 免责声明已阅读 | **UNVERIFIED** | |
| S2 | 自动化查询接口使用是否被允许 | **UNVERIFIED** | 本轮只读探测有响应 ≠ 许可 |
| S3 | 频率与并发限制已确认 | **UNVERIFIED** | |
| S4 | 数据再加工 / 对外展示限制已确认 | **UNVERIFIED** | |

## 深交所（SZSE）

| # | 检查项 | 状态 | 证据/缺口 |
|---|---|---|---|
| Z1 | 网站使用条款已阅读 | **UNVERIFIED** | |
| Z2 | API/公告接口自动化访问许可 | **UNVERIFIED** | |
| Z3 | 频率限制已确认 | **UNVERIFIED** | |
| Z4 | 附件下载与本地归档许可 | **UNVERIFIED** | 本轮 PDF HEAD only |

## 北交所（BSE）

| # | 检查项 | 状态 | 证据/缺口 |
|---|---|---|---|
| B1 | 网站使用条款已阅读 | **UNVERIFIED** | 披露页本轮不可达 |
| B2 | 自动化访问许可 | **UNVERIFIED** | |
| B3 | 反爬/安全机制绕过政策 | **BLOCKED**（流程） | 首页反爬脚本；**禁止**在未授权下绕过 |
| B4 | 频率与归档许可 | **UNVERIFIED** | |

## 操作合规（采集实现前）

| # | 检查项 | 状态 |
|---|---|---|
| O1 | 采集 User-Agent / 联系方式可追溯 | UNVERIFIED |
| O2 | 指数退避与日配额已配置 | UNVERIFIED（未实施生产采集） |
| O3 | 生产与 Shadow 存储隔离方案已审 | UNVERIFIED（设计有；未跑） |
| O4 | 禁止把第三方 vendor 数据冒充交易所首发 | CONFIRMED（上游规则继承） |

## 签署栏（人工）

| 角色 | 姓名 | 日期 | 签署源范围 | 结果 |
|---|---|---|---|---|
| 合规/研究负责人 | _待填_ | _待填_ | CNINFO/SSE/SZSE/BSE | _待填_ |

**当前汇总**：关键 ToS/频率项均为 **UNVERIFIED** → 不得升级生产采集授权。
