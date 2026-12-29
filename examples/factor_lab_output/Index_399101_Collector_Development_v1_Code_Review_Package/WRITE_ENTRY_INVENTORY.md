# 写入入口与 IsolationGuard 关系

本清单只整理现有代码，未改代码。

## 采集器运行写入入口

| 模块 | 写入内容 | 入口 | 是否经 Guard |
|---|---|---|---|
| EvidenceWriter | 临时 raw / 最终 raw / manifest / parsed / review_append | `guard.write_new_bytes` / `guard.append_bytes` | 是 |
| StateStore | state.json | `guard.write_state_bytes` | 是 |
| Alerter | alert_log.jsonl | `guard.append_bytes` | 是 |
| Collector | scheduler/capture 日志、gaps、duplicates、resume 事件 | `guard.append_bytes` / `guard.write_new_bytes` | 是 |
| AuditExporter | A1-A6 证据包 | `guard.write_new_bytes` | 是 |
| IsolationGuard | capture 根创建、deny_events.jsonl、父目录创建、state 原子替换 | Guard 内部 `mkdir` / `open` / `os.replace` | Guard 自身执行 |
| Fetcher | 无文件写入 | 无 | 不适用 |
| Parser | 只返回 parquet 字节 | 无直接写盘 | 写盘由 EvidenceWriter 完成 |
| Validator / Scheduler / CalendarReader / ClockChecker | 无文件写入 | 无 | 不适用 |

## 未发现的写入

- 采集器代码无 `subprocess` 写文件
- Fetcher / Parser / Validator 无直接 `open` 写盘
- 默认 runtime `start_runtime()` 不写采集成功文件

## 测试夹具写入

测试脚本会在独立临时目录预置 raw、半文件、Fixture 日历和测试报告。这些是测试夹具写入，不是采集器运行路径。

## T26 实际调用

T26 对六类保护区调用的是 `IsolationGuard.write_new_bytes`，即实际写入入口，不是只调用 `inspect`。  
六类均返回拒绝。  
该测试证明 Guard 写入入口会拦截保护区，不单独证明任意第三方代码无法旁路写盘。
