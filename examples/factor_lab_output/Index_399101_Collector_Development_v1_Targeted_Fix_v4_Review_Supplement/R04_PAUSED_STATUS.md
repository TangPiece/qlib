# R04 paused / status 组合

本包只读。未构造新状态文件做运行验证。下列结论来自当前源码。

## 代码位置

- state_store.py 19：`PAUSED_COMPATIBLE_STATUS = {PAUSED, STATE_CORRUPT, TX_CORRUPT}`
- state_store.py 43-58：`KNOWN_STATUS` 包含 `STATE_CORRUPT` 与 `TX_CORRUPT`
- state_store.py 165-170：
  - `paused=true` 且 status 不在兼容集合 → `PAUSED_STATUS_INCONSISTENT`
  - `paused=false` 且 status=`PAUSED` → `PAUSED_STATUS_INCONSISTENT`
  - 没有拒绝 `paused=false` + `STATE_CORRUPT`
  - 没有拒绝 `paused=false` + `TX_CORRUPT`
- collector.py 247-249：resume 只在 `load_error` 时阻断
- collector.py 301-303：trigger 只在 `load_error` 时阻断
- collector.py 327：trigger 只在 `paused=true` 时跳过请求
- collector.py 115-121：recover 只在 `load_error` 时返回 STATE_CORRUPT

## 状态组合表

| paused | status | 加载结果 | resume | trigger |
|---|---|---|---|---|
| true | PAUSED | 允许 | 仅当 pause_reason 可识别 | 不请求 |
| true | STATE_CORRUPT | 允许 | load_error 路径之外，此组合本身可通过 schema | paused=true 时不请求 |
| true | TX_CORRUPT | 允许 | 同上 | paused=true 时不请求 |
| true | WAIT_SESSION | STATE_CORRUPT / PAUSED_STATUS_INCONSISTENT | 不恢复 | 不请求 |
| false | PAUSED | STATE_CORRUPT / PAUSED_STATUS_INCONSISTENT | 不恢复 | 不请求 |
| false | WAIT_SESSION | 允许 | 合法恢复路径可用 | 可继续到请求判定 |
| false | STATE_CORRUPT | 允许，不是 load_error | 源码未单独阻断 | 源码未因该 status 阻断；若 paused=false 且其他条件满足，可能继续请求 |
| false | TX_CORRUPT | 允许，不是 load_error | 源码未单独阻断 | 同上 |

## V4 测试覆盖

- V4-03-05：paused=true 且 status=WAIT_SESSION → 拒绝
- V4-03-06：paused=false 且 status=PAUSED → 拒绝
- 未测 paused=false + STATE_CORRUPT
- 未测 paused=false + TX_CORRUPT

## 结论

`paused=false` 时允许 `STATE_CORRUPT` 或 `TX_CORRUPT` 通过 schema。  
这两组合前不能假定 recover/resume/trigger 一定阻断。  
本包未运行新用例，故“是否实际发请求”记为 NOT_VERIFIED；schema 缺口本身已由源码确认。

FIX-03 因此不能维持无条件 PASS_WITH_LIMITATIONS。本项：REVISE。
