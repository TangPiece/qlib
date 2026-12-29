# 399101 未来日频 PIT 采集实施协议（草案，未授权执行）

本文件只定义未来若获授权时的采集与审计规则。  
本包未启动采集器，未写入任何成分数据文件，未更新 Registry。

## 1. 数据隔离

两条数据线永久分开管理：

| 数据线 | 当前状态 | 允许用途 |
|---|---|---|
| 历史 254 个成分快照 | `MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT` | 仅按 `asof_date` 做月度历史结构观察 |
| 未来每日成分快照 | 尚未建立 | 建成并审计通过后，才可申请日频 PIT 资格评审 |

禁止把两条线拼成一条看似完整的日频历史序列。  
禁止用未来采集结果回写、覆盖或扩展历史 254 个 asof 快照。  
`2026-12-14` 至 `2026-12-25` 的 10 个交易日缺口永久保留。

## 2. 候选数据源与当前结论

### 2.1 官方首选候选：国证 `sample-detail/detail`

- 请求需带 `page=1&rows=1000` 才能一次取全；默认只返回 20 条
- 2026-12-27 探测：`dateStr=2026-12-25`，`total=956`，与购买仓 `2026-12-11` 名单及当前截面名单完全一致
- 带历史 `date` 参数仍返回同一份 `2026-12-25` 截面，不能取历史日
- 字段：`dateStr, indexcode, indexname, seccode, secname, trade, weight`
- `indexcode` / `indexname` 当前为 null
- `weight` 仅前 10 只有数值，其余 946 只为 `--`
- 无 `publish_time` / `available_time`
- HTTP `Date`、`Cache-Control: max-age=60` 只能证明本次请求时刻与短缓存，不能当作官方公布时间

该接口目前只能证明：**可以取到带 `dateStr` 的当前完整名单**。  
不能证明历史任一日名单，也不能单独证明 PIT。

### 2.2 官方下载文件：国证 `download-history`

- 无日期参数：`2026-11-30` / 957 只，与购买仓同日快照完全一致
- 带 `date` 或 `startDate/endDate`：文件哈希相同，仍为 `2026-11-30` / 957 只，忽略请求日
- 字段：`日期, 样本代码, 样本简称, 所属行业, 总市值(亿元), 权重（%）`
- 无公布时间字段
- 当前该文件比 `detail` 接口滞后：多出的一只是 `002717 *ST岭南`；该股在购买仓最后一次出现于 `2026-11-30`，`2026-12-11` 已不在名单中

该文件不能作为未来日频主源。若未来并行保存，只能作为滞后对照，且必须记录其自身 `日期` 字段，不得把下载日写成 asof。

### 2.3 官方调样文件：国证 `download-adjustment`

- 2026-12-27 返回文本：`399101的样本历史调样文件不存在！`
- 既有资格包曾得到 1 行调样记录；当前不可稳定获得
- 不能作为每日变更日志

### 2.4 非官方对照

- 当前截面接口：956 只，与国证 `detail` 2026-12-25 名单一致；无历史日期参数；响应 `timestamp` 是接口拉取时刻，不是指数公司公布时间
- 新浪最新成分：分页 24 页，有 `纳入日期`，但不是官方源，且首页不能代表全量
- 新浪历史成分：当前页仅 1 条记录，不能重建历史

非官方源只允许做交叉核对，不得作为 PIT 权威源。

## 3. 发布时间与 available_time

当前可验证事实：

- 购买仓、国证 detail、国证 download-history 均无官方 `publish_time` / `available_time`
- 不得把 `dateStr`、文件内 `日期`、新浪 `纳入日期`、HTTP `Date`、接口 `timestamp`、本地 `retrieved_at` 改写成 `publish_time`
- `retrieved_at` 只证明本地实际取到数据的时间
- 在可靠官方发布时间证据出现前，未来即使连续落盘，也只能登记为 `DAILY_SNAPSHOT_CAPTURED_NOT_VERIFIED_PIT`，不得写 PIT PASS

若日后出现可核验的官方公告、带时间戳的官方文件或可重复验证的发布时间字段，须另开审计包，不得在采集过程中静默升级资格。

## 4. 未来落盘格式（仅协议，本包未创建数据目录）

若后续单独授权采集，建议每个交易日只追加、不覆盖：

```text
index_members_daily_pit_capture/399101/
  raw/YYYY-MM-DD/<source>_<retrieved_at>.<ext>
  parsed/YYYY-MM-DD.parquet
  manifest/YYYY-MM-DD.json
  gaps.jsonl
  capture_log.jsonl
```

`manifest` 至少包含：

- `asof_date`：采用源响应自身日期字段；若源日期不等于目标交易日，则该日记缺口，不得改写源日期
- `publish_time`：仅当有可靠官方证据时填写，否则 `null`
- `available_time`：仅当有可靠可获得时间证据时填写，否则 `null`
- `retrieved_at`：本地实际采集时间，ISO-8601
- `index_code`：`399101.SZ`
- `source`：官方接口标识
- `request_url` / `request_params`
- `http_status`
- `raw_payload_hash`：原始响应 SHA256
- `n_codes`
- `code_list_hash`
- `prev_asof_date` / `added` / `removed`：仅相对上一成功交易日快照计算，不回写历史
- `crosscheck`：与非权威源的差异，只记录不改名单
- `status`：`CAPTURED` / `GAP` / `DELAYED` / `DUPLICATE` / `ANOMALY`

解析表字段至少：`asof_date, index_code, code, retrieved_at, source, raw_payload_hash`。  
`code` 必须保留 6 位，下载文件中的整数代码要补零。

原始响应与解析结果分开保存。同一交易日重复抓取不得覆盖已落盘 raw 文件；新响应另存并标记 `DUPLICATE` 或版本号。

## 5. 每日采集规则

1. 以交易日历为准，每个交易日独立采集，不允许只采月末。
2. 建议在当日收盘后、确认源 `dateStr` 已切到该交易日后再落盘；若源日期仍停留在上一交易日，记 `DELAYED`，可在同日稍后重试，重试仍不匹配则该日记缺口。
3. 非交易日不采集，也不把周末取到的上一交易日名单写成周末或下一交易日。
4. 采集失败、超时、解析失败、成分只数异常、代码无法规范化：当日 `GAP`，禁止用前一日、上月 asof 或当前名单填补。
5. 禁止用当前 956 只回填任何历史日期，包括 `2026-12-14` 至授权启动日前一日。
6. 正式启动日前的日期一律不补采、不伪造成功记录。
7. 成分变更只根据相邻两个成功快照计算，写入当日 manifest；不得据此改历史。

## 6. 异常阈值（协议建议，未运行）

- `n_codes` 相对上一成功日变动超过预注册阈值，或出现非 `002/003` 代码：`ANOMALY`，保留原始响应，不自动修正
- 与非官方对照源不一致：记录差异，不以对照源覆盖官方名单
- 国证 `detail` 与 `download-history` 日期不一致：以各自源日期分别登记，不互相改写
- 同一 `asof_date` 出现两份不同 `code_list_hash`：保留两份 raw，当日不得静默选一份覆盖

## 7. Registry 将来分登记方案（本包不改 Registry）

历史数据集保持现登记，不改 `pit_status`：

- `index_members`：继续 `MONTHLY_ASOF_NO_PUBLISH_TIME`
- `index_399101_daily_pit`：继续 `FAIL`

未来若授权采集，应新增独立数据集，例如：

- `dataset_id`: `index_399101_daily_snapshot_capture`
- `data_layer`: `increment` 或独立 capture 层
- `authority_level`: 采集观察期 `CANDIDATE`
- `pit_status`: `DAILY_SNAPSHOT_CAPTURED_NOT_VERIFIED_PIT`
- `update_method`: `daily_forward_capture_only`
- limitations：无官方 publish_time 前不得 PIT PASS；不得与 `index_members` 合并；缺口不填

只有独立 PIT 资格评审通过后，才允许把该新数据集的 `pit_status` 另案升级。历史 254 快照不随之升级。

## 8. 运行环境与资源（设计，未部署）

- 环境：本机定时任务即可；单日原始 JSON 约 131 KB，xlsx 约 40–44 KB
- 依赖：网络可达官方接口、可写 capture 目录、交易日历、SHA256
- 调度：每个交易日收盘后主跑一次；若 `dateStr` 未切换，允许有限次重试
- 告警：主跑失败、重试耗尽、源日期不匹配、只数异常、哈希无法写入时告警；告警不等于允许补数
- 资源消耗低，主要风险是源滞后、接口改版和漏跑，不是算力
- 连续运行观察期的长度由后续独立评审确定；本包不启动观察期

## 9. PIT 资格申请前置条件

必须同时满足后，才能另案申请 PIT 评审：

1. 采集器已按本协议连续运行并留下缺口审计
2. 官方来源验证通过，且主源不是滞后下载文件或非官方对照
3. `publish_time` 与 `available_time` 有可靠证据，或评审明确接受何种替代证据
4. 历史月频快照与未来日频采集仍隔离
5. 未发生当前名单回填或前值填充

任一条件不满足，日频 PIT 维持 FAIL。
