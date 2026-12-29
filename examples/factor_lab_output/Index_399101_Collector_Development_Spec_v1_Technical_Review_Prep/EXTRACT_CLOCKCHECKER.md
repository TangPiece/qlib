# ClockChecker 规格原文提取

## 1. UTC 时间戳生成规则

来源：`DEVELOPMENT_SPEC.md` 第 3 节，第 58–60 行

```text
1. 记录 `request_started_at` UTC
2. 发起请求
3. 完整响应到达后记录 `retrieved_at` UTC，不得用请求开始时间替代
```

来源：`DEVELOPMENT_SPEC.md` 第 5 节

```text
- 时区：调度 `Asia/Shanghai`，证据时间 UTC
```

来源：`DEVELOPMENT_SPEC.md` 第 7 节

```text
- `retrieved_at`：完整响应取得时间，UTC ISO-8601
```

来源：`MODULE_INTERFACES.md` ClockChecker / Fetcher

```text
## ClockChecker

- 输出：`clock_sync_status` = `SYNCED` / `UNSYNCED` / `UNKNOWN`
- `retrieved_at` 必须在完整响应后采集

## Fetcher

- 输出：`http_status`、`raw_bytes`、`request_started_at`、`retrieved_at`、`error`
```

来源：`TEST_PLAN.md` T10

```text
| T10 | 单元 | `retrieved_at` 早于请求开始 | 实现应不可能；若出现则失败 |
```

开发规格未写明：

- ISO-8601 是否必须带 `Z` 或 `+00:00`
- 时钟源是系统 UTC 还是外部授时
- `request_finished_at` 是否仍要求记录（执行规格第 6 节要求该字段）

## 2. 时钟同步状态检测

开发规格已写：

```text
- 每次记录 `clock_sync_status`
```

ClockChecker 输出三种状态：`SYNCED` / `UNSYNCED` / `UNKNOWN`。

开发规格未写明：

- 如何判定 SYNCED / UNSYNCED / UNKNOWN
- 检测命令、阈值、失败回退
- UNKNOWN 与 UNSYNCED 是否同等阻断 B 阶段
- 启动预检查中时钟检查失败时进入何状态

执行规格启动前置条件第 4 条：

```text
4. 采集机器时钟同步状态可记录
```

执行规格暂停条件包含「时钟状态不可记录」。开发规格第 9 节 PRECHECK 含义未展开。

## 3. 时钟异常时的阻断规则

来源：`DEVELOPMENT_SPEC.md` 第 7 节，第 108–110 行

```text
- 每次记录 `clock_sync_status`
- 时钟未同步：可保留采集记录，但该次不得用于 B 阶段证据
- 收盘后取得的名单不得被任何下游写成当日收盘可用
```

来源：`TEST_PLAN.md` T11

```text
| T11 | 单元 | 时钟 UNSYNCED | 记录保留，标记不得用于 B |
```

来源：`RISK_MATRIX.md`

```text
| 时钟漂移 | UNSYNCED | 记录状态 | 把该次当作 B 阶段证据 |
```

开发规格未写明：

- `UNKNOWN` 是否同样不得用于 B
- 时钟未同步时是否允许记 A 观察成功
- 时钟异常是否触发告警

执行规格故障矩阵：

```text
| 时钟未同步 | 可继续采集，但记录不得用于 B | 否 | 若其他成功条件满足，可记 A 观察成功，但标记时钟异常 | 否 | 是 |
```

执行规格第 7 节：

```text
- 时钟未同步或状态缺失：该次记录不得用于 B 阶段通过；A 阶段仍须保留该记录，并计入时钟异常
```

## 4. retrieved_at、available_time、publish_time 赋值和审计

来源：`DEVELOPMENT_SPEC.md` 第 7 节，第 102–107 行

```text
## 7. 时间与时钟

- `publish_time` 默认 `null`
- `retrieved_at`：完整响应取得时间，UTC ISO-8601
- `available_time`：默认等于 `retrieved_at`
- `available_time >= retrieved_at`
- 每次记录 `clock_sync_status`
- 时钟未同步：可保留采集记录，但该次不得用于 B 阶段证据
- 收盘后取得的名单不得被任何下游写成当日收盘可用
```

开发规格未写明：

- 若未来出现官方 `publish_time` 时，`available_time` 如何改取更早官方证据
- `asof_date` 与 `dateStr` 的赋值字段
- 时间字段写入 manifest 的强制清单

执行规格 / v1.1 冻结规则：

```text
- publish_time：无官方证据时为 null
- retrieved_at：完整响应取得时间，UTC，ISO-8601，不是请求开始时间
- available_time：无更早官方证据时等于 retrieved_at
- available_time 不得早于 retrieved_at
- 实际使用时间不得早于 available_time
- 收盘后取得的名单不得用于该日收盘决策
```

## 5. 不符合 B 阶段时间证据要求时的处理

开发规格已写：时钟未同步的该次不得用于 B 阶段证据。  
开发规格未写：B 阶段审查如何读取这些标记，也未授权进入 B 评审。  
开发规格第 13 节：A 阶段独立评审之后仍有后续门禁；未把采集成功写成 B/C 通过。

## 6. 对应测试

| 审查点 | 开发规格测试 | 执行状态 |
|---|---|---|
| retrieved_at 早于请求开始 | T10 | 未执行 |
| 时钟 UNSYNCED 不得用于 B | T11 | 未执行 |
| publish_time 默认 null | 无独立用例 | 未覆盖 |
| available_time 早于 retrieved_at | 无独立用例 | 未覆盖 |
| clock_sync_status=UNKNOWN | 无独立用例 | 未覆盖 |
| 时钟同步检测方法 | 规格未定义检测方法 | 不可验证 |
| 收盘后名单不得用于当日收盘决策 | 无独立用例 | 未覆盖 |
