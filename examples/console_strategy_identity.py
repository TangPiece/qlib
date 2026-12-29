#!/usr/bin/env python3
"""控制台策略身份：训练模型与规则/CTA/EP 规则策略分开。

strategy_kind 只负责分流和列表展示；strategy_id 决定用哪套自己的预测规则。
训练导出脚本不改，列表在字段缺失时按实验名推断。
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

# 列表「类型」列的中文标签。
KIND_LABELS = {
    "qlib_train": "训练模型",
    "rule": "规则策略",
    "cta": "CTA",
    "ep_rule": "EP规则",
}

# 实验名前缀 → (strategy_kind, strategy_id)。更长的前缀写在前面。
_PREFIX_MAP: Tuple[Tuple[str, str, str], ...] = (
    ("LOW_VOL_21D_OOS_", "rule", "low_vol_21d"),
    ("LOW_RANGE_21D_OOS_", "rule", "low_range_21d"),
    ("LOW_CLOSE_VWAP_DEV_21D_OOS_", "rule", "low_close_vwap_dev_21d"),
    ("LOW_UPPER_SHADOW_21D_OOS_", "rule", "low_upper_shadow_21d"),
    # 更长的 EPDELTA 前缀必须写在原 REGIME 前面，避免被短前缀误匹配。
    # HIST_2006_2026 前缀必须写在 EPDELTA OOS 前缀之前。
    ("REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_HIST_2006_2026_", "rule", "regime_index_mom_volfilter_vwapmom_epdelta_63d"),
    ("REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_OOS_", "rule", "regime_index_mom_volfilter_vwapmom_epdelta_63d"),
    # 原 REGIME 长窗前缀必须写在 OOS 前缀之前，避免列表身份落到训练模型。
    ("REGIME_INDEX_MOM_VOLFILTER_63D_HIST_2006_2026_", "rule", "regime_index_mom_volfilter_63d"),
    ("REGIME_INDEX_MOM_VOLFILTER_63D_OOS_", "rule", "regime_index_mom_volfilter_63d"),
    ("CTA_ETF_TREND_V2_LOWVOL_OOS", "cta", "cta_etf_trend_v2_lowvol"),
    ("CTA_ETF_TREND_V1_OOS", "cta", "cta_etf_trend_v1"),
    ("EP_Qlib_Delta_", "ep_rule", "ep_qlib_delta"),
    ("EP_Qlib_Topk_", "ep_rule", "ep_qlib_topk"),
    # 三腿诊断组合只展示历史，身份必须落在规则策略，避免被当成训练模型。
    # 2006 长窗前缀单独登记，避免和 2021 月度诊断共用说明。
    ("TripleSleeve_WH_ETF_SC_2006_2026_DIAGNOSTIC_", "rule", "triple_sleeve_2006_diagnostic"),
    ("TripleSleeve_SC_CURRENT_SNAPSHOT_DIAGNOSTIC_", "rule", "triple_sleeve_diagnostic"),
)

NONTRAIN_KINDS = {"rule", "cta", "ep_rule"}


def infer_identity(exp_name: str) -> Tuple[str, Optional[str]]:
    """按实验名推断身份。对不上非训练前缀时视为训练模型。"""
    name = str(exp_name or "").strip()
    for prefix, kind, strategy_id in _PREFIX_MAP:
        if name == prefix or name.startswith(prefix):
            return kind, strategy_id
    return "qlib_train", None


def resolve_identity(
    exp_name: str,
    payload: Optional[Dict] = None,
) -> Tuple[str, Optional[str]]:
    """优先读 positions.json 已写入的字段，缺失再按实验名推断。"""
    kind = None
    strategy_id = None
    if isinstance(payload, dict):
        raw_kind = payload.get("strategy_kind")
        raw_id = payload.get("strategy_id")
        if raw_kind:
            kind = str(raw_kind).strip()
        if raw_id:
            strategy_id = str(raw_id).strip()
    inferred_kind, inferred_id = infer_identity(exp_name)
    if not kind:
        kind = inferred_kind
    if not strategy_id:
        strategy_id = inferred_id
    return kind, strategy_id


def kind_label(kind: str) -> str:
    """列表展示用中文。未知 kind 原样返回。"""
    return KIND_LABELS.get(kind, kind or "训练模型")


def is_nontrain(kind: str, strategy_id: Optional[str]) -> bool:
    """非训练且已登记 strategy_id 才能走规则预测。"""
    return kind in NONTRAIN_KINDS and bool(strategy_id)


# 三腿诊断非正式 HIST，持仓页不得生成下一交易日信号。
NO_LIVE_PREDICT_IDS = {
    "triple_sleeve_diagnostic",
    "triple_sleeve_2006_diagnostic",
}


def live_predict_block_reason(strategy_id: Optional[str]) -> Optional[str]:
    """诊断组合禁止预测时返回原因；其它策略返回 None。"""
    sid = str(strategy_id or "").strip()
    if sid not in NO_LIVE_PREDICT_IDS:
        return None
    return (
        "DIAGNOSTIC_ONLY 三腿诊断组合：399101 PIT 仍 FAIL，正式 HIST 仍为 FAIL，"
        "不提供下一交易日预测。Paper=NO，Live=NO。"
    )


def stamp_payload(payload: dict, exp_name: str) -> dict:
    """导出时写入 strategy_kind / strategy_id。未登记的实验名不打标。不改 days。"""
    kind, strategy_id = infer_identity(exp_name)
    if kind == "qlib_train" or not strategy_id:
        return payload
    payload["strategy_kind"] = kind
    payload["strategy_id"] = strategy_id
    return payload
