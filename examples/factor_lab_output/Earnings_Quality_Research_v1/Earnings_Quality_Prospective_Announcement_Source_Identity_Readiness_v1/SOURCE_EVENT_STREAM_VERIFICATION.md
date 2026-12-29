# Source Event Stream Verification

包：`Earnings_Quality_Prospective_Announcement_Source_Identity_Readiness_v1`  
母项目：`Earnings_Quality_Research_v1`  
授权：`source_identity_readiness_authorized=true`；**Shadow/生产采集未授权**  
证据：`evidence/source_event_stream_probe.json`、`evidence/source_type_and_raw_supplement.json`

## 0. 硬原则（继承上游）

1. **可达性 ≠ 生产可用性 / 可靠事件流**。
2. 本轮仅只读接口/页面探测；**禁止**写入生产公告账本；**禁止** Shadow 采集入库。
3. 单元格：`PASS` / `PARTIAL` / `FAIL` / `UNVERIFIED`；缺口不得推测填满。

## 1. 上游裁决（只读继承）

| 项 | 值 |
|---|---|
| Implementation Readiness | **CONDITIONAL**（非 READY_FOR_IMPLEMENTATION；非 PIT_READY） |
| 接受方案 | C；设计参考 D |
| 四因子历史 | BLOCKED_PIT_DATA |
| Materialization | FAIL（保留；本包只校验哈希） |
| Shadow | SHADOW_NOT_RUN；本轮不授权 |
| production_collection_authorized | false |

## 2. 探测摘要

| 源 | 首页/披露页 | 列表/查询接口 | 类型覆盖线索 | 原文获取线索 | 可靠事件流？ | 生产可用？ |
|---|---|---|---|---|---|---|
| 巨潮 CNINFO | PASS | **PARTIAL**（`hisAnnouncement/query` POST 200） | PARTIAL | PARTIAL（PDF HEAD 200） | **否** | **否** |
| 上交所 SSE | PASS | **PARTIAL**（`queryCompanyBulletinNew.do` 200/JSONP） | PARTIAL | UNVERIFIED | **否** | **否** |
| 深交所 SZSE | PASS | **PARTIAL**（`/api/disc/announcement/annList` 200） | PARTIAL | PARTIAL（PDF HEAD 200） | **否** | **否** |
| 北交所 BSE | PARTIAL（首页 200，反爬脚本） | **FAIL**（披露页 302 循环） | UNVERIFIED | UNVERIFIED | **否** | **否** |

## 3. 分源契约核验

### 3.1 巨潮资讯（CNINFO）

| 维度 | 结论 | 证据 |
|---|---|---|
| 事件流路径 | `POST /new/hisAnnouncement/query`（form-urlencoded）返回 JSON 列表 | probe `CNINFO_HIS_ANNOUNCEMENT_QUERY_POST` HTTP 200；字段含 `announcements[]`、`announcementId`、`announcementTitle`、`announcementTime`、`adjunctUrl`、`announcementType` |
| 公告类型覆盖 | **PARTIAL**：可通过 `category=category_*_szsh` 过滤；完整官方码表 **UNVERIFIED** | 年报/半年报/季报/业绩预告等 filter 均有 `totalAnnouncement>0`；见 supplement |
| 首发/修订/更正 | **PARTIAL（标题信号）**：样本见「更正公告」「更正后」「补充公告」；系统化修订识别 **UNVERIFIED** | 标题抽样；非码表 |
| 原始文件 | **PARTIAL**：`adjunctUrl` → `static.cninfo.com.cn/finalpage/...PDF`；HEAD `Content-Type: application/pdf` | 未下载归档（禁止生产入库） |
| 生产可用性 | **否** | 限速/ToS/完整性/修订链均未达标 |

上游 HEAD 500 缺口：本轮改用最小 POST，**列表契约部分证实**；仍不等于生产就绪。

### 3.2 上交所（SSE）

| 维度 | 结论 | 证据 |
|---|---|---|
| 事件流路径 | `query.sse.com.cn/.../queryCompanyBulletinNew.do` JSONP | `SSE_QUERY_COMPANY_BULLETIN` 200；字段名线索含 `BULLETIN_TYPE`、`TITLE`、`reportType`、`SECURITY_CODE` |
| 类型覆盖 | PARTIAL（存在 `BULLETIN_TYPE`/`reportType` 参数位） | 完整码表 **UNVERIFIED** |
| 原文 | UNVERIFIED | 本轮未证实稳定 PDF URL 模式 |
| 生产可用性 | **否** | |

### 3.3 深交所（SZSE）

| 维度 | 结论 | 证据 |
|---|---|---|
| 事件流路径 | `POST /api/disc/announcement/annList` JSON | 200；`data[]` 含 `annId`、`title`、`publishTime`、`attachPath`、`secCode` |
| 类型覆盖 | PARTIAL：存在 `bigCategoryId`/`smallCategoryId` 字段位；本轮样本值为 null | 码表 **UNVERIFIED** |
| 原文 | PARTIAL：`attachPath` + `disc.static.szse.cn/download/...PDF` HEAD 200 | 未归档 |
| `publishTime` 精度 | 样本多为 `YYYY-MM-DD 00:00:00` → 倾向 DATE_ONLY；TIMESTAMP_VERIFIED **不可默认** | |
| 生产可用性 | **否** | |

### 3.4 北交所（BSE）

| 维度 | 结论 | 证据 |
|---|---|---|
| 首页 | PASS（200）但 body 为反爬/混淆脚本 | `BSE_HOME` |
| 披露页/列表 | **FAIL**（HTTP 302 重定向循环） | `BSE_DISCLOSURE_PAGE` 等 |
| 类型/原文 | **UNVERIFIED** | 本轮无法建立事件流契约 |
| 生产可用性 | **否** | |

## 4. 跨源结论

- 四源**无一**达到可靠生产事件流。
- CNINFO / SZSE / SSE 具备**只读列表接口部分证据**；BSE 列表契约本轮失败。
- **不**授权 Shadow / 生产采集；**不**宣称 PIT_READY。

## 5. UNVERIFIED 清单（源侧）

1. 任一源的完整官方公告类型码表与「首发/修订/更正/撤回」正式枚举映射  
2. SSE 稳定原文下载契约  
3. BSE 可用列表/附件 API  
4. 跨源同事件对齐与冲突率（需 Shadow 周期）  
5. ToS / 频率合规人工确认（见合规清单）  
