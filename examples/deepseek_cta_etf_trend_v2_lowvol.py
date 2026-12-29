#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DeepSeek 冻结的 v2：MA20/MA60 趋势 + RV20 滚动中位低波动入场过滤。

买入必须同时满足 trend 与 lowvol；持仓后只在 trend 死叉时卖出。
波动率阈值只用 T-1 及以前的 252 个有效 RV20 中位数，禁止全样本分位。
Paper=NO，Live=NO。不改基线产物，不根据样本外结果调参。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

import deepseek_cta_etf_trend_v1 as base

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CTA_ETF_Trend_v2_LowVol")
BASELINE_DIR = base.OUT_DIR
UNIVERSE = list(base.UNIVERSE)
FAST, SLOW = base.FAST, base.SLOW
RV_WIN = 20
THR_WIN = 252
ANN_FACTOR = 252.0
TARGET_WEIGHT = base.TARGET_WEIGHT
CAPITAL = base.CAPITAL
LOT = base.LOT
COMMISSION_RATE = base.COMMISSION_RATE
SLIPPAGE = base.SLIPPAGE
IS_START, IS_END = base.IS_START, base.IS_END
OOS_START, OOS_END = base.OOS_START, base.OOS_END
FULL_START, FULL_END = base.FULL_START, base.FULL_END
AMOUNT_TO_YUAN = base.AMOUNT_TO_YUAN
BASELINE_OOS_MDD = -0.19990083834204486


def _sha256(path: Path) -> str:
    """计算文件 SHA256，供归档核对。"""
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _list_map() -> dict[str, str]:
    """读取四只标的上市日，格式 YYYYMMDD。"""
    out = {}
    for r in base.LISTED.itertuples(index=False):
        code = str(r.ts_code)
        if code in UNIVERSE and pd.notna(r.list_date):
            out[code] = str(int(r.list_date))
    return out


def build_features(hfq: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """
    按标的计算后复权均线、RV20 与无前视阈值。

    RV20 用截至当日的 20 个对数收益；阈值用严格早于当日的最近 252 个有效 RV20 中位数。
    """
    feats: dict[str, pd.DataFrame] = {}
    for code in UNIVERSE:
        s = hfq[hfq["ts_code"] == code].sort_values("trade_date").copy()
        s["trade_date"] = s["trade_date"].astype(str)
        close = s["close"].astype(float)
        s["ma20"] = close.rolling(FAST, min_periods=FAST).mean()
        s["ma60"] = close.rolling(SLOW, min_periods=SLOW).mean()
        s["trend"] = np.where(s["ma20"].notna() & s["ma60"].notna() & (s["ma20"] > s["ma60"]), 1, 0)
        logret = np.log(close / close.shift(1))
        # 20 个日收益需要 21 个收盘价；样本标准差 ddof=1
        s["rv20"] = logret.rolling(RV_WIN, min_periods=RV_WIN).std(ddof=1) * np.sqrt(ANN_FACTOR)
        thr = []
        valid_hist: list[float] = []
        for rv in s["rv20"].tolist():
            if len(valid_hist) < THR_WIN:
                thr.append(np.nan)
            else:
                thr.append(float(np.median(valid_hist[-THR_WIN:])))
            if pd.notna(rv):
                valid_hist.append(float(rv))
        s["threshold"] = thr
        s["lowvol"] = np.where(
            s["rv20"].notna() & s["threshold"].notna() & (s["rv20"] <= s["threshold"]),
            1,
            0,
        )
        s["entry"] = np.where((s["trend"] == 1) & (s["lowvol"] == 1), 1, 0)
        feats[code] = s.set_index("trade_date")
    return feats


def _asof_row(feat: pd.DataFrame, date: str) -> pd.Series | None:
    """取不晚于 date 的最近一根特征；没有则返回 None。"""
    if date in feat.index:
        row = feat.loc[date]
        return row.iloc[0] if isinstance(row, pd.DataFrame) else row
    prev = feat.index[feat.index <= date]
    if len(prev) == 0:
        return None
    row = feat.loc[prev[-1]]
    return row.iloc[0] if isinstance(row, pd.DataFrame) else row


def run_audit(raw: pd.DataFrame, hfq: pd.DataFrame, calendar: list[str], feats: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """按 DeepSeek v2 审计字段检查 RV20、阈值与日线完整性。"""
    list_map = _list_map()
    rows = []
    for code in UNIVERSE:
        r = raw[raw["ts_code"] == code].sort_values("trade_date")
        h = hfq[hfq["ts_code"] == code].sort_values("trade_date")
        feat = feats[code]
        list_date = list_map.get(code, "")
        first_date = str(r["trade_date"].min()) if len(r) else ""
        last_date = str(r["trade_date"].max()) if len(r) else ""
        start = max(list_date, first_date) if list_date and first_date else first_date
        expected = [d for d in calendar if start <= d <= last_date] if start and last_date else []
        have = set(r["trade_date"].astype(str))
        missing_days = sum(1 for d in expected if d not in have)
        dup_raw = int(r["trade_date"].duplicated().sum()) if len(r) else 0
        dup_hfq = int(h["trade_date"].duplicated().sum()) if len(h) else 0
        nonpositive_open = int(((r["open"] <= 0) | r["open"].isna()).sum()) if len(r) else 0
        nonpositive_close = int(((r["close"] <= 0) | r["close"].isna()).sum()) if len(r) else 0
        adj_missing = int(h["adj_factor"].isna().sum()) if len(h) else 0
        rv_valid = feat["rv20"].dropna()
        thr_valid = feat["threshold"].dropna()
        first_rv20 = str(rv_valid.index.min()) if len(rv_valid) else ""
        first_thr = str(thr_valid.index.min()) if len(thr_valid) else ""
        oos_feat = feat[(feat.index >= OOS_START) & (feat.index <= OOS_END)]
        oos_rv_ok = bool(oos_feat["rv20"].notna().any())
        oos_thr_ok = bool(oos_feat["threshold"].notna().any())
        # 预热空仓天数：回测窗内阈值尚未形成的交易日
        warm = 0
        for d in calendar:
            if d < FULL_START or d > FULL_END:
                continue
            row = _asof_row(feat, d)
            if row is None or pd.isna(row["threshold"]):
                warm += 1
        fail = []
        if not oos_rv_ok:
            fail.append("样本外无有效RV20")
        if not oos_thr_ok:
            fail.append("样本外无有效阈值")
        if missing_days:
            fail.append(f"日线缺失{missing_days}天")
        if dup_raw or dup_hfq:
            fail.append("存在重复日期")
        if nonpositive_open:
            fail.append("存在非正开盘价")
        if nonpositive_close:
            fail.append("存在非正收盘价")
        if adj_missing:
            fail.append("复权因子缺失")
        passed = len(fail) == 0
        rows.append(
            {
                "ts_code": code,
                "list_date": list_date,
                "first_rv20_date": first_rv20,
                "first_threshold_date": first_thr,
                "n_rv20": int(rv_valid.shape[0]),
                "n_threshold_valid": int(thr_valid.shape[0]),
                "rv20_missing": int(feat["rv20"].isna().sum()),
                "threshold_missing": int(feat["threshold"].isna().sum()),
                "warmup_flat_days": warm,
                "oos_first_trade_date": "",
                "missing_days": missing_days,
                "dup_dates": dup_raw + dup_hfq,
                "nonpositive_open": nonpositive_open,
                "nonpositive_close": nonpositive_close,
                "adj_factor_missing": adj_missing,
                "audit_pass": bool(passed),
                "fail_reasons": ";".join(fail),
            }
        )
    return pd.DataFrame(rows)


def run_backtest(
    raw: pd.DataFrame,
    calendar: list[str],
    feats: dict[str, pd.DataFrame],
    commission_rate: float = COMMISSION_RATE,
    slippage: float = SLIPPAGE,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """按 v2 冻结规则回测。买入看 entry，卖出只看 trend 死叉。"""
    raw_i = raw.set_index(["ts_code", "trade_date"]).sort_index()
    dates = [d for d in calendar if FULL_START <= d <= FULL_END]
    cash = CAPITAL
    shares = {c: 0 for c in UNIVERSE}
    last_buy_date = {c: None for c in UNIVERSE}
    last_close = {c: np.nan for c in UNIVERSE}
    # 昨日收盘信号，供今日开盘执行；首日无昨日信号，保持空仓
    trend = {c: 0 for c in UNIVERSE}
    lowvol = {c: 0 for c in UNIVERSE}
    entry = {c: 0 for c in UNIVERSE}
    rv20 = {c: np.nan for c in UNIVERSE}
    threshold = {c: np.nan for c in UNIVERSE}
    ma20 = {c: np.nan for c in UNIVERSE}
    ma60 = {c: np.nan for c in UNIVERSE}

    nav_rows = []
    trade_rows = []

    def mark_equity(px_map: dict) -> tuple[float, float]:
        pos_val = 0.0
        for c in UNIVERSE:
            px = px_map.get(c, last_close[c])
            if shares[c] and pd.notna(px):
                pos_val += shares[c] * float(px)
        return cash + pos_val, pos_val

    prev_equity = CAPITAL

    for date in dates:
        open_px, close_px, vol_map, amt_map, tradable = {}, {}, {}, {}, {}
        for code in UNIVERSE:
            key = (code, date)
            if key in raw_i.index:
                row = raw_i.loc[key]
                if isinstance(row, pd.DataFrame):
                    row = row.iloc[0]
                open_px[code] = float(row["open"]) if pd.notna(row["open"]) else np.nan
                close_px[code] = float(row["close"]) if pd.notna(row["close"]) else np.nan
                vol_map[code] = float(row["vol"]) if pd.notna(row["vol"]) else 0.0
                amt_map[code] = float(row["amount"]) * AMOUNT_TO_YUAN if pd.notna(row["amount"]) else np.nan
            else:
                open_px[code] = np.nan
                close_px[code] = np.nan
                vol_map[code] = 0.0
                amt_map[code] = np.nan
            tradable[code] = pd.notna(open_px[code]) and open_px[code] > 0 and vol_map[code] > 0

        # 先卖后买，代码升序；卖出只看昨日 trend 死叉
        for code in UNIVERSE:
            if shares[code] <= 0:
                continue
            if trend[code] == 1:
                continue
            if not tradable[code]:
                continue
            if last_buy_date[code] == date:
                continue
            exec_price = open_px[code] * (1.0 - slippage)
            qty = shares[code]
            amount = qty * exec_price
            commission = amount * commission_rate
            slip_cost = qty * open_px[code] * slippage
            cash += amount - commission
            shares[code] = 0
            last_buy_date[code] = None
            eq_now, _ = mark_equity({c: open_px[c] if pd.notna(open_px[c]) else last_close[c] for c in UNIVERSE})
            mkt = amt_map[code]
            trade_rows.append(
                {
                    "date": date,
                    "code": code,
                    "action": "SELL",
                    "reason": "exit_trend",
                    "open": open_px[code],
                    "exec_price": exec_price,
                    "shares": qty,
                    "amount": amount,
                    "commission": commission,
                    "slippage_cost": slip_cost,
                    "cash_after": cash,
                    "equity_after": eq_now,
                    "market_amount": mkt,
                    "participation": (amount / mkt) if pd.notna(mkt) and mkt > 0 else np.nan,
                    "rv20": rv20[code],
                    "threshold": threshold[code],
                    "ma20": ma20[code],
                    "ma60": ma60[code],
                    "trend": trend[code],
                    "lowvol": lowvol[code],
                    "entry": entry[code],
                }
            )

        for code in UNIVERSE:
            if entry[code] != 1:
                continue
            if shares[code] > 0:
                continue
            if not tradable[code]:
                continue
            exec_price = open_px[code] * (1.0 + slippage)
            target_amount = TARGET_WEIGHT * prev_equity
            budget = min(target_amount, cash)
            if budget <= 0 or exec_price <= 0:
                continue
            qty = int(np.floor(budget / (exec_price * LOT))) * LOT
            while qty >= LOT:
                amount = qty * exec_price
                commission = amount * commission_rate
                if amount + commission <= cash + 1e-9:
                    break
                qty -= LOT
            if qty < LOT:
                continue
            amount = qty * exec_price
            commission = amount * commission_rate
            slip_cost = qty * open_px[code] * slippage
            cash -= amount + commission
            shares[code] = qty
            last_buy_date[code] = date
            eq_now, _ = mark_equity({c: open_px[c] if pd.notna(open_px[c]) else last_close[c] for c in UNIVERSE})
            mkt = amt_map[code]
            trade_rows.append(
                {
                    "date": date,
                    "code": code,
                    "action": "BUY",
                    "reason": "entry_trend_lowvol",
                    "open": open_px[code],
                    "exec_price": exec_price,
                    "shares": qty,
                    "amount": amount,
                    "commission": commission,
                    "slippage_cost": slip_cost,
                    "cash_after": cash,
                    "equity_after": eq_now,
                    "market_amount": mkt,
                    "participation": (amount / mkt) if pd.notna(mkt) and mkt > 0 else np.nan,
                    "rv20": rv20[code],
                    "threshold": threshold[code],
                    "ma20": ma20[code],
                    "ma60": ma60[code],
                    "trend": trend[code],
                    "lowvol": lowvol[code],
                    "entry": entry[code],
                }
            )

        for code in UNIVERSE:
            if pd.notna(close_px[code]) and close_px[code] > 0:
                last_close[code] = close_px[code]
        equity, pos_val = mark_equity(last_close)

        # 收盘后更新信号，供下一交易日开盘使用
        for code in UNIVERSE:
            row = _asof_row(feats[code], date)
            if row is None:
                trend[code] = 0
                lowvol[code] = 0
                entry[code] = 0
                rv20[code] = np.nan
                threshold[code] = np.nan
                ma20[code] = np.nan
                ma60[code] = np.nan
                continue
            trend[code] = int(row["trend"]) if pd.notna(row["trend"]) else 0
            lowvol[code] = int(row["lowvol"]) if pd.notna(row["lowvol"]) else 0
            entry[code] = int(row["entry"]) if pd.notna(row["entry"]) else 0
            rv20[code] = float(row["rv20"]) if pd.notna(row["rv20"]) else np.nan
            threshold[code] = float(row["threshold"]) if pd.notna(row["threshold"]) else np.nan
            ma20[code] = float(row["ma20"]) if pd.notna(row["ma20"]) else np.nan
            ma60[code] = float(row["ma60"]) if pd.notna(row["ma60"]) else np.nan

        weights = {}
        for code in UNIVERSE:
            mv = shares[code] * float(last_close[code]) if shares[code] and pd.notna(last_close[code]) else 0.0
            weights[code] = mv / equity if equity else 0.0
        nav_rows.append(
            {
                "date": date,
                "equity": equity,
                "cash": cash,
                "position_value": pos_val,
                "positions": json.dumps({c: int(shares[c]) for c in UNIVERSE}, ensure_ascii=False),
                "signals": json.dumps({c: int(entry[c]) for c in UNIVERSE}, ensure_ascii=False),
                "trend": json.dumps({c: int(trend[c]) for c in UNIVERSE}, ensure_ascii=False),
                "lowvol": json.dumps({c: int(lowvol[c]) for c in UNIVERSE}, ensure_ascii=False),
                "rv20": json.dumps({c: (None if pd.isna(rv20[c]) else float(rv20[c])) for c in UNIVERSE}, ensure_ascii=False),
                "threshold": json.dumps(
                    {c: (None if pd.isna(threshold[c]) else float(threshold[c])) for c in UNIVERSE},
                    ensure_ascii=False,
                ),
                "entry_signal": json.dumps({c: int(entry[c]) for c in UNIVERSE}, ensure_ascii=False),
                "weight_518880": weights["518880.SH"],
                "weight_159980": weights["159980.SZ"],
                "weight_159981": weights["159981.SZ"],
                "weight_159985": weights["159985.SZ"],
                "n_positions": int(sum(1 for c in UNIVERSE if shares[c] > 0)),
                "cash_ratio": cash / equity if equity else np.nan,
                "positions_detail": json.dumps({c: int(shares[c]) for c in UNIVERSE}, ensure_ascii=False),
                "close_detail": json.dumps(
                    {c: (None if pd.isna(last_close[c]) else float(last_close[c])) for c in UNIVERSE},
                    ensure_ascii=False,
                ),
            }
        )
        prev_equity = equity

    return pd.DataFrame(nav_rows), pd.DataFrame(trade_rows)


def _window_extra(nav: pd.DataFrame, start: str, end: str) -> dict:
    """补平均现金比例、平均持仓数、最大单标的权重。"""
    w = nav[(nav["date"] >= start) & (nav["date"] <= end)]
    max_w = 0.0
    for col in ["weight_518880", "weight_159980", "weight_159981", "weight_159985"]:
        if len(w):
            max_w = max(max_w, float(w[col].max()))
    return {
        "avg_cash_ratio": float(w["cash_ratio"].mean()) if len(w) else np.nan,
        "avg_n_held": float(w["n_positions"].mean()) if len(w) else np.nan,
        "max_name_weight": max_w,
        "buy_count": 0,
        "sell_count": 0,
    }


def filter_stats(
    calendar: list[str],
    feats: dict[str, pd.DataFrame],
    baseline_trades: pd.DataFrame,
) -> pd.DataFrame:
    """统计趋势日、低波动通过率，以及被过滤的基线买入次数。"""
    rows = []
    windows = {"IS": (IS_START, IS_END), "OOS": (OOS_START, OOS_END), "FULL": (FULL_START, FULL_END)}
    cal = [d for d in calendar if FULL_START <= d <= FULL_END]
    prev_day = {cal[i]: cal[i - 1] for i in range(1, len(cal))}
    for code in UNIVERSE:
        feat = feats[code]
        thr_start = str(feat["threshold"].dropna().index.min()) if feat["threshold"].notna().any() else ""
        for win, (start, end) in windows.items():
            days = [d for d in cal if start <= d <= end]
            trend_n = low_n = both_n = n = 0
            flip_n = 0
            prev_low = None
            for d in days:
                row = _asof_row(feat, d)
                if row is None:
                    continue
                n += 1
                tr = int(row["trend"]) if pd.notna(row["trend"]) else 0
                lv = int(row["lowvol"]) if pd.notna(row["lowvol"]) else 0
                if tr == 1:
                    trend_n += 1
                if lv == 1:
                    low_n += 1
                if tr == 1 and lv == 1:
                    both_n += 1
                if prev_low == 1 and lv == 0 and tr == 1:
                    flip_n += 1
                prev_low = lv
            # 基线买入发生在 T+1；对照信号日 T 的 v2 lowvol
            b = baseline_trades[
                (baseline_trades["code"] == code)
                & (baseline_trades["action"] == "BUY")
                & (baseline_trades["date"] >= start)
                & (baseline_trades["date"] <= end)
            ]
            filtered = 0
            for buy_date in b["date"].astype(str):
                sig_day = prev_day.get(buy_date)
                if not sig_day:
                    continue
                row = _asof_row(feat, sig_day)
                if row is None or int(row["lowvol"]) == 0:
                    filtered += 1
            rows.append(
                {
                    "ts_code": code,
                    "window": win,
                    "n_days": n,
                    "trend_days": trend_n,
                    "lowvol_pass_days": low_n,
                    "trend_and_lowvol_days": both_n,
                    "lowvol_pass_rate": (low_n / n) if n else np.nan,
                    "trend_day_lowvol_pass_rate": (both_n / trend_n) if trend_n else np.nan,
                    "filtered_baseline_buys": filtered,
                    "baseline_buys": int(len(b)),
                    "hold_lowvol_1_to_0_days": flip_n,
                    "threshold_valid_start": thr_start,
                }
            )
    return pd.DataFrame(rows)


def judge(oos: dict, audit_ok: bool) -> dict:
    """按 DeepSeek 事前门槛判定样本外是否可交易。"""
    if not audit_ok:
        return {"verdict": "数据不可评估", "failed": ["数据审计未通过"]}
    checks = {
        "年化收益>0": oos["ann_return"] > 0,
        "夏普>0.5": oos["sharpe_rf0"] > 0.5,
        "最大回撤<20%": abs(oos["max_drawdown"]) < 0.20,
        "交易次数>=20": oos["trade_count"] >= 20,
        "样本外总收益>0": oos["total_return"] > 0,
    }
    failed = [k for k, v in checks.items() if not v]
    verdict = "可交易" if not failed else "不可交易"
    # 回撤改善按绝对值变小判定；原始值是负数，不能直接拿“更小”当改善
    improved = bool(verdict == "可交易" and abs(oos["max_drawdown"]) < abs(BASELINE_OOS_MDD))
    note = ""
    if verdict == "可交易" and improved:
        note = "回撤改善"
    elif verdict == "可交易":
        note = "可交易但未改善回撤，不自动替换基线"
    return {"verdict": verdict, "failed": failed, "checks": checks, "mdd_improved": improved, "note": note}


def _perf_with_trades(nav: pd.DataFrame, trades: pd.DataFrame, start: str, end: str) -> dict:
    """复用基线绩效函数，并补买卖次数与暴露统计。"""
    # 基线 _perf 需要 positions_detail / close_detail
    perf = base._perf(nav, trades, start, end)
    extra = _window_extra(nav, start, end)
    t_w = trades[(trades["date"] >= start) & (trades["date"] <= end)]
    extra["buy_count"] = int((t_w["action"] == "BUY").sum()) if len(t_w) else 0
    extra["sell_count"] = int((t_w["action"] == "SELL").sum()) if len(t_w) else 0
    perf.update(extra)
    return perf


def validate_outputs(nav: pd.DataFrame, trades: pd.DataFrame) -> dict:
    """核对净值恒等式、样本外行数、买卖约束。"""
    eq_err = float((nav["cash"] + nav["position_value"] - nav["equity"]).abs().max())
    oos_n = int(((nav["date"] >= OOS_START) & (nav["date"] <= OOS_END)).sum())
    dup_nav = int(nav["date"].duplicated().sum())
    dup_tr = int(trades.duplicated(["date", "code", "action"]).sum()) if len(trades) else 0
    same_day_sell = 0
    if len(trades):
        buys = set(zip(trades.loc[trades["action"] == "BUY", "date"], trades.loc[trades["action"] == "BUY", "code"]))
        sells = trades[trades["action"] == "SELL"]
        same_day_sell = int(sum((d, c) in buys for d, c in zip(sells["date"], sells["code"])))
    lot_bad = int((trades["shares"] % LOT != 0).sum()) if len(trades) else 0
    reasons_ok = True
    if len(trades):
        reasons_ok = set(trades["reason"]).issubset({"entry_trend_lowvol", "exit_trend"})
    return {
        "equity_identity_max_abs_err": eq_err,
        "oos_nav_rows": oos_n,
        "nav_dup_dates": dup_nav,
        "trade_dup_keys": dup_tr,
        "same_day_buy_sell": same_day_sell,
        "lot_violations": lot_bad,
        "reason_ok": reasons_ok,
        "pass": eq_err < 0.01 and oos_n == 1440 and dup_nav == 0 and dup_tr == 0 and same_day_sell == 0 and lot_bad == 0 and reasons_ok,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw, hfq, calendar = base.load_panel()
    raw["trade_date"] = raw["trade_date"].astype(str)
    hfq["trade_date"] = hfq["trade_date"].astype(str)
    calendar = [str(d) for d in calendar]
    feats = build_features(hfq)
    audit = run_audit(raw, hfq, calendar, feats)
    audit_ok = bool(audit["audit_pass"].all())
    audit.to_csv(OUT_DIR / "audit.csv", index=False)

    result = {
        "paper": "NO",
        "live": "NO",
        "strategy": "v2_ma20_ma60_rv20_rolling_median_entry_filter",
        "audit_pass": audit_ok,
        "audit": audit.to_dict(orient="records"),
    }
    if not audit_ok:
        result["verdict"] = "数据不可评估"
        (OUT_DIR / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        (OUT_DIR / "gate.json").write_text(
            json.dumps({"status": "FAIL", "verdict": "数据不可评估", "paper": "NO", "live": "NO"}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print("AUDIT_FAIL")
        print(audit.to_string(index=False))
        return

    nav, trades = run_backtest(raw, calendar, feats)
    # 回填样本外首笔交易日
    for i, row in audit.iterrows():
        code = row["ts_code"]
        t = trades[(trades["code"] == code) & (trades["date"] >= OOS_START) & (trades["date"] <= OOS_END)]
        audit.at[i, "oos_first_trade_date"] = str(t["date"].iloc[0]) if len(t) else ""
    audit.to_csv(OUT_DIR / "audit.csv", index=False)

    nav_out = nav.drop(columns=["positions_detail", "close_detail"])
    nav_out.to_csv(OUT_DIR / "daily_nav.csv", index=False)
    trades.to_csv(OUT_DIR / "trades.csv", index=False)

    windows = {
        "IS": _perf_with_trades(nav, trades, IS_START, IS_END),
        "OOS": _perf_with_trades(nav, trades, OOS_START, OOS_END),
        "FULL": _perf_with_trades(nav, trades, FULL_START, FULL_END),
    }
    verdict = judge(windows["OOS"], audit_ok)
    summary_rows = []
    for name, w in windows.items():
        row = {"window": name}
        row.update({k: v for k, v in w.items() if k != "pnl_contrib"})
        for code, pnl in w["pnl_contrib"].items():
            row[f"pnl_{code}"] = pnl
        summary_rows.append(row)
    summary = pd.DataFrame(summary_rows)
    summary.to_csv(OUT_DIR / "summary.csv", index=False)

    baseline_trades = pd.read_csv(BASELINE_DIR / "trades.csv")
    baseline_trades["date"] = baseline_trades["date"].astype(str)
    fstats = filter_stats(calendar, feats, baseline_trades)
    fstats.to_csv(OUT_DIR / "filter_stats.csv", index=False)

    # 成本压力：只改费率，不改信号
    stress_specs = [
        ("slip_0.10_comm_0.01", 0.0001, 0.0010),
        ("slip_0.20_comm_0.01", 0.0001, 0.0020),
        ("slip_0.05_comm_0.02", 0.0002, 0.0005),
        ("slip_0.05_comm_0.03", 0.0003, 0.0005),
    ]
    stress_rows = []
    for name, comm, slip in stress_specs:
        nav_s, trades_s = run_backtest(raw, calendar, feats, commission_rate=comm, slippage=slip)
        oos_s = _perf_with_trades(nav_s, trades_s, OOS_START, OOS_END)
        stress_rows.append(
            {
                "scenario": name,
                "commission_rate": comm,
                "slippage": slip,
                "oos_total_return": oos_s["total_return"],
                "oos_ann_return": oos_s["ann_return"],
                "oos_sharpe": oos_s["sharpe_rf0"],
                "oos_max_drawdown": oos_s["max_drawdown"],
                "oos_trade_count": oos_s["trade_count"],
                "oos_end_equity": oos_s["end_equity"],
            }
        )
    stress = pd.DataFrame(stress_rows)
    stress.to_csv(OUT_DIR / "cost_stress.csv", index=False)

    baseline_summary = pd.read_csv(BASELINE_DIR / "summary.csv")
    base_oos = baseline_summary[baseline_summary["window"] == "OOS"].iloc[0]
    v2_oos = windows["OOS"]
    compare_metrics = [
        ("total_return", float(base_oos["total_return"]), v2_oos["total_return"]),
        ("ann_return", float(base_oos["ann_return"]), v2_oos["ann_return"]),
        ("sharpe_rf0", float(base_oos["sharpe_rf0"]), v2_oos["sharpe_rf0"]),
        ("max_drawdown", float(base_oos["max_drawdown"]), v2_oos["max_drawdown"]),
        ("trade_count", float(base_oos["trade_count"]), float(v2_oos["trade_count"])),
        ("avg_cash_ratio", 0.359163, v2_oos["avg_cash_ratio"]),
        ("avg_n_held", 2.5083, v2_oos["avg_n_held"]),
        ("max_name_weight", 0.436836, v2_oos["max_name_weight"]),
    ]
    compare = pd.DataFrame(
        [{"metric": m, "baseline": b, "v2": v, "diff": v - b} for m, b, v in compare_metrics]
    )
    compare.to_csv(OUT_DIR / "baseline_compare.csv", index=False)

    checks = validate_outputs(nav_out, trades)
    archive = []
    for fname in ["audit.csv", "daily_nav.csv", "trades.csv", "summary.csv", "filter_stats.csv", "cost_stress.csv", "baseline_compare.csv"]:
        p = OUT_DIR / fname
        df = pd.read_csv(p)
        archive.append(
            {
                "file": fname,
                "rows": int(len(df)),
                "cols": int(df.shape[1]),
                "sha256": _sha256(p),
                "missing_cells": int(df.isna().sum().sum()),
            }
        )
    archive_df = pd.DataFrame(archive)
    archive_df.to_csv(OUT_DIR / "archive.csv", index=False)

    result.update(
        {
            "windows": windows,
            "verdict": verdict,
            "checks": checks,
            "stress": stress.to_dict(orient="records"),
            "compare": compare.to_dict(orient="records"),
            "filter_stats": fstats.to_dict(orient="records"),
            "archive": archive,
            "oos_start_equity": windows["OOS"]["start_equity"],
        }
    )
    (OUT_DIR / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    gate_status = "PASS" if audit_ok and checks["pass"] and verdict["verdict"] == "可交易" else "FAIL"
    # 审计与归档通过但策略门槛失败时，研究包仍算执行完成，Gate 记策略判定
    gate = {
        "package": "DeepSeek_CTA_ETF_Trend_v2_LowVol",
        "status": gate_status,
        "audit_pass": audit_ok,
        "output_checks_pass": checks["pass"],
        "oos_verdict": verdict["verdict"],
        "oos_failed": verdict["failed"],
        "mdd_improved_vs_baseline": verdict["mdd_improved"],
        "note": verdict.get("note", ""),
        "paper": "NO",
        "live": "NO",
        "oos": {
            "start_equity": windows["OOS"]["start_equity"],
            "end_equity": windows["OOS"]["end_equity"],
            "total_return": windows["OOS"]["total_return"],
            "ann_return": windows["OOS"]["ann_return"],
            "sharpe_rf0": windows["OOS"]["sharpe_rf0"],
            "max_drawdown": windows["OOS"]["max_drawdown"],
            "trade_count": windows["OOS"]["trade_count"],
        },
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), encoding="utf-8")

    print("AUDIT_PASS", audit_ok)
    print(audit.to_string(index=False))
    print(summary.to_string(index=False))
    print("VERDICT", json.dumps(verdict, ensure_ascii=False))
    print("CHECKS", json.dumps(checks, ensure_ascii=False))
    print(compare.to_string(index=False))
    print(stress.to_string(index=False))
    print("NAV_LAST", nav.iloc[-1][["date", "equity", "cash", "n_positions"]].to_dict())
    print("N_TRADES", len(trades))
    print("OOS_START_EQUITY", windows["OOS"]["start_equity"])


if __name__ == "__main__":
    main()
