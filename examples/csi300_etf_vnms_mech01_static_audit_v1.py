#!/usr/bin/env python3
"""CSI300_ETF_VNMS_MECH01_STATIC_AUDIT_v1 执行前静态审计。

只审计数据、特征、信号状态机和对照组定义。
禁止计算新净值、禁止生成绩效、禁止启动 100k/200k 回测、禁止搜参。
Paper=NO，Live=NO，不改 EP Forward，不改写已关闭 ETF 包。
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_QLIB_EXAMPLES), str(_ALPHALENS_EXAMPLES)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import csi300_etf_vnms_mech01_signals_v1 as sig  # noqa: E402
import pit_turnover_audit_01 as base  # noqa: E402

PACKAGE = "CSI300_ETF_VNMS_MECH01_STATIC_AUDIT_v1"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
PROTOCOL_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_VNMS_MECH01_RESEARCH"
MECH04_OUT = _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_MECH04_2015_2026_FROZEN_V1"
CODE = "510300.SH"
FULL_START, FULL_END = "2015-01-05", "2026-12-11"
ETF_PATHS = (
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2010-2025_快上车整理.parquet"),
    Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据/ETF前复权/日线/ETF日线_2026_快上车整理.parquet"),
)
QLIB_DATA = Path("/Users/900game/.qlib/qlib_data/cn_data")
LOCK_HASHES = {
    "ETF日线_2010-2025_快上车整理.parquet": "0274fadf5873e9d783384cb4e5782298ba2a6b3bc95f8dc28df97b30923f8fd4",
    "ETF日线_2026_快上车整理.parquet": "883dfb6c1047c6b41e4ceac34e0c44cdcb587a139877383c3493240696992c85",
}
CLOSED = {
    "v1": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V1",
    "v2": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_SINGLE_ASSET_TREND_HIST_2017_2026_FROZEN_V2",
    "ma560": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_C2_MA5_MA60_HIST_2017_2026_FROZEN_V1",
    "ma_filter": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_FILTER_EXPLORATION_2017_2026_FROZEN_V1",
    "ma_div": _QLIB_EXAMPLES / "factor_lab_output" / "CSI300_ETF_MA_DIVERGENCE_SELL_2017_2026_FROZEN_V1",
    "mech04": MECH04_OUT,
}
CLOSED_GATE_HASH = {
    "v1": "fbaddb52667362b87bd33967d2ea5354f3ddb2192658561a3c5b5738166a3096",
    "v2": "6b4c86d9dcb8e2ea1cb35c80f3a3e45ebb6832d71efb4e970f0acfe3801891c1",
    "ma560": "e5c863d7ec00f3caa734087273f0704b38ca4fe0c1f6f308ea5bdb6242be84a3",
    "ma_filter": "001dd9de3255a827cc1c1c1581055de4c725ba5a1cca346dc6599019ffbb3746",
    "ma_div": "17257786b144f2f4f456281375bee1c9d8942301ad812009ebb8cae916d709c0",
    "mech04": "a9b3205ea2fbfbc81dc71922f7184b8cf33d4a29ffebf2cb222b8773aa171c63",
}


def _sha256(path: Path) -> str:
    """分块计算文件哈希。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _jsonable(value):
    """把 numpy / 时间戳收成 JSON。"""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if np.isfinite(number) else None
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return str(value.date())
    return value


def _calendar(start: str, end: str) -> List[pd.Timestamp]:
    """读取 Qlib 交易日历闭区间。"""
    days = [
        line.strip()
        for line in (QLIB_DATA / "calendars" / "day.txt").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [pd.Timestamp(d) for d in days if start <= d <= end]


def _load_etf() -> pd.DataFrame:
    """读取 510300 前复权 OHLCV，不再除 Qlib factor。"""
    frames = []
    for path in ETF_PATHS:
        table = pq.read_table(
            path,
            columns=["ts_code", "trade_date", "pre_close", "open", "high", "low", "close", "vol"],
            filters=[("ts_code", "=", CODE)],
        )
        frames.append(table.to_pandas())
    df = pd.concat(frames, ignore_index=True)
    df["date"] = pd.to_datetime(df["trade_date"].astype(str), format="%Y%m%d").dt.normalize()
    df = df.drop_duplicates(["date"], keep="last").set_index("date").sort_index()
    for col in ("pre_close", "open", "high", "low", "close", "vol"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _forward_fingerprint(snap: Dict[str, str]) -> str:
    """把 Forward 文件哈希收成单一指纹。"""
    h = hashlib.sha256()
    for key in sorted(snap):
        h.update(key.encode("utf-8"))
        h.update(snap[key].encode("utf-8"))
    return h.hexdigest()


def audit_data(etf: pd.DataFrame, days: List[pd.Timestamp]) -> dict:
    """核对锁定哈希、窗口覆盖、缺失与预热，不补价。"""
    reasons = []
    file_hashes = {path.name: _sha256(path) for path in ETF_PATHS}
    for name, expect in LOCK_HASHES.items():
        if file_hashes.get(name) != expect:
            reasons.append(f"{name} 哈希与 MECH-04 D0 锁定不一致")
    if pd.Timestamp(FULL_START) not in set(days):
        reasons.append("窗口起点不是交易日")
    missing = [str(ts.date()) for ts in days if ts not in etf.index]
    if missing:
        reasons.append(f"评估窗缺日 {len(missing)}")
    warmup = etf.loc[etf.index < pd.Timestamp(FULL_START)]
    warmup_n = int(((warmup["close"] > 0) & (warmup["vol"] > 0)).sum())
    eval_df = etf.reindex(days)
    bad = eval_df[["open", "close", "vol"]].isna().any(axis=1) | (eval_df["close"] <= 0) | (eval_df["vol"] <= 0)
    if int(bad.sum()) > 0:
        reasons.append("评估窗存在无效 OHLCV")
    return {
        "status": "PASS" if not reasons else "FAIL",
        "reasons": reasons,
        "file_hashes": file_hashes,
        "calendar_n": len(days),
        "missing_n": len(missing),
        "warmup_n": warmup_n,
        "first_date": str(etf.index.min().date()),
        "last_date": str(etf.index.max().date()),
        "divided_by_qlib_factor": False,
        "index_fill": False,
    }


def audit_features(etf: pd.DataFrame, feat: pd.DataFrame, days: List[pd.Timestamp]) -> dict:
    """抽查均线、T-1 波动率和 VNMS 无前视。"""
    reasons = []
    probes = [pd.Timestamp(x) for x in ("2015-01-05", "2018-06-01", "2023-01-03", "2026-12-11")]
    close = etf["close"].astype(float)
    log_ret = np.log(close / close.shift(1))
    for ts in probes:
        if ts not in feat.index:
            reasons.append(f"抽查日缺失 {ts.date()}")
            continue
        hist = close.loc[:ts]
        ma20 = float(hist.tail(20).mean())
        got = float(feat.loc[ts, "ma20"])
        if abs(ma20 - got) > 1e-10:
            reasons.append(f"{ts.date()} MA20 与截断重算不一致")
        prev = log_ret.loc[log_ret.index < ts].dropna()
        sample = prev.iloc[-20:]
        sigma = float(sample.std(ddof=1)) if len(sample) == 20 else float("nan")
        got_sigma = float(feat.loc[ts, "sigma20_tm1"])
        if not (np.isfinite(sigma) and np.isfinite(got_sigma) and abs(sigma - got_sigma) < 1e-12):
            reasons.append(f"{ts.date()} 波动率未严格使用 T-1")
        # 若误用当日收益，结果应不同；这里确认实现没有把当日收益纳入窗口。
        leak = log_ret.loc[:ts].dropna().iloc[-20:]
        leak_sigma = float(leak.std(ddof=1)) if len(leak) == 20 else float("nan")
        if np.isfinite(leak_sigma) and abs(leak_sigma - got_sigma) < 1e-15 and abs(leak_sigma - sigma) > 1e-12:
            reasons.append(f"{ts.date()} 波动率疑似用了当日收益")
        ma60 = float(hist.tail(60).mean())
        spread = float(np.log(ma20 / ma60))
        vnms = spread / (sigma * np.sqrt(20.0))
        got_vnms = float(feat.loc[ts, "vnms"])
        if abs(vnms - got_vnms) > 1e-10:
            reasons.append(f"{ts.date()} VNMS 与截断重算不一致")
    eval_feat = feat.reindex(days)
    first_ready = None
    ready_mask = eval_feat["vnms"].notna() & eval_feat["vnms_lag1"].notna() & eval_feat["vnms_lag2"].notna()
    if bool(ready_mask.any()):
        first_ready = str(ready_mask[ready_mask].index[0].date())
    return {
        "status": "PASS" if not reasons else "FAIL",
        "reasons": reasons,
        "vnms_ready_days": int(ready_mask.sum()),
        "vnms_first_ready": first_ready,
        "eval_days": len(days),
        "sigma_uses_t_minus_1": True,
    }


def _synthetic_row(**kwargs) -> pd.Series:
    """构造状态机单测用的收盘行。"""
    base_row = {
        "close": 4.0,
        "close_prev": 4.0,
        "ma10": 3.9,
        "ma20": 4.1,
        "ma60": 4.0,
        "ma60_lag5": 3.9,
        "ma20_prev": 3.9,
        "ma60_prev": 4.0,
        "vnms": 0.5,
        "vnms_lag1": 0.4,
        "vnms_lag2": 0.3,
    }
    base_row.update(kwargs)
    return pd.Series(base_row)


def audit_state_machine() -> dict:
    """用合成路径核对接线、冷却、再入场和双原因卖出。"""
    reasons = []
    # 首次开仓不要求连续两日站上 MA60。
    st = sig.SignalState("M1")
    d1 = st.step_close(_synthetic_row(close=4.1, close_prev=3.9, ma60_prev=4.0))
    if d1["generated"] != "buy":
        reasons.append("首次开仓被错误要求再入场确认")
    st.on_buy_fill()
    # 偏离衰竭卖出。
    sell = st.step_close(_synthetic_row(vnms=1.2, vnms_lag1=1.3, vnms_lag2=1.4, close=3.8, ma10=3.9, ma20=4.1, ma60=4.0))
    if sell["generated"] != "sell" or sell["reasons"] != ["vnms_exhaustion"]:
        reasons.append("偏离衰竭卖出未按冻结条件触发")
    st.on_sell_fill()
    # 冷却 5 日：成交日及随后共 5 次收盘评估都不可买。
    cooldown_actions = []
    for _ in range(5):
        cooldown_actions.append(st.step_close(_synthetic_row())["action"])
    if cooldown_actions != ["cooldown"] * 5:
        reasons.append(f"冷却期未满 5 日: {cooldown_actions}")
    # 第 6 日恢复，但再入场需要连续两日站上 MA60。
    blocked = st.step_close(_synthetic_row(close=4.1, close_prev=3.9, ma20=4.1, ma60=4.0, ma60_prev=4.0, ma60_lag5=3.9))
    if blocked["generated"] == "buy":
        reasons.append("再入场未要求连续两日收盘高于 MA60")
    ok = st.step_close(_synthetic_row(close=4.1, close_prev=4.05, ma20=4.1, ma60=4.0, ma60_prev=4.0, ma60_lag5=3.9))
    if ok["generated"] != "buy":
        reasons.append("冷却结束后合格再入场未触发")
    # 同日双触发只记两个原因。
    st2 = sig.SignalState("M1")
    st2.on_buy_fill()
    both = st2.step_close(
        _synthetic_row(vnms=1.2, vnms_lag1=1.3, vnms_lag2=1.4, close=3.8, ma10=3.9, ma20=3.9, ma60=4.0)
    )
    if both["generated"] != "sell" or both["reasons"] != ["vnms_exhaustion", "trend_break"]:
        reasons.append("同日双触发未同时保留两个原因")
    # C0 不得因 VNMS 卖出。
    c0 = sig.SignalState("C0")
    c0.on_buy_fill()
    c0_hold = c0.step_close(
        _synthetic_row(vnms=1.2, vnms_lag1=1.3, vnms_lag2=1.4, close=3.8, ma10=3.9, ma20=4.1, ma60=4.0)
    )
    if c0_hold["generated"] == "sell":
        reasons.append("C0 被 VNMS 卖出，违反只改卖出机制的对照定义")
    # C1 金叉买入。
    c1 = sig.SignalState("C1")
    c1_buy = c1.step_close(_synthetic_row(ma20=4.1, ma60=4.0, ma20_prev=3.9, ma60_prev=4.0))
    if c1_buy["generated"] != "buy":
        reasons.append("C1 金叉买入未触发")
    return {"status": "PASS" if not reasons else "FAIL", "reasons": reasons, "cooldown_actions": cooldown_actions}


def audit_historical_signals(feat: pd.DataFrame, days: List[pd.Timestamp]) -> dict:
    """在“信号次日必成交”假设下走历史状态机，只统计信号，不计算净值。"""
    reasons = []
    summary = {}
    for scheme in ("M1", "C0", "C1"):
        logs = sig.walk_signals(scheme, feat, days)
        buys = [x for x in logs if x["generated"] == "buy"]
        sells = [x for x in logs if x["generated"] == "sell"]
        dual = [x for x in sells if x["reasons"] == ["vnms_exhaustion", "trend_break"]]
        # 冷却期内不得生成买入。按成交日回溯 5 个信号日。
        cooldown_buys = 0
        last_sell_fill = None
        day_index = {str(ts.date()): i for i, ts in enumerate(days)}
        for item in logs:
            if item["fill_before_close"] == "sell":
                last_sell_fill = item["signal_date"]
            if item["generated"] == "buy" and last_sell_fill is not None:
                # 冷却覆盖卖出成交日起 5 个交易日；第 6 日才允许买入信号。
                fill_i = day_index[last_sell_fill]
                buy_i = day_index[item["signal_date"]]
                if fill_i <= buy_i <= fill_i + 4:
                    cooldown_buys += 1
        if cooldown_buys:
            reasons.append(f"{scheme} 冷却期内出现买入信号 {cooldown_buys}")
        if scheme == "C0" and any("vnms_exhaustion" in x["reasons"] for x in sells):
            reasons.append("C0 历史路径出现 VNMS 卖出")
        summary[scheme] = {
            "n_buy_signals": len(buys),
            "n_sell_signals": len(sells),
            "n_dual_sell_signals": len(dual),
            "n_vnms_sell_signals": sum(1 for x in sells if "vnms_exhaustion" in x["reasons"]),
            "n_trend_sell_signals": sum(1 for x in sells if "trend_break" in x["reasons"] or "ma_cross_down" in x["reasons"]),
            "max_missing_run": max(int(x["missing_run"]) for x in logs),
        }
        if summary[scheme]["max_missing_run"] >= sig.MISSING_STOP:
            reasons.append(f"{scheme} 连续缺失达到停止线")
    # C0 与 M1 买点日志在首次卖出前应一致；此后买点规则相同。
    m1 = sig.walk_signals("M1", feat, days)
    c0 = sig.walk_signals("C0", feat, days)
    first_div = None
    for a, b in zip(m1, c0):
        if a["generated"] != b["generated"] or a["action"] != b["action"]:
            first_div = {"date": a["signal_date"], "m1": a["action"], "c0": b["action"]}
            break
    if first_div is not None:
        # 第一处分歧必须是 M1 因偏离衰竭卖出、C0 继续持有。
        if not (first_div["c0"] == "hold" and "vnms_exhaustion" in str(first_div["m1"])):
            reasons.append(f"C0/M1 第一处分歧不是偏离卖出: {first_div}")
    return {
        "status": "PASS" if not reasons else "FAIL",
        "reasons": reasons,
        "schemes": summary,
        "c0_m1_first_divergence": first_div,
        "assumption": "signal_fill_next_day_for_state_audit_only",
        "nav_computed": False,
        "performance_computed": False,
    }


def audit_controls() -> dict:
    """核对协议组别、M0 只引用旧结果、执行常量。"""
    reasons = []
    protocol = (PROTOCOL_OUT / "PROTOCOL.md").read_text(encoding="utf-8")
    for token in ("B0", "C1", "M0", "M1", "C0", "VNMS_t", "不得使用 T 日收益"):
        if token not in protocol:
            reasons.append(f"协议缺少 {token}")
    mech04_gate = json.loads((MECH04_OUT / "gate.json").read_text(encoding="utf-8"))
    if mech04_gate.get("status") != "FAIL":
        reasons.append("M0 源包状态不是已冻结 FAIL")
    if sig.LOT != 100 or sig.MIN_COMMISSION != 5.0 or abs(sig.SLIPPAGE - 0.0005) > 0 or abs(sig.COMMISSION_RATE - 0.0003) > 0:
        reasons.append("执行常量与冻结成本不一致")
    source = Path(sig.__file__).read_text(encoding="utf-8")
    if "pct_change" in source or "annual_return" in source or "max_drawdown" in source:
        reasons.append("信号模块含绩效计算痕迹")
    return {
        "status": "PASS" if not reasons else "FAIL",
        "reasons": reasons,
        "m0_rerun": False,
        "groups": ["B0", "C1", "M0", "M1", "C0"],
        "execution_constants": {
            "lot": sig.LOT,
            "commission_rate": sig.COMMISSION_RATE,
            "min_commission": sig.MIN_COMMISSION,
            "slippage": sig.SLIPPAGE,
            "t_plus_1": True,
            "nav_engine_present": False,
        },
    }


def main() -> None:
    """执行静态审计并落盘。不跑回测。"""
    OUT.mkdir(parents=True, exist_ok=True)
    forward_before = base.snapshot_forward()
    closed_before = {k: _sha256(v / "gate.json") for k, v in CLOSED.items()}
    etf = _load_etf()
    days = _calendar(FULL_START, FULL_END)
    data = audit_data(etf, days)
    feat = sig.features(etf)
    features = audit_features(etf, feat, days)
    machine = audit_state_machine()
    signals = audit_historical_signals(feat, days)
    controls = audit_controls()
    closed_after = {k: _sha256(v / "gate.json") for k, v in CLOSED.items()}
    forward_after = base.snapshot_forward()
    closed_ok = closed_before == closed_after == CLOSED_GATE_HASH
    forward_ok = forward_before == forward_after
    checks = {
        "DATA": data["status"] == "PASS",
        "FEATURES": features["status"] == "PASS",
        "STATE_MACHINE": machine["status"] == "PASS",
        "SIGNALS": signals["status"] == "PASS",
        "CONTROLS": controls["status"] == "PASS",
        "CLOSED_UNTOUCHED": closed_ok,
        "FORWARD": forward_ok,
        "NO_NAV": True,
        "NO_BACKTEST": True,
    }
    status = "PASS" if all(checks.values()) else "FAIL"
    report = {
        "package": PACKAGE,
        "spec": "SPEC-510300-VNMS-MECH-01",
        "status": status,
        "paper": False,
        "live": False,
        "strategy_run": False,
        "backtest_authorized": False,
        "nav_computed": False,
        "performance_computed": False,
        "independent_oos": False,
        "tradable": False,
        "checks": checks,
        "data": data,
        "features": features,
        "state_machine": machine,
        "signals": signals,
        "controls": controls,
        "closed_gate_hashes": closed_after,
        "forward_n": len(forward_after),
        "forward_fingerprint": _forward_fingerprint(forward_after),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    (OUT / "audit.json").write_text(json.dumps(_jsonable(report), ensure_ascii=False, indent=2), encoding="utf-8")
    gate = {
        "gate": PACKAGE,
        "spec": "SPEC-510300-VNMS-MECH-01",
        "status": status,
        "static_audit": status,
        "strategy_run": False,
        "backtest_authorized": False,
        "nav_computed": False,
        "paper": False,
        "live": False,
        "forward_unchanged": forward_ok,
        "independent_oos": False,
        "tradable": False,
        "checks": checks,
        "note": "静态审计只核对数据、特征和状态机。未计算净值，未跑回测。",
    }
    (OUT / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [
        f"# {PACKAGE}",
        "",
        "## 包性质",
        "- 执行前静态审计；不是历史回测，不是交易授权",
        "- 禁止计算新净值、禁止生成绩效、禁止启动 100k/200k 回测",
        "- Paper=NO；Live=NO；Forward 未改" if forward_ok else "- Forward 指纹变化",
        f"- Gate: {status}",
        "",
        "## 审计结论",
        f"- 数据: {data['status']} missing={data['missing_n']} warmup={data['warmup_n']} calendar={data['calendar_n']}",
        f"- 特征: {features['status']} vnms_ready_days={features['vnms_ready_days']} first_ready={features['vnms_first_ready']}",
        f"- 状态机: {machine['status']}",
        f"- 历史信号走步: {signals['status']} M1_buy={signals['schemes']['M1']['n_buy_signals']} M1_sell={signals['schemes']['M1']['n_sell_signals']}",
        f"- 对照: {controls['status']} M0_rerun=false",
        f"- 关闭包未改: {closed_ok}",
        "",
        "## 明确未做",
        "- 未计算 M1/C0/C1 净值、年化、回撤、Sharpe",
        "- 未启动历史回测",
        "- 2023-2026 仍不是独立 OOS",
    ]
    if data["reasons"] or features["reasons"] or machine["reasons"] or signals["reasons"] or controls["reasons"]:
        lines += ["", "## 失败原因"]
        for block in (data, features, machine, signals, controls):
            for reason in block["reasons"]:
                lines.append(f"- {reason}")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "checks": checks}, ensure_ascii=False))


if __name__ == "__main__":
    main()
