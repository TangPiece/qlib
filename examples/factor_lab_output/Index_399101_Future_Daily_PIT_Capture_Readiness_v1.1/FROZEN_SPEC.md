# Index_399101_Future_Daily_PIT_Capture_Readiness_v1.1 冻结规格

授权来源：ChatGPT「【执行授权】Index_399101_Future_Daily_PIT_Capture_Readiness_v1.1」。  
任务性质：只读研究结论基础上的协议修订与冻结草案。不实施采集。

## 目标

基于 v1 已完成的可行性调查及独立评审意见，编制 v1.1 协议，补齐时间字段、日期一致性、原始证据和 PIT 资格分级。

## 必须保留的历史数据口径

历史 254 个快照：`MONTHLY_ASOF_SNAPSHOT_NOT_VERIFIED_PIT`

不得：

- 将历史 asof 扩展到其他交易日
- 补造 `publish_time` / `available_time`
- 使用当前名单回填历史
- 回补 `2026-12-14` 至 `2026-12-25` 的十个交易日缺口
- 修改既有研究包的月度 last-asof 使用方式

`index_399101_daily_pit` 继续 `FAIL`。

## 必须新增并冻结的规则

1. 时间字段区分 `asof_date`、`retrieved_at`、`available_time`
2. 接口返回 `dateStr` 必须与目标交易日一致，否则拒绝登记为该日快照
3. 保存原始响应、请求参数、采集时间、HTTP 状态、SHA256；重复采集不覆盖
4. PIT 资格分为 `CAPTURE_OPERATIONAL`、`AVAILABILITY_AUDITED`、`PIT_QUALIFIED`，不得自动升级
5. 独立评审后补充：A/B/C 可审计准入条件；`retrieved_at` 统一时区、机器时钟同步、完整响应取得时间；实际使用时间不得早于 `available_time`；连续运行天数不能单独构成 PIT 资格证据

## 本包允许

- 编制 v1.1 协议文档
- 编制 v1 到 v1.1 的字段级差异
- 对照 v1 研究结论进行只读一致性检查
- 输出协议 SHA256 和冻结状态

## 严格禁止

- 启动采集器
- 实际抓取或下载新数据
- 修改数据文件
- 修改 Registry
- 修改研究脚本或 Qlib bin
- 修改 Forward
- 重跑历史研究、训练或回测
- 启动 Phase 4
- 自动申请或执行采集授权

Paper=NO  
Live=NO  
Forward=UNTOUCHED  
Registry=UNCHANGED  
Collector=NOT_STARTED  
Phase4=NOT_AUTHORIZED

完成后停止，提交独立评审报告。
