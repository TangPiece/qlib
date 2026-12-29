"""非 Qlib 训练策略的 IC 回填结果读取。

数字由 console_nontrain_ic_backfill_01.py 算好并落在研究输出目录；
各导出脚本重导持仓时从这里取，避免重导后卡片又变回空。
只读，不触碰训练模型、mlruns 或 EP Forward。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

_EXAMPLES = Path(__file__).resolve().parent
PACKAGE = "CONSOLE_NONTRAIN_IC_BACKFILL_01"
IC_JSON = _EXAMPLES / "factor_lab_output" / PACKAGE / "ic_backfill.json"
# 卡片只认这四个键，和训练模型 sig_analysis 的展示一致。
CARD_KEYS = ("IC", "ICIR", "Rank IC", "Rank ICIR")


def load_backfill_ic(strategy_id: str) -> Dict[str, Any]:
    """按 strategy_id 取回填结果，返回可直接并入 metrics 的字段。

    @param strategy_id 控制台登记的策略 id（如 regime_index_mom_volfilter_63d）
    @returns 有数时含四个卡片键和 ic_definition；判定不适用时只含 ic_na（原因）；
             文件缺失或未登记时返回空 dict，调用方保持原值。
    """
    if not IC_JSON.is_file():
        return {}
    payload = json.loads(IC_JSON.read_text(encoding="utf-8"))
    row = (payload.get("strategies") or {}).get(strategy_id)
    if not row:
        return {}
    if row.get("ic_na"):
        # 不适用时四项保持空，并带上原因，持仓页据此显示「不适用」。
        out: Dict[str, Any] = {k: None for k in CARD_KEYS}
        out["ic_na"] = row["ic_na"]
        return out
    out = {k: row.get(k) for k in CARD_KEYS}
    out["ic_definition"] = payload.get("definition")
    return out
