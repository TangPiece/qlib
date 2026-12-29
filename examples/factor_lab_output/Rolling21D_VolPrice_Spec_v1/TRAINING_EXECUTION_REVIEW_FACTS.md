【Cursor 回传】Rolling21D_VolPrice 训练执行授权审查材料（只列事实，未执行训练）

状态：TRAINING_PROTOCOL_FREEZE_APPROVED = TRUE / TRAINING_AUTHORIZATION = FALSE / NEXT_GATE = TRAINING_EXECUTION_AUTHORIZATION_REVIEW
本轮只整理审查材料：没有实例化或运行模型，没有启动 qrun，没有生成实验记录，没有计算真实 IC，也没有执行 OOS 评价。协议文件均未修改。
Paper=NO，Live=NO；EP Forward 未改（90 个文件 SHA256 逐个一致）。

一、核验项 1：19 个冻结文件的 SHA256
- 本轮重新执行了冻结清单校验：19 个文件和 12 个原生源码的 sha256 与冻结时逐一相同，ok=true。
- 冻结清单 sha256 前缀 ab996c6f；协议正文 6486011b；评价代码 fc099797；OOS 评价参照 4f8bdc4b；Qlib commit f4700caf。

二、核验项 2：11 份 qrun 配置
- 11 份配置都在冻结清单内，sha256 与清单一致，数量为 11。
- 每份配置的执行方式：在 qlib 仓库根目录用原生 qrun 运行，一份配置对应一个 recorder。实验名固定为 Rolling21D_VolPrice_v1，记录写在本研究包内的 mlruns 目录。
- 不写自制的训练或回测脚本。

三、核验项 3：训练范围
- 只运行以下 11 个任务：A_Ridge 1 个；A_LightGBM 的 seed 0、1、2、3、4，共 5 个；B_LSTM 的 seed 0、1、2、3、4，共 5 个。
- 计划按 A_Ridge → A_LightGBM seed 0–4 → B_LSTM seed 0–4 的顺序串行执行，只用 CPU。
- 每个任务只运行一次。

四、核验项 4：禁止事项（训练阶段同样适用）
- 不搜参；
- 不增加模型（GRU、TCN、Transformer 等），不增加特征或指标；
- 不补跑其他 seed；
- 不因 OOS 表现修改协议，包括不事后补加 bagging_freq，也不调整过滤规则；
- 不挂 PortAnaRecord，不做组合或交易回测，不扩展到 Portfolio 或 Trading；
- 不做增量实验 C；
- Paper=NO，Live=NO；不修改 EP Forward、生产数据库、页面和采集器。

五、核验项 5：训练失败的处理
- 冻结协议第 6 节原文：运行失败（报错或断言失败）可以在修复工程问题后重跑，但需要记录原因，并且不得改动模型、超参数、早停和 batch 设定。
- 冻结裁决的变更控制：发现工程错误或配置错误时，必须先提交变更说明，经独立审查后才能修改。
- 两者合并后的执行方式：
  - 凡需要修改任何冻结文件（包括代码、配置），都先停止运行，提交变更说明，经审查后再修改，然后重新冻结并重新校验。
  - 冻结文件完全不变、只是因进程中断等外部原因而重跑同一份配置时，记录原因；同时已经产生的失败 recorder 要保留，不删除。
- 运行前和每个任务开始前，都对冻结清单做 sha256 校验；任何不一致都会中止执行。

六、必须事先披露的执行事实：训练与 OOS 评价发生在同一次 qrun 中
- 冻结配置挂载的是 SignalRecord 和 SigAnaRecord。依据 Qlib 原生源码：
  - 训练完成后，SignalRecord 会对 test 段（即 OOS，2023-01-03 至 2026-11-19）做预测，并以原始复权标签保存 label；
  - SigAnaRecord 随后在同一次运行中计算 OOS 的 IC、ICIR、Rank IC 和 Rank ICIR，并写入 recorder。
- 因此，按冻结配置执行训练，就等于同时生成 OOS 预测和 Qlib 原生的 OOS IC 指标，无法做到只训练、不产生 OOS 结果。
- 如果要把训练和 OOS 评价拆成两步，就必须改动冻结的 qrun 配置（去掉 record），这属于协议变更。
- 协议规定的补充统计在全部 11 个任务完成后进行：先做 R06 对齐断言，再计算逐 seed 的 Newey-West t、非重叠 Rank IC 和年度指标，并生成完整报告。这些统计只读取 recorder 中保存的预测和标签。

七、运行后的核验（协议已定义）
- A_LightGBM：从 recorder 中读取实际生效参数，确认 5 个 seed 的各子种子分别等于 0–4；确认 bagging_freq=0、num_threads=1；记录最优轮次和模型 sha256。
- B_LSTM：确认 valid 评估行数为 66,009；5 个 seed 的初始参数 sha256 两两不同；记录最优 epoch 和最优 valid 指标。
- 全部任务：OOS 预测为 280,736 行；R06 的 5 条对齐断言全部通过；完整报告列出 5+5 个 seed 和 Ridge 的全部指标。

八、资源事实
- 运行环境：macOS，只用 CPU。LightGBM 实际为单线程；LSTM 的 torch 固定使用 4 个线程。
- 数据规模：train 344,674 行，valid 66,009 行，OOS 预测 280,736 行。
- 冻结协议中各任务的训练上限：LightGBM 最多 1000 轮（早停 50）；LSTM 最多 200 个 epoch（早停 20）。
