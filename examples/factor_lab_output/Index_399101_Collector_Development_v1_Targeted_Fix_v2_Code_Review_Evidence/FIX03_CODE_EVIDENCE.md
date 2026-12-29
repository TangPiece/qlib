# FIX-03 只读代码证据

本文件只陈述当前实现。本包未改代码、未重跑测试。

## 恢复入口调用链

1. StateStore.load
   - 文件不存在：保持内存 DEFAULT_STATE，不报损坏
   - 读失败 / JSON 失败 / 根不是 object：load_error=STATE_CORRUPT:...，内存 paused=True，pause_reason=STATE_CORRUPT
   - `pause_reason_present = "pause_reason" in loaded`
   - 缺 pause_reason 键时，merged.pause_reason=None，migrated_from_legacy=True，不把缺失当成可恢复 null 以外的默许
2. Collector.__init__
   - load 后若 migrated_from_legacy，写 audit 原始副本，pause_reason_inferred=False，fail_closed=True
   - load_error 则直接 return，不改写损坏文件，不进入 WAIT_SESSION
3. recover：load_error → STATE_CORRUPT，resumed=False
4. apply_resume_event：
   - load_error → STATE_CORRUPT，不恢复
   - paused 为真时，必须 pause_reason_present 且 reason 属于 {DISK_WRITE_FAILED, CONSECUTIVE_FAIL_3}，否则保持 PAUSED，fail_closed=True
   - DISK_WRITE_FAILED 再 probe_writable，失败保持 PAUSED
5. trigger：load_error → requested=False；paused → 不发请求

Scheduler.should_request 也拒绝 paused。trigger 在调用 scheduler 前已拦截 paused。

## 状态兼容矩阵

| 情形 | load | init | recover | resume | trigger | 历史测试 |
|---|---|---|---|---|---|---|
| pause_reason 缺失，paused=true | pause_reason_present=False | 写 legacy audit | 不自动解除暂停 | PAUSED, fail_closed | requested=False | V2-03-01 |
| pause_reason=null，paused=true | present=True，值 None | 不迁移 | 保持 | PAUSED | 未单测 trigger | V2-03-02 |
| pause_reason="" | present=True | 保持 | 保持 | PAUSED | 未单测 trigger | V2-03-03 |
| 未知字符串 | present=True | 保持 | 保持 | PAUSED | 未单测 trigger | V2-03-04 |
| paused 字段缺失 | DEFAULT 合并后 paused=False | 可能进入 WAIT_SESSION | 不因缺 paused 阻断 | 因 paused 不为真，不走 fail-closed 分支 | 可能发请求 | 未测 |
| status 字段缺失 | DEFAULT status 被 loaded 覆盖规则：update 后缺键则保留 DEFAULT | 视 paused | 视其余字段 | 视 paused | 视 paused | 未穷尽 |
| 状态文件为空 | json.loads 失败 | load_error return | STATE_CORRUPT | STATE_CORRUPT | requested=False | 未单列；损坏类见 V2-03-06 |
| JSON 损坏 | load_error | 不改写文件 | STATE_CORRUPT | STATE_CORRUPT | requested=False | V2-03-06 |
| 字段类型错误 | 多数不校验类型；pause_reason 非已知值且 paused 则 resume 失败关闭 | 未专门处理 | 未专门处理 | 若 paused 且原因不在已知集合则 PAUSED | 若 paused 则不请求 | 未穷尽 |
| 旧版本无 pause_reason | 同缺失 | 写原始副本 | 不推断原因 | PAUSED | 不请求 | V2-03-01 |
| DISK_WRITE_FAILED 仍不可写 | 正常 | 正常 | 正常 | PAUSED | 不请求 | V2-03-07 |
| DISK_WRITE_FAILED 已可写 | 正常 | 正常 | 正常 | WAIT_SESSION, backfill=false | 可继续 | V2-03-08 |
| CONSECUTIVE_FAIL_3 | 正常 | 正常 | 正常 | 可按既有规则恢复, backfill=false | 暂停期间不请求 | V2-03-09 / V2-03-10 |
| V2-03-05 | 已知 DISK_WRITE_FAILED，缺少数组字段由 load 补齐 | 只断言 paused 与 reason 仍在 | 未调用 resume | 未调用 | 未调用 | 未覆盖缺 paused / 缺 status / 类型错误 / 空文件 |

## V2-03-05 未穷尽组合

测试注释写明：缺少数组字段由 load 补齐，但 paused 原因已知；缺少 paused 字段不算本项。  
因此 V2-03-05 只证明：在 paused=true 且 pause_reason=DISK_WRITE_FAILED、其他数组字段缺失时，load 后 paused/reason 仍在。  
未证明：paused 缺失、status 缺失、字段类型错误、空文件、所有缺字段组合都 fail-closed。

## 结论边界

paused=true 且 pause_reason 缺失、null、空字符串或未知值时，resume 保持 PAUSED。  
状态 JSON 损坏时，init/recover/resume/trigger 均阻断。  
paused 字段缺失会被 DEFAULT 补成 False，这是当前代码的兼容缺口，V2 测试未覆盖。
