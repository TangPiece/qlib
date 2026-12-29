【Cursor 执行完成回传】Earnings_Quality_Prospective_Announcement_Source_Identity_Readiness_v1

## Gate 结论

- status: **CONDITIONAL**
- PIT_READY: **false**（未宣称；本轮禁止宣称）
- ready_for_production: **false**
- shadow_collection_authorized: **false**
- Shadow: **SHADOW_NOT_RUN**（本轮未授权、未执行）
- Paper: **NO** / Live: **NO**
- factor / IC / training / backtest: **false**；未执行
- ready_for_shadow_decision_fact: **true**（仅表示事实已齐备可供裁决讨论；**不**等于授权 Shadow）

## 上游裁决（继承，未改判）

- Implementation Readiness = CONDITIONAL（ChatGPT 接受；非 READY_FOR_IMPLEMENTATION；非 PIT_READY）
- 接受方案 C；设计方案 D
- 四因子历史研究 = BLOCKED_PIT_DATA
- Materialization = FAIL（核心哈希校验 match=true；未覆盖写入）
- Spec = FROZEN（未修改）
- Forward 未改；available_time 未改
- production_collection_authorized = false

## 本轮授权与动作

- source_identity_readiness_authorized = true
- 只读接口/页面探测与文档核验；禁止生产账本写入；禁止 Shadow/生产采集
- 未算因子；未训练；未回测；worker 未自行 AI Relay

## 五项工作（均已落盘；缺口标 UNVERIFIED）

1. 四源事件流契约核验  
   - 巨潮：`hisAnnouncement/query` POST 返回列表 JSON（PARTIAL）；PDF HEAD 可达（PARTIAL）  
   - 上交所：bulletin 查询 JSONP 有响应（PARTIAL）；原文契约 UNVERIFIED  
   - 深交所：`annList` API 有响应；PDF HEAD 可达（PARTIAL）  
   - 北交所：首页可达但披露列表 302 循环（FAIL）；类型/原文 UNVERIFIED  
   - 硬原则：可达性 ≠ 可靠事件流 ≠ 生产可用；四源 production_usable=false

2. 交易所公告类型码表  
   - 仅记录有证据的 category 过滤与标题信号（更正/补充/业绩预告）  
   - 完整官方码表与首发/修订/撤回正式枚举 = **UNVERIFIED**（未伪造）

3. 证券主体身份映射方案  
   - 定义 instrument_identity_id 与 append-only 代码映射表草案  
   - 覆盖代码变更、退市、重新上市；不确定禁止自动合并

4. 合规人工核验清单  
   - 可勾选清单已输出  
   - 使用条款 / 访问频率 / 归档许可：关键项保持 **UNVERIFIED**（本轮无人确认，未假装已确认）  
   - 北交所反爬绕过标流程 BLOCKED（未授权禁止绕过）

5. PIT 时间公式形式化 + 边界测试  
   - DATE_ONLY: L = max(NextTradingClose(D), first_seen_at)；effective_available_at = FirstTradingCloseNotBefore(L)  
   - TIMESTAMP_VERIFIED: L = max(官方可信时间戳, first_seen_at)；effective_available_at = FirstTradingCloseNotBefore(L)  
   - effective_available_at = 研究截面可用时间，不是对官方发布时间的重新解释  
   - 边界测试 10/10 PASS（非交易日、收盘后、盘中、补采晚于公告日等）；交易日历烟雾使用 Qlib calendar

## 与上游 PIT v2 差异（事实）

- 本轮 ChatGPT 公式对 TIMESTAMP_VERIFIED 与 DATE_ONLY 均强制对齐到「第一个不早于 L 的交易日收盘」  
- 上游 v2 对 TIMESTAMP_VERIFIED 曾写 effective_available_at = first_seen_at（未对齐收盘）  
- 上游 v2 文件未改写；本包单独形式化

## CONDITIONAL 主因

- 完整类型码表 UNVERIFIED  
- ToS/限速人工确认 UNVERIFIED  
- 北交所列表契约 FAIL  
- Shadow 真实周期未跑  
- 主体 identity 仅设计未建生产表

## 约束事实

- 接受 C；不修复历史 available_time  
- 不授权生产采集或因子计算  
- 本包不授权 Shadow 采集  
- 勿将本包解读为 PIT_READY 或 READY_FOR_PRODUCTION  
- 勿重跑已完成且裁决明确不必重跑的审计包以「刷」状态
