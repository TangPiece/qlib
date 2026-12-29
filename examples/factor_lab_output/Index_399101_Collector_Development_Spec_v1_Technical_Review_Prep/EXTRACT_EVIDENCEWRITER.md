# EvidenceWriter 规格原文提取

## 1. 原始响应只追加、不覆盖

来源：`DEVELOPMENT_SPEC.md` 第 2 节模块表，第 43 行

```text
| EvidenceWriter | 只追加写入 raw/manifest/log | 覆盖已有文件 |
```

来源：`DEVELOPMENT_SPEC.md` 第 3 节，第 56–63 行

```text
处理顺序：

1. 记录 `request_started_at` UTC
2. 发起请求
3. 完整响应到达后记录 `retrieved_at` UTC，不得用请求开始时间替代
4. 计算原始字节 SHA256
5. 先落盘 raw，再解析
6. 校验 HTTP、JSON、`dateStr`、`seccode`、`n_codes`
7. 写 manifest；成功才写 parsed
```

来源：`DEVELOPMENT_SPEC.md` 第 6 节，第 94–100 行

```text
写入规则：

- 原始文件名包含 `capture_id`、UTC 时间和 SHA256
- 打开模式只允许新建，不允许覆盖
- 若目标文件已存在：本次尝试失败并告警，不得改写旧文件
- 解析表、manifest、日志同样只追加或新建

人工复核只能新增 `review_append.jsonl`，不得改 raw 和原始 status。
```

来源：`MODULE_INTERFACES.md` EvidenceWriter

```text
- 输入：capture_id、raw_bytes、manifest 字段
- 行为：目标路径已存在则失败；成功则新建文件并返回 sha256
- 禁止 overwrite=true
```

来源：`DATA_SAFETY.md`

```text
## 不可覆盖

- 禁止 `latest.json` 这类固定可覆盖文件名
- 禁止用新响应替换旧 raw
- 禁止人工复核改原始 status
- 重复采集只新增 `capture_id`

## 失败安全

磁盘不可写、哈希复核失败、路径越界：当日失败并告警，不回退到旧名单。
```

## 2. 文件命名与重复采集冲突

开发规格命名规则：

```text
- 原始文件名包含 `capture_id`、UTC 时间和 SHA256
```

开发规格未展开 `capture_id` 的组成公式。冻结执行规格命名规范为：

```text
raw/YYYY-MM-DD/
  detail_<capture_id>_<request_started_at_utc>_<sha256>.json

- capture_id = 399101_<target_trade_date>_<attempt_no>_<request_started_at_utc>
- attempt_no 从 1 开始，主跑为 1，重试为 2、3
- 时间戳文件名使用 UTC，去掉冒号
- 原始文件名必须包含 SHA256 前 16 位以上
- 禁止使用会覆盖旧文件的固定文件名，例如 latest.json
```

重复采集：

- 开发规格：目标文件已存在则失败并告警；重复采集只新增 `capture_id`
- 执行规格：同日多份不同名单全部保留，记 `DUPLICATE`，不得静默挑选覆盖
- 开发规格未单独定义 `DUPLICATE` 状态，状态清单中也没有 `DUPLICATE`

来源：`TEST_PLAN.md` T08、T15

```text
| T08 | 故障注入 | 目标 raw 文件已存在 | 拒绝覆盖并告警 |
| T15 | 单元 | 人工复核 | 只追加 review 记录，raw 哈希不变 |
```

## 3. SHA256 与证据清单关联

开发规格已写：

- 计算原始字节 SHA256
- 原始文件名包含 SHA256
- EvidenceWriter 成功则新建文件并返回 sha256
- 写入后立即计算并保存 SHA256
- 复核失败则该次不得记成功

来源：`DATA_SAFETY.md`

```text
写前检查：

1. 路径必须位于 capture 根下
2. 目标文件不得已存在
3. 写入后立即计算并保存 SHA256
4. 复核失败则该次不得记成功
```

来源：`TEST_PLAN.md` T09

```text
| T09 | 故障注入 | SHA256 复核失败 | 不记成功 |
```

开发规格未写明：

- manifest 中 SHA256 字段名
- 文件名内 SHA256 截断长度
- 复核失败后已新建 raw 是否保留
- SHA256 与 capture_id 的一一对应检查

执行规格第 6 节要求每次尝试保存原始响应 SHA256，且必须能用保存的原始字节复核。

## 4. 原子写入、进程中断、磁盘写入失败

开发规格已写：

- 只允许新建，不允许覆盖
- 先落盘 raw，再解析
- 磁盘不可写：当日失败并告警，不回退到旧名单
- 目标文件已存在：失败并告警

开发规格未写明：

- 是否使用临时文件再原子改名
- 写入中途崩溃后半文件如何识别
- fsync 要求
- 磁盘写满后是否进入暂停
- manifest 与 raw 的提交顺序若中断如何对账

执行规格暂停条件包含「磁盘不可写」。开发规格第 8 节只把连续 3 日无成功写成暂停，未把磁盘不可写单独列为暂停入口。

## 5. 历史原始响应防覆盖

开发规格已写：

- 若目标文件已存在：不得改写旧文件
- 禁止用新响应替换旧 raw
- 人工复核不得改 raw
- 成功快照相关：Parser 仅对成功响应写 parsed；开发规格未复述「成功快照一经登记不得被后续重跑改写」，该句在执行规格第 8 节

来源：`TEST_PLAN.md` T08、T15。无「历史 raw 被二次打开写入」之外的覆盖路径测试。

## 6. 对应测试

| 审查点 | 开发规格测试 | 执行状态 |
|---|---|---|
| 目标 raw 已存在拒绝覆盖 | T08 | 未执行 |
| SHA256 复核失败不记成功 | T09 | 未执行 |
| 人工复核不改 raw | T15 | 未执行 |
| 空响应留失败证据 | T07 | 未执行 |
| ANOMALY 原件保留 | T05 | 未执行 |
| 原子写入 / 临时文件 | 无 | 未覆盖 |
| 进程中断半文件 | 无 | 未覆盖 |
| 磁盘写入失败 | 无独立用例；DATA_SAFETY 有失败安全句 | 未覆盖 |
| 同日不同名单 DUPLICATE | 无；开发规格状态清单无 DUPLICATE | 未覆盖 |
