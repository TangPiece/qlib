#!/usr/bin/env python3
"""控制台持仓页的非训练策略说明。

只描述已登记的规则 / CTA / EP 策略，不给 Qlib 训练模型加说明。
切换策略的当前阶段按持仓页选择日（成交日）对齐决策日志，不改预测脚本。
Paper=NO，Live=NO，不改 EP Forward。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from console_strategy_identity import infer_identity, is_nontrain, kind_label, resolve_identity

_EXAMPLES = Path(__file__).resolve().parent
_FACTOR_LAB = _EXAMPLES / "factor_lab_output"
_RUNS = _EXAMPLES / "console" / "data" / "runs"

# 原 REGIME 与 EPDELTA 实验各自一份决策日志，切换日必须读自己的包。
_REGIME_REPORTS = {
    "regime_index_mom_volfilter_63d": (
        _FACTOR_LAB
        / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_CLOSEVWAPDEV_63D_CSI300_OOS_01"
        / "regime_report.json"
    ),
    "regime_index_mom_volfilter_vwapmom_epdelta_63d": (
        _FACTOR_LAB
        / "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D_CSI300_OOS_01"
        / "regime_report.json"
    ),
}

_SWITCH_RULE = (
    "指数 63 日动量 > 0 且 63 日波动 < 252 日波动 → 下一期用 B；"
    "否则用 A。252 日窗口不足或字段非有限时用 A。"
)

# 各 strategy_id 的冻结说明。字段给持仓页直接展示，不写本地路径。
_BRIEFS: Dict[str, Dict[str, Any]] = {
    "low_vol_21d": {
        "title": "LOW_VOL_21D",
        "summary": "CSI300 PIT 低波动规则：21 日收益波动越低越好，调仓日取 Top10 等权。",
        "lines": [
            "因子：-1 * Std($adjclose / Ref($adjclose, 1) - 1, 21)",
            "宇宙：CSI300 PIT；Top10 等权；21 个交易日调仓",
            "成交：T 收盘出信号，T+1 开盘成交；COST_V1",
            "不是 Qlib 训练模型，预测只走本策略自己的因子。",
        ],
        "switches": False,
    },
    "low_range_21d": {
        "title": "LOW_RANGE_21D",
        "summary": "CSI300 PIT 低振幅规则：21 日平均振幅越低越好，调仓日取 Top10 等权。",
        "lines": [
            "因子：-1 * Mean(($high - $low) / $close, 21)",
            "宇宙：CSI300 PIT；Top10 等权；21 个交易日调仓",
            "成交：T 收盘出信号，T+1 开盘成交；COST_V1",
            "不是 Qlib 训练模型，预测只走本策略自己的因子。",
        ],
        "switches": False,
    },
    "low_close_vwap_dev_21d": {
        "title": "LOW_CLOSE_VWAP_DEV_21D",
        "summary": "CSI300 PIT 收盘相对 VWAP 偏离规则：21 日平均绝对偏离越小越好。",
        "lines": [
            "因子：-1 * Mean(Abs($close / $vwap - 1), 21)，min_periods=15",
            "宇宙：CSI300 PIT；Top10 等权；21 个交易日调仓",
            "成交：T 收盘出信号，T+1 开盘成交；COST_V1",
            "这也是原 REGIME 策略的子策略 A。",
        ],
        "switches": False,
    },
    "low_upper_shadow_21d": {
        "title": "LOW_UPPER_SHADOW_21D",
        "summary": "CSI300 PIT 上影线规则：21 日平均上影线比例越低越好。",
        "lines": [
            "因子：-1 * Mean(($high - $close) / $close, 21)，min_periods=15",
            "宇宙：CSI300 PIT；Top10 等权；21 个交易日调仓",
            "成交：T 收盘出信号，T+1 开盘成交；COST_V1",
            "不是 Qlib 训练模型，预测只走本策略自己的因子。",
        ],
        "switches": False,
    },
    "regime_index_mom_volfilter_63d": {
        "title": "REGIME_INDEX_MOM_VOLFILTER_63D",
        "summary": "指数动量+波动过滤切换：A=LOW_CLOSE_VWAP_DEV，B=VWAP 动量。",
        "lines": [
            "宇宙：CSI300 PIT；Top10 等权；21 个交易日调仓",
            "成交：T 收盘出信号，T+1 开盘成交；COST_V1",
            "非调仓日继续持有本期子策略已经买进的仓。",
        ],
        "switches": True,
        "switch_rule": _SWITCH_RULE,
        "arms": {
            "A": {
                "name": "LOW_CLOSE_VWAP_DEV",
                "detail": "因子 -1 * Mean(Abs($close / $vwap - 1), 21)，min_periods=15；选偏离最小的 Top10。",
            },
            "B": {
                "name": "VWAP_MOM",
                "detail": "因子 $vwap / Ref($vwap, 21) - 1；选 21 日 VWAP 动量最大的 Top10。",
            },
        },
    },
    "regime_index_mom_volfilter_vwapmom_epdelta_63d": {
        "title": "REGIME_INDEX_MOM_VOLFILTER_VWAPMOM_EPDELTA_63D",
        "summary": "同一套指数切换，但 A 换成 EP_Qlib_Delta；B 仍是 VWAP 动量。这是独立实验，不替换原 REGIME。",
        "lines": [
            "宇宙：CSI300 PIT；Top10 等权；21 个交易日调仓",
            "成交：T 收盘出信号，T+1 开盘成交；COST_V1",
            "A 日当场重算 EP，不读 EP_Qlib_Delta 持仓文件。",
        ],
        "switches": True,
        "switch_rule": _SWITCH_RULE,
        "arms": {
            "A": {
                "name": "EP_Qlib_Delta",
                "detail": "EP 分数 Top10 等权；宇宙=CSI300 PIT ∩ 未停牌 ∩ 有限 EP。",
            },
            "B": {
                "name": "VWAP_MOM",
                "detail": "因子 $vwap / Ref($vwap, 21) - 1；与原 REGIME 的 B 相同。",
            },
        },
    },
    "cta_etf_trend_v1": {
        "title": "CTA_ETF_TREND_V1",
        "summary": "四只商品/黄金 ETF 的 MA20/MA60 趋势跟随，只做多。",
        "lines": [
            "宇宙：159980.SZ、159981.SZ、159985.SZ、518880.SH",
            "信号：MA20 > MA60 持有，否则空仓；T 收盘信号，T+1 开盘成交",
            "资金 100 万，单标的目标权重 25%",
            "不是 Qlib 训练模型，预测只走本策略自己的均线规则。",
        ],
        "switches": False,
    },
    "cta_etf_trend_v2_lowvol": {
        "title": "CTA_ETF_TREND_V2_LOWVOL",
        "summary": "在 v1 均线趋势上加低波动入场过滤；卖出仍只看趋势死叉。",
        "lines": [
            "宇宙与 v1 相同：四只商品/黄金 ETF",
            "买入必须同时满足 trend 与 lowvol；持仓后只在 MA20/MA60 死叉时卖出",
            "低波动阈值只用 T-1 及以前的 252 个有效 RV20 中位数",
            "不是 Qlib 训练模型，预测只走本策略自己的入场/出场规则。",
        ],
        "switches": False,
    },
    "ep_qlib_delta": {
        "title": "EP_Qlib_Delta",
        "summary": "EP 分数 Top10 等权，调仓日把现仓差额换到当日目标名单。",
        "lines": [
            "信号：PIT 可用的 EP；Top10 等权",
            "换仓：Delta，目标名单外的卖掉，新进的买进",
            "21 个交易日网格调仓；非调仓日继续持有",
            "不是 Qlib 训练模型，预测只走本策略自己的 EP 分数。",
        ],
        "switches": False,
    },
    "ep_qlib_topk": {
        "title": "EP_Qlib_Topk",
        "summary": "同一套 EP 分数，但按 TopkDropout 换仓：topk=10，每期最多丢掉 2 只。",
        "lines": [
            "信号：PIT 可用的 EP",
            "换仓：TopkDropout topk=10 / n_drop=2，不是整组换成当日 Top10",
            "21 个交易日网格调仓；非调仓日继续持有",
            "不是 Qlib 训练模型，预测只走本策略自己的 EP 分数。",
        ],
        "switches": False,
    },
    "triple_sleeve_diagnostic": {
        "title": "三腿诊断组合",
        "summary": "白马 15% / ETF 35% / 小市值 50% 独立资金。本条是 399101 月度历史成分 last-asof 诊断，不是正式 HIST。",
        "lines": [
            "白马与 ETF 复用正式 HIST 已实现净值；小市值按信号日可用的最近一张月度成分快照选股，不是日频 PIT",
            "正式 HIST 因 399101 PIT 缺失仍为 FAIL；本条不得写成 PIT 已修复或正式三腿结论",
            "窗口 2021-10-15 ~ 2026-11-12；信号 T 收盘，成交 T+1 开盘；COST_V1",
            "截面 IC 不适用。不提供下一交易日预测。Paper=NO，Live=NO。",
        ],
        "switches": False,
    },
    "triple_sleeve_2006_diagnostic": {
        "title": "三腿 2006 长窗诊断",
        "summary": "白马 15% / ETF 35% / 小市值 50% 独立资金。本条是 2006 起长窗非正式诊断，不是正式 HIST。",
        "lines": [
            "白马、ETF、小市值均按本包 2006 长窗重跑，不复用 2021 起点旧净值",
            "小市值宇宙为 399101 月度 last-asof，不是日频 PIT；正式 HIST 与 pit_399101 仍为 FAIL",
            "ETF 为已上市扩张池：只在当日已有前复权收盘且满 25 日的原 5 只里取动量第 1；未上市持现金",
            "窗口 2006-01-04 ~ 2026-11-12；信号 T 收盘，成交 T+1 开盘；COST_V1",
            "截面 IC 不适用。不提供下一交易日预测。Paper=NO，Live=NO。",
        ],
        "switches": False,
    },
}


def _read_json(path: Path) -> Optional[dict]:
    """读 JSON；文件不存在返回 None。"""
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _compact_decisions(raw: Sequence[dict]) -> List[Dict[str, Any]]:
    """决策日志只保留持仓页需要的字段。"""
    out: List[Dict[str, Any]] = []
    for row in raw or []:
        if not isinstance(row, dict):
            continue
        selected = str(row.get("selected_strategy") or "").strip().upper()
        exec_date = str(row.get("exec_date") or "").strip()
        signal_date = str(row.get("signal_date") or "").strip()
        if selected not in {"A", "B"} or not exec_date:
            continue
        item = {
            "signal_date": signal_date,
            "exec_date": exec_date,
            "selected_strategy": selected,
            "index_mom_63d": row.get("index_mom_63d"),
            "index_vol_63d": row.get("index_vol_63d"),
            "index_vol_252d": row.get("index_vol_252d"),
            "regime_window_missing": bool(row.get("regime_window_missing")),
        }
        out.append(item)
    out.sort(key=lambda d: d["exec_date"])
    return out


def load_regime_decisions(strategy_id: str) -> List[Dict[str, Any]]:
    """读取该切换策略自己的冻结决策日志。缺文件则空列表。"""
    path = _REGIME_REPORTS.get(strategy_id)
    if path is None:
        return []
    payload = _read_json(path) or {}
    return _compact_decisions(payload.get("regime_decision_log") or [])


def _live_overlay(exp_name: str) -> Optional[Dict[str, Any]]:
    """若本实验已有预测信号，取出其中的 regime，供日志末日之后的阶段使用。"""
    safe = str(exp_name or "").replace("/", "_")
    payload = _read_json(_RUNS / f"{safe}_live_signal.json")
    if not payload:
        return None
    selected = str(payload.get("regime") or "").strip().upper()
    if selected not in {"A", "B"}:
        return None
    return {
        "selected_strategy": selected,
        "signal_date": str(payload.get("regime_signal_date") or payload.get("signal_date") or ""),
        "exec_date": str(payload.get("execute_date") or ""),
        "source": "live_signal",
    }


def resolve_stage(
    decisions: Sequence[Dict[str, Any]],
    asof: str,
    live: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """按成交日 asof 判定当前阶段用的子策略。

    持仓页选择日是成交日，因此取最后一条 exec_date <= asof 的决策。
    若 asof 早于首期执行日，标明尚未进入首期。
    日志之后若 live_signal 的执行日已到且信号日更新，则改用预测结果。
    """
    asof = str(asof or "").strip()
    current = None
    upcoming = None
    for row in decisions:
        if row["exec_date"] <= asof:
            current = row
        elif upcoming is None:
            upcoming = row
            break
    source = "decision_log"
    if live and live.get("exec_date") and live["exec_date"] <= asof:
        live_sig = str(live.get("signal_date") or "")
        cur_sig = str((current or {}).get("signal_date") or "")
        if current is None or live_sig > cur_sig:
            current = {
                "signal_date": live_sig,
                "exec_date": live.get("exec_date"),
                "selected_strategy": live.get("selected_strategy"),
                "index_mom_63d": None,
                "index_vol_63d": None,
                "index_vol_252d": None,
                "regime_window_missing": False,
            }
            source = "live_signal"
    if current is None:
        return {
            "asof": asof,
            "pending": True,
            "selected_strategy": (upcoming or {}).get("selected_strategy"),
            "signal_date": (upcoming or {}).get("signal_date"),
            "exec_date": (upcoming or {}).get("exec_date"),
            "source": source if upcoming else "none",
            "index_mom_63d": (upcoming or {}).get("index_mom_63d"),
            "index_vol_63d": (upcoming or {}).get("index_vol_63d"),
            "index_vol_252d": (upcoming or {}).get("index_vol_252d"),
            "regime_window_missing": bool((upcoming or {}).get("regime_window_missing")),
        }
    return {
        "asof": asof,
        "pending": False,
        "selected_strategy": current.get("selected_strategy"),
        "signal_date": current.get("signal_date"),
        "exec_date": current.get("exec_date"),
        "source": source,
        "index_mom_63d": current.get("index_mom_63d"),
        "index_vol_63d": current.get("index_vol_63d"),
        "index_vol_252d": current.get("index_vol_252d"),
        "regime_window_missing": bool(current.get("regime_window_missing")),
    }


def brief_payload(exp_name: str, asof: Optional[str] = None) -> Dict[str, Any]:
    """组装持仓页说明。训练模型 show=false。asof 有值时附带当前阶段。"""
    name = str(exp_name or "").strip()
    pos = _read_json(_RUNS / f"{name.replace('/', '_')}_positions.json")
    kind, strategy_id = resolve_identity(name, pos if isinstance(pos, dict) else None)
    if not kind:
        kind, strategy_id = infer_identity(name)
    payload: Dict[str, Any] = {
        "show": False,
        "exp_name": name,
        "strategy_kind": kind,
        "strategy_id": strategy_id,
        "kind_label": kind_label(kind),
        "paper": False,
        "live": False,
    }
    if not is_nontrain(kind, strategy_id) or strategy_id not in _BRIEFS:
        return payload
    brief = _BRIEFS[strategy_id]
    payload.update(
        {
            "show": True,
            "title": brief["title"],
            "summary": brief["summary"],
            "lines": list(brief.get("lines") or []),
            "switches": bool(brief.get("switches")),
        }
    )
    if brief.get("switches"):
        decisions = load_regime_decisions(strategy_id)
        live = _live_overlay(name)
        payload["switch_rule"] = brief.get("switch_rule")
        payload["arms"] = brief.get("arms") or {}
        payload["decisions"] = decisions
        payload["live_stage"] = live
        payload["decision_log_ok"] = bool(decisions)
        if asof:
            payload["stage"] = resolve_stage(decisions, asof, live)
    return payload
