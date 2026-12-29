# Rolling21D_VolPrice Alpha 评价归档（冻结协议 Final_Protocol_Clarification_v1）

裁决：`ALPHA_EVALUATION_COMPLETED_PASS_WITH_LIMITATIONS`；`B_BETTER_THAN_A = TRUE`（见 `CHATGPT_REPLY_12.md`）。
本阶段正式归档：不重跑，不搜参，不修改冻结协议，也不修改本次 OOS 结果。
Paper=NO，Live=NO；EP Forward 未改。增量价值评价、Portfolio、Trading 均未授权。

## 1. 有效实验（11 个 FINISHED recorder，实验名 `Rolling21D_VolPrice_v1`）

| 任务 | recorder |
|---|---|
| A_Ridge | 467a55f10cf8402c84b4bb8e75a5bff3 |
| A_LightGBM seed 0–4 | a2fb7f63…, ec12a1d1…, 5f7b1f24…, e90e0a7d…, a0251bd9… |
| B_LSTM seed 0–4 | f9c3b5ae…, ab0f02b2…, d526e08f…, 71e83e63…, def73d25… |

完整 ID、逐种子指标、运行后核验结果和 Qlib 原生指标见 `FROZEN_RUN_RESULTS.json`（sha256 `b286ee97…`）。

## 2. 被排除的 recorder（不是有效实验）

- **recorder ID**：`771538ced781411598c609dd1bc6366c`，实验同上。
- **状态**：RUNNING，`end_time` 为空。artifacts 只有代码快照和 task 配置，没有 `pred.pkl`、`label.pkl`、`seed_audit.pkl`，也没有任何指标。
- **排除理由**：这是首次启动时的 A_Ridge。进程在数据加载阶段随启动它的 shell 会话被外部结束，见 `RUN_LOG.jsonl` 中的 `EXTERNAL_INTERRUPTION` 事件，日志在 `run_logs/A_Ridge.interrupted1.log`。冻结文件没有改动，随后用同一份配置重新运行，生成了有效 recorder `467a55f1…`。
- **处理**：保留，不删除；评价脚本只统计它的数量，不使用它的数据（`unfinished_recorders_kept_not_evaluated`）。

## 3. 评价工具的工程修复（不是协议变更）

详见 `EVAL_TOOL_ENGINEERING_FIX.json`。
- **对象**：`evaluate_frozen_runs_v1.py`，不在冻结清单内。
- **问题**：直接反序列化 qrun 保存的 config 时失败。config 里带有训练好的模型对象：先是研究模块未注册导致 LoadObjectError，注册之后在同一进程中加载 LightGBM 和 torch 模型对象又发生段错误。两次失败都发生在读取结果之前，没有输出任何指标。
- **修复**：改为从 recorder 的 params 中读取 `model.class` 和 `model.kwargs.seed` 来识别任务。所有指标仍然调用冻结的 `protocol_eval.py`（`fc099797`）。
- **指纹**：修复前 sha256 `6712f1f2…`，副本为 `evaluate_frozen_runs_v1_before_fix.py.txt`；修复后 sha256 `a648fed1…`。

## 4. 结果摘要

| 模型 | Rank IC 均值 | ICIR | NW t | 非重叠均值 |
|---|---|---|---|---|
| A_Ridge（参照） | 0.0499 | 0.302 | 2.57 | 0.0498 |
| A_LightGBM 中位数 | 0.0369 | 0.243 | 2.25 | 0.0368 |
| B_LSTM 中位数 | 0.0606 | 0.343 | 3.24 | 0.0605 |

预注册的三项条件全部满足：中位数 B > A；同编号种子 5/5 组 B 更高；B 的 NW t 中位数 ≥ 2。

## 5. 限制与解释边界（必须随结果一起报告）

1. 同编号种子的 5/5 只是方向一致性，不是配对统计检验。NW t 检验的是各模型自身的 Rank IC 均值是否不为零，不是 B 与 A 差值的显著性检验。B 相对 A 的提升没有经过独立的差值显著性检验。
2. Ridge 参照（0.0499）高于全部 LightGBM 种子；B_LSTM 种子 3（0.0500）与 Ridge 基本持平。B 优于 A_LightGBM，并不等于已经证明 LSTM 相对简单模型有稳定的增量价值。
3. 早停发生得很早：LightGBM 的最优轮次为 2–10 棵树；LSTM 有 4/5 个种子的最优 epoch 为 0。不得据此事后调整训练轮数或早停规则。
4. 年度表现：A_LightGBM 在 2023 年全部为负；B_LSTM 各年度中位数都为正，但 2025 年回落；2026 年只到 11-19，不是完整年度；非重叠诊断在不同起点之间波动较大。
5. 外部公司行为和停牌清单为 UNVERIFIED，标签口径为 Adjusted_Return_Internal_Consistent；LightGBM 的行采样不生效；OOS 截尾比例为 test 7.76%、train 4.82%；结果只在相同环境下可复现。
6. 本结果是预测能力的比较，不证明可交易性，也不证明实战价值。
