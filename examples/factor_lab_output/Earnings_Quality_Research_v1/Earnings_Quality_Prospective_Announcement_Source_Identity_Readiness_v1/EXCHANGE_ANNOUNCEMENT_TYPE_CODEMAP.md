# Exchange Announcement Type Codemap

包：`Earnings_Quality_Prospective_Announcement_Source_Identity_Readiness_v1`  
原则：**未证实部分标 UNVERIFIED；禁止伪造完整码表**  
机器可读摘录：`exchange_announcement_type_codemap.json`

## 1. 目标角色（账本侧，已冻结于 Design Schema）

账本 `announcement_type` / `disclosure_role` / 生命周期（设计枚举，**非交易所官方码**）：

| 账本字段 | 值 | 含义 |
|---|---|---|
| `announcement_type` | `PERIODIC_REPORT` | 定期报告正文 |
| | `EARNINGS_PREANNOUNCE` | 业绩预告 |
| | `EARNINGS_EXPRESS` | 业绩快报 |
| | `CORRECTION` | 更正公告 |
| | `SUPPLEMENT` | 补充公告 |
| | `OTHER_DISCLOSURE` | 其他 |
| `disclosure_role` | `FIRST` / `REVISION` / `CORRECTION` / `OTHER` | 修订链角色 |
| `lifecycle`（扩展） | `WITHDRAWN` / `RETRACTED` | 撤回/作废（上游 identity 规则） |

本文件回答的是：**交易所/巨潮侧原始类型码如何映射到上述角色**——仅记录有证据的部分。

## 2. 首发 / 修订 / 更正 / 撤回 — 跨源状态

| 角色 | CNINFO | SSE | SZSE | BSE | 备注 |
|---|---|---|---|---|---|
| 首发（FIRST） | **UNVERIFIED** 专用码；可用「同逻辑簇最早正文」推断 | UNVERIFIED | UNVERIFIED | UNVERIFIED | 禁止仅靠单一 type code 断言首发 |
| 修订（REVISION） | **UNVERIFIED** 专用码 | UNVERIFIED | UNVERIFIED | UNVERIFIED | 标题「修订」信号 **UNVERIFIED**（本轮样本未系统抽取） |
| 更正（CORRECTION） | **PARTIAL**：标题含「更正公告」「更正后」；query 类别可落到定期报告 filter | UNVERIFIED | UNVERIFIED | UNVERIFIED | 非官方 enum 证实 |
| 撤回（WITHDRAWN） | **UNVERIFIED**（本轮样本未观察到） | UNVERIFIED | UNVERIFIED | UNVERIFIED | 不得伪造撤回码 |
| 补充（SUPPLEMENT） | **PARTIAL**：标题含「补充公告」 | UNVERIFIED | UNVERIFIED | UNVERIFIED | |

## 3. 巨潮 CNINFO（有限观测）

### 3.1 查询类别过滤器（OBSERVED，标签映射仍 UNVERIFIED）

| `category` 过滤值 | HTTP/行数 | 含义假设（UI 惯例） | 官方码表确认 |
|---|---|---|---|
| `category_ndbg_szsh` | 200，有行 | 年报 | **UNVERIFIED** |
| `category_bndbg_szsh` | 200，有行 | 半年报 | **UNVERIFIED** |
| `category_yjdbg_szsh` | 200，有行 | 一季报 | **UNVERIFIED** |
| `category_sjdbg_szsh` | 200，有行 | 三季报 | **UNVERIFIED** |
| `category_yjygjxz_szsh` | 200，有行 | 业绩预告及相关 | **UNVERIFIED** |
| `category_qyfpxzcs_szsh` | 200，有行 | 权益分派实施 | **UNVERIFIED** |

说明：过滤器可区分**大类披露族**；完整 `category_*` 全集与中文官方名称对照表 **未**取得 → 不全量枚举。

### 3.2 `announcementType` 字段

- 形态：管道分隔数字码，如 `01010503||010129||010301||012701`
- 本轮 `announcementTypeName` 常为 `null`
- **完整数字码 → 中文类型词典：UNVERIFIED**（禁止臆造）
- 建议实施：原样存 `source_type_raw`；映射到账本 enum 用规则+人工抽检；未识别 → `OTHER_DISCLOSURE`

### 3.3 标题生命周期信号（OBSERVED）

| 信号子串 | 建议 disclosure_role / type | 状态 |
|---|---|---|
| `更正公告` / `更正后` | CORRECTION | PARTIAL |
| `补充公告` | SUPPLEMENT | PARTIAL |
| `业绩预告` | EARNINGS_PREANNOUNCE | PARTIAL |
| `撤回` | WITHDRAWN | **UNVERIFIED**（未见） |

## 4. 上交所 SSE

| 线索 | 状态 |
|---|---|
| JSONP 参数/字段：`reportType`、`BULLETIN_TYPE` | 存在（PARTIAL） |
| 官方报告类型码表全文 | **UNVERIFIED** |
| 首发/修订/更正/撤回枚举 | **UNVERIFIED** |

## 5. 深交所 SZSE

| 线索 | 状态 |
|---|---|
| `bigCategoryId` / `smallCategoryId` 字段位 | 存在；本轮样本为 null → **UNVERIFIED** |
| 频道 `channelCode=listedNotice_disc` | OBSERVED |
| 完整分类码表 | **UNVERIFIED** |

## 6. 北交所 BSE

| 线索 | 状态 |
|---|---|
| 全部类型码 | **UNVERIFIED**（列表契约本轮失败） |

## 7. 映射策略（设计，非冻结生产规则）

```
source_type_raw  →  (rules + title signals)  →  ledger announcement_type / disclosure_role
未命中           →  OTHER_DISCLOSURE / OTHER + UNVERIFIED_TYPE flag
禁止             →  静默猜 FIRST；禁止伪造撤回码关闭缺口
```

## 8. 冻结声明

- 本文件 **不是** 完整交易所码表。
- Gate 不得因本文件宣称类型覆盖生产就绪。
