# Index_399101_Collector_Development_Spec_v1_Technical_Revision_v1

状态：REVISION_PASS_WITH_LIMITATIONS  
overall：PASS_WITH_LIMITATIONS  
ChatGPT 独立评审：PASS_WITH_LIMITATIONS（规格设计有条件通过，非开发授权）  

Paper=NO，Live=NO，Forward 未改  
任务性质：仅修订开发规格文档  
采集器开发：未授权，未执行  
采集器启动：未授权，未执行  
测试执行：未执行，T01–T28 全部 NOT_RUN  
接口请求：未执行  
原 Development Spec v1：未改  
Phase 4：NOT_AUTHORIZED  
日频 PIT：FAIL

## 本轮做了什么

按 ChatGPT 定点修订规划，只补严开发规格，不写采集器代码。  
补齐 Scheduler 状态转移、EvidenceWriter 提交恢复、ClockChecker 判定阻断、IsolationGuard 强制路径检查、Validator/Alerter 契约，以及 T01–T28 测试矩阵。

## Gate

| Gate | 结论 | 含义 |
|---|---|---|
| RV-G01 | PASS | 原 v1 规格、v1.1 协议、执行规格补充哈希未变 |
| RV-G02 | PASS | 已给出完整状态转移表和成功后停请求规则 |
| RV-G03 | PASS | 已冻结 capture_id 公式、提交顺序、半文件和 DUPLICATE |
| RV-G04 | PASS | 已规定 SYNCED/UNSYNCED/UNKNOWN 及 B 阶段阻断 |
| RV-G05 | PASS | 已规定规范化、符号链接、全写入口和越权事件 |
| RV-G06 | PASS | T01–T28 矩阵齐全，全部 NOT_RUN |
| RV-G07 | PASS | 接口、架构图、状态机、测试矩阵已对齐 DELAYED 与 Alerter |
| RV-G08 | PASS | 未开发、未测试、未请求接口、Registry/数据/Forward 未改 |

## 关键修订

- `capture_id` 采用冻结公式 `399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>`
- 当日成功后 16:50 / 17:10 不再请求
- `DAY_FAILED` 与 `DAY_ANOMALY` 都计入连续无成功
- manifest 未完成不得记成功
- `UNKNOWN` 与状态缺失不得用于 B 阶段
- 全部写入口必须经过 IsolationGuard

## 哈希

- 原 Development Spec v1 combined：`88b9fa41d920040b941e6670a55ae685d5b963cf965d100dea36331ad7823749`
- 修订正文 combined：`21b1e41df7339a7116f317e4301fce331c422acaef5a88cbeb1198d1a952d698`
- 执行规格补充 combined 仍为 `4676f526e8d2e578956a37f0ba82a669268a207fdfe004a119d72c948ec794dd`

## 限制

- ChatGPT 独立评审为 PASS_WITH_LIMITATIONS：五项修订基本补齐，但评审依据是修订摘要，哈希被记为 Cursor 回传值
- 规格设计通过不等于实现正确，也不等于采集器已具备运行条件
- 采集器开发、启动、真实接口请求、新数据抓取仍未授权
- 不是开发授权，不是试运行授权，不是 PIT 资格通过
- 测试未执行，T01–T28 仍为 NOT_RUN
- 时钟可靠性、原子写入、Guard 全覆盖、连续运行稳定性仍待未来代码审查和测试验证
