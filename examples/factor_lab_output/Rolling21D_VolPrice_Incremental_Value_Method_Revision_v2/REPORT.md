# REPORT — Rolling21D_VolPrice_Incremental_Value_Method_Revision_v2

状态：COMPLETED_METHOD_NOT_QUALIFIED；ORIGINAL_G2 = REJECTED；真实 OOS 增量指标未计算；冻结 = FALSE；执行授权 = FALSE。

- 方法定义：`iv_methods_v2.py`（7 个候选：ΔR²、百分位 / 正态分数秩 × 线性 / 三次多项式条件化 × 样本内 / 5 折交叉拟合）
- 模拟：`iv_method_sim_v2.py` → `IV_METHOD_SIM_V2.json`、`sim_v2.log`（15 个零假设 × 200 次，4 个备择 × 100 次，用时 817 s）
- 结论文档：`METHOD_REVISION_V2.md`
- 清单：`IV_METHOD_REVISION_V2_MANIFEST.json`

要点：
1. 预设资格（每个零假设场景误判率 ≤ 0.05）下无合格候选。
2. 线性条件化在 Ridge 共同非线性零假设下误判率 1.00；三次多项式修复 quad 型，但 relu 型下误判率 0.09–1.00（视汇总规则）。
3. 交叉拟合未改善误判率。
4. 重叠标签下 NW lag 20 的 t 标准差 1.13–1.16，双侧 5% 经验水平 7.4%–10.7%。
5. 5 seed 方向强相关：零假设下 ≥4 seed 为正的比例为 0.325。

核验：Alpha 冻结清单 --verify ok；protocol_eval / FROZEN_RUN_RESULTS / 参照 sha256 未变；EP Forward 90 文件校验通过；
v2 代码不导入 qlib、不访问 recorder 或参照文件。
