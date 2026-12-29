# 系统架构图

```mermaid
flowchart TD
  AUTH[独立启动授权] --> PRE[Precheck]
  PRE -->|日历不足| BLOCK[BLOCKED_CALENDAR_COVERAGE]
  PRE -->|通过| SCH[Scheduler 16:30/16:50/17:10]
  SCH --> FETCH[Fetcher CNI detail]
  FETCH --> RAW[Append-only Raw Store]
  RAW --> VAL[Validator]
  VAL -->|dateStr匹配且非异常| OK[SUCCESS_CAPTURED]
  VAL -->|可重试失败| RETRY[RETRY_WAIT]
  VAL -->|异常隔离| ANOM[DAY_ANOMALY]
  VAL -->|重试耗尽| FAIL[DAY_FAILED]
  OK --> AUDIT[A1-A6 Evidence Export]
  FAIL --> AUDIT
  ANOM --> AUDIT
  GUARD[Isolation Guard] -.-> REG[Registry]
  GUARD -.-> QLIB[Qlib bin/calendar]
  GUARD -.-> MEM[index_members]
  GUARD -.-> FWD[Forward]
```

架构原则：采集器只写自己的 append-only 证据目录。Guard 对 Registry、Qlib、购买仓成分和 Forward 只读或不访问。
