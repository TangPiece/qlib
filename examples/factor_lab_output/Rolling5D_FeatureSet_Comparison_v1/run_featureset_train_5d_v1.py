"""
Rolling5D 特征集对比（周度，探索性，用户授权）：复用 Rolling21D_FeatureSet_Comparison_v1 的训练器，只改 3 处：
- 标签：Ref($close, -5) / Ref($open, -1) - 1（次日开盘买入、持有到第 5 个交易日收盘）
- 实验名与输出目录：本包独立 mlruns / RUN_LOG.jsonl / research_models.py 拷贝
其余（Universe 与过滤、切分、处理器、5 个特征集×模型、超参数、seed 0–4）与 21D 版完全相同。
train 截止 2021-12-02 与 valid 起点 2022-01-04 间隔 > 5 个交易日，5 日标签不跨段泄漏。
Paper = NO，Live = NO，不改 EP Forward。

运行（qlib 仓库根目录）：
    .venv/bin/python examples/factor_lab_output/Rolling5D_FeatureSet_Comparison_v1/run_featureset_train_5d_v1.py --job lgb
    .venv/bin/python examples/factor_lab_output/Rolling5D_FeatureSet_Comparison_v1/run_featureset_train_5d_v1.py --job lstm --torch-threads 4
"""

import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parent / "Rolling21D_FeatureSet_Comparison_v1"))
import run_featureset_train_v1 as base  # noqa: E402

# 只覆盖模块级常量；base 内各函数运行时读取这些全局名
base.OUT = OUT
base.EXP = "Rolling5D_FeatureSet_Comparison_v1"
base.LABEL = (["Ref($close, -5) / Ref($open, -1) - 1"], ["LABEL0"])

if __name__ == "__main__":
    base.main()
