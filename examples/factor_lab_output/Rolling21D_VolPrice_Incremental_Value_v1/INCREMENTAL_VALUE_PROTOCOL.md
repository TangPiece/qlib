# Rolling21D_VolPrice Incremental Value 研究协议（设计稿 v1，未冻结）

包名：`Rolling21D_VolPrice_Incremental_Value_Protocol_Design_v1`
阶段：Alpha → Incremental Value（离线条件增量信息统计研究；非训练、非策略）
状态：设计完成；方法论审查发现 G2 原定义在零假设下不具判别力（第 8 节）；**未冻结、未授权执行**。

约束：INCREMENTAL_VALUE_EXECUTION_AUTHORIZED = FALSE；Paper = NO；Live = NO；EP Forward 不改；
生产数据库 / 页面 / 采集器不改；Market Watch V2.5 observation 受保护。本阶段未在真实 OOS 上计算任何 ΔR² / 条件 RankIC。

---

## 1. 研究问题

已知 A_Ridge 的 OOS 横截面预测排序时，B_LSTM（seed 0–4）的预测排序是否仍含有与未来 21 日收益（原始复权标签）
横截面相关的额外信息。LSTM 与 Ridge 的 Rank IC 差值不作为增量信息证据。A_LightGBM 不纳入。

## 2. 数据来源与 recorder 清单

实验 `Rolling21D_VolPrice_v1`（Alpha 阶段唯一实验，状态全部 FINISHED）：

| 任务 | recorder_id | pred.pkl sha256（前 12） |
|---|---|---|
| A_Ridge | 467a55f10cf8402c84b4bb8e75a5bff3 | 189f278348da |
| B_LSTM_seed0 | f9c3b5ae7e8948469d00ad7adb585214 | 0d3d8dd7e44a |
| B_LSTM_seed1 | ab0f02b2780e455887c4e2e0afd54ebd | ff46f3c96352 |
| B_LSTM_seed2 | d526e08fc784451bba743ecb752a29e1 | e4a655d75b74 |
| B_LSTM_seed3 | 71e83e63a16b4e3bb6a9761155dec365 | a3869ef337fe |
| B_LSTM_seed4 | def73d2554f14640b9d81dcae790f052 | 49fe4f6d7fdc |

六个 recorder 的 label.pkl sha256 相同：c471a54a49db…。完整 sha256 见 `IV_DATA_AUDIT.json`。
中断遗留的 RUNNING recorder（771538ced781…）不使用。
使用的数据：上述 pred.pkl / label.pkl、Alpha 冻结的 R06 评价参照（oos_eval_reference.csv.gz）、
冻结评价代码 protocol_eval.py。不引入任何新行情、财务或外部数据。

## 3. IV-01 对齐规格

1. 每个 recorder 用冻结的 `protocol_eval.align_and_assert` 校验：pred 280,736 行且键集合等于参照；键唯一；pred 无 NaN；
   label 与参照逐行相同（float32，NaN 位置相同）；无效标签恰 352 行；有效样本恰 280,384 行；939 日逐日截面数与参照相同。
2. Ridge 与每个 LSTM seed 的有效样本键逐行相同（`Index.equals`），标签逐行相同。
3. 任一失败：停止后续统计，提交差异报告。

**数据可用性审计结果（已执行，不含任何指标）**：6 个 recorder 全部通过 R06；5 个 LSTM seed 的键与标签均与 Ridge 逐行相同；
共同样本 280,384 行 / 939 日（2023-01-03 至 2026-11-19），每日 n 最小 294、中位 299、最大 300；预测无 NaN，
无当日常数预测。当日预测并列：Ridge 0 日；LSTM 各 seed 1–4 日存在并列，每日最多并列 1 行（平均秩处理）。

## 4. IV-02 横截面秩标准化

- 每个 signal_date 独立，在同一有效样本上对 y（标签）、r（Ridge 预测）、l（LSTM 预测）分别取
  mid-rank 百分位 `p = (rank_average − 0.5) / n_t`；并列取平均秩（pandas `rank(method="average")`）。
- 仅用于本阶段统计，不修改归档预测。ΔR² 与条件 RankIC 是秩的仿射不变量，百分位的线性定义不影响结果。
- 固定，不得根据结果更换。

## 5. IV-03 日度 ΔR²（指令规定的主研究）

每日、每个 seed：基准 OLS `y ~ 1 + r`，扩展 OLS `y ~ 1 + r + l`（同一截面），
`ΔR²_t = R²_ext − R²_base`。闭式（ρ 为当日秩 Pearson 相关）：

- `R²_base = ρ_yr²`
- `R²_ext = (ρ_yr² + ρ_yl² − 2 ρ_yr ρ_yl ρ_rl) / (1 − ρ_rl²)`

输出：均值、中位数、ΔR² > 0 的日比例、NW t、年度均值、21 起点非重叠诊断；诊断列：每日 n、ρ_rl、1/(n_t − 2)。

## 6. IV-04 条件 RankIC（指令规定的辅助研究）

每日：l 对 (1, r) 的 OLS 残差与 y 对 (1, r) 的 OLS 残差的 Pearson 相关，即偏相关
`ρ_yl·r = (ρ_yl − ρ_yr ρ_rl) / sqrt((1 − ρ_yr²)(1 − ρ_rl²))`。
输出：均值、ICIR（均值 / 标准差 ddof=1）、NW t、年度、非重叠诊断。为条件相关性诊断，非独立 OOS 预测成绩。

恒等式（已数值验证）：`ΔR²_t = ρ_yl·r² × (1 − R²_base)`。

## 7. NW / 非重叠 / 年度 / 五 seed 汇总

- NW、非重叠、年度直接调用 Alpha 阶段冻结的 `protocol_eval`（sha256 fc0997976fc1…）：Bartlett、lag = 20、
  γ 除以 T、无有限样本修正、无预白化；21 个起点、步长 21、每个信号日恰进入一组；自然年 2023/2024/2025/2026，
  2026 截至 11-19，标注非完整年度；年度与非重叠只作诊断，不作独立检验。
- IV-05：5 个 seed 全部逐个报告；各指标给中位数、最小、最大、正向 seed 数、年度差异；
  5 个 seed 共享同一 Ridge、同一标签、同一 OOS，不视为独立样本；不挑选 seed。

## 8. 方法论审查发现（合成数据，`IV_SELFTEST.json`）

模拟结构与 OOS 相同：939 日 × 每日 299 只 × 5 个 LSTM seed，NW 使用冻结函数。
合成生成：y = b·z + γ·u + ε；Ridge = z；LSTM = ρ·z + sqrt(1−ρ²)·(κ·u + sqrt(1−κ²)·v_seed)；γ = 0 即 LSTM 无增量信息。
b = 0.05 使 Ridge 日度 Rank IC ≈ 0.047（与 Alpha 阶段量级相近）；b = 0.25 为压力场景。

判定规则（均为「5 seed 均值中位数 > 0、≥ 4 个 seed 均值 > 0、NW t 中位数 ≥ 2」三条件）：
- R-G2：统计量 = 日度 ΔR²（指令原文 G2）
- R-CP：统计量 = 条件 RankIC（IV-02 百分位秩）
- R-CN：统计量 = 条件 RankIC（正态分数秩 Φ⁻¹(p)，对照用）

| 场景 | 重复 | R-G2 通过率 | R-CP 通过率 | R-CN 通过率 | ΔR² 均值 | 条件 RankIC 均值（百分位） |
|---|---|---|---|---|---|---|
| 零假设：y 纯噪声，ρ=0.6 | 100 | 1.00 | 0.00 | 0.00 | 0.00335 | 0.00007 |
| 零假设：b=0.05，ρ=0.3 | 100 | 1.00 | 0.00 | 0.00 | 0.00334 | 0.00054 |
| 零假设：b=0.05，ρ=0.6 | 100 | 1.00 | 0.00 | 0.00 | 0.00335 | 0.00096 |
| 零假设：b=0.05，ρ=0.9 | 100 | 1.00 | 0.02 | 0.00 | 0.00335 | 0.00096 |
| 零假设压力：b=0.25，ρ=0.6 | 100 | 1.00 | 0.89 | 0.01 | 0.00322 | 0.00533 |
| 零假设：LSTM 含 y 无关信息 u（κ=0.7） | 100 | 1.00 | 0.09 | 0.02 | 0.00335 | 0.00119 |
| 备择：γ=0.02 | 40 | 1.00 | 1.00 | 1.00 | 0.00356 | 0.01416 |
| 备择：γ=0.04 | 40 | 1.00 | 1.00 | 1.00 | 0.00406 | 0.02734 |

事实：
1. 嵌套 OLS 的 ΔR² 为样本内拟合增量，逐日恒 ≥ 0（零假设下 ΔR² > 0 的日比例 = 1.00）；零假设期望 ≈ 1/(n_t − 2)
   （n = 299 时 0.00337，模拟 0.00335）。日度波动小，零假设下其 NW t 远高于 2。
2. 因此 G2 三条件（ΔR² 均值 > 0、≥ 4 seed > 0、ΔR² 的 NW t 中位数 ≥ 2）在全部 6 个零假设场景下通过率 100%，
   G2 原定义不能区分有无增量信息；「ΔR² 为正的日比例」同样恒为 1。
3. 条件 RankIC 有符号，在 y 与 Ridge/LSTM 无关时均值 ≈ 0。在 Alpha 量级（Ridge Rank IC ≈ 0.05）的条件独立零假设下，
   R-CP 通过率 0.00–0.09；当 Ridge 预测力很强（Rank IC ≈ 0.23）时，对 Ridge 百分位秩的线性条件化不能完全剔除 Ridge
   的非线性秩信息，R-CP 通过率 0.89。正态分数秩下 R-CN 在所有零假设场景通过率 ≤ 0.02，备择场景两者均 1.00。
4. ΔR² 与条件 RankIC 满足 ΔR² = ρ_yl·r²(1 − R²_base)：ΔR² 丢失方向信息，条件 RankIC 保留方向。
5. 上述结论只针对统计量的零假设行为；所有数字来自合成数据，与真实 OOS 结果无关。

本设计稿未改动 G2；`iv_eval.gate_g2_as_specified` 按指令原文实现。

## 9. Gate 规格（G0–G4）

- **G0 数据完整性**：第 3 节全部通过；否则 FAIL。（数据可用性审计已通过，正式执行时重跑。）
- **G1 统计实现正确性**：基准 / 扩展使用同一截面；每日样本数与参照一致；闭式 ΔR² / 条件 RankIC 与 lstsq 显式拟合抽样复核
  一致（容差 1e-10）；恒等式成立（1e-12）；NW lag = 20；非重叠覆盖每日恰一次；否则 FAIL。（合成数据自检已通过。）
- **G2 增量信息存在性**（指令原文）：5 seed 平均日度 ΔR² 中位数 > 0；≥ 4 个 seed 平均日度 ΔR² > 0；ΔR² NW t 中位数 ≥ 2。
  三项同时满足 → INCREMENTAL_INFORMATION_SUPPORTED，否则 NO_DEMONSTRATED_INCREMENTAL_VALUE。
  **审查状态：NOT_DISCRIMINATIVE_UNDER_NULL（第 8 节），冻结前需确定 G2 定义。**
- **G3 条件相关性一致性**：5 seed 条件 RankIC 逐个、年度、非重叠诊断、方向一致性；只判断辅助指标是否支持主结论，
  不能据此事后修改 G2。
- **G4 研究限制与结论边界**：见第 10 节，必须原样披露。

## 10. 研究限制（G4）

结果仅适用于本次 OOS（2023-01-03 至 2026-11-19）；外部公司行为未核验；外部停牌清单未核验；
标签口径 Adjusted_Return_Internal_Consistent；不能证明可交易性、组合收益改善、交易成本后有效、跨市场环境长期稳定；
条件相关性不能解释为可部署增量策略；横截面回归使用同日未来收益标签，是离线评价统计量，非独立样本验证的增量预测器；
5 个 seed 共享同一基准与样本，非独立证据。

## 11. 禁止事项

重新训练 Ridge / LightGBM / LSTM；修改冻结模型或训练配置；修改 OOS 标签、特征、Universe、日期或样本；搜参；
新增 GRU / TCN / Transformer 或实验 C；训练 Ridge + LSTM 融合模型；按 OOS 结果重选 seed；构建组合权重；
Portfolio / Trading 回测；交易成本优化；Paper / Live；修改 EP Forward；修改生产数据库、页面、采集器；
修改 Market Watch V2.5 observation；看到真实结果后改回归规格或秩方法。
需要修改归档数据或冻结代码才能继续时，停止并提交独立变更说明。

## 12. 文件与代码变更边界

- 只写本包目录。Alpha 包（含 mlruns、protocol_eval.py、FROZEN_RUN_RESULTS.json、冻结清单）只读；
  `protocol_eval` 以 import 方式只读调用，不复制、不修改。
- 本包代码：`iv_eval.py`（统计定义）、`iv_selftest_v1.py`（合成自检，不读真实预测）、
  `iv_data_audit_v1.py`（IV-01 数据可用性，只做对齐与 sha256，不算指标）。
- 正式执行脚本（读真实数据并计算 ΔR² / 条件 RankIC）在执行授权前不编写、不运行。

## 13. 可复现性与 sha256

见 `IV_DESIGN_MANIFEST.json`（本包文件、Alpha 冻结件、recorder 工件哈希）。
运行环境：qlib 仓库 `.venv`，Qlib commit f4700caf；自检随机种子 20261221。
