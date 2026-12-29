# Rolling21D_VolPrice_Spec_v1 — REPORT

## 状态

| 轮次 | 指令 | 结果 |
|---|---|---|
| Phase 0 | 数据事实统计 + 规格草案 | 完成；ChatGPT 裁决 REVISION_AUTHORIZED |
| Phase 1 | `Rolling21D_VolPrice_Spec_v1_Revision` | SPEC_REVISED_PENDING_REVIEW；ChatGPT 判 SPEC_REVISED_CONDITIONAL（`gate_revision.json`） |
| Phase 1b | `Rolling21D_VolPrice_Final_Spec_Audit_v1` | FINAL_SPEC_REVIEWED_PENDING_FREEZE；ChatGPT 判 FINAL_SPEC_REVIEWED_CONDITIONAL（`gate_final_audit.json`） |
| Phase 1c | `Rolling21D_VolPrice_ExperimentB_Architecture_Revision_v1` | EXPERIMENT_A_FROZEN_CANDIDATE / EXPERIMENT_B_ARCHITECTURE_REVIEWED；ChatGPT 判 ARCHITECTURE_APPROVED_PENDING_DATA_RECONCILIATION（`gate_expb_arch.json`） |
| Phase 1d | `Rolling21D_VolPrice_Final_Data_Reconciliation_v1` | DATA_RECONCILIATION_PASS；ChatGPT 判 DATA_RECONCILIATION_ACCEPTED、TRAINING_PROTOCOL_FREEZE_ALLOWED（`gate_data_recon.json`） |
| Phase 2 | `Rolling21D_VolPrice_Training_Protocol_Freeze_v1` | TRAINING_PROTOCOL_PROPOSED_PENDING_FREEZE；ChatGPT 判 TRAINING_PROTOCOL_CONDITIONAL_APPROVAL，只允许修订（`gate_protocol_v0.json`、`TRAINING_PROTOCOL_v0.md`） |
| Phase 2b | `Rolling21D_VolPrice_Training_Protocol_Revision_v1` | TRAINING_PROTOCOL_REVISED_PENDING_FREEZE_REVIEW；ChatGPT 判 R01/R02/R04/R05/R06 PASS、R03 CONDITIONAL（`gate_protocol_revision.json`、`TRAINING_PROTOCOL_v1rev.md`、`CHATGPT_REPLY_07.md`） |
| Phase 2c | `Rolling21D_VolPrice_Final_Protocol_Clarification_v1` | FINAL_PROTOCOL_CLARIFIED；ChatGPT 判 TRAINING_PROTOCOL_FREEZE_APPROVED（`gate_final_clarification.json`、`CHATGPT_REPLY_08.md`） |
| Phase 2d | 冻结落盘 | **TRAINING_PROTOCOL_FREEZE_APPROVED = TRUE / TRAINING_AUTHORIZATION = FALSE**（`gate.json`、`FROZEN_PROTOCOL_MANIFEST.json`）；训练前须单独获得 TRAINING_EXECUTION_AUTHORIZATION |

| Phase 3 | `START_ROLLING21D_VOLPRICE_TRAINING_11_TASKS` | **11/11 完成；运行后核验 PASS；R06 PASS；B_better_than_A = TRUE**（`gate.json`、`FROZEN_RUN_RESULTS.json`、`RUN_LOG.jsonl`） |

## 训练与 OOS 评价结果（冻结协议）

| 模型 | Rank IC 均值 | ICIR | NW t | 非重叠均值 |
|---|---|---|---|---|
| A_Ridge（参照） | 0.0499 | 0.302 | 2.57 | 0.0498 |
| A_LightGBM 中位数（seed 0–4: 0.0344 / 0.0291 / 0.0369 / 0.0440 / 0.0443） | 0.0369 | 0.243 | 2.25 | 0.0368 |
| B_LSTM 中位数（seed 0–4: 0.0606 / 0.0613 / 0.0702 / 0.0500 / 0.0531） | 0.0606 | 0.343 | 3.24 | 0.0605 |

- 预注册三条件全部满足：中位数 B > A；同编号种子 5/5 组 B 更高（仅作方向一致性描述）；B 的 NW t 中位数 3.24 ≥ 2。
- 需要同时列出的事实：Ridge 参照高于全部 LightGBM 种子；LightGBM 早停时只有 2–10 棵树；LSTM 有 4 个种子的最优 epoch 是第 0 个；LightGBM 在 2023 年全部为负。
- 外部中断 1 次：首次启动的 A_Ridge recorder 被保留，不参与评价。
- 评价脚本 `evaluate_frozen_runs_v1.py` 不在冻结范围内。它从 recorder 的 params 识别任务，不反序列化模型对象（在同一进程中反序列化会段错误）。

## 冻结记录

- 冻结版本为 Final_Protocol_Clarification_v1。冻结清单 `FROZEN_PROTOCOL_MANIFEST.json` 记录了 19 个文件的 sha256：协议正文、评价代码、研究子类、评价参照、两份 dataset 配置、规格和架构文档、11 份 yaml。另外记录了 12 个原生源码的 sha256。
- 一致性检查全部 PASS：与 `PROTOCOL_FINGERPRINTS.json` 逐项一致；评价代码 `fc099797`、评价参照 `4f8bdc4b`、Qlib commit `f4700caf` 都与裁决一致；原生源码相对该 commit 无改动。
- 任何训练开始前，先运行 `freeze_protocol_v1.py --verify`；任一文件的 sha256 变化，都判定为协议已被改动。

## Final Protocol Clarification 要点

- 同编号种子比较（A 的种子 k 对 B 的种子 k）只作方向一致性描述，不是配对统计检验，不解释为显著性，也不计算任何配对检验。判定输出里固定标注这一点，并且不含配对检验统计量。
- 三条判定条件保留，必须同时满足；断言 A 和 B 各自恰好是种子 0–4。
- 新增 `full_report`：逐个列出 A_LightGBM 的 5 个种子、B_LSTM 的 5 个种子和 A_Ridge 的全部指标及中位数，缺项即报错。
- 相对 Revision 版，只有 `protocol_eval.py` 改变；yaml、研究子类、评价参照和 dataset 配置的 sha256 都没变；合成数据自检全部 PASS。

## Training Protocol Revision 要点（R01–R06）

- **R01（LightGBM）**：已从源码核验参数传递路径：yaml kwargs → `self.params` → `lgb.train`。
  - 6 个子种子显式设为 seed。真正产生差异的随机过程是分箱抽样和列采样。
  - `bagging_freq` 没有设置，所以 `subsample` 不触发行采样，这与 Alpha158 原配置一致。
  - `num_threads` 实际被强制为 1，yaml 已从 8 改为 1。
- **R02（LSTM）**：numpy 和 torch 在构建网络前播种；batch 打乱用 `np.random`，fit 时会重新播种；不使用 DataLoader；Python random 统一播种；线程数固定为 4；开启确定性算法；逐种子审计结果写入 recorder。
- **R03**：每个种子分别计算全部指标，模型汇总取中位数；B 优于 A 的第 3 条改为「5 个种子 NW t 的中位数 ≥ 2」。
- **R04**：Newey-West 用 Bartlett 核，lag 固定为 20，除以 T，不做修正；与 statsmodels 的结果差 2.2e-16。
- **R05**：非重叠 Rank IC 取 21 个起点、步长 21，只作稳健性诊断。
- **R06**：5 条对齐断言，配合冻结的评价参照（280,736 / 280,384 / 352 / 939 天）；合成数据自检能拦截 5 种错误。
- 本轮没有运行模型，没有计算真实 IC，没有生成 mlruns；EP Forward 未改。

## Training Protocol 要点

- 运行清单共 11 个 Qlib 原生 qrun workflow：A_Ridge 1 个；A_LightGBM 和 B_LSTM 各用种子 0–4，各 5 个。只挂 `SignalRecord` 和 `SigAnaRecord`，不挂 `PortAnaRecord`。
- 超参数：LightGBM 逐字取自 Qlib 的 Alpha158 基准，LSTM 逐字取自 Alpha360 基准，都没有搜参；Ridge 的 `alpha=1.0` 待裁决。
- 批次问题的修复：`LSTMFullEval`（以及 GRU、TCN 的对应子类）让 valid 早停覆盖全部 66,009 行，预测用 `atleast_1d`，并加了 NaN 断言和行数断言；静态校验全部 PASS。
- 预注册的 A/B 比较规则：比较 OOS Rank IC 均值的种子中位数；按种子配对，B 至少 4/5 胜出；Newey-West t ≥ 2。
- 本轮没有实例化或运行任何模型，没有使用 OOS，也没有生成 mlruns。

## Final Data Reconciliation 要点

- OOS 的几个行数都已解释清楚：280,736 是 infer 行数；减去 352 行标签 NaN 得到 280,384 行有效标签；287,036 是把 11-20 至 12-18 尾部 6,300 行（标签未成熟）也算进去的结果。不存在数据不一致。
- A 与 B 在 train、valid、OOS、OOS 尾部各层逐行比较，只在 A 或只在 B 的行数都是 0；标签值、标签有效性逐行相同；OOS 最终评价样本 280,384 行完全相同。
- Batch：原生 `predict` 覆盖全部 valid、OOS 样本；`test_epoch` 用于验证早停，会固定丢弃 9 行（2022-12-01 最后 9 只股票）；修订方案是写研究子类覆写 `test_epoch`，本轮没有改代码。

## Experiment B Architecture Revision 要点

- 实验 B 采用以下架构：Qlib 表达式引擎逐股票按交易日历构建 T-20 到 T 的窗口，共 126 列；交给 `DatasetH`，由 Qlib 原生 LSTM、GRU、TCN 在模型内 reshape 为 21×6。不使用 `MTSDatasetH` 和 `TSDatasetH`。
- 独立张量构建器与 Qlib 原生路径在 712,553 个样本上逐元素对账：原始值最大相对差 5.96e-8，标准化后最大差 5.83e-6，NaN 为 0。
- 3 个 T 日恒定位置的原始值都是 1，经 train 拟合标准化后在所有分段都严格为 0，等价固定零 Mask，21×6 结构保持完整。
- 不采用另外两种方案的原因：
  - `MTSDatasetH` 会静默执行 `nan_to_num`，并且 test 段标签被 learn 处理器改写；
  - `TSDatasetH` 会让 2.60% 的样本需要补 NaN 或前向填充，而且无法按 T 日锚定。
- 实验 A 与 B 的 Universe、信号日期、样本集、标签、切分、处理器和回看长度（20 天）完全一致。两份 Qlib `DatasetH` 配置已落盘并记录 sha256。

## Final Spec Audit 要点

- 实验 A 最终 11 个特征：NaN、Inf、恒定值、完全重复均为 0。有 5 对高相关（0.948 ~ 0.990），只作诊断。
- 截面尺度：已删除的复权成交量水平特征与 Log(factor) 的逐日截面 Spearman 为 −0.624；保留的 11 个特征绝对值都 ≤ 0.110。
- 实验 B 恒定列有 3 个（CLOSE_L00、VOLUME_L00、AMOUNT_L00；上一轮只报了 1 个，本轮更正）。删除后为 123 列，与 `MTSDatasetH(input_size=6)` 不兼容。保留 126 列时可正常构建，batch 形状为 (270, 21, 6)，`nan_to_num` 实际改动 0 格。
- 标准化参数只由 train 拟合，已与手算结果对账；训练标签为 CSRankNorm，评价标签与原始复权收益逐行一致。

约束：Paper=NO、Live=NO。EP Forward 未改（90 个文件前后指纹一致）。未训练、未计算 IC/RankIC、未分层、未回测、未搜参、未启动实验 B。

## Gate 检查项（对照 ChatGPT 修订指令）

| 指令项 | 结果 | 证据 |
|---|---|---|
| 标签复权：口径核实，T+1 开盘与 T+21 收盘使用同一复权基准，给出可复现公式 | 同一基准 PASS；可复现 PASS；外部公司行为核对 UNVERIFIED | `LABEL_ADJUSTMENT_CHECK.json` |
| 特征窗口冻结为 T-20 ~ T | PASS（14 个 A 特征、126 个 B 特征，左扩展均 ≤ 20，右扩展均为 0） | `REVISION_CHECKS.json` → `window_audit` |
| 完整 21 日窗口，不做任何填充 | PASS（Qlib 原生过滤器与手算样本集逐行一致，各 712,553 行） | `strict_window_parity` |
| 停牌与数据源缺失分开 | PASS（不完整窗口全部是「有行但 NaN」；无行情行为 0） | `missing_causes` |
| 删除换手率，不引入新数据源 | PASS | `SPEC_REVISED.md` 第 3 节 |
| 实验 A 按 A1 / A2 / A3 分组，并新增 5 个候选特征 | PASS（共 14 个特征，NaN 和 Inf 均为 0） | `feature_computability.A` |
| 实验 B：标准化、缺失处理、样本对齐规则 | PASS_WITH_NOTES（不采用原生跨行切片，改用 `input_size=6` 模式） | `SPEC_REVISED.md` 第 4 节 |
| 时间切分边界可执行、可审计 | PASS（每个边界隔开 21 个信号日，标签区间不重叠） | `split_bounds` |
| Alpha 评价与交易评价分离 | PASS | `SPEC_REVISED.md` 第 6 节 |

## 关键发现

1. 开盘价和收盘价用同一个复权因子，而且复权基准固定，新数据不会回改历史。证据：
   - 识别出 4,609 个实质除权日，99.98% 是 factor 上升；
   - 复权隔夜跳空的中位数绝对值，除权日 0.43%，普通日 0.36%；原始价在除权日的跳空中位数为 −1.67%；
   - 与 2026-12-16 的数据快照对比，3 只除权股（含 SH600519）的历史价格均未改变。
2. `$volume` 是复权成交量（原始手数 ÷ factor），`$amount` 是原始成交额，单位千元。
3. `$change` 是原始价的收盘涨跌幅，Qlib 回测默认的涨跌停判定就用这个字段。
4. Qlib 滚动算子都是 `min_periods=1`，必须在样本层用 `ExpressionDFilter` 显式要求完整窗口。
5. `MTSDatasetH` 的原生跨行切片模式有三处与修订规则冲突：会做 `nan_to_num`，序列按行相邻而非交易日相邻，并且会补零。

## 产物

| 文件 | 说明 |
|---|---|
| `SPEC_REVISED.md` | 修订后的完整规格 |
| `gate.json` | Gate 判定 |
| `LABEL_ADJUSTMENT_CHECK.json` / `label_adjustment_check_v1.py` | 标签复权核验 |
| `REVISION_CHECKS.json` / `revision_checks_v1.py` | 窗口审计、过滤器对账、缺失分类、切分边界、可计算性 |
| `DATA_FACTS.json` / `data_facts_v1.py` | Phase 0 数据事实 |
| `SPEC_DRAFT.md` | Phase 0 草案（历史） |
| `CHATGPT_RELAY.md` / `CHATGPT_REPLY_01.md` | Phase 0 回传与回复 |
| `CHATGPT_RELAY_REVISION.md` / `CHATGPT_REPLY_02.md` | Phase 1 回传与回复 |
| `FINAL_SPEC.md` / `FINAL_SPEC_AUDIT.json` / `final_spec_audit_v1.py` | Phase 1b 最终规格与审计 |
| `gate_revision.json` | Phase 1 Gate 存档 |
| `CHATGPT_RELAY_FINAL_AUDIT.md` / `CHATGPT_REPLY_03.md` | Phase 1b 回传与回复 |
| `gate_final_audit.json` | Phase 1b Gate 存档 |
| `EXPB_ARCHITECTURE.md` / `EXPB_ARCHITECTURE_AUDIT.json` / `expb_architecture_audit_v1.py` | Phase 1c 架构规格与审计 |
| `experiment_A_dataset_config.json` / `experiment_B_dataset_config.json` | 实验 A、B 的 Qlib DatasetH 配置（冻结候选，sha256 见 `gate.json`） |
| `CHATGPT_RELAY_EXPB_ARCH.md` / `CHATGPT_REPLY_04.md` | Phase 1c 回传与回复 |
| `gate_expb_arch.json` | Phase 1c Gate 存档 |
| `FINAL_DATA_RECONCILIATION.md` / `FINAL_DATA_RECONCILIATION.json` / `final_data_reconciliation_v1.py` | Phase 1d 数据对账 |
| `CHATGPT_RELAY_DATA_RECON.md` / `CHATGPT_REPLY_05.md` | Phase 1d 回传与回复 |
| `gate_data_recon.json` | Phase 1d Gate 存档 |
| `TRAINING_PROTOCOL.md` / `research_models.py` / `build_protocol_configs_v1.py` / `workflows/*.yaml` | Phase 2 训练协议草案、研究子类、qrun 配置 |
| `PROTOCOL_STATIC_CHECKS.json` / `PROTOCOL_FINGERPRINTS.json` | Phase 2 静态校验与指纹 |
| `CHATGPT_RELAY_PROTOCOL.md` / `CHATGPT_REPLY_06.md` | Phase 2 回传与回复 |
| `TRAINING_PROTOCOL_v0.md` / `PROTOCOL_*_v0.json` / `workflows_v0/` / `gate_protocol_v0.json` | Phase 2 v0 存档 |
| `protocol_eval.py` | 评价指标定义与 R06 对齐断言 |
| `oos_eval_reference.csv.gz` / `OOS_EVAL_REFERENCE.json` / `build_oos_eval_reference_v1.py` | 冻结的 OOS 评价参照（只含标签与有效性，不含预测） |
| `PROTOCOL_SELFTEST.json` / `protocol_selftest_v1.py` | 合成数据自检 |
| `CHATGPT_RELAY_PROTOCOL_REVISION.md` / `CHATGPT_REPLY_07.md` | Phase 2b 回传与回复 |
| `TRAINING_PROTOCOL_v1rev.md` / `PROTOCOL_*_v1rev.json` / `protocol_eval_v1rev.py.txt` / `gate_protocol_revision.json` | Phase 2b 存档 |
| `CHATGPT_RELAY_FINAL_CLARIFICATION.md` / `CHATGPT_REPLY_08.md` | Phase 2c 回传与冻结裁决 |
| `FROZEN_PROTOCOL_MANIFEST.json` / `freeze_protocol_v1.py` | 冻结清单与校验脚本 |
| `CHATGPT_RELAY_FREEZE_RECORD.md` / `CHATGPT_REPLY_09.md` | 冻结落盘回传与审查 |
| `TRAINING_EXECUTION_REVIEW_FACTS.md` / `CHATGPT_REPLY_10.md` / `CHATGPT_RELAY_OOS_ACCEPTANCE.md` / `CHATGPT_REPLY_11.md` | 训练执行授权审查与授权 |
| `run_training_11_tasks.sh` / `RUN_LOG.jsonl` / `run_logs/` / `mlruns/` | 训练执行器、事件日志、qrun 日志、Qlib recorder |
| `evaluate_frozen_runs_v1.py` / `FROZEN_RUN_RESULTS.json` | 运行后核验、R06、完整报告 |
| `CHATGPT_RELAY_TRAINING_RESULTS.md` / `CHATGPT_REPLY_12.md` | 训练结果回传与裁决（ALPHA_EVALUATION_COMPLETED_PASS_WITH_LIMITATIONS） |
| `ALPHA_EVALUATION_ARCHIVE.md` | Alpha 评价归档（有效与被排除的 recorder、工程修复、限制） |
| `EVAL_TOOL_ENGINEERING_FIX.json` / `evaluate_frozen_runs_v1_before_fix.py.txt` | 评价工具工程修复记录（修复前后指纹） |
