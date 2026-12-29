【Cursor 执行完成回传】Index_399101_Daily_Capture_Execution_Spec_v1 补充修订

Gate：
- status: EXECUTION_SPEC_SUPPLEMENTED_PENDING_REREVIEW
- overall: PASS
- 初评: PASS_WITH_LIMITATIONS，暂不冻结
- 复审: PENDING
- 日频 PIT: FAIL
- 历史口径: MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT
- 采集器: 未启动，未授权
- 采集器开发: 未授权
- 接口请求: 未执行
- 新数据抓取: 未执行
- Registry: 未改
- 数据文件: 未改
- v1.1 冻结协议: 未改
- Phase 4: NOT_AUTHORIZED
- Paper=NO，Live=NO，Forward=UNTOUCHED（90 文件）

补充事项：
- 已区分交易日任务记录覆盖率与有效成功快照率
- 交易日记录覆盖率分母固定为 60
- 成功快照率分母固定为 60，必须报告；成功快照日数为 0 时报告 0/60
- dateStr 匹配率分母为成功快照日数；成功快照日数为 0 时记 N/A，不得记 100%
- 失败记录完整性分母为失败日数；失败日数为 0 时记 N/A
- 因无连续运行基线，当前不冻结最低成功快照比例
- 不冻结比例的依据：v1 只证明单日当前截面可取；连续运行稳定性仍为 NOT_VERIFIED；本地尚无未来窗口实际成功/失败分布
- 本观察窗口 A 阶段结论上限：TASK_RECORD_AND_EVIDENCE_MANAGEMENT_PASS
- 不得宣称 EFFECTIVE_DAILY_CAPTURE_OPERATIONAL_PASS
- 60 个交易日全部只有失败记录，不得解释为日频采集运行能力已经通过
- 观察窗口结束后不得根据实际结果调整门槛
- 若未来要设立有效运行能力最低成功门槛，必须在下一观察窗口开始前另案预先冻结
- ANOMALY 不等于源数据错误；异常原件必须保留；不得自动删除、替代或前值填充；不得登记为成功快照
- 相对上次成功增减超过 30 只只作隔离阈值；暂停期累计变化不得直接视为数据错误
- 人工复核只能追加结论，不得改写原始响应和原始状态记录
- 未修改 v1.1 的 A1-A6 原始定义，未降低 B/C 要求

哈希：
- 原草案 combined SHA256=1343b08c64de9b3f13885d52ce7cc838dadc7702cda91e07c84f8aaa868f1052
- EXECUTION_SPEC_SUPPLEMENT SHA256=b909a8662ec5c9a151464f73814cc6b6516160b18c467abc00448ea09b8555e3
- SUPPLEMENT_DIFF SHA256=c6f86647878272c0ade25ea6a47b12841a670a5b4ec76a4ebe9191015f559a31
- A_STAGE_METRICS SHA256=aca81a570baca9565697dfa0bf4c0b7f8eeb2e48a0bca7eac37123b641670507
- A1_A6_THRESHOLD_MAPPING SHA256=edc126bdfa43f11155010dacec581c08a867e8b4291fac70db477a593cd0d279
- 补充 combined SHA256=4676f526e8d2e578956a37f0ba82a669268a207fdfe004a119d72c948ec794dd
- v1.1 协议哈希不变：
  - FROZEN_SPEC=5d2482768a480e7d9e3e49f1024cd72e248723e4337afe1b277be956773a17df
  - CAPTURE_PROTOCOL_v1.1=fd496162a807c23470b950417aaa1676c4d904aa2a7fde0ba4bd16d2ba3efce6
  - PROTOCOL_SUPPLEMENT_DIFF=881cad3c27cb2cee84651c5d8d7c840a0a47d1912325bead653e34139a81d5f5
- Registry 与 index_members 哈希未变

限制：
- 补充稿待独立复审，尚未冻结
- 即使补充规格最终 PASS，也只代表执行规格完整，不代表采集器开发或启动已授权
- 不是采集执行，也不是 PIT 资格通过
- 勿重跑已完成的 v1 / v1.1、Phase 3A / Phase 3B / 399101 资格审计
