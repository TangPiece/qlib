# ClockChecker 判定及阻断规则

本文件补齐时钟状态判定。不降低 v1.1 协议。本包不采集时钟样本。

## 1. 时间字段

| 字段 | 规则 |
|---|---|
| `request_started_at` | 发起请求前记录，UTC ISO-8601 |
| `retrieved_at` | 完整响应取得时间，UTC ISO-8601；无完整响应时可空，但必须有失败证据 |
| `request_finished_at` | 请求结束时间，UTC ISO-8601；成功时不得早于 `retrieved_at` 的记录时点逻辑，且 `retrieved_at` 不得用它事后回填替代“完整响应取得时间”的采集动作 |
| `publish_time` | 无可靠官方证据时必须为 `null` |
| `available_time` | 无更早官方证据时等于 `retrieved_at`；必须 `available_time >= retrieved_at` |
| `clock_sync_status` | 每次尝试必填 |

`retrieved_at` 必须对应完整响应取得时间，不得用请求开始时间、中间时间或落盘后补记时间替代。

## 2. 同步判定

每次 PRECHECK 和每次尝试都必须运行 ClockChecker，并保存检测方法与原始检测结果。

| 状态 | 判定依据 |
|---|---|
| `SYNCED` | 本机时钟同步检测成功完成，且检测结果表明系统时钟处于已同步状态 |
| `UNSYNCED` | 检测成功完成，但结果表明未同步、漂移超限或同步失败 |
| `UNKNOWN` | 检测命令不可用、权限不足、输出无法解析、结果缺失，或无法确认是否同步 |

要求：

- 检测方法必须可记录、可复查
- 不得把 HTTP `Date`、接口时间戳或文件修改时间当成时钟已同步证据
- 不得把 `UNKNOWN` 记成 `SYNCED`
- 检测失败本身记 `UNKNOWN`，并告警

本规格不冻结某一个操作系统命令名称，但实现时必须把实际检测方法写入 manifest。若未来要改检测方法，须另案修订，不得在运行后改口径。

## 3. B 阶段阻断

以下任一情况，该次时间证据不得用于 B 阶段通过：

- `clock_sync_status = UNSYNCED`
- `clock_sync_status = UNKNOWN`
- `clock_sync_status` 缺失
- `retrieved_at` 缺失或不是完整响应取得时间
- `available_time < retrieved_at`

这些记录可以保留为 A 阶段观察记录，但必须标记时间证据异常。  
若其他成功条件满足，A 观察可以记成功，同时保留时钟异常标记。  
不得把时钟异常记录伪装成 B 阶段有效证据。

## 4. 收盘决策限制

若某日收盘后才取得该日名单，这份数据不能用于该日收盘决策。  
最早只能在 `available_time` 之后的决策时点使用。

## 5. 不可降低的协议要求

- 不得把 `publish_time` 从 `null` 改成已验证
- 不得把 `available_time` 提前到 `retrieved_at` 之前
- 不得把连续运行天数解释为 PIT 资格
- A/B/C 不得自动升级
