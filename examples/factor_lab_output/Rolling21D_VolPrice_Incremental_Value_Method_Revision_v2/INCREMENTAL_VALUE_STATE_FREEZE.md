# Incremental Value 阶段状态冻结报告

任务：Incremental Value Method Revision v2 审查后状态冻结（只做状态归档，不开展新方法研究）
依据：ChatGPT 回复 15（CHATGPT_REPLY_15.md）

## 1. 正式结论

| 项目 | 状态 |
|---|---|
| INCREMENTAL_VALUE_METHOD_REVISION_STATUS | COMPLETED_METHOD_NOT_QUALIFIED |
| ORIGINAL_G2（M0 ΔR²） | REJECTED |
| M1_M2_M3_M6（线性条件化） | REJECTED |
| M4_M5（三次多项式条件化） | NOT_QUALIFIED |
| AGG_MED / AGG_ENS / AGG_ALL5 | NOT_QUALIFIED |
| INCREMENTAL_VALUE_METHOD_QUALIFIED | FALSE |
| INCREMENTAL_VALUE_PROTOCOL_FREEZE_APPROVED | FALSE |
| INCREMENTAL_VALUE_EXECUTION_AUTHORIZED | FALSE |
| 阶段状态 | RESEARCH_BLOCKED_BY_METHOD_QUALIFICATION |
| PAPER / LIVE | NO / NO |
| EP_FORWARD | UNCHANGED |
| PRODUCTION_DB / PAGE / COLLECTORS | UNCHANGED |

后续如需继续，须先提交独立的方法论方案（研究目标、零假设、条件函数假设、统计校准方式、模拟资格标准），
未经单独批准不得进入真实 OOS 增量评价。

## 2. v2 原始报告及 SHA256（状态冻结前）

| 文件 | sha256 |
|---|---|
| METHOD_REVISION_V2.md | 40813eee42942a3efd5fb45a4a288f2e91fcdcdcae4ce16eea1528825d79f70a |
| IV_METHOD_SIM_V2.json | 2e882fb612322b76557ed3594e65e968ead0123676b4d4076ffbb760c4bf5d86 |
| iv_methods_v2.py | df11bea5ce17b0b5c1165fd5fd8a08834ef8d02a32b0892d6a0233f823cb4f83 |
| iv_method_sim_v2.py | bce58b463812a7dc5e9a2ee1c4ecce9415ab8ee2686f52c3402cff17b47d4436 |
| CHATGPT_RELAY_METHOD_REVISION_V2.md | d1baa9055abd2dfb7cda62ed0c3507c361134d294aeba7556156d3e5c3404130 |
| IV_METHOD_REVISION_V2_MANIFEST.json | 72bfc2a00d6c2bcd071086c9eb4d15d3cca2fb7f7f9972cfeaf9e13385d03b76 |
| gate.json（冻结前版本） | 26bd4139e79f61b5c17bcaa8d1407ac1513baa5dc234c790d53b04548a5678e3 |
| REPORT.md | 0978e1edb7235d782d001cef64c3c0a34ce80e3297bf8bd7c8ae07a3b7ed1159 |
| sim_v2.log | 5bc70f5b293cf316ae431510373e00233b0985564aa21a3b76d8ce88b6409882 |

清单复核：IV_METHOD_REVISION_V2_MANIFEST.json 中全部包文件 sha256 与磁盘一致（不一致 0 个）。
v1 设计包证据（INCREMENTAL_VALUE_PROTOCOL.md、iv_eval.py、IV_SELFTEST.json、IV_DATA_AUDIT.json、IV_DESIGN_MANIFEST.json）保留不动。

## 3. 方法资格审查结论与失败原因

预设资格：每一个零假设场景经验误判率点估计 ≤ 0.05（15 个零假设场景 × 200 次）。

| 方法 | AGG_MED | AGG_ENS | AGG_ALL5 | 失败原因 |
|---|---|---|---|---|
| M0 ΔR² | 1.00 | 1.00 | 1.00 | 嵌套 OLS 样本内增量恒 ≥ 0，零假设期望 ≈ 1/(n−2)，无区分能力 |
| M1 百分位·线性·样本内 | 1.00（N06a） | 1.00（N03） | 1.00（N06a） | 线性条件化不能剔除共同非线性；百分位秩在 Ridge 强时即有正偏 |
| M2 正态分数·线性·样本内 | 1.00（N06a） | 1.00（N06a） | 1.00（N06a） | 线性条件化不能剔除共同非线性 |
| M3 正态分数·线性·交叉拟合 | 1.00（N06a） | 1.00（N06a） | 1.00（N06a） | 同 M2；交叉拟合不消除函数设定误差 |
| M4 正态分数·三次·样本内 | 0.585（N06c） | 0.995（N06c） | 0.090（N06c） | 三次多项式不覆盖 relu 型非线性 |
| M5 正态分数·三次·交叉拟合 | 0.830（N06c） | 1.000（N06c） | 0.275（N06c） | 同 M4；交叉拟合未改善 |
| M6 百分位·线性·交叉拟合 | 1.00（N06a） | 1.00（N03） | 1.00（N06a） | 同 M1 |

汇总规则：AGG_ENS 放大小偏差（M2 在 N03：AGG_MED 0.000 → AGG_ENS 0.195）；AGG_MED 对 relu 型不足以控制；
AGG_ALL5 最保守但仍有 M4 relu 0.090 超标，且功效最低（A01 0.17–0.24）。

保留的研究结论：
1. 原始样本内 ΔR² 不具备零假设区分能力。
2. 线性条件化无法可靠排除非线性共同信息。
3. 三次多项式条件化无法覆盖一般非线性条件关系。
4. 交叉拟合不能自动消除条件函数设定错误。
5. 冻结 NW lag 20 在重叠标签模拟中过度拒绝（t 标准差 1.128–1.165；双侧 5% 经验水平 7.4%–10.7%）。
6. 5 个 seed 方向明显相关（零假设下 ≥4/5 为正 32.5%，独立时 18.75%），不能作为独立重复证据。
7. 当前结果既不能证明 LSTM 有增量信息，也不能证明其没有增量信息。

## 4. Alpha 冻结件校验

- freeze_protocol_v1.py --verify：ok
- protocol_eval.py fc0997976fc1713035b4ebde62c75e8dfff79506738d5c80296ab91dfc238eb0（未变）
- FROZEN_PROTOCOL_MANIFEST.json ab996c6f6366e0d9ba5afbd5c59233e82e19ed9f8fb3367263dad6efa0716ef1（未变）
- FROZEN_RUN_RESULTS.json b286ee97f249d8db1a088d7932a3bf2d1752a7921e66f64807706d3c22bfe286（未变）
- oos_eval_reference.csv.gz 4f8bdc4b4a443ced6d0c929f35705ca722e76572c119fcf6563582247c81d34d（未变）
- A_Ridge、B_LSTM recorder 及其 pred / label 工件未修改。

## 5. 真实 OOS 数据未读取的执行证明

- 静态检查：v2 全部代码（iv_methods_v2.py、iv_method_sim_v2.py）不含 qlib 导入、recorder 访问、load_object、
  read_pickle、read_csv、load_reference、mlruns 或评价参照路径（检索结果为空）。
- v2 仅以 import 方式调用冻结 protocol_eval.newey_west_t（纯函数，输入为合成序列）；未调用 load_reference / align_and_assert。
- 运行日志 sim_v2.log 与 IV_METHOD_SIM_V2.json 只含合成场景输出。
- 真实数据的唯一读取发生在 v1 设计阶段的 IV-01 数据可用性审计（按当时授权读取 pred / label 做对齐与 sha256，
  未计算 IC、ΔR²、条件 RankIC 或任何指标；见 v1 IV_DATA_AUDIT.json）。
- 全部 Incremental Value 阶段未计算任何真实 OOS 增量指标。

## 6. 约束

Paper = NO；Live = NO；EP Forward = UNCHANGED（90 文件 sha 校验通过）；生产数据库 / 页面 / 采集器未改；
未训练、未生成预测、未回测、未做参数 / 阶数 / 阈值搜索。
