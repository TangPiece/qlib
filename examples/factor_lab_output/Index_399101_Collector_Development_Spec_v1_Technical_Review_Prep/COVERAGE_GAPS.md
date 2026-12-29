# 已覆盖与未覆盖风险清单

本清单只反映 Development Spec 已写内容和测试计划覆盖情况。未执行测试一律记 NOT_RUN。规格未写明的机制记为未覆盖，不补写成已设计。

## 已在开发规格中写明的保护原则

| 风险 | 规格已写原则 | 对应测试 | 测试执行 |
|---|---|---|---|
| 非交易日误采 | 非交易日不得触发成功采集 | T01 | NOT_RUN |
| 日历覆盖不足 | BLOCKED_CALENDAR_COVERAGE，不更新日历 | T02 | NOT_RUN |
| 日期不一致 | dateStr 不一致不记成功 | T03 | NOT_RUN |
| 结构变化 | 缺字段 / 非 JSON 不记成功 | T04 | NOT_RUN |
| 只数突变 | ANOMALY 隔离，原件保留 | T05 | NOT_RUN |
| 请求失败无限重试 | 超时 40 秒，单日最多 3 次 | T06 | NOT_RUN |
| 空响应前值填充 | 留失败证据，不前值填充 | T07 | NOT_RUN |
| 原始文件覆盖 | 已存在则拒绝并告警 | T08 | NOT_RUN |
| 哈希不可复核仍记成功 | 复核失败不记成功 | T09 | NOT_RUN |
| 用请求开始时间当 retrieved_at | retrieved_at 必须在完整响应后 | T10 | NOT_RUN |
| 时钟未同步仍作 B 证据 | 记录保留，不得用于 B | T11 | NOT_RUN |
| 连续失败不暂停 | 连续 3 日无成功进入 PAUSED | T12 | NOT_RUN |
| 误写 Registry | Guard 拒绝 | T13 | NOT_RUN |
| 零成功仍自动 A PASS | A3=N/A，完整 A 不得自动 PASS | T14 | NOT_RUN |
| 人工复核改 raw | 只追加 review，raw 哈希不变 | T15 | NOT_RUN |
| A 证据结论不分栏 | 三类结论分栏 | T16 | NOT_RUN |

## 规格已写但测试未覆盖

| 风险 | 规格位置 | 缺口 |
|---|---|---|
| 漏跑必须补失败记录 | DEVELOPMENT_SPEC 第 5 节 | 无独立测试 |
| 调度时刻 16:30/16:50/17:10 | DEVELOPMENT_SPEC 第 5 节 | 无时刻测试 |
| 暂停后恢复须另记事件 | DEVELOPMENT_SPEC 第 8 节 | T12 不测恢复 |
| 收盘后名单不得用于当日收盘决策 | DEVELOPMENT_SPEC 第 7 节 | 无测试 |
| publish_time 默认 null | DEVELOPMENT_SPEC 第 7 节 | 无测试 |
| available_time 不得早于 retrieved_at | DEVELOPMENT_SPEC 第 7 节 | 无测试 |
| 路径必须位于 capture 根下 | DATA_SAFETY | 无路径穿越测试 |
| 磁盘不可写失败并告警 | DATA_SAFETY | 无测试 |
| Guard 保护 Qlib / index_members / Forward / 冻结研究包 | 第 12 节 / IsolationGuard | T13 只测 Registry |
| 开发完成后不得自动试运行 | 第 13 节 / 代码审查第 14 项 | 测试计划无对应项 |

## 规格未写明

| 主题 | 未写明内容 |
|---|---|
| Scheduler | 进程重启恢复、重复触发幂等、跨日切换、错过时刻后的处理、16:30 成功后是否还调度 16:50/17:10 |
| Scheduler | `DAY_ANOMALY` 是否计入连续 3 日无成功；开发规格未写死，执行规格计入 |
| EvidenceWriter | 原子写入、临时文件、fsync、半文件识别、manifest 提交顺序 |
| EvidenceWriter | `capture_id` 公式；开发规格只要求文件名包含 capture_id / UTC / SHA256 |
| EvidenceWriter | `DUPLICATE` 状态；执行规格有，开发规格状态清单无 |
| ClockChecker | SYNCED / UNSYNCED / UNKNOWN 的判定方法 |
| ClockChecker | UNKNOWN 是否与 UNSYNCED 同等阻断 B |
| IsolationGuard | `..` 穿越规范化、符号链接真实路径、全部写入口是否强制过 Guard |
| IsolationGuard | 越权事件日志字段，以及拒绝后是当日失败还是暂停 |
| 测试 | T01–T16 的本地夹具字节、字段清单、注入方法均未单列 |

## 明确不得写成 PASS 的事项

- T01–T16 全部 NOT_RUN
- 代码审查 14 项未对实际代码执行
- 采集器未开发、未启动
- 真实接口未请求
- 日频 PIT 仍为 FAIL
- 本包只提供审查材料，不构成技术评审结论，更不构成开发授权
