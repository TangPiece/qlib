# Source Scope Candidate Analysis

包：`Earnings_Quality_Prospective_Announcement_Source_Authorization_Decision_v1`  
性质：**候选来源范围事实**（非最终授权裁决）  
约束：Paper=NO；Live=NO；未执行 Shadow / 生产采集；未扩写采集器。

## 0. 候选命题（待裁决，本包不直接认定）

> 先只验证 **CNINFO + 上交所（SSE）+ 深交所（SZSE）**，**暂不**把北交所（BSE）列为当前采集范围。

本文件只提供宇宙覆盖量化与上游可达性对照；**不得**把「CSI300 零 BSE」直接等同为「排除 BSE 无影响 / 已授权排除」。

## 1. 研究宇宙定义（只读）

| 项 | 事实 |
|---|---|
| 母项目 Materialization 宇宙标签 | `CSI300_PIT_strict_historical_constituents` |
| 数据源 | Qlib instruments（只读）`csi300.txt` 等 |
| Spec / Materialization | FROZEN / FAIL（本包只读校验，未改写） |

## 2. CSI300 PIT 覆盖 vs BSE

证据：`evidence/bse_universe_coverage.json`

| 指标 | 数值 |
|---|---|
| CSI300 历史曾入选唯一代码数 | 949（SSE 545 + SZSE 404） |
| CSI300 ever BSE 代码数 | **0** |
| asof 2020-12-31 … 2025-12-08 截面成分数 | 各 300 |
| 各 asof 的 BSE 成分数 | **全部为 0** |
| 排除 BSE 后 CSI300 截面覆盖损失（绝对） | **0** |
| 排除 BSE 后 CSI300 截面覆盖损失（占比） | **0.0** |
| asof 2025-12-08 交易所构成 | SSE 192 / SZSE 108 / BSE 0 |

**解读（事实，非裁决）**：在当前本地 Qlib CSI300 PIT 文件上，把 BSE **排除在采集范围外**，对 **CSI300 成分覆盖的可计量损失为 0**。这**不**证明：未来指数规则不变、转板/扩容不会引入 BSE、或全市场/其他宇宙也无影响。

## 3. 对照宇宙（避免过度外推）

| 宇宙文件 | asof 2025-12-08 成分数 | BSE 数 | BSE 占比 | 排除 BSE 覆盖损失占比 |
|---|---:|---:|---:|---:|
| csi300.txt | 300 | 0 | 0.0% | 0.0% |
| csi500.txt | 500 | 0 | 0.0% | 0.0% |
| csi800.txt | 800 | 0 | 0.0% | 0.0% |
| csi1000.txt | 1000 | 0 | 0.0% | 0.0% |
| csiall.txt | 5057 | 187 | 3.70% | 3.70% |
| all.txt | 5462 | 285 | 5.22% | 5.22% |

补充：

- `all.txt` ever BSE 唯一代码 **608**；`csiall.txt` ever BSE **435**。
- `all.txt` asof 2020-12-31 BSE=0；2021-12-31 起出现 BSE（79，约 1.69%），至 2025-12-08 升至 285（约 5.22%）。
- CSI1000 / CSI500 / CSI800 在本数据文件上同样 **ever BSE=0**。

**解读**：若未来研究宇宙从 CSI300 扩展到 `csiall` / `all`，排除 BSE **不再是零损失**；候选「暂不含 BSE」的影响取决于冻结宇宙边界。

## 4. 与上游源契约事实的对齐（只读引用）

上游 Source Identity Readiness（CONDITIONAL）：

| 源 | 列表/事件流（上游） | 生产可用 |
|---|---|---|
| CNINFO | PARTIAL | 否 |
| SSE | PARTIAL | 否 |
| SZSE | PARTIAL | 否 |
| BSE | 列表 **FAIL**（披露页 302 循环）；反爬脚本 | 否 |

排除 BSE 作为**候选采集范围缩窄**，与上游 BSE 契约 FAIL / 反爬 BLOCKED（禁止绕过）在工程可行性上同向，但**合规与授权仍独立**，不得因覆盖损失为 0 或探测失败而自动授权采集其余三源。

## 5. 候选范围建议事实（供裁决，非本包授权）

| 陈述 | 状态 |
|---|---|
| 候选范围 A：CNINFO + SSE + SZSE（不含 BSE）对当前 CSI300 PIT 成分覆盖损失 = 0 | **有证据** |
| 候选范围 A 对 `all`/`csiall` 存在非零 BSE 损失 | **有证据** |
| 因此可永久排除 BSE / 无需再评估 | **不得认定** |
| 候选范围 A 已获 Shadow 或生产采集授权 | **否**（本轮 `shadow/production=false`） |
| BSE 保留为「未来宇宙扩展时再评估」的候选项 | **事实开放**；未实施 |

## 6. 本轮未做

- 未启动任何采集器 / Shadow / 生产写入  
- 未绕过 BSE 反爬  
- 未修改 Spec / Materialization / available_time / Forward  
