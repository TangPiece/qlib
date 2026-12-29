# Index_399101_Future_Daily_PIT_Capture_Readiness_v1.1

状态：PROTOCOL_FROZEN  
overall：PASS_WITH_LIMITATIONS  
freeze_status：FROZEN  
Paper=NO，Live=NO，Forward 未改  
采集器：未启动，未授权  
Registry：未改  
新数据抓取：未执行  
Phase 4：NOT_AUTHORIZED  
`index_399101_daily_pit`：FAIL

## 本轮做了什么

先按授权完成 v1.1 协议修订。独立评审结论为 `PASS_WITH_LIMITATIONS / PENDING_FREEZE`，并授权只补充协议文字与差异记录。

本轮补充：

- A/B/C 可审计准入条件 A1–A6、B1–B6、C1–C6
- `retrieved_at` 统一时区、优先 UTC
- 机器时钟同步状态
- `retrieved_at` 必须是完整响应取得时间
- 实际使用时间不得早于 `available_time`
- 连续运行天数不能单独构成 PIT 资格证据

未重跑 v1 接口探测，未重跑 v1.1 一致性检查，未启动采集器，未改 Registry / Forward。

## 冻结口径

- 历史 254 个快照：`MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT`
- 10 个交易日缺口保持不变
- 日频 PIT 继续 `FAIL`

## Gate

| Gate | 结论 | 含义 |
|---|---|---|
| V11-G01 | PASS | 历史口径与 v1 研究结论保持不变 |
| V11-G02 | PASS | 时间字段已区分，并补充 `retrieved_at` 定义 |
| V11-G03 | PASS | `dateStr` 必须等于目标交易日 |
| V11-G04 | PASS | 原始证据不可覆盖 |
| V11-G05 | PASS | A/B/C 分级及客观准入条件已写入 |
| V11-G06 | PASS | 未采集、未抓新数据、未改数据/Registry/Forward，未进入 Phase 4 |
| V11-G07 | PASS | 初稿一致性检查 31/31 通过；本轮按评审要求未重跑 |
| V11-G08 | PASS | 已输出补充后协议 SHA256 |
| V11-S01 | PASS | 已补充 A/B/C 准入、时钟口径、使用时点和连续运行天数边界 |

## 补充后协议哈希

- `FROZEN_SPEC.md`：`5d2482768a480e7d9e3e49f1024cd72e248723e4337afe1b277be956773a17df`
- `CAPTURE_PROTOCOL_v1.1.md`：`fd496162a807c23470b950417aaa1676c4d904aa2a7fde0ba4bd16d2ba3efce6`
- `PROTOCOL_DIFF_v1_to_v1.1.json`：`73b301d2a75b06a4ca59c32a540702cb7baddcbd022592b72b61892957517ae7`
- `PROTOCOL_SUPPLEMENT_DIFF.json`：`881cad3c27cb2cee84651c5d8d7c840a0a47d1912325bead653e34139a81d5f5`
- combined：`fb907c8d0dc804f1fcc5817634b77bc7515bffab6bccee732f4e10edebd7547c`

## 完整性

- Registry 15 文件哈希与 Phase 3B after-state 一致
- `index_members.parquet` 哈希未变
- Forward 90 文件，树哈希未变

## 限制

- 最终独立评审：PASS_WITH_LIMITATIONS / FROZEN
- 观察窗口长度和采集执行验收标准须在单独执行规格中预先冻结，本协议冻结不等于采集授权
- 不是采集执行，也不是 PIT 资格通过
- 连续运行稳定性仍为 NOT_VERIFIED
