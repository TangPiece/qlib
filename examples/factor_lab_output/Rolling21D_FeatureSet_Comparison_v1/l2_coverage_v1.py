"""只读审计：L2 日频因子在 CSI300 PIT 成分股上的逐年非缺失率。

Qlib 表达式引擎用多进程，脚本必须以文件运行并放在 __main__ 保护下（macOS spawn）。
输出 L2_COVERAGE.json，供特征集对比实验判断 L2 是否覆盖完整训练窗口。
"""

import json
from pathlib import Path

import qlib
from qlib.data import D

OUT = Path(__file__).resolve().parent / "L2_COVERAGE.json"
START, END = "2017-01-03", "2026-11-19"


def main():
    qlib.init(provider_uri="~/.qlib/qlib_data/cn_data", region="cn")
    feat_dir = Path("~/.qlib/qlib_data/cn_data/features/sh600519").expanduser()
    # 全部 l2_* 字段名（以 sh600519 的 bin 为准）
    l2_fields = sorted(p.name.split(".")[0] for p in feat_dir.glob("l2_*.day.bin"))
    df = D.features(D.instruments("csi300"), ["$close"] + [f"${f}" for f in l2_fields], start_time=START, end_time=END)
    df.columns = [c.lstrip("$") for c in df.columns]
    # 只在有行情（close 非空）的样本上统计 L2 覆盖
    df = df[df["close"].notna()]
    year = df.index.get_level_values("datetime").year
    cov = df[l2_fields].notna().groupby(year).mean()
    out = {
        "rows_with_close": int(len(df)),
        "n_l2_fields": len(l2_fields),
        "coverage_by_year_median_over_fields": cov.median(axis=1).round(4).to_dict(),
        "coverage_by_year_min_over_fields": cov.min(axis=1).round(4).to_dict(),
        "worst_fields_overall": df[l2_fields].notna().mean().sort_values().head(10).round(4).to_dict(),
    }
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    print(json.dumps(out, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
