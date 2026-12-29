【Cursor 执行完成回传】Rolling21D_VolPrice_Incremental_Value_Protocol_Design_v1

一、最终状态
INCREMENTAL_VALUE_PROTOCOL_DESIGN_STATUS = DESIGN_COMPLETED_WITH_BLOCKING_METHOD_FINDING_G2
INCREMENTAL_VALUE_PROTOCOL_FREEZE_APPROVED = FALSE
INCREMENTAL_VALUE_EXECUTION_AUTHORIZED = FALSE
ALPHA_EVALUATION_UNCHANGED = TRUE（Alpha 冻结清单校验通过；Alpha 结果文件与冻结评价代码 sha256 未变）
PAPER = NO
LIVE = NO
EP_FORWARD = UNCHANGED（90 个文件 sha 校验通过）
PRODUCTION_DB = UNCHANGED
PRODUCTION_PAGE = UNCHANGED
COLLECTORS = UNCHANGED
Market Watch V2.5 observation = PROTECTED
未训练任何模型，未生成新预测，未在真实 OOS 上计算任何 Delta_R2 或 Conditional_RankIC。

二、交付内容
研究问题定义；数据来源与 recorder 清单（A_Ridge 1 个 + B_LSTM seed 0–4 共 5 个，均 FINISHED；中断遗留的 RUNNING recorder 不使用；A_LightGBM 不纳入）；IV-01 对齐规格；IV-02 秩标准化规格；IV-03 ΔR² 方法；IV-04 条件 RankIC 方法；NW / 非重叠 / 年度规格；IV-05 五 seed 汇总规则；G0–G4；研究限制；禁止事项；文件与代码变更边界；sha256 清单（含 6 个 recorder 的 pred / label 工件哈希）；正式执行授权申请模板。

三、冻结规格摘要
IV-01：每个 recorder 用 Alpha 冻结的 R06 对齐函数校验（pred 280,736 行、键唯一、无 NaN、标签与参照逐行一致、无效标签 352、有效 280,384、939 日逐日截面数一致）；Ridge 与各 LSTM seed 有效样本键与标签逐行相同；任一失败即停止。
IV-02：每日在同一有效样本上对标签、Ridge 预测、LSTM 预测取 mid-rank 百分位 (rank_average − 0.5)/n；并列取平均秩；ΔR² 与条件 RankIC 对秩的线性变换不变。
IV-03：每日 OLS 基准 y~1+r、扩展 y~1+r+l，ΔR² = R²_ext − R²_base；闭式 R²_base = ρ_yr²，R²_ext = (ρ_yr² + ρ_yl² − 2ρ_yrρ_ylρ_rl)/(1 − ρ_rl²)。
IV-04：l 与 y 分别对 (1, r) 回归残差的 Pearson 相关 = 偏相关 (ρ_yl − ρ_yrρ_rl)/sqrt((1−ρ_yr²)(1−ρ_rl²))。恒等式 ΔR² = 偏相关² × (1 − R²_base)。
NW / 非重叠 / 年度：直接调用 Alpha 冻结评价函数（Bartlett、lag 20、γ 除以 T、无修正、无预白化；21 起点步长 21；2023–2026，2026 截至 11-19 非完整年度）。
IV-05：5 seed 逐个报告 + 中位数 / 最小 / 最大 / 正向 seed 数 / 年度差异；5 seed 共享同一基准与样本，不视为独立证据。
G2 按指令原文实现，未改动。

四、IV-01 数据可用性审计（已执行，只做对齐与哈希，不含任何指标）
6 个 recorder 全部通过 R06。5 个 LSTM seed 的有效样本键与标签均与 Ridge 逐行相同。共同样本 280,384 行 / 939 日（2023-01-03 至 2026-11-19），每日 n：最小 294、中位 299、最大 300。预测无 NaN，无当日常数预测。当日预测并列：Ridge 0 日；LSTM 各 seed 1–4 日存在并列，每日最多 1 行并列。六个 recorder 的 label 工件哈希相同。

五、G1 实现自检（合成数据）：PASS
闭式 ΔR² / 条件 RankIC 与 numpy lstsq 显式拟合最大差 2.8e-16；恒等式最大差 4.3e-17；向量化路径与模块路径最大差 2.8e-16；并列平均秩正确。

六、方法论审查发现（合成数据，结构同 OOS：939 日 × 每日 299 只 × 5 个 seed，NW 用冻结函数）
生成：y = b·z + γ·u + ε；Ridge = z；LSTM = ρ·z + sqrt(1−ρ²)·(κ·u + sqrt(1−κ²)·v_seed)；γ = 0 即 LSTM 无增量信息。b = 0.05 使 Ridge 日度 Rank IC ≈ 0.047；b = 0.25 为压力场景（Rank IC ≈ 0.23）。
三条件规则均为「5 seed 均值中位数 > 0、≥ 4 seed 均值 > 0、NW t 中位数 ≥ 2」，统计量分别为：R-G2 = 日度 ΔR²（指令原文 G2）；R-CP = 条件 RankIC（百分位秩）；R-CN = 条件 RankIC（正态分数秩，对照）。

通过率（R-G2 / R-CP / R-CN），ΔR² 均值，条件 RankIC 均值（百分位）：
零假设 y 纯噪声 ρ=0.6（100 次）：1.00 / 0.00 / 0.00；0.00335；0.00007
零假设 b=0.05 ρ=0.3（100 次）：1.00 / 0.00 / 0.00；0.00334；0.00054
零假设 b=0.05 ρ=0.6（100 次）：1.00 / 0.00 / 0.00；0.00335；0.00096
零假设 b=0.05 ρ=0.9（100 次）：1.00 / 0.02 / 0.00；0.00335；0.00096
零假设压力 b=0.25 ρ=0.6（100 次）：1.00 / 0.89 / 0.01；0.00322；0.00533
零假设 LSTM 含与 y 无关信息 κ=0.7（100 次）：1.00 / 0.09 / 0.02；0.00335；0.00119
备择 γ=0.02（40 次）：1.00 / 1.00 / 1.00；0.00356；0.01416
备择 γ=0.04（40 次）：1.00 / 1.00 / 1.00；0.00406；0.02734

事实：
1. 嵌套 OLS 的 ΔR² 为样本内拟合增量，逐日恒 ≥ 0；零假设期望 ≈ 1/(n−2)（n=299 时 0.00337，模拟 0.00335）；零假设下 ΔR² 为正的日比例 = 1.00，日度波动小，NW t 远高于 2。
2. 指令原文 G2 三条件在全部 6 个零假设场景下通过率 100%，不能区分有无增量信息。
3. 条件 RankIC 有符号；Alpha 量级零假设下 R-CP 通过率 0.00–0.09；Ridge 预测力很强时，对 Ridge 百分位秩的线性条件化不能完全剔除 Ridge 的非线性秩信息，R-CP 通过率 0.89；正态分数秩 R-CN 全部零假设场景通过率 ≤ 0.02；备择场景三者均为 1.00。
4. ΔR² 不含方向信息；条件 RankIC 含方向信息。
5. 以上数字均来自合成数据，与真实 OOS 无关。
因 G2 当前定义不具判别力，本协议未达到冻结条件；本阶段未自行修改 G2。

七、约束
不训练、不生成预测、不改归档 OOS；Alpha 评价不重跑；A_LightGBM 不纳入；Paper = NO；Live = NO；EP Forward 未改。
