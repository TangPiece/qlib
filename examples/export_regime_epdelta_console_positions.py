#!/usr/bin/env python3
"""把 EPDELTA REGIME 样本外持仓写进模型训练控制台「历史训练结果」。

规则与新实验包相同：切换条件不变，A 用 EP_Qlib_Delta，B 用 VWAP_MOM。
最大回撤卡片用账户净值高点回落。IC 四项取自 CONSOLE_NONTRAIN_IC_BACKFILL_01（A 臂 EP、B 臂 VWAP_MOM 逐日拼接）。
Paper=NO，Live=NO，不改 EP Forward，不重写研究包 JSON，不改原 REGIME 列表项。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import List

import pandas as pd

_EXAMPLES = Path(__file__).resolve().parent
_BENCH = _EXAMPLES / "benchmarks" / "LightGBM"
for _p in (str(_EXAMPLES), str(_BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import export_low_close_vwap_dev_console_positions as cvd_exp  # noqa: E402
import pit_turnover_audit_01 as base  # noqa: E402
import regime_index_mom_volfilter_vwapmom_closevwapdev_63d_csi300_oos_01 as regime  # noqa: E402
import regime_index_mom_volfilter_vwapmom_epdelta_63d_csi300_oos_01 as epdelta  # noqa: E402
from console_strategy_identity import stamp_payload  # noqa: E402
from console_nontrain_ic import load_backfill_ic  # noqa: E402
from export_positions_view import (  # noqa: E402
    DEFAULT_INDUSTRY_MAP,
    NAME_MAP_PATH,
    load_industry_intervals,
    load_or_build_name_map,
)

OUT_DIR = _EXAMPLES / "console" / "data" / "runs"
PUBLISHED = epdelta.OUT


def _write(exp_name: str, stats: dict, bench: pd.Series, days: List[dict]) -> Path:
    """写成控制台能扫到的 *_positions.json。净值先换成相对期初。"""
    shown = dict(stats)
    shown["nav"] = stats["nav"] / float(stats["initial_cash"])
    metrics = cvd_exp._metrics_account_mdd(shown, bench, {})
    payload = {
        "exp_name": exp_name,
        "recorder_id": None,
        # 列表接口只扫 JSON 开头，身份字段必须靠前。
        "strategy_kind": "rule",
        "strategy_id": "regime_index_mom_volfilter_vwapmom_epdelta_63d",
        "start": days[0]["date"] if days else "",
        "end": days[-1]["date"] if days else "",
        "first_account_value": days[0]["account_value"] if days else None,
        "last_account_value": days[-1]["account_value"] if days else None,
        "metrics": {k: v for k, v in metrics.items() if k != "yearly"},
        "yearly_excess": metrics["yearly"],
        "days": days,
        "paper": False,
        "live": False,
    }
    # 加入列表时标明规则策略，避免和训练模型或原 REGIME 混用身份。
    stamp_payload(payload, exp_name)
    # 重导时带上已回填的 IC 四项；证据缺失则保持空，不现场估算。
    payload["metrics"].update(load_backfill_ic(payload["strategy_id"]))
    path = OUT_DIR / f"{exp_name}_positions.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    ewc = payload["metrics"]["port"]["excess_with_cost"]
    print(
        f"wrote {path.name} days={len(days)} "
        f"final={payload['last_account_value']} excess={ewc['annualized_return']} "
        f"account_mdd={ewc['max_drawdown']}",
        flush=True,
    )
    return path


def main() -> None:
    """导出 EPDELTA REGIME 的 10 万、20 万两条样本外持仓。"""
    before = base.snapshot_forward()
    name_map = load_or_build_name_map(NAME_MAP_PATH)
    intervals = load_industry_intervals(DEFAULT_INDUSTRY_MAP)
    prepared = epdelta.prepare_oos_inputs()
    published = {}
    for label in ("100k", "200k"):
        path = PUBLISHED / f"portfolio_oos_{label}.json"
        if path.is_file():
            published[label] = json.loads(path.read_text(encoding="utf-8"))["final_asset"]
    for capital, tag in ((100_000.0, "100k"), (200_000.0, "200k")):
        stats = regime._run_book(
            capital,
            prepared["oos_days"],
            prepared["plans"],
            prepared["active_factor"],
            prepared["raw_open"],
            prepared["raw_close"],
            record_books=True,
        )
        expected = published.get(tag)
        if expected is not None and abs(float(stats["final_asset"]) - float(expected)) > 0.05:
            raise SystemExit(
                f"{tag} final {stats['final_asset']} != published {expected}"
            )
        days = cvd_exp.exp._days_payload(stats["books"], name_map, intervals)
        _write(
            f"REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_OOS_{tag}",
            stats,
            prepared["bench_oos"],
            days,
        )
    after = base.snapshot_forward()
    if before != after:
        raise SystemExit("EP Forward 指纹变化，已中止")
    print("forward_unchanged True", flush=True)


if __name__ == "__main__":
    main()
