#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S005 成本压力：只把滑点从 0.1% 改为 0.2%，不改信号参数。

结果写到独立目录，不覆盖原 S005 落盘。Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
from pathlib import Path

import deepseek_etf_ma_cross_v1 as base
import deepseek_etf_xs_trend_lowvol_v1 as s005
import deepseek_etf_dc_atr_v1 as dc

OUT = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Zhipu_REGIME_SELECT_DIAG_v1")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    base.SLIP = 0.002  # 仅执行假设：买卖滑点加倍
    calendar = base.load_calendar()
    hs300 = base.load_hs300_close(calendar)
    missing = []
    master, miss_m = base.load_master()
    missing.extend(miss_m)
    unadj, adj = base.load_bars(set(calendar), missing)
    static = base.classify_static(master, set(unadj["ts_code"].unique()))
    panels, first_valid, last_valid, cal_idx, _ = base.build_panels(unadj, adj, calendar, static)
    dc.attach_adj_ohlc(panels, dc.load_adj_ohlc(set(calendar)))
    tradable_codes = static.loc[static["static_exclude"] == "", "ts_code"].tolist()
    amt60, valid_cnt = base.rolling_amt60(panels, calendar, cal_idx, tradable_codes)
    metrics, _ = s005.run_backtest(
        60, calendar, cal_idx, panels, first_valid, last_valid, static, amt60, valid_cnt, hs300, False
    )
    orig = json.loads((Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_ETF_XS_TREND_LOWVOL_v1") / "metrics.json").read_text())
    out = {
        "paper": "NO",
        "live": "NO",
        "slip": 0.002,
        "full_ann_stress": metrics["full"]["ann_return"],
        "full_ann_orig": orig["full"]["ann_return"],
        "full_ann_diff": metrics["full"]["ann_return"] - orig["full"]["ann_return"],
        "full_sharpe_stress": metrics["full"]["sharpe"],
        "full_mdd_stress": metrics["full"]["max_drawdown"],
        "oos_ann_stress": metrics["out_sample"]["ann_return"],
        "metrics": metrics,
    }
    (OUT / "task3_4_cost_stress.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "metrics"}, ensure_ascii=False, indent=2, default=float))


if __name__ == "__main__":
    main()
