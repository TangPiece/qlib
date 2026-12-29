# 独立代码审查补充证据

只读整理。未改代码、测试、Fixture。未重跑 T01–T28。  
行号对应开发包当前源文件。

## 1. T18 进程级恢复

标记：`PROCESS_LEVEL_RECOVERY_NOT_VERIFIED`

### 持久化字段

`state_store.py` `DEFAULT_STATE` 第 12–26 行包含：

- `status`
- `paused`
- `current_trade_date`
- `attempt_no`
- `consecutive_no_success`
- `day_final`
- `fired_slots`
- `resume_events`
- `attempts`

### 读写过程

- 写入：`StateStore.save` 第 57–60 行 -> `IsolationGuard.write_state_bytes` 第 159–173 行
- 读取：`StateStore.load` 第 43–55 行，读取 `state.json`
- 新 Collector 构造：`collector.py` `__init__` 第 63 行调用 `self.state.load()`
- 显式恢复：`Collector.recover` 第 88–111 行再次 `state.load()`，并检查半文件

### T18 实际调用链

1. `tests/run_t01_t28.py` 第 323 行：第一次 `trigger`，HTTP 500
2. 第 324 行：读取 `attempt_no`，实际为 1
3. 第 329–336 行：新建 Collector，调用 `recover()`
4. 恢复后 `attempt_no=1`，状态 `RETRY_WAIT`

### OS 级测试

当前没有 kill 进程后由新 OS 进程重新加载的测试。  
同进程对象重建不得表述为完整进程崩溃恢复验证。

## 2. T22 磁盘失败暂停语义

### 状态转移代码

`collector.py` `_run_attempt` 第 294–305 行：

- 捕获 `EvidenceError` / `GuardDenied`
- 若异常文本为 `DISK_WRITE_FAILED` 或包含 `DISK`：设置 `paused=True`，`status=PAUSED`
- 告警后直接返回 `PAUSED`

`evidence_writer.py` `commit_raw` 第 50–51 行：`inject_fsync_fail` 抛出 `DISK_WRITE_FAILED`

### 与三日规则的关系

- 三日规则：`collector.py` `_bump_no_success` 第 506–512 行，仅在 `_finalize_day` 且状态属于 `DAY_FAILED` / `DAY_ANOMALY` / `DUPLICATE` 时加一
- T22 磁盘失败路径第 304–305 行直接返回 `PAUSED`，不调用 `_finalize_day`，因此**不增加** `consecutive_no_success`
- T12 三日暂停与 T22 磁盘暂停是两条路径

### 恢复条件

`apply_resume_event` 第 113–130 行：

- 要求独立恢复事件字段
- 将 `paused=False`，`consecutive_no_success=0`
- 返回 `backfill=False`
- 不改写已失败日为成功
- 当前恢复函数不区分暂停原因，磁盘暂停与三日暂停共用同一恢复入口

暂停期间：`trigger` 第 152–162 行不发请求；若当日无最终记录则记 `PAUSED`。

## 3. T26 全写入路径检索

采集器运行代码检索结果（不含测试夹具）：

| 文件 | 函数 | 行号 | 操作 | 是否经 Guard |
|---|---|---|---|---|
| isolation_guard.py | `__init__` | 39 | `capture_root.mkdir` | Guard 自身，目标即 capture 根 |
| isolation_guard.py | `_deny_event` | 123–126 | `mkdir` + `open("a")` 写 deny 日志 | Guard 自身，路径固定为 capture 根内 `logs/deny_events.jsonl` |
| isolation_guard.py | `write_new_bytes` | 129–146 | 检查后 `os.open(O_EXCL)` / fsync / 目录 fsync | 是，先 `check_write` |
| isolation_guard.py | `append_bytes` | 148–157 | 检查后 append + fsync | 是 |
| isolation_guard.py | `write_state_bytes` | 159–173 | tmp 新建、`unlink` 残留 tmp、`os.replace` | 是，且仅允许 `state.json` |
| isolation_guard.py | `_fsync_dir` | 175–181 | 只读打开目录并 fsync | Guard 自身 |
| evidence_writer.py | `commit_raw` | 55, 62 | 写 tmp / 最终 raw | 经 `guard.write_new_bytes` |
| evidence_writer.py | `commit_manifest` | 73 | 写 manifest | 经 Guard |
| evidence_writer.py | `commit_parsed_parquet` | 79 | 写 parsed | 经 Guard |
| evidence_writer.py | `append_review` | 143 | 追加 review | 经 Guard |
| state_store.py | `save` | 60 | 写 state.json | 经 Guard |
| alerter.py | `alert` | 58 | 追加 alert 日志 | 经 Guard |
| collector.py | `_log` / `_append_jsonl` | 74, 78 | 日志 / gaps / duplicates | 经 Guard |
| collector.py | `apply_resume_event` | 119–122 | 写恢复事件 | 经 Guard |
| audit_exporter.py | `export` | 115 | 写审计包 | 经 Guard |
| parser.py | `to_parquet_bytes` | 39–42 | 只写内存 BytesIO | 不落盘 |
| fetcher.py | `fetch` | 51–98 | 无文件写入 | 不适用 |
| clock_checker.py | `_default_detect` | 19–24 | `subprocess.run(systemsetup)` 只读探测 | 不写文件 |

未在采集器运行代码中发现：

- `Path.write_bytes` / `Path.write_text`
- `shutil`
- `os.rename`
- `socket` / `urllib` / `requests` / `httpx`
- 写文件子进程

测试夹具另有直接写盘，见 `tests/run_t01_t28.py` 第 66、199–200、327–328、532–545、562 行，以及 `tests/fixtures.py` 第 39 行。这些不属于采集器运行路径。

### Guard 自身路径约束

- capture 根在构造时 `resolve()` 后创建
- deny 日志固定写在该 capture 根下
- `__init__` 创建 capture 根时，若调用方把 capture 根指到保护区，当前构造函数**没有**再跑一遍保护区拒绝
- 这是现有实现事实，提交独立审查

### 防护现状

- `..`：`check_write` 第 84–86 行直接 `PATH_ESCAPE`
- 符号链接：第 41–51、88–92 行解析真实路径
- 目标已存在：`write_new_bytes` 使用 `O_EXCL`，第 134–139 行
- TOCTOU：检查与 `O_EXCL` 打开之间仍有窗口；最终靠 `O_EXCL` 防覆盖，不是完整 TOCTOU 证明
- `write_state_bytes` 第 168–169 行对残留 state tmp 直接 `unlink`，未再走 `check_write`

## 4. Fetcher 网络隔离

完整实现见 `fetcher.py` 第 42–98 行，`network_guard.py` 第 10–13 行，`constants.py` 第 18 行。

- 默认 `adapter is None` 时调用 `assert_network_allowed`
- `ALLOW_REAL_NETWORK = False`，代码检索未发现环境变量读取
- 即使未来把开关改为 True，当前实现仍 `raise RealNetworkForbidden("live fetcher is not implemented...")`
- Fetcher 无 HTTP 客户端导入
- `real_request_count` 仅在越过拒绝分支后才会加一；默认路径在加一前返回
- 测试报告中的 0 来自：默认 Fetcher 实测 `real_request_count=0`，且测试只注入 FixtureAdapter

区分：

- “当前测试没有请求网络”：测试使用 FixtureAdapter
- “代码架构默认禁止真实网络”：无 adapter 时硬拒绝，且 live 请求未实现

`TIMEOUT_SECONDS=40` 已定义为常量，但当前 Fetcher 没有真实超时请求实现。

## 5. EvidenceWriter 调用链

1. temp 创建：`commit_raw` 第 47、55 行，经 Guard `O_EXCL` 新建 `*.tmp.<capture_id>`
2. 写入与 fsync：由 `write_new_bytes` 第 140–145 行完成
3. SHA256 复核：第 56–60 行读 tmp 复核；失败抛 `SHA256_MISMATCH`
4. raw final 提交：第 62–65 行再次 Guard 新建最终 raw 并复核
5. 覆盖拒绝：第 48–49 行最终 raw 已存在则 `OVERWRITE_DENIED`；Guard `O_EXCL` 再次拒绝
6. parsed：`collector.py` 第 337–349 行，仅 success_candidate 时写 parsed
7. manifest：第 401 行 `commit_manifest`；成功 manifest 仅在 parsed 成功后写入
8. 目录 fsync：`write_new_bytes` 第 145 行
9. 中断识别：`detect_incomplete` 第 81–127 行识别 TMP_RAW、RAW_WITHOUT_MANIFEST 等
10. DUPLICATE：`collector.py` 第 317–319、452–455 行；不同 capture_id 各自新建 raw，不覆盖

补充事实：

- `commit_raw` 提交最终 raw 后**没有删除** tmp 文件
- `detect_incomplete` 把任何 `.tmp.` 文件记为 `TMP_RAW`
- T18 恢复记录中同时出现人为半文件和第一次尝试残留 tmp
- 若某日已是 `SUCCESS_CAPTURED` 且仍留有 tmp，`recover` 第 93–97 行会把该日改记 `DAY_FAILED`

## 6. ClockChecker

- 默认时间来源：本机 `systemsetup -getusingnetworktime`，`clock_checker.py` 第 15–39 行
- 判定：含 `on` -> SYNCED；含 `off` -> UNSYNCED；失败/无法解析 -> UNKNOWN
- `check` 第 41–51 行：非法状态强制 UNKNOWN
- B 阻断：第 54–56 行，非 SYNCED 即阻断
- `request_started_at`：`fetcher.py` 第 52–53 行
- `request_finished_at`：第 78 行
- `retrieved_at`：第 82–84 行，完整响应后采集
- UTC：`timeutil.py` `to_utc_iso`
- manifest 写入时钟字段：`collector.py` 第 388–390、399 行
- T01–T28 全部注入 detector，未执行默认本机命令
- 时钟可靠性保持 `NOT_VERIFIED`

## 7. 源文件 SHA256

见同目录 `SOURCE_SHA256.json`。整理前后与开发包源文件一致。
