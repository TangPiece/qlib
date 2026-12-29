# R06 测试实现与断言核验

本包只读。未重跑测试。以下只报告现有测试代码中的实际断言。

## 路径

- 测试代码：`/Users/900game/Desktop/ai/qlib/examples/index_399101_collector_v1/tests/run_targeted_fix_v4.py`
- Fixture 模块：`/Users/900game/Desktop/ai/qlib/examples/index_399101_collector_v1/tests/fixtures.py`
- 测试内响应：`ok_response()`，不是单独 JSON fixture 文件
- 日历 Fixture：`write_calendar()` 写临时 calendar.txt
- V4 测试会读取固定 Qlib 日历的最后 10 个交易日：load_days() 43-44 行

## 26 项映射

全部位于 `run_all()`。

| ID | 实现位置 | 关键断言 |
|---|---|---|
| V4-01-01 | 140-165 | denied 且 Registry 哈希不变；不断言 reason==SYMLINK_ESCAPE；不检查 audit 目录新增文件 |
| V4-01-02 | 167-210 | 六类操作均为 ROOT_PATH_FD_MISMATCH；替换目录仅 marker.txt；protected_n=0；原 keep.txt 仍在 |
| V4-01-03 | 212-227 | exists_nofollow 为 False 且未创建缺失目录 |
| V4-01-04 | 229-233 | 写入后读回成功 |
| V4-01-05 | 235-243 | Registry 哈希不变 |
| V4-02-01 至 08 | 246-349，corrupt_and_block | recover=TX_CORRUPT；trigger=TX_CORRUPT；requested=false；fetches=0；raws=[]；manifests=[]；原日志不变 |
| V4-02-09 | 351-382 | recover 不是 SUCCESS_CAPTURED；requested=false；fetches=0；raws=[]；manifests=[] |
| V4-02-10 | 384-415 | 日期为空仍发现其他日损坏日志；TX_CORRUPT；requested=false；fetches=0；raws=[]；manifests=[]；原日志不变 |
| V4-02-11 | 417-430 | seq=1 且 checksum 保持 |
| V4-03-01 至 09 | 433-486，state_case | load_error 非空；resumed=false；requested=false；fetches=0；raws=[]；manifests=[]；原状态文件不变 |
| V4-03-10 | 488-504 | resumed=true 且 backfill=false |

## 专项核对

### FIX-01 是否验证保护区内无文件产生
- V4-01-02：是，检查 extra_protected 为空，替换目录无新业务文件。
- V4-01-01：否，只检查 Registry 哈希。
- V4-01-05：否，只检查 Registry 哈希。

### FIX-02 是否验证 fetches=0、raws=[]、manifests=[]
- V4-02-01 至 08、10：是。
- V4-02-09：是。

### FIX-03 是否验证非法状态下 resume/trigger 均被阻断
- V4-03-01 至 09：是，针对这些用例写入的非法状态。
- 未覆盖 paused=false + STATE_CORRUPT / TX_CORRUPT。

本项：PASS_WITH_LIMITATIONS。测试实现与 JSON 断言可核对，但覆盖缺口与原始 stdout 缺失仍在。
