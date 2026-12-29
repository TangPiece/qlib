# FIX-03 只读代码证据

本文件只陈述当前 state_store.py 与 Collector resume/trigger。本包未改源码、未改测试、未重跑测试。

## Schema

必要字段：status, paused, pause_reason, current_trade_date, attempt_no, consecutive_no_success, day_final, day_success_snapshot, day_unresolved_tx, fired_slots, same_day_hashes, resume_events, attempts。

类型与范围：

- paused 必须是严格 bool；null / 字符串 / 整数拒绝
- status 必须是已知字符串枚举
- current_trade_date 为 null 或 str；不校验 YYYY-MM-DD
- attempt_no / consecutive_no_success 必须是非 bool 整数且 >=0；无上限
- 五个日映射必须是 dict；不校验内部日期或状态值
- resume_events / attempts 必须是 list
- pause_reason 为 null 或 str
- last_success_n_codes / last_success_trade_date / window 不在必要字段中，缺失时由 DEFAULT_STATE 补齐

没有检查 paused=true 与 status 是否一致。例如 paused=true 且 status=WAIT_SESSION 可通过 load。trigger 仍因 paused 不发请求。

缺 pause_reason 现属必要字段缺失，进入 STATE_CORRUPT，不再只保持 PAUSED。

## 加载与保存

- 文件不存在：使用内存 DEFAULT_STATE，不视为损坏
- 空文件：STATE_CORRUPT:EMPTY_FILE
- JSON 损坏：STATE_CORRUPT
- 校验失败：只改内存，不覆盖原文件
- `save` 在 load_error 时拒绝写入

Collector.__init__ 在 load_error 时直接返回，不把损坏状态改写成 WAIT_SESSION。

## resume 与 trigger

- `apply_resume_event` 先 `state.load()`；load_error 则 resumed=false, backfill=false
- `trigger` 先 `state.load()`；load_error 则 requested=false
- 合法 DISK 恢复仍要求 pause_reason 属于已知集合，且 capture 根可写；成功后 backfill=false

合法恢复事件不能绕过损坏状态：load_error 在识别 pause_reason 之前返回。

## 历史测试对应

| 编号 | 历史结果要点 | 覆盖边界 |
|---|---|---|
| V3-03-01 | MISSING_FIELDS paused；resume 未恢复；requested=false | 重构 Collector 模拟加载 |
| V3-03-02 | MISSING_FIELDS status | 同上 |
| V3-03-03 | MISSING_FIELDS attempt_no | 同上 |
| V3-03-04/05/06 | PAUSED_TYPE | null / 字符串 / 整数 |
| V3-03-07/08 | ATTEMPT_NO_INVALID | 类型错误 / 负数 |
| V3-03-09 | CONSECUTIVE_NO_SUCCESS_INVALID | 1.5 |
| V3-03-10 | EMPTY_FILE | 空文件 |
| V3-03-11 | JSON 损坏 | |
| V3-03-12 | STATUS_INVALID | 未知枚举 |
| V3-03-13 | 原始字节保持 | 损坏文件未被覆盖 |
| V3-03-14 | resumed true, backfill false | 合法 DISK 恢复 |

V3-03-01 至 V3-03-12 的通过条件：load_error 非空、resume.resumed is False、trigger.requested is False。历史 actual 未记录 raw 数量、manifest 数量或 fetches。未测：缺 current_trade_date、缺 day_final、day_final 非 dict、attempt_no 超过每日上限、paused 与 status 不一致、current_trade_date 格式错误。

重构 Collector 是同进程重新加载，不是操作系统级进程恢复。PROCESS_LEVEL_RECOVERY 仍 NOT_VERIFIED。
