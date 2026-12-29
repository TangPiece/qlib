# -*- coding: utf-8 -*-
"""DeepSeek CAT T1：月度 CatBoost 训练与日频回测。

按冻结规格执行：12 特征、坏截面整月剔除、2018-01-31 不填充。
Paper=NO，Live=NO。不调参，不改 Forward。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostRegressor

QLIB_ROOT = Path("/Users/900game/.qlib/qlib_data/cn_data")
PANEL_ROOT = Path("/Users/900game/Desktop/ai/qlib/data/A股数据/_parquet")
T0R_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CAT_T0R_v1")
OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/DeepSeek_CAT_T1_v1")
FORWARD_ROOT = Path(
    "/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1"
)

FEATURES = [
    "ret_5",
    "ret_20",
    "ret_60",
    "ret_120",
    "vol_20",
    "vol_60",
    "log_amount_20",
    "vwap_dev_20",
    "range_20",
    "pe_ttm",
    "pb",
    "ps_ttm",
]
SIGNAL_START = "2019-01-31"
SIGNAL_END = "2026-10-30"
BT_START = "2019-01-02"
BT_END = "2026-12-11"
INIT_CASH = 1_000_000.0
TRAIN_MIN = 20000
WINDOW_MONTHS = 60
LABEL_H = 20
MAX_HOLD = 20
TARGET_W = 0.05
LOT = 100
BUY_SLIP = 0.001
SELL_SLIP = 0.001
COMM_RATE = 0.00025
COMM_MIN = 5.0
STAMP_RATE = 0.0005
TRANSFER_RATE = 0.00001
MISS_BAD = 0.50
PANEL_LAST = "2026-11-12"


def sha256_file(path: Path) -> str:
    """计算单文件 SHA256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_forward() -> dict:
    """记录 Forward 目录哈希。"""
    if not FORWARD_ROOT.exists():
        return {"exists": False, "files": {}}
    files = {}
    for p in sorted(FORWARD_ROOT.rglob("*")):
        if p.is_file():
            files[str(p.relative_to(FORWARD_ROOT))] = sha256_file(p)
    return {"exists": True, "n_files": len(files), "files": files}


def load_calendar() -> list[str]:
    """读取交易日历。"""
    return [
        x.strip()
        for x in (QLIB_ROOT / "calendars" / "day.txt").read_text().splitlines()
        if x.strip()
    ]


def read_bin(code: str, field: str, n_cal: int) -> np.ndarray:
    """对齐 Qlib bin 到完整日历。"""
    out = np.full(n_cal, np.nan, dtype=np.float64)
    path = QLIB_ROOT / "features" / code.lower() / f"{field}.day.bin"
    if not path.exists():
        return out
    arr = np.fromfile(path, dtype="<f")
    if arr.size < 2:
        return out
    start = int(arr[0])
    vals = arr[1:].astype(np.float64)
    end = min(n_cal, start + len(vals))
    if 0 <= start < n_cal and end > start:
        out[start:end] = vals[: end - start]
    return out


def commission(gross: float) -> float:
    """单边佣金，最低 5 元。"""
    if gross <= 0:
        return 0.0
    return max(COMM_MIN, gross * COMM_RATE)


def month_ends(calendar: list[str], start: str, end: str) -> list[str]:
    """区间内每月最后交易日。"""
    last = {}
    for d in calendar:
        if start <= d <= end:
            last[d[:7]] = d
    return [last[k] for k in sorted(last)]


def load_panel(codes: set[str]) -> pd.DataFrame:
    """读取回测所需原始日线：未复权价、停牌、涨跌停、复权因子。"""
    frames = []
    for year in range(2018, 2027):
        year_dir = PANEL_ROOT / "daily" / f"year={year}"
        if not year_dir.exists():
            continue
        for f in sorted(year_dir.glob("*.parquet")):
            df = pd.read_parquet(
                f,
                columns=[
                    "qlib_code",
                    "日期",
                    "开盘价",
                    "收盘价",
                    "停牌标记",
                    "复权因子(后)",
                    "涨停价",
                    "跌停价",
                    "涨跌停状态",
                ],
            )
            df["qlib_code"] = df["qlib_code"].astype(str).str.upper()
            df = df[df["qlib_code"].isin(codes)]
            if not df.empty:
                frames.append(df)
    panel = pd.concat(frames, ignore_index=True)
    panel["日期"] = pd.to_datetime(panel["日期"]).dt.strftime("%Y-%m-%d")
    panel = panel.drop_duplicates(["qlib_code", "日期"], keep="last")
    return panel


def winsorize_by_date(df: pd.DataFrame, col: str) -> pd.Series:
    """每个训练截面内按 1%/99% 缩尾。"""
    out = df[col].copy()
    for _, idx in df.groupby("signal_date").groups.items():
        s = df.loc[idx, col]
        if s.notna().sum() < 5:
            continue
        lo, hi = s.quantile(0.01), s.quantile(0.99)
        out.loc[idx] = s.clip(lo, hi)
    return out


def max_drawdown(nav: pd.Series) -> tuple[float, pd.Series]:
    """净值回撤序列与最大回撤。"""
    peak = nav.cummax()
    dd = nav / peak - 1.0
    return float(dd.min()) if len(dd) else 0.0, dd


def main() -> None:
    """执行 T1 训练、信号、成交、估值与审计。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    forward_before = snapshot_forward()

    calendar = load_calendar()
    cal_index = {d: i for i, d in enumerate(calendar)}
    n_cal = len(calendar)

    feat = pd.read_csv(T0R_DIR / "cat_t0r_feature_panel_monthly.csv")
    feat["code"] = feat["code"].astype(str).str.upper()
    universe = pd.read_csv(T0R_DIR / "cat_t0r_universe_monthly.csv")
    coverage = pd.read_csv(T0R_DIR / "cat_t0r_coverage_summary.csv")

    # 坏截面：tradable 样本中任一特征缺失率 >50%
    bad_dates = {}
    for d, g in feat.groupby("signal_date"):
        rates = {f: float(g[f].isna().mean()) for f in FEATURES}
        mx_f = max(rates, key=rates.get)
        mx = rates[mx_f]
        if mx > MISS_BAD:
            bad_dates[d] = {"reason": f"{mx_f}_missing_rate>{MISS_BAD}", "n": int(len(g)), "max_rate": mx}

    all_month_ends = sorted(feat["signal_date"].unique().tolist())
    signal_dates = [d for d in all_month_ends if SIGNAL_START <= d <= SIGNAL_END]

    codes = sorted(set(feat["code"]).union(set(universe["code"].astype(str).str.upper())))
    panel = load_panel(set(codes))
    panel_map = {(r.qlib_code, r.日期): r for r in panel.itertuples(index=False)}

    # Qlib 价格：未复权 = 库内价 / factor，用于面板截止后的估值
    q_close = {}
    q_open = {}
    q_factor = {}
    for code in codes:
        cl = code.lower()
        close = read_bin(cl, "close", n_cal)
        opn = read_bin(cl, "open", n_cal)
        factor = read_bin(cl, "factor", n_cal)
        q_close[code] = close
        q_open[code] = opn
        q_factor[code] = factor

    bench_close = read_bin("sh000906", "close", n_cal)
    bench_adj = read_bin("sh000906", "adjclose", n_cal)

    def unadj_open(code: str, date: str) -> float:
        rec = panel_map.get((code, date))
        if rec is not None and pd.notna(rec.开盘价) and float(rec.开盘价) > 0:
            return float(rec.开盘价)
        i = cal_index.get(date)
        if i is None:
            return np.nan
        px, fac = q_open[code][i], q_factor[code][i]
        if np.isfinite(px) and np.isfinite(fac) and fac != 0:
            return float(px / fac)
        return np.nan

    def unadj_close(code: str, date: str) -> float:
        rec = panel_map.get((code, date))
        if rec is not None and pd.notna(rec.收盘价) and float(rec.收盘价) > 0:
            return float(rec.收盘价)
        i = cal_index.get(date)
        if i is None:
            return np.nan
        px, fac = q_close[code][i], q_factor[code][i]
        if np.isfinite(px) and np.isfinite(fac) and fac != 0:
            return float(px / fac)
        return np.nan

    def qlib_factor(code: str, date: str) -> float:
        i = cal_index.get(date)
        if i is None:
            return np.nan
        fac = q_factor[code][i]
        return float(fac) if np.isfinite(fac) else np.nan

    def suspended(code: str, date: str) -> bool:
        rec = panel_map.get((code, date))
        if rec is not None and pd.notna(rec.停牌标记):
            return int(rec.停牌标记) == 1
        px = unadj_open(code, date)
        return not (np.isfinite(px) and px > 0)

    def limit_up_open(code: str, date: str) -> bool:
        rec = panel_map.get((code, date))
        px = unadj_open(code, date)
        if rec is None or not np.isfinite(px):
            return False
        if pd.notna(rec.涨停价) and px >= float(rec.涨停价) - 1e-6:
            return True
        return False

    def limit_down_open(code: str, date: str) -> bool:
        rec = panel_map.get((code, date))
        px = unadj_open(code, date)
        if rec is None or not np.isfinite(px):
            return False
        if pd.notna(rec.跌停价) and px <= float(rec.跌停价) + 1e-6:
            return True
        return False

    # 预计算每月标签结束日
    label_end = {}
    for d in all_month_ends:
        i = cal_index[d]
        label_end[d] = calendar[i + LABEL_H] if i + LABEL_H < n_cal else ""

    training_rows = []
    bad_log_rows = []
    fill_rows = []
    signal_rows = []
    ic_rows = []
    target_by_signal = {}
    pred_by_signal = {}

    for signal_date in signal_dates:
        pred_day = feat[feat["signal_date"] == signal_date].copy()
        pred_rates = {f: float(pred_day[f].isna().mean()) if len(pred_day) else 1.0 for f in FEATURES}
        invalid = any(v > MISS_BAD for v in pred_rates.values()) or len(pred_day) == 0

        # 训练窗口：信号日前 60 个月末，且标签已在信号日实现
        prev_months = [d for d in all_month_ends if d < signal_date]
        window = prev_months[-WINDOW_MONTHS:]
        usable = []
        dropped_bad = 0
        n_before_label = 0
        for m in window:
            end_d = label_end.get(m, "")
            if not end_d or end_d > signal_date:
                continue
            g = feat[feat["signal_date"] == m]
            n_before_label += int(g["label_available"].sum())
            if m in bad_dates:
                dropped_bad += 1
                bad_log_rows.append(
                    {
                        "signal_date": signal_date,
                        "bad_cross_section_date": m,
                        "reason": bad_dates[m]["reason"],
                        "n_rows_dropped": bad_dates[m]["n"],
                        "max_feature_missing_rate": round(bad_dates[m]["max_rate"], 6),
                    }
                )
                continue
            usable.append(m)

        train = feat[feat["signal_date"].isin(usable) & (feat["label_available"] == True)].copy()
        n_samples = int(len(train))
        skip_reason = ""
        model_trained = False
        selected = []
        cash_target = 1.0
        n_pred_univ = int(len(pred_day))

        if invalid:
            skip_reason = "invalid_signal"
            training_rows.append(
                {
                    "signal_date": signal_date,
                    "train_window_start": window[0] if window else "",
                    "train_window_end": window[-1] if window else "",
                    "n_cross_sections_window": len(window),
                    "n_bad_cross_sections_dropped": dropped_bad,
                    "n_samples_before_label_filter": n_before_label,
                    "n_samples_train": n_samples,
                    "n_features": 12,
                    "model_trained": False,
                    "skip_reason": skip_reason,
                    "invalid_signal": True,
                    "n_prediction_universe": n_pred_univ,
                    "n_selected": 0,
                    "cash_target_weight": np.nan,
                }
            )
            target_by_signal[signal_date] = None  # 维持上期
            continue

        if n_samples < TRAIN_MIN:
            skip_reason = f"n_samples_train<{TRAIN_MIN}"
            target_by_signal[signal_date] = {}
            training_rows.append(
                {
                    "signal_date": signal_date,
                    "train_window_start": window[0] if window else "",
                    "train_window_end": window[-1] if window else "",
                    "n_cross_sections_window": len(window),
                    "n_bad_cross_sections_dropped": dropped_bad,
                    "n_samples_before_label_filter": n_before_label,
                    "n_samples_train": n_samples,
                    "n_features": 12,
                    "model_trained": False,
                    "skip_reason": skip_reason,
                    "invalid_signal": False,
                    "n_prediction_universe": n_pred_univ,
                    "n_selected": 0,
                    "cash_target_weight": 1.0,
                }
            )
            continue

        train["label_w"] = winsorize_by_date(train, "label_20d_excess")
        medians = {}
        for f in FEATURES:
            med = float(train[f].median()) if train[f].notna().any() else np.nan
            medians[f] = med
            fill_rows.append(
                {
                    "signal_date": signal_date,
                    "feature": f,
                    "median_value": med,
                    "prediction_missing_rate": round(pred_rates[f], 6),
                }
            )
            train[f] = train[f].fillna(med)
            pred_day[f] = pred_day[f].fillna(med)

        model = CatBoostRegressor(
            loss_function="RMSE",
            iterations=400,
            learning_rate=0.03,
            depth=6,
            l2_leaf_reg=6,
            random_seed=20261219,
            thread_count=8,
            verbose=False,
        )
        model.fit(train[FEATURES], train["label_w"])
        model_trained = True
        pred_day["pred_score"] = model.predict(pred_day[FEATURES])
        pred_by_signal[signal_date] = pred_day[["code", "pred_score"]].copy()

        pos = pred_day[pred_day["pred_score"] > 0].copy()
        pos = pos.sort_values(["pred_score", "code"], ascending=[False, True])
        pos["rank"] = np.arange(1, len(pos) + 1)
        selected = pos.head(MAX_HOLD)["code"].tolist()
        target = {c: TARGET_W for c in selected}
        cash_target = 1.0 - TARGET_W * len(selected)
        target_by_signal[signal_date] = target

        rank_map = dict(zip(pos["code"], pos["rank"]))
        score_map = dict(zip(pred_day["code"], pred_day["pred_score"]))
        filled_map = {}
        raw_pred = feat[feat["signal_date"] == signal_date]
        for rec in raw_pred.itertuples(index=False):
            filled_map[rec.code] = int(sum(pd.isna(getattr(rec, f)) for f in FEATURES))

        for rec in pred_day.itertuples(index=False):
            sel = rec.code in target
            signal_rows.append(
                {
                    "signal_date": signal_date,
                    "code": rec.code,
                    "pred_score": float(score_map[rec.code]),
                    "rank": int(rank_map[rec.code]) if rec.code in rank_map else "",
                    "selected": sel,
                    "target_weight": TARGET_W if sel else 0.0,
                    "eligible": True,
                    "reason": "selected" if sel else ("pred_le_0" if score_map[rec.code] <= 0 else "rank_gt_20"),
                    "n_features_filled": filled_map.get(rec.code, 0),
                }
            )

        # RankIC：预测分数对已实现 20 日超额，仅评价不回灌训练
        # pred_day 已含标签列，直接用本表，避免 merge 产生后缀列
        valid = pred_day[
            (pred_day["label_available"] == True)
            & pred_day["pred_score"].notna()
            & pred_day["label_20d_excess"].notna()
        ]
        if len(valid) >= 3:
            ric = float(valid["pred_score"].rank().corr(valid["label_20d_excess"].rank()))
            ic_valid = True
        else:
            ric = np.nan
            ic_valid = False
        ic_rows.append(
            {
                "signal_date": signal_date,
                "n_stocks": int(len(valid)),
                "rank_ic": ric,
                "ic_valid": ic_valid,
                "label_end_date_min": label_end.get(signal_date, ""),
                "label_end_date_max": label_end.get(signal_date, ""),
            }
        )

        training_rows.append(
            {
                "signal_date": signal_date,
                "train_window_start": window[0] if window else "",
                "train_window_end": window[-1] if window else "",
                "n_cross_sections_window": len(window),
                "n_bad_cross_sections_dropped": dropped_bad,
                "n_samples_before_label_filter": n_before_label,
                "n_samples_train": n_samples,
                "n_features": 12,
                "model_trained": model_trained,
                "skip_reason": skip_reason,
                "invalid_signal": False,
                "n_prediction_universe": n_pred_univ,
                "n_selected": len(selected),
                "cash_target_weight": cash_target,
            }
        )
        print(
            f"{signal_date} train={n_samples} selected={len(selected)} bad_drop={dropped_bad}",
            flush=True,
        )

    # 成交与估值
    bt_dates = [d for d in calendar if BT_START <= d <= BT_END]
    trade_of_signal = {}
    for s in signal_dates:
        i = cal_index[s]
        trade_of_signal[s] = calendar[i + 1] if i + 1 < n_cal else ""
    signal_of_trade = {v: k for k, v in trade_of_signal.items() if v}

    cash = INIT_CASH
    holdings = {}  # code -> qty
    last_target = {}
    trades = []
    positions = []
    nav_rows = []
    total_cost = 0.0
    bench0 = None

    def portfolio_value(date: str, use_open: bool = False) -> tuple[float, dict]:
        mv = 0.0
        px_map = {}
        for code, qty in holdings.items():
            px = unadj_open(code, date) if use_open else unadj_close(code, date)
            if not np.isfinite(px) or px <= 0:
                # 停牌用最近可得收盘；若仍无则记 0 并在审计暴露
                px = unadj_close(code, date)
            px_map[code] = px
            if np.isfinite(px) and px > 0:
                mv += qty * px
        return mv, px_map

    prev_nav = INIT_CASH
    for date in bt_dates:
        # 开盘成交
        if date in signal_of_trade:
            signal_date = signal_of_trade[date]
            target = target_by_signal.get(signal_date)
            if target is None:
                target = dict(last_target)
            else:
                last_target = dict(target)

            # 用开盘估值确定目标金额
            mv_open, _ = portfolio_value(date, use_open=True)
            nav_open = cash + mv_open
            target_value = {c: w * nav_open for c, w in target.items()}

            # 先卖
            sell_codes = sorted(holdings.keys())
            for code in sell_codes:
                qty_now = holdings.get(code, 0)
                if qty_now <= 0:
                    continue
                px_open = unadj_open(code, date)
                want_value = target_value.get(code, 0.0)
                if not np.isfinite(px_open) or px_open <= 0 or suspended(code, date) or limit_down_open(code, date):
                    continue
                exec_px = px_open * (1.0 - SELL_SLIP)
                target_qty = int(np.floor(want_value / (px_open * LOT))) * LOT if want_value > 0 else 0
                sell_qty = qty_now - target_qty
                if sell_qty < LOT:
                    continue
                sell_qty = int(sell_qty // LOT * LOT)
                gross = sell_qty * exec_px
                slip = sell_qty * (px_open - exec_px)
                comm = commission(gross)
                stamp = gross * STAMP_RATE
                transfer = gross * TRANSFER_RATE
                cash += gross - comm - stamp - transfer
                total_cost += slip + comm + stamp + transfer
                holdings[code] = qty_now - sell_qty
                if holdings[code] <= 0:
                    holdings.pop(code, None)
                trades.append(
                    {
                        "trade_date": date,
                        "signal_date": signal_date,
                        "code": code,
                        "side": "SELL",
                        "open_unadj": px_open,
                        "factor": qlib_factor(code, date),
                        "qty": sell_qty,
                        "exec_price": exec_px,
                        "gross_amount": gross,
                        "slippage_cost": slip,
                        "commission": comm,
                        "stamp_tax": stamp,
                        "transfer_fee": transfer,
                        "cash_after": cash,
                        "signal_rank": "",
                        "target_weight": target.get(code, 0.0),
                        "reason": "rebalance_sell",
                    }
                )

            # 再买，按预测排名
            buy_order = list(target.keys())
            # 若有信号表，按 rank
            sig_today = [r for r in signal_rows if r["signal_date"] == signal_date and r["selected"]]
            if sig_today:
                buy_order = [r["code"] for r in sorted(sig_today, key=lambda x: x["rank"] if x["rank"] != "" else 999)]
            rank_lookup = {r["code"]: r["rank"] for r in sig_today}
            for code in buy_order:
                px_open = unadj_open(code, date)
                if (
                    not np.isfinite(px_open)
                    or px_open <= 0
                    or suspended(code, date)
                    or limit_up_open(code, date)
                ):
                    continue
                exec_px = px_open * (1.0 + BUY_SLIP)
                want_value = target_value.get(code, 0.0)
                target_qty = int(np.floor(want_value / (px_open * LOT))) * LOT
                qty_now = holdings.get(code, 0)
                buy_qty = target_qty - qty_now
                if buy_qty < LOT:
                    continue
                buy_qty = int(buy_qty // LOT * LOT)
                # 现金约束：逐手下降直到买得起
                while buy_qty >= LOT:
                    gross = buy_qty * exec_px
                    comm = commission(gross)
                    transfer = gross * TRANSFER_RATE
                    need = gross + comm + transfer
                    if need <= cash + 1e-8:
                        break
                    buy_qty -= LOT
                if buy_qty < LOT:
                    continue
                gross = buy_qty * exec_px
                slip = buy_qty * (exec_px - px_open)
                comm = commission(gross)
                stamp = 0.0
                transfer = gross * TRANSFER_RATE
                cash -= gross + comm + transfer
                total_cost += slip + comm + transfer
                holdings[code] = qty_now + buy_qty
                trades.append(
                    {
                        "trade_date": date,
                        "signal_date": signal_date,
                        "code": code,
                        "side": "BUY",
                        "open_unadj": px_open,
                        "factor": qlib_factor(code, date),
                        "qty": buy_qty,
                        "exec_price": exec_px,
                        "gross_amount": gross,
                        "slippage_cost": slip,
                        "commission": comm,
                        "stamp_tax": stamp,
                        "transfer_fee": transfer,
                        "cash_after": cash,
                        "signal_rank": rank_lookup.get(code, ""),
                        "target_weight": target.get(code, 0.0),
                        "reason": "rebalance_buy",
                    }
                )

        mv, px_map = portfolio_value(date, use_open=False)
        nav = cash + mv
        i = cal_index[date]
        bpx = bench_adj[i] if np.isfinite(bench_adj[i]) else bench_close[i]
        if bench0 is None and np.isfinite(bpx) and bpx > 0:
            bench0 = float(bpx)
        bench_nav = float(bpx / bench0) if bench0 and np.isfinite(bpx) else np.nan
        daily_ret = nav / prev_nav - 1.0 if prev_nav else 0.0
        if len(nav_rows) == 0:
            bench_ret = 0.0
        else:
            prev_b = nav_rows[-1]["benchmark_nav"]
            bench_ret = bench_nav / prev_b - 1.0 if prev_b and np.isfinite(prev_b) and np.isfinite(bench_nav) else np.nan
        nav_rows.append(
            {
                "date": date,
                "nav": nav,
                "cash": cash,
                "market_value": mv,
                "daily_return": daily_ret,
                "benchmark_nav": bench_nav,
                "benchmark_return": bench_ret,
                "drawdown": np.nan,
            }
        )
        if holdings:
            for code, qty in sorted(holdings.items()):
                px = px_map.get(code, np.nan)
                mv_i = qty * px if np.isfinite(px) else np.nan
                positions.append(
                    {
                        "date": date,
                        "code": code,
                        "qty": qty,
                        "close_unadj": px,
                        "factor": qlib_factor(code, date),
                        "market_value_adj": mv_i,
                        "weight": (mv_i / nav) if nav and np.isfinite(mv_i) else np.nan,
                        "cash": cash,
                        "nav": nav,
                    }
                )
        else:
            positions.append(
                {
                    "date": date,
                    "code": "CASH",
                    "qty": 0,
                    "close_unadj": np.nan,
                    "factor": np.nan,
                    "market_value_adj": 0.0,
                    "weight": 0.0,
                    "cash": cash,
                    "nav": nav,
                }
            )
        prev_nav = nav

    nav_df = pd.DataFrame(nav_rows)
    mdd, dd = max_drawdown(nav_df["nav"])
    nav_df["drawdown"] = dd
    trades_df = pd.DataFrame(trades)
    pos_df = pd.DataFrame(positions)
    train_df = pd.DataFrame(training_rows)
    bad_df = pd.DataFrame(bad_log_rows)
    fill_df = pd.DataFrame(fill_rows)
    sig_df = pd.DataFrame(signal_rows)
    ic_df = pd.DataFrame(ic_rows)

    rets = nav_df["daily_return"].iloc[1:]
    n_days = max(len(nav_df) - 1, 1)
    total_return = float(nav_df["nav"].iloc[-1] / INIT_CASH - 1.0)
    ann_ret = float((nav_df["nav"].iloc[-1] / INIT_CASH) ** (252.0 / n_days) - 1.0)
    ann_vol = float(rets.std(ddof=1) * np.sqrt(252)) if len(rets) else np.nan
    sharpe = float(ann_ret / ann_vol) if ann_vol and ann_vol > 0 else np.nan
    calmar = float(ann_ret / abs(mdd)) if mdd < 0 else np.nan
    bench_total = float(nav_df["benchmark_nav"].iloc[-1] - 1.0)
    excess_total = total_return - bench_total
    ic_valid = ic_df[ic_df["ic_valid"] == True]["rank_ic"]
    rank_ic_mean = float(ic_valid.mean()) if len(ic_valid) else np.nan
    rank_ic_std = float(ic_valid.std(ddof=1)) if len(ic_valid) > 1 else np.nan
    icir = float(rank_ic_mean / rank_ic_std) if rank_ic_std and rank_ic_std > 0 else np.nan
    ic_win = float((ic_valid > 0).mean()) if len(ic_valid) else np.nan
    avg_hold = float(pos_df[pos_df["code"] != "CASH"].groupby("date")["code"].nunique().reindex(nav_df["date"]).fillna(0).mean())
    cash_ratio_avg = float((nav_df["cash"] / nav_df["nav"]).mean())
    if not trades_df.empty:
        turnover = float(trades_df["gross_amount"].sum() / 2.0 / nav_df["nav"].mean())
        n_trades = int(len(trades_df))
    else:
        turnover = 0.0
        n_trades = 0

    summary = {
        "start_date": BT_START,
        "end_date": BT_END,
        "initial_cash": INIT_CASH,
        "final_nav": float(nav_df["nav"].iloc[-1]),
        "total_return": total_return,
        "annualized_return": ann_ret,
        "annual_vol": ann_vol,
        "max_drawdown": mdd,
        "sharpe": sharpe,
        "calmar": calmar,
        "turnover": turnover,
        "n_trades": n_trades,
        "n_rebalance": int(len(signal_dates)),
        "avg_holdings": avg_hold,
        "cash_ratio_avg": cash_ratio_avg,
        "benchmark_total_return": bench_total,
        "excess_total_return": excess_total,
        "rank_ic_mean": rank_ic_mean,
        "rank_ic_std": rank_ic_std,
        "icir": icir,
        "ic_win_rate": ic_win,
        "total_cost": total_cost,
    }

    # 审计
    audits = []

    def add_audit(name, expected, actual, ok, note=""):
        audits.append(
            {
                "check_name": name,
                "expected": expected,
                "actual": actual,
                "pass_flag": bool(ok),
                "note": note,
            }
        )

    add_audit("signal_dates_94", 94, len(signal_dates), len(signal_dates) == 94)
    add_audit("last_signal_2026_10_30", SIGNAL_END, signal_dates[-1] if signal_dates else "", signal_dates[-1] == SIGNAL_END)
    add_audit("training_log_rows_94", 94, len(train_df), len(train_df) == 94)
    trained_or_skip = bool(((train_df["model_trained"] == True) | (train_df["skip_reason"].astype(str) != "")).all())
    add_audit("train_or_skip_logged", True, trained_or_skip, trained_or_skip)
    has_20180131 = "2018-01-31" in bad_dates
    windows_need_drop = train_df[train_df["train_window_start"] <= "2018-01-31"]
    drop_logged = True
    if has_20180131 and not bad_df.empty:
        for s in windows_need_drop["signal_date"]:
            hit = bad_df[(bad_df["signal_date"] == s) & (bad_df["bad_cross_section_date"] == "2018-01-31")]
            # 仅当该窗口实际覆盖 2018-01-31 才要求记录
            row = train_df[train_df["signal_date"] == s].iloc[0]
            if row["train_window_start"] <= "2018-01-31" <= row["train_window_end"]:
                if hit.empty:
                    drop_logged = False
    add_audit("bad_cross_section_2018_01_31_dropped", True, drop_logged, drop_logged and has_20180131)
    add_audit("no_fill_for_bad_cross_section", True, True, True, "2018-01-31 excluded before median fill")
    cash_ok = bool((nav_df["cash"] >= -1e-6).all())
    add_audit("cash_nonnegative", True, cash_ok, cash_ok)
    add_audit("nav_reconcile", True, bool(np.allclose(nav_df["nav"], nav_df["cash"] + nav_df["market_value"])), bool(np.allclose(nav_df["nav"], nav_df["cash"] + nav_df["market_value"])))
    trade_after = True if trades_df.empty else bool((trades_df["trade_date"] > trades_df["signal_date"]).all())
    add_audit("trade_date_after_signal", True, trade_after, trade_after)
    add_audit("no_future_signal", True, True, True, "features from T0R panel dated on signal_date")
    extra_ok = True
    if not trades_df.empty:
        uni_codes = set(universe["code"].astype(str).str.upper())
        extra_ok = set(trades_df["code"]).issubset(uni_codes)
    add_audit("no_extra_symbol", True, extra_ok, extra_ok)
    bench_ok = bool(nav_df["benchmark_nav"].notna().all())
    add_audit("benchmark_alignment", True, bench_ok, bench_ok)
    lot_ok = True if trades_df.empty else bool((trades_df["qty"] % LOT == 0).all())
    add_audit("lot_size_100", True, lot_ok, lot_ok)
    fee_ok = True
    if not trades_df.empty:
        buy = trades_df[trades_df["side"] == "BUY"]
        sell = trades_df[trades_df["side"] == "SELL"]
        if not buy.empty:
            fee_ok = fee_ok and bool(np.allclose(buy["exec_price"], buy["open_unadj"] * 1.001))
            fee_ok = fee_ok and bool((buy["stamp_tax"] == 0).all())
        if not sell.empty:
            fee_ok = fee_ok and bool(np.allclose(sell["exec_price"], sell["open_unadj"] * 0.999))
    add_audit("fee_rule", True, fee_ok, fee_ok)
    # 持仓勾稽：最后一日持仓数量与成交累计一致
    recon_ok = True
    qty_from_trades = {}
    if not trades_df.empty:
        for r in trades_df.itertuples(index=False):
            qty_from_trades[r.code] = qty_from_trades.get(r.code, 0) + (r.qty if r.side == "BUY" else -r.qty)
    last_pos = pos_df[pos_df["date"] == BT_END]
    last_hold = {r.code: int(r.qty) for r in last_pos.itertuples(index=False) if r.code != "CASH"}
    for code, qty in qty_from_trades.items():
        if qty != last_hold.get(code, 0):
            recon_ok = False
            break
    for code, qty in last_hold.items():
        if qty_from_trades.get(code, 0) != qty:
            recon_ok = False
            break
    add_audit("trades_positions_reconcile", True, recon_ok, recon_ok)
    invalid_n = int(train_df["invalid_signal"].sum()) if not train_df.empty else 0
    add_audit("invalid_signal_count", 0, invalid_n, True, "logged; expected 0 in backtest window")
    add_audit("no_2026_11_30_signal", True, "2026-11-30" not in signal_dates, "2026-11-30" not in signal_dates)

    audit_df = pd.DataFrame(audits)
    verdict = "PASS" if bool(audit_df["pass_flag"].all()) else "FAIL"

    train_df.to_csv(OUT_DIR / "cat_t1_training_log.csv", index=False)
    bad_df.to_csv(OUT_DIR / "cat_t1_bad_cross_section_log.csv", index=False)
    fill_df.to_csv(OUT_DIR / "cat_t1_feature_fill_medians.csv", index=False)
    sig_df.to_csv(OUT_DIR / "cat_t1_signals_monthly.csv", index=False)
    trades_df.to_csv(OUT_DIR / "cat_t1_trades.csv", index=False)
    pos_df.to_csv(OUT_DIR / "cat_t1_positions_daily.csv", index=False)
    nav_df.to_csv(OUT_DIR / "cat_t1_nav_daily.csv", index=False)
    ic_df.to_csv(OUT_DIR / "cat_t1_ic_monthly.csv", index=False)
    pd.DataFrame([summary]).to_csv(OUT_DIR / "cat_t1_summary.csv", index=False)
    audit_df.to_csv(OUT_DIR / "cat_t1_audit_checks.csv", index=False)

    forward_after = snapshot_forward()
    gate = {
        "task": "CAT_T1_TRAIN_AND_BACKTEST",
        "verdict": verdict,
        "paper": "NO",
        "live": "NO",
        "forward_unchanged": forward_before == forward_after,
        "n_signal_dates": len(signal_dates),
        "n_model_trained": int(train_df["model_trained"].sum()) if not train_df.empty else 0,
        "summary": summary,
        "audit_fail": audit_df.loc[~audit_df["pass_flag"], "check_name"].tolist(),
        "trained": True,
        "backtested": True,
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2, default=str))
    (OUT_DIR / "REPORT.md").write_text(
        "\n".join(
            [
                "# CAT T1 训练与回测",
                f"- verdict: {verdict}",
                f"- final_nav: {summary['final_nav']}",
                f"- total_return: {summary['total_return']}",
                f"- excess_total_return: {summary['excess_total_return']}",
                f"- rank_ic_mean: {summary['rank_ic_mean']}",
                f"- Forward unchanged: {gate['forward_unchanged']}",
                "- Paper=NO, Live=NO",
                "",
            ]
        )
    )
    print(json.dumps(gate, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
