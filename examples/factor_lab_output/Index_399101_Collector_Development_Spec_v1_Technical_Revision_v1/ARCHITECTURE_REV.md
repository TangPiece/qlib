# 系统架构图（修订同步版）

```mermaid
flowchart TD
  AUTH[独立启动授权] --> PRE[Precheck]
  PRE -->|日历不足| BLOCK[BLOCKED_CALENDAR_COVERAGE]
  PRE -->|磁盘不可写或时钟状态不可记录| PAUSE[PAUSED]
  PRE -->|通过| SCH[Scheduler 16:30/16:50/17:10]
  SCH -->|当日已成功| SKIP[保持 SUCCESS_CAPTURED 不再请求]
  SCH -->|未成功且到达固定时刻| FETCH[Fetcher CNI detail]
  FETCH --> RAW[EvidenceWriter temp-fsync-commit raw]
  RAW --> VAL[Validator]
  VAL -->|dateStr匹配且非异常| MAN[Commit manifest]
  MAN --> OK[SUCCESS_CAPTURED]
  VAL -->|DELAYED 或可重试失败| RETRY[RETRY_WAIT]
  RETRY -->|下一固定时刻且未成功| SCH
  VAL -->|异常隔离| ANOM[DAY_ANOMALY]
  VAL -->|重试耗尽| FAIL[DAY_FAILED]
  VAL -->|同日不同名单| DUP[DUPLICATE]
  FAIL --> PAUSECHK{连续3日无成功?}
  ANOM --> PAUSECHK
  PAUSECHK -->|是| PAUSE
  PAUSECHK -->|否| NEXT[下一交易日 WAIT_SESSION]
  OK --> AUDIT[A1-A6 Evidence Export]
  FAIL --> AUDIT
  ANOM --> AUDIT
  DUP --> AUDIT
  GUARD[IsolationGuard] -.-> ALLWRITE[全部写入口]
  GUARD -.-> REG[Registry]
  GUARD -.-> QLIB[Qlib bin/calendar]
  GUARD -.-> MEM[index_members/购买仓]
  GUARD -.-> FWD[Forward]
  GUARD -.-> FROZEN[已冻结研究包]
```

架构原则：

- 当日成功后不再请求
- raw 先提交，manifest 未完成不得记成功
- Guard 覆盖全部写入口
- `WINDOW_COMPLETE` 和 `A_REVIEW_ELIGIBLE` 不自动升级资格
