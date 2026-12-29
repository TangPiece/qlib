# REPORT — Rolling21D_VolPrice_Incremental_Value_Protocol_Design_v1

状态：DESIGN_COMPLETED_WITH_BLOCKING_METHOD_FINDING_G2；冻结 = FALSE；执行授权 = FALSE。

## 交付

| 交付项 | 文件 |
|---|---|
| 研究问题、数据来源、recorder 清单、IV-01~05 规格、NW/非重叠/年度、G0–G4、限制、禁止、变更边界 | INCREMENTAL_VALUE_PROTOCOL.md |
| 统计定义代码（未在真实数据上运行） | iv_eval.py |
| 合成自检 + 方法论审查 | iv_selftest_v1.py → IV_SELFTEST.json |
| IV-01 数据可用性审计（无指标） | iv_data_audit_v1.py → IV_DATA_AUDIT.json |
| sha256 清单 | IV_DESIGN_MANIFEST.json |
| 执行授权申请模板 | IV_EXECUTION_AUTHORIZATION_TEMPLATE.md |

## 结果

- IV-01 数据可用性：PASS（6 recorder R06 通过；LSTM 5 seed 键 / 标签与 Ridge 逐行一致；280,384 行 / 939 日；n 294/299/300）。
- G1 实现自检：PASS（闭式 vs lstsq 2.8e-16；恒等式 4.3e-17；并列平均秩正确）。
- G2 原定义方法论审查：ΔR² 逐日恒 ≥ 0、零假设期望 ≈ 1/(n−2) = 0.00337；6 个零假设场景 G2 通过率均为 100%。
- 条件 RankIC 三条件规则：Alpha 量级零假设通过率 0–9%；Ridge 强预测力压力场景 89%（百分位秩）；正态分数秩 ≤ 2%。

## 核验

- Alpha 冻结清单 --verify ok；FROZEN_RUN_RESULTS.json sha256 b286ee97… 未变；protocol_eval.py fc099797… 未变。
- EP Forward 90 文件 sha 校验通过。
- 未训练、未生成预测、未在真实 OOS 上计算 ΔR² / 条件 RankIC。
