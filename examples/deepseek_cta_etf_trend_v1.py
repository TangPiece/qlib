#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DeepSeek 指定的商品/黄金 ETF 日线趋势跟随回测。

冻结规格：MA20/MA60，只做多，T 收盘信号、T+1 未复权开盘成交，
四只固定宇宙，资金 100 万，单标的目标权重 25%。
Paper=NO，Live=NO。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

# 数据根目录
DATA_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/全市场ETF复权日线分时数据")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CTA_ETF_Trend_v1")

# DeepSeek 冻结宇宙，禁止替换
UNIVERSE = ["159980.SZ", "159981.SZ", "159985.SZ", "518880.SH"]
LISTED = pd.read_csv(DATA_ROOT / "基础信息/ETF清单_仅上市中_快上车整理.csv")

# 冻结参数
FAST = 20
SLOW = 60
TARGET_WEIGHT = 0.25
CAPITAL = 1_000_000.0
LOT = 100
COMMISSION_RATE = 0.0001  # 单边 0.01%
SLIPPAGE = 0.0005  # 单边 0.05%

IS_START, IS_END = "20140102", "20201231"
OOS_START, OOS_END = "20210104", "20261211"
FULL_START, FULL_END = "20140102", "20261211"

# 成交额原字段单位为千元，换算为元后再和 500 万比较
AMOUNT_TO_YUAN = 1000.0
OOS_MIN_MEAN_AMOUNT_YUAN = 5_000_000.0


def _read_daily(kind: str) -> pd.DataFrame:
    """读取 ETF 日线并统一 trade_date 为 YYYYMMDD 字符串。"""
    if kind == "raw":
        folder = DATA_ROOT / "日线数据"
    elif kind == "hfq":
        folder = DATA_ROOT / "ETF后复权/日线"
    else:
        raise ValueError(kind)
    frames = [
        pd.read_parquet(folder / "ETF日线_2010-2025_快上车整理.parquet"),
        pd.read_parquet(folder / "ETF日线_2026_快上车整理.parquet"),
    ]
    df = pd.concat(frames, ignore_index=True)
    df["trade_date"] = df["trade_date"].astype(str)
    return df


def load_panel() -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """加载四只标的未复权/后复权面板，并返回 ETF 交易日历。"""
    raw = _read_daily("raw")
    hfq = _read_daily("hfq")
    raw = raw[raw["ts_code"].isin(UNIVERSE)].copy()
    hfq = hfq[hfq["ts_code"].isin(UNIVERSE)].copy()
    calendar = sorted(_read_daily("raw")["trade_date"].unique())
    return raw, hfq, calendar


def run_audit(raw: pd.DataFrame, hfq: pd.DataFrame, calendar: list[str]) -> pd.DataFrame:
    """按 DeepSeek 审计字段检查四只标的，日均成交额按元计算。"""
    list_map = {
        str(r.ts_code): str(int(r.list_date)) if pd.notna(r.list_date) else ""
        for r in LISTED.itertuples(index=False)
        if str(r.ts_code) in UNIVERSE
    }
    rows = []
    cal_set = set(calendar)
    for code in UNIVERSE:
        r = raw[raw["ts_code"] == code].sort_values("trade_date")
        h = hfq[hfq["ts_code"] == code].sort_values("trade_date")
        list_date = list_map.get(code, "")
        first_date = str(r["trade_date"].min()) if len(r) else ""
        last_date = str(r["trade_date"].max()) if len(r) else ""
        start = max(list_date, first_date) if list_date and first_date else first_date
        expected = [d for d in calendar if start <= d <= last_date] if start and last_date else []
        have = set(r["trade_date"])
        missing_days = sum(1 for d in expected if d not in have)
        n_trade_days = int(len(r))
        miss_rate = (missing_days / len(expected)) if expected else 1.0
        nonpositive_open = int(((r["open"] <= 0) | r["open"].isna()).sum()) if len(r) else 0
        nonpositive_close = int(((r["close"] <= 0) | r["close"].isna()).sum()) if len(r) else 0
        adj_missing = int(h["adj_factor"].isna().sum()) if len(h) else n_trade_days
        mean_amount = float(r["amount"].mean() * AMOUNT_TO_YUAN) if len(r) else np.nan
        median_amount = float(r["amount"].median() * AMOUNT_TO_YUAN) if len(r) else np.nan
        oos = r[(r["trade_date"] >= OOS_START) & (r["trade_date"] <= OOS_END)]
        oos_mean_amount = float(oos["amount"].mean() * AMOUNT_TO_YUAN) if len(oos) else np.nan
        oos_has_data = len(oos) > 0
        passed = (
            oos_has_data
            and miss_rate <= 0.05
            and nonpositive_open == 0
            and nonpositive_close == 0
            and adj_missing == 0
            and pd.notna(oos_mean_amount)
            and oos_mean_amount >= OOS_MIN_MEAN_AMOUNT_YUAN
        )
        fail_reasons = []
        if not oos_has_data:
            fail_reasons.append("样本外无日线")
        if miss_rate > 0.05:
            fail_reasons.append(f"缺失率{miss_rate:.4%}>5%")
        if nonpositive_open:
            fail_reasons.append("存在非正开盘价")
        if nonpositive_close:
            fail_reasons.append("存在非正收盘价")
        if adj_missing:
            fail_reasons.append("复权因子缺失")
        if not (pd.notna(oos_mean_amount) and oos_mean_amount >= OOS_MIN_MEAN_AMOUNT_YUAN):
            fail_reasons.append("样本外日均成交额不足500万元")
        rows.append(
            {
                "ts_code": code,
                "list_date": list_date,
                "first_date": first_date,
                "last_date": last_date,
                "n_trade_days": n_trade_days,
                "expected_days": len(expected),
                "missing_days": missing_days,
                "missing_rate": miss_rate,
                "nonpositive_open": nonpositive_open,
                "nonpositive_close": nonpositive_close,
                "adj_factor_missing": adj_missing,
                "mean_amount_yuan": mean_amount,
                "median_amount_yuan": median_amount,
                "oos_n": int(len(oos)),
                "oos_mean_amount_yuan": oos_mean_amount,
                "audit_pass": bool(passed),
                "fail_reasons": ";".join(fail_reasons),
            }
        )
        _ = cal_set  # 日历已用于 expected
    return pd.DataFrame(rows)


def _max_drawdown(equity: pd.Series) -> tuple[float, str, str]:
    """返回最大回撤（负数）、起点日期、终点日期。"""
    if equity.empty:
        return 0.0, "", ""
    peak = equity.cummax()
    dd = equity / peak - 1.0
    end = str(dd.idxmin())
    start = str(equity.loc[:end].idxmax())
    return float(dd.min()), start, end


def _perf(nav: pd.DataFrame, trades: pd.DataFrame, start: str, end: str) -> dict:
    """按窗口计算成本后绩效；窗口收益相对窗口首日前一日权益。"""
    nav_w = nav[(nav["date"] >= start) & (nav["date"] <= end)].copy()
    if nav_w.empty:
        return {}
    prev = nav[nav["date"] < start]
    start_equity = float(prev["equity"].iloc[-1]) if len(prev) else float(CAPITAL)
    eq = nav_w.set_index("date")["equity"]
    # 把窗口起点前权益接到序列前端，保证首日收益可算
    eq_path = pd.concat([pd.Series({nav_w["date"].iloc[0] + "_pre": start_equity}), eq])
    rets = eq.pct_change()
    rets.iloc[0] = eq.iloc[0] / start_equity - 1.0
    n = len(eq)
    total_ret = float(eq.iloc[-1] / start_equity - 1.0)
    ann_ret = float((1.0 + total_ret) ** (252.0 / n) - 1.0) if n > 0 else np.nan
    ann_vol = float(rets.std(ddof=1) * np.sqrt(252.0)) if n > 1 else np.nan
    sharpe = float(ann_ret / ann_vol) if ann_vol and ann_vol > 0 else np.nan
    mdd, mdd_start, mdd_end = _max_drawdown(eq)
    # 回撤日期若落在窗口内即可；起点可能是窗口首日
    calmar = float(ann_ret / abs(mdd)) if mdd < 0 else np.nan

    t_w = trades[(trades["date"] >= start) & (trades["date"] <= end)].copy()
    n_trades = int(len(t_w))
    turnover = float(t_w["amount"].abs().sum() / eq.mean()) if len(eq) and eq.mean() else np.nan
    commission = float(t_w["commission"].sum()) if n_trades else 0.0
    slip = float(t_w["slippage_cost"].sum()) if n_trades else 0.0

    # 闭合交易：同一标的一次买入到随后一次卖出
    closed = []
    open_leg = {}
    for rec in trades.sort_values(["date", "code"]).itertuples(index=False):
        if rec.date > end:
            break
        if rec.action == "BUY":
            open_leg[rec.code] = rec
        elif rec.action == "SELL" and rec.code in open_leg:
            buy = open_leg.pop(rec.code)
            # 仅统计卖出日落在窗口内的闭合交易
            if start <= rec.date <= end:
                # amount 已按含滑点成交价计算，滑点不再重复扣减
                buy_cost = buy.amount + buy.commission
                sell_proceeds = rec.amount - rec.commission
                closed.append(sell_proceeds - buy_cost)
    wins = [x for x in closed if x > 0]
    losses = [x for x in closed if x < 0]
    win_rate = float(len(wins) / len(closed)) if closed else np.nan
    avg_win = float(np.mean(wins)) if wins else np.nan
    avg_loss = float(np.mean(np.abs(losses))) if losses else np.nan
    payoff = float(avg_win / avg_loss) if wins and losses and avg_loss > 0 else np.nan

    contrib = {}
    for code in UNIVERSE:
        ct = t_w[t_w["code"] == code]
        # 用窗口内买卖现金流近似贡献，持仓盯市在组合层体现
        cashflow = 0.0
        for rec in ct.itertuples(index=False):
            # amount 已含滑点，只再扣佣金
            if rec.action == "BUY":
                cashflow -= rec.amount + rec.commission
            else:
                cashflow += rec.amount - rec.commission
        # 窗口初持仓按窗口首日开盘前市值计入，窗口末持仓按末日收盘计入
        first_row = nav_w.iloc[0]
        last_row = nav_w.iloc[-1]
        # positions 存的是收盘后股数；窗口贡献用末日市值 - 窗口前一日市值 + 现金流
        contrib[code] = cashflow  # 先放现金流，下面补市值差

    # 用每日持仓明细补各标的盯市贡献
    pos_start = {}
    pos_end = {}
    if len(prev):
        pos_start = json.loads(prev.iloc[-1]["positions_detail"])
        px_start = json.loads(prev.iloc[-1]["close_detail"])
    else:
        px_start = {}
    pos_end = json.loads(nav_w.iloc[-1]["positions_detail"])
    px_end = json.loads(nav_w.iloc[-1]["close_detail"])
    pnl_contrib = {}
    for code in UNIVERSE:
        mv0 = float(pos_start.get(code, 0) * px_start.get(code, 0.0))
        mv1 = float(pos_end.get(code, 0) * px_end.get(code, 0.0))
        cashflow = 0.0
        for rec in t_w[t_w["code"] == code].itertuples(index=False):
            # amount 已含滑点，只再扣佣金
            if rec.action == "BUY":
                cashflow -= rec.amount + rec.commission
            else:
                cashflow += rec.amount - rec.commission
        pnl_contrib[code] = mv1 - mv0 + cashflow

    return {
        "start": start,
        "end": end,
        "n_days": n,
        "start_equity": start_equity,
        "end_equity": float(eq.iloc[-1]),
        "total_return": total_ret,
        "ann_return": ann_ret,
        "ann_vol": ann_vol,
        "sharpe_rf0": sharpe,
        "max_drawdown": mdd,
        "max_dd_start": mdd_start,
        "max_dd_end": mdd_end,
        "calmar": calmar,
        "trade_count": n_trades,
        "closed_trades": int(len(closed)),
        "win_rate": win_rate,
        "payoff_ratio": payoff,
        "turnover": turnover,
        "commission_sum": commission,
        "slippage_sum": slip,
        "pnl_contrib": pnl_contrib,
    }


def run_backtest(raw: pd.DataFrame, hfq: pd.DataFrame, calendar: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """按冻结规则跑全区间回测，返回日净值和交易明细。"""
    raw_i = raw.set_index(["ts_code", "trade_date"]).sort_index()
    hfq_i = hfq.set_index(["ts_code", "trade_date"]).sort_index()

    # 预计算每只标的后复权收盘序列，供均线使用
    adj_close = {}
    for code in UNIVERSE:
        s = hfq[hfq["ts_code"] == code].sort_values("trade_date")
        adj_close[code] = s.set_index("trade_date")["close"].astype(float)

    dates = [d for d in calendar if FULL_START <= d <= FULL_END]
    cash = CAPITAL
    shares = {c: 0 for c in UNIVERSE}
    last_buy_date = {c: None for c in UNIVERSE}
    last_close = {c: np.nan for c in UNIVERSE}
    # 昨日收盘后的最新信号，供今日开盘执行
    signal = {c: 0 for c in UNIVERSE}

    nav_rows = []
    trade_rows = []

    def mark_equity(px_map: dict) -> float:
        pos_val = 0.0
        for c in UNIVERSE:
            px = px_map.get(c, last_close[c])
            if shares[c] and pd.notna(px):
                pos_val += shares[c] * float(px)
        return cash + pos_val, pos_val

    prev_equity = CAPITAL

    for i, date in enumerate(dates):
        # 开盘可交易检查
        open_px = {}
        tradable = {}
        close_px = {}
        vol_map = {}
        for code in UNIVERSE:
            key = (code, date)
            if key in raw_i.index:
                row = raw_i.loc[key]
                if isinstance(row, pd.DataFrame):
                    row = row.iloc[0]
                open_px[code] = float(row["open"]) if pd.notna(row["open"]) else np.nan
                close_px[code] = float(row["close"]) if pd.notna(row["close"]) else np.nan
                vol_map[code] = float(row["vol"]) if pd.notna(row["vol"]) else 0.0
            else:
                open_px[code] = np.nan
                close_px[code] = np.nan
                vol_map[code] = 0.0
            tradable[code] = (
                pd.notna(open_px[code])
                and open_px[code] > 0
                and vol_map[code] > 0
            )

        # 先卖后买；卖出按代码升序，买入按代码升序
        # 目标由昨日收盘信号决定
        for code in UNIVERSE:
            if shares[code] <= 0:
                continue
            if signal[code] == 1:
                continue
            if not tradable[code]:
                continue
            # 至少持有一个交易日：买入当日不可卖
            if last_buy_date[code] == date:
                continue
            exec_price = open_px[code] * (1.0 - SLIPPAGE)
            qty = shares[code]
            amount = qty * exec_price
            commission = amount * COMMISSION_RATE
            slip_cost = qty * open_px[code] * SLIPPAGE
            cash += amount - commission
            shares[code] = 0
            last_buy_date[code] = None
            eq_now, _ = mark_equity({c: open_px[c] if pd.notna(open_px[c]) else last_close[c] for c in UNIVERSE})
            trade_rows.append(
                {
                    "date": date,
                    "code": code,
                    "signal": signal[code],
                    "action": "SELL",
                    "open": open_px[code],
                    "exec_price": exec_price,
                    "shares": qty,
                    "amount": amount,
                    "commission": commission,
                    "slippage_cost": slip_cost,
                    "cash_after": cash,
                    "equity_after": eq_now,
                }
            )

        for code in UNIVERSE:
            if signal[code] != 1:
                continue
            if shares[code] > 0:
                continue
            if not tradable[code]:
                continue
            exec_price = open_px[code] * (1.0 + SLIPPAGE)
            target_amount = TARGET_WEIGHT * prev_equity
            budget = min(target_amount, cash)
            if budget <= 0 or exec_price <= 0:
                continue
            qty = int(np.floor(budget / (exec_price * LOT))) * LOT
            # 佣金也要从现金扣除，必要时减一手
            while qty >= LOT:
                amount = qty * exec_price
                commission = amount * COMMISSION_RATE
                if amount + commission <= cash + 1e-9:
                    break
                qty -= LOT
            if qty < LOT:
                continue
            amount = qty * exec_price
            commission = amount * COMMISSION_RATE
            slip_cost = qty * open_px[code] * SLIPPAGE
            cash -= amount + commission
            shares[code] = qty
            last_buy_date[code] = date
            eq_now, _ = mark_equity({c: open_px[c] if pd.notna(open_px[c]) else last_close[c] for c in UNIVERSE})
            trade_rows.append(
                {
                    "date": date,
                    "code": code,
                    "signal": signal[code],
                    "action": "BUY",
                    "open": open_px[code],
                    "exec_price": exec_price,
                    "shares": qty,
                    "amount": amount,
                    "commission": commission,
                    "slippage_cost": slip_cost,
                    "cash_after": cash,
                    "equity_after": eq_now,
                }
            )

        # 收盘盯市
        for code in UNIVERSE:
            if pd.notna(close_px[code]) and close_px[code] > 0:
                last_close[code] = close_px[code]
        equity, pos_val = mark_equity(last_close)

        # 收盘后更新信号：后复权收盘均线，历史不足 60 日不交易
        new_signal = {}
        for code in UNIVERSE:
            hist = adj_close[code]
            hist = hist[hist.index <= date]
            if len(hist) < SLOW:
                new_signal[code] = 0
            else:
                ma_fast = float(hist.iloc[-FAST:].mean())
                ma_slow = float(hist.iloc[-SLOW:].mean())
                new_signal[code] = 1 if ma_fast > ma_slow else 0
        signal = new_signal

        nav_rows.append(
            {
                "date": date,
                "equity": equity,
                "cash": cash,
                "position_value": pos_val,
                "positions": json.dumps({c: int(shares[c]) for c in UNIVERSE}, ensure_ascii=False),
                "signals": json.dumps({c: int(signal[c]) for c in UNIVERSE}, ensure_ascii=False),
                "positions_detail": json.dumps({c: int(shares[c]) for c in UNIVERSE}, ensure_ascii=False),
                "close_detail": json.dumps(
                    {c: (None if pd.isna(last_close[c]) else float(last_close[c])) for c in UNIVERSE},
                    ensure_ascii=False,
                ),
            }
        )
        prev_equity = equity

    nav = pd.DataFrame(nav_rows)
    trades = pd.DataFrame(trade_rows)
    return nav, trades


def judge(oos: dict, audit_ok: bool) -> dict:
    """按 DeepSeek 的样本外门槛给出可交易判定。"""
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
    return {"verdict": verdict, "failed": failed, "checks": checks}


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw, hfq, calendar = load_panel()
    audit = run_audit(raw, hfq, calendar)
    audit.to_csv(OUT_DIR / "audit.csv", index=False)
    audit_ok = bool(audit["audit_pass"].all())

    result = {
        "paper": "NO",
        "live": "NO",
        "amount_unit_note": "源字段 amount 为千元，审计已换算为元",
        "execution_note": "同日先卖后买，卖出与买入各自按代码升序；信号不变不调仓",
        "audit_pass": audit_ok,
        "audit": audit.to_dict(orient="records"),
    }

    if not audit_ok:
        result["verdict"] = "数据不可评估"
        (OUT_DIR / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    nav, trades = run_backtest(raw, hfq, calendar)
    nav_out = nav.drop(columns=["positions_detail", "close_detail"])
    nav_out.to_csv(OUT_DIR / "daily_nav.csv", index=False)
    trades.to_csv(OUT_DIR / "trades.csv", index=False)

    windows = {
        "IS": _perf(nav, trades, IS_START, IS_END),
        "OOS": _perf(nav, trades, OOS_START, OOS_END),
        "FULL": _perf(nav, trades, FULL_START, FULL_END),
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

    result["windows"] = windows
    result["verdict"] = verdict
    (OUT_DIR / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # 控制台打印关键数字，便于回传
    print("AUDIT_PASS", audit_ok)
    print(audit.to_string(index=False))
    print(summary.to_string(index=False))
    print("VERDICT", json.dumps(verdict, ensure_ascii=False))
    print("NAV_LAST", nav.iloc[-1][["date", "equity", "cash", "position_value"]].to_dict())
    print("N_TRADES", len(trades))


if __name__ == "__main__":
    main()
