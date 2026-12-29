# Index_399101_Future_Daily_PIT_Capture_Readiness_v1

状态：READINESS_PROTOCOL_DRAFTED_PENDING_REVIEW  
overall：PASS_WITH_LIMITATIONS  
Paper=NO，Live=NO，Forward 未改  
采集器：未启动  
Registry：未改  
Phase 4：NOT_AUTHORIZED  
`index_399101_daily_pit`：FAIL

## 本轮做了什么

按授权只读调查 399101 官方/对照成分源的每日可获取性、发布时间证据、原始响应保存与隔离协议。证据只写入本包目录。未写成分数据，未改 Registry，未开增量，未改研究脚本 / Qlib bin / 既有研究包，未重跑历史研究。

## 冻结口径

- 历史 254 个快照：`MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT`
- 不得标 pit_status PASS
- 不得把 asof 快照扩展到其他交易日
- 不得补造 `publish_time` / `available_time`
- 用户提出“历史按月频使用、新数据保证日频 PIT”不改变上述冻结状态

## Gate

| Gate | 结论 | 含义 |
|---|---|---|
| R-G01 | PASS | 历史口径保持 `MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT`，未升格 PIT |
| R-G02 | PASS | 未补造 publish_time / available_time |
| R-G03 | PASS | 官方源与对照源已只读探测，历史日频仍不可得 |
| R-G04 | PASS | 已起草每日采集、缺口、禁止回填、隔离与 Registry 分登记协议 |
| R-G05 | PASS | 未启动采集器，未写数据文件，未改 Registry |
| R-G06 | PASS | Forward 90 文件未改；Paper=NO；Live=NO；Phase 4 未启动 |
| R-G07 | PASS | 当前完整名单可取，但已明确不得用于历史回填，也不得据此判定日频 PIT PASS |

硬约束全部满足。限制项见下，故 overall 为 `PASS_WITH_LIMITATIONS`，不是日频 PIT PASS。

## 关键数字

### 本地历史

- 399101 asof：254 个，`2005-12-30` 至 `2026-12-11`
- 最新 asof：`2026-12-11` / 956 只
- `2026-11-30` asof：957 只
- 字段仅有 `asof_date, index_code, code`
- 缺口交易日：`2026-12-14, 2026-12-15, 2026-12-16, 2026-12-17, 2026-12-18, 2026-12-21, 2026-12-22, 2026-12-23, 2026-12-24, 2026-12-25`，共 10 日
- 指数日线末日 `2026-12-25` 是点位行情，不是成分 PIT
- Qlib 日历末日：`2026-12-25`

### 国证 detail 当前全量

- 默认页：20 条，`dateStr=2026-12-25`
- `page=1&rows=1000`：956 条，`dateStr=2026-12-25`，SHA256=`65d7d48cdd7f811baae86e63e75c36c60e29b678cda03d2795e8b248a37d83d8`
- 与购买仓 `2026-12-11` 名单一致
- 与当前截面 956 只一致
- 带历史 date=`2026-12-25/12-11/12-12/11-30/2021-10-15/2015-06-15` 均返回同一份当前截面
- 无 publish/available 字段
- weight：10 只有数值，946 只为 `--`

### 国证 download-history

- 无日期参数：43677 bytes，SHA256=`5944971beab72945ad4de810030c9e60b1cc049a9ec5e7c352a0e047abe82d25`，`2026-11-30` / 957，002=918，003=39
- 与购买仓 `2026-11-30` 名单一致
- 带 date=`2026-12-11` 或 `2021-10-15` 或 start/end：40049 bytes，SHA256=`3bcdb47c1b05c2762ed427ef49cc831b3a4ccd86270a8793cdd42fe213cf4a07`，仍为 `2026-11-30` / 957
- 两份 xlsx 代码集合相同，但都比 detail 当前名单多 `002717`
- `002717 *ST岭南` 在购买仓最后出现于 `2026-11-30`，`2026-12-11` 已不在

### 其他源

- 国证调样下载：45 bytes，文本“399101的样本历史调样文件不存在！”
- 新浪最新成分：24 页，首页 40 只；有纳入日期，非官方全量证据
- 新浪历史成分：当前页 1 条
- 当前截面接口：956 只；响应 timestamp=`2026-12-27T11:57:10.778Z`，这是拉取时刻

### 完整性

- Registry 15 个文件 SHA256 与 Phase 3B after-state 完全一致
- `index_members.parquet` SHA256=`d0aadb278977b0139c60da8bb746b8fd692b7c576dd05d6b25413295d5f569b6`
- Forward 文件数：90

## 可行性结论

1. 未来若单独授权，国证 `detail` 全量接口可作为“每个交易日抓当前名单”的候选主源；必须核验 `dateStr` 等于目标交易日。
2. 该能力只支持从正式启动日起向前采集，不能回补历史，也不能回补 10 个缺口交易日。
3. 国证历史下载目前忽略请求日，且文件日期滞后，不能当历史 PIT，也不能当当前日频主源。
4. 当前所有已探测源都没有可靠官方 `publish_time` / `available_time`。因此即使未来连续落盘，在独立资格评审前也不得判定日频 PIT PASS。
5. 历史 254 快照继续只按 asof 观察使用，状态不变。

## 限制

- 本包是协议与可行性草案，不是采集执行，也不是 PIT 资格通过
- 未做连续多日运行观察
- 未验证官方接口长期稳定性与改版风险
- 国证 `download-history` 无日期与带日期两次响应字节数不同，但解析后日期、只数、代码集合相同；差异原因未进一步拆 xlsx 内部结构
- 新浪未抓完全部 24 页，因其不是权威源

## 产物

- `FROZEN_SPEC.md`
- `CAPTURE_PROTOCOL.md`
- `source_probe.json`
- `source_probe_v2.json`
- `cni_detail_pagination_probe.json`
- `cni_detail_dated_full_probe.json`
- `integrity.json`
- `gate.json`
- `evidence/`
- `CHATGPT_RELAY.md`
