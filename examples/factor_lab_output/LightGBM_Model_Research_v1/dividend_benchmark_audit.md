# Dividend / Total-Return Benchmark Audit

- dividend_benchmark_gate: **BLOCKED**
- qualified_local_total_return_index: `False`
- blocking: `True`

## 搜索结论

- 冻结基准：`SH000300`（价格指数）
- 覆盖：2005-01-04 ~ 2026-12-04，n_open_finite=5324，freq=day
- 孪生价格指数 SZ399300：存在=`True`
- 全收益候选代码（H00300 / SH000300TR / CSI300TR 等）：**本地 features 均不存在**
- instruments 关键词命中数：0
- 文档关键词命中数：0

## 价格指数 vs 全收益差异诊断

- 状态：**不可验证**
- 原因：本地 cn_data 未找到 CSI300 全收益指数序列，无法计算价格指数与全收益收益差

## 与个股复权 Open 对应关系

个股 $open 为复权（含分红复权）；指数为价格指数 → 同公式同日期可算，但口径非全收益对全收益

## 禁止事项

- **禁止自行替换基准**
- 无合格方案 → 列候选等裁决；本项未解决则 `p0_verdict` 不得 PASS、不得进 P1

## 候选方案（待裁决）

### 候选 A_import_official_tr

- 描述：导入官方沪深300全收益指数（如 H00300 / 中证发布全收益）日频 Open/Close，写入 Qlib features，标签基准改用该代码
- 对 Y21：Y21 超额去掉股息差偏置；标签分布均值/方差可能系统性下移（个股复权含分红、原价格指数不含）
- 对 IC：IC 可能变化（标签噪声结构变）；方向与幅度不可验证，需重算后对比
- 对交易超额：P3 交易超额相对基准若改全收益，绝对超额水平与现 SH000300 账本不可直接比
- auto_apply：False（须裁决）

### 候选 B_keep_price_index_document_bias

- 描述：继续用 SH000300 价格指数，冻结文档声明「超额含股息差」；全研究链同口径对比（ALSTM/MOM 亦用价格指数）
- 对 Y21：标签定义不变；股息差作为系统性口径偏差保留
- 对 IC：与既有 ALSTM/Alpha158 链路可比性最好
- 对交易超额：交易超额仍相对价格指数；与全收益超额不可混报
- auto_apply：False（须裁决）

### 候选 C_synthetic_tr_from_constituents

- 描述：用 CSI300 PIT 成分股复权收益按指数权重合成全收益代理
- 对 Y21：可近似全收益，但权重/股本/分红除权时点误差 → 非官方指数；标签 SSOT 风险高
- 对 IC：合成误差进入标签，IC 可信度下降
- 对交易超额：交易超额相对合成基准，外部不可复核
- auto_apply：False（须裁决）

## 关键数字摘要

- price_index_open_finite_days: 5324
- total_return_index_available: None
- tr_candidate_exists_any: False
