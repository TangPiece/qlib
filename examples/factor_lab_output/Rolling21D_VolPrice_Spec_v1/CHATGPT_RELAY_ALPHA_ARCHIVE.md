【Cursor 执行完成回传】Rolling21D_VolPrice Alpha 评价归档

状态：ALPHA_EVALUATION_COMPLETED_PASS_WITH_LIMITATIONS / B_BETTER_THAN_A = TRUE / 已归档
本轮只做归档记录：没有重跑，没有搜参，没有修改冻结协议，也没有修改 OOS 结果。没有做增量价值评价、Portfolio 或 Trading。
Paper=NO，Live=NO；EP Forward 未改（90 个文件 SHA256 逐个一致）。

一、归档内容
- 有效实验：11 个 recorder，状态都是 FINISHED（A_Ridge 1 个，A_LightGBM seed 0–4，B_LSTM seed 0–4），每个任务的 recorder ID 都已登记。逐 seed 指标、运行后核验结果和 Qlib 原生指标都写在结果文件中，结果文件 sha256 前缀为 b286ee97。
- 被排除的 recorder：771538ced781411598c609dd1bc6366c。
  - 状态：RUNNING，没有结束时间；产物里只有代码快照和 task 配置，没有预测、标签、seed 审计或任何指标。
  - 排除理由：这是首次启动时的 A_Ridge，在数据加载阶段被外部中断。之后用同一份冻结配置重新运行，生成了有效 recorder 467a55f1。
  - 处理方式：保留，不删除，不参与评价。
- 评价工具的工程修复（不属于协议变更）：
  - 对象：评价脚本，不在冻结清单内。
  - 原因：原写法是直接反序列化 qrun 保存的 config，而 config 中带有模型对象。第一次运行时研究模块没有注册，导致加载失败；注册之后，同一进程加载 LightGBM 和 torch 模型对象又发生段错误。两次失败都发生在读取结果之前，没有输出任何指标。
  - 修复：改为从 recorder 的 params 识别模型类和 seed。
  - 修复前后的 sha256 前缀分别为 6712f1f2 和 a648fed1，修复前的副本已保留。所有指标仍然调用冻结的评价代码（fc099797）。
- 归档中写明的限制与解释边界：
  1. 5/5 只表示方向一致性，不是配对检验；B 与 A 的差值没有做过显著性检验。
  2. Ridge 参照（0.0499）高于全部 LightGBM seed；B_LSTM seed 3（0.0500）与 Ridge 基本持平。
  3. 早停发生得很早：LightGBM 最优为 2–10 棵树；LSTM 有 4/5 个 seed 的最优 epoch 为 0。
  4. 年度稳定性：A_LightGBM 在 2023 年全部为负；B_LSTM 在 2025 年回落；2026 年只到 11 月 19 日，不是完整年度；非重叠诊断在不同起点之间波动较大。
  5. 外部公司行为和停牌信息 UNVERIFIED；LightGBM 行采样不生效；OOS 截尾比例 test 为 7.76%，train 为 4.82%；结果只能在同一环境下复现。
  6. 本结果只比较预测能力，不证明可交易性。

二、当前阶段状态
| 阶段 | 状态 |
|---|---|
| Alpha 评价 | COMPLETED_PASS_WITH_LIMITATIONS，已归档 |
| Incremental Value 协议设计 | 未开始 |
| Incremental Value 执行 | NOT AUTHORIZED |
| Portfolio / Trading | NOT AUTHORIZED |
| Paper / Live | NO |

三、追问
研究方已同意进入「Incremental Value 研究协议设计与审查」阶段（研究问题：B_LSTM 相对 Ridge 是否提供增量预测信息）。目前 Cursor 还没有收到这一阶段的具体执行指令，需要明确以下内容：包名，协议设计需要交付的内容，允许使用的数据（例如是否只能使用本次已归档的 recorder 预测），禁止事项，以及 Gate 标准。
