# -*- coding: utf-8 -*-
"""DeepSeek 冻结规格 v2：中证1000 LightGBM 滚动选股（n=20, m=20），Top200 自由流通市值加权 + 前400缓冲 + 20% 换手上限。

在 v1 数据/特征流水线基础上（复用 v1 模块）执行 DeepSeek 的 v2 结构性修订及 V1–V7 口径答复：
- 特征 F1–F11（删除全空的 F12）；LightGBM 增加 subsample_freq=1；
- 资格池额外要求自由流通市值（或流通市值）可得；
- 组合：目标 200 只（已持有且前 400 的旧股按分数取前 200 + 非持有前 200 新股补足），自由流通市值加权；
  每期买入/卖出各不超过期初权益 20%；科创板 200 股起买、1 股递增；
- P4/P5 用“组合日收益 − 中证1000 日收益”连乘的市场中性近似净值。
Paper=NO，Live=NO。不改 EP Forward。
"""

from __future__ import annotations

import json
import math
import multiprocessing as mp
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deepseek_csi1000_lgbm_n20m20_v1 as v1  # noqa: E402

PKG = "DeepSeek_CSI1000_LGBM_N20M20_v2"
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / PKG
CACHE_DIR = OUT_DIR / "_cache"
FORWARD_BEFORE = Path("/tmp/forward_sha256_before_csi1000_lgbm_v2.json")
TOPN = 200
BUFFER_RANK = 400
TURN_CAP = 0.20
N_FEAT = 11  # F1–F11
FEATURES = v1.FEATURES[:N_FEAT]


def is_star(code: str) -> bool:
    """科创板代码（SH688/SH689）。"""
    return code.startswith("SH688") or code.startswith("SH689")


def ffmcap_mask(panel: pd.DataFrame, date_pos: dict, code_pos: dict):
    """V1：自由流通市值 = 自由流通股本 × 未复权收盘；缺失用流通市值；二者皆缺则移出资格池。"""
    cols = ["qlib_code", "日期", "收盘价", "自由流通股本(股)", "流通市值(元)"]
    dates = sorted(date_pos, key=date_pos.get)
    code_set, frames = set(code_pos), []
    for year in range(int(dates[0][:4]), int(dates[-1][:4]) + 1):
        for part in sorted((v1.PANEL_ROOT / "daily" / f"year={year}").glob("*.parquet")):
            df = pd.read_parquet(part, columns=cols)
            frames.append(df[df["qlib_code"].isin(code_set)])
    p = pd.concat(frames, ignore_index=True)
    p["日期"] = pd.to_datetime(p["日期"]).dt.strftime("%Y-%m-%d")
    p = p[p["日期"].isin(date_pos)].drop_duplicates(["qlib_code", "日期"], keep="last")
    close = v1.to_matrix(p, "收盘价", date_pos, code_pos)
    ffs = v1.to_matrix(p, "自由流通股本(股)", date_pos, code_pos)
    fmc = v1.to_matrix(p, "流通市值(元)", date_pos, code_pos)
    ffm = ffs * close
    ffm = np.where(np.isfinite(ffm) & (ffm > 0), ffm, np.where(np.isfinite(fmc) & (fmc > 0), fmc, np.nan))
    used_fallback = int(np.sum(~(np.isfinite(ffs * close) & (ffs * close > 0)) & np.isfinite(ffm)))
    return np.isfinite(ffm), {"ffmcap": ffm, "ffmcap_fallback_cells": used_fallback}


def lot_qty(code: str, amount: float, px: float, cash: float) -> int:
    """按板块整手规则计算可买股数：主板/创业板 100 股整数倍；科创板 ≥200 股、1 股递增；受现金与最低佣金约束。"""
    unit, min_q = (1, 200) if is_star(code) else (v1.LOT, v1.LOT)
    amt = min(amount, cash)
    q = int(math.floor(amt / (px * (1 + v1.COMM + v1.TRANSFER)) / unit) * unit)
    while q >= min_q:
        notional = q * px
        if notional + max(v1.COMM * notional, v1.MIN_COMM) + v1.TRANSFER * notional <= cash + 1e-6:
            return q
        q -= unit
    return 0


def main() -> None:
    """数据 → 训练 → 回测 → 指标 → 落盘。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not FORWARD_BEFORE.exists():
        FORWARD_BEFORE.write_text(json.dumps(v1.snapshot_forward()))

    ds = v1.build_dataset(extra_mask_fn=ffmcap_mask)
    dates, codes, dpos = ds["dates"], ds["codes"], ds["date_pos"]
    n_d, n_c = len(dates), len(codes)
    ffm = ds["extra"]["ffmcap"]
    cov = ds["coverage"].drop(columns=["F12_NEG_ACCRUALS"])
    cov.to_csv(OUT_DIR / "feature_coverage_daily.csv", index=False)

    s0 = dpos[v1.FIRST_SIGNAL]
    sig_idx = list(range(s0, n_d - 1, v1.REBAL_STEP))
    # 复用 v1 训练函数：替换全局特征矩阵（去 F12）与超参（加 subsample_freq=1）
    v1.LGB_PARAMS = {**v1.LGB_PARAMS, "subsample_freq": 1}
    v1.G.update(dict(dates=dates, rd=ds["rd"], X=np.ascontiguousarray(ds["X"][:, :N_FEAT]), lab=ds["lab"],
                     pool_n=ds["pool_n"], sig_idx=sig_idx,
                     c_start=dpos[next(d for d in dates if d >= v1.CSI1000_START)]))
    pred_path, meta_path = CACHE_DIR / "predictions.npy", CACHE_DIR / "train_meta.json"
    if pred_path.exists() and meta_path.exists():
        score = np.load(pred_path)
        train_meta = json.loads(meta_path.read_text())
    else:
        score = np.full(len(ds["rd"]), np.nan)
        train_meta = []
        with mp.get_context("fork").Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
            for res in pool.imap_unordered(v1.train_one, range(len(sig_idx))):
                score[res["rows"]] = res["pred"]
                train_meta.append({k: (v.tolist() if isinstance(v, np.ndarray) else v)
                                   for k, v in res.items() if k not in ("rows", "pred")})
                print(f"[train] {len(train_meta)}/{len(sig_idx)} tau={dates[res['tau']]} "
                      f"best_iter={res['best_iter']}", flush=True)
        train_meta.sort(key=lambda x: x["k"])
        np.save(pred_path, score)
        meta_path.write_text(json.dumps(train_meta, ensure_ascii=False, indent=1))
    score_m = np.full((n_d, n_c), np.nan)
    score_m[ds["rd"], ds["rc"]] = score
    elig = ds["elig"]
    oos1 = dpos[v1.OOS_END]

    # ---------------- 信号层 ----------------
    ic_rows = []
    for di in range(s0, oos1 + 1):
        idx = np.where(elig[di] & np.isfinite(score_m[di]))[0]
        if idx.size < v1.MIN_POOL:
            continue
        s, fr, lm = score_m[di, idx], ds["fwd20"][di, idx], np.log(ds["mcap"][di, idx])
        ok = np.isfinite(fr) & np.isfinite(lm)
        if ok.sum() < 30:
            continue
        A = np.column_stack([np.ones(ok.sum()), lm[ok]])
        beta, *_ = np.linalg.lstsq(A, s[ok], rcond=None)
        ic_rows.append({"date": dates[di], "n": int(ok.sum()),
                        "rank_ic_neutral": float(pd.Series(s[ok] - A @ beta).corr(pd.Series(fr[ok]), method="spearman")),
                        "rank_ic_raw": float(pd.Series(s[ok]).corr(pd.Series(fr[ok]), method="spearman"))})
    ic_df = pd.DataFrame(ic_rows)

    # S4 前瞻：T+1 开盘进；T+21 开盘出，不可得顺延至 T+25 首个可得开盘，仍不可得用 T+25 最近有效收盘
    adj_open, adj_ff = ds["adj_open"], ds["adj_ff"]
    fwd_open = np.full((n_d, n_c), np.nan)
    for di in range(n_d - 26):
        ext = adj_ff[di + 25].copy()
        for k in range(25, 20, -1):  # 倒序覆盖，最终保留最早可得开盘
            o = adj_open[di + k]
            ext = np.where(np.isfinite(o), o, ext)
        fwd_open[di] = ext / adj_open[di + 1] - 1.0
    dec_rows = []
    for di in sig_idx:
        idx = np.where(elig[di] & np.isfinite(score_m[di]) & np.isfinite(fwd_open[di]))[0]
        if idx.size < v1.MIN_POOL:
            continue
        grp = pd.qcut(pd.Series(score_m[di, idx]).rank(method="first"), 10, labels=False).to_numpy()
        gm = pd.Series(fwd_open[di, idx]).groupby(grp).mean()
        dec_rows.append({"date": dates[di], **{f"G{i + 1}": float(gm.get(i, np.nan)) for i in range(10)},
                         "G10_minus_G1": float(gm.get(9, np.nan) - gm.get(0, np.nan))})
    dec_df = pd.DataFrame(dec_rows)

    # ---------------- 日频逐笔账本 ----------------
    open_, close, suspend = ds["open_"], ds["close"], ds["suspend"]
    lu, ld = ds["limit_up"], ds["limit_down"]
    fac_ff = pd.DataFrame(np.where(ds["factor"] > 0, ds["factor"], np.nan)).ffill().to_numpy()
    close_ok = (suspend == 0) & (close > 0)
    last_close = pd.DataFrame(np.where(close_ok, close, np.nan)).ffill().to_numpy()
    sig_set = set(sig_idx)
    cash = v1.INIT_CASH
    shares = np.zeros(n_c)
    pending_sell: set[int] = set()
    sell_first_day: dict[int, int] = {}
    buy_orders: dict[int, dict] = {}
    trades, nav_rows, pos_rows, period_rows, mcap_expo = [], [], [], [], []
    buys_ratio = np.zeros(n_d)
    st = {k: 0 for k in ["buy_orders", "buy_filled_t1", "buy_filled_delayed", "buy_expired", "buy_cash_cut",
                         "sell_orders", "sell_filled_t1", "sell_filled_delayed", "sell_cancelled_back_in_400",
                         "sell_deferred_by_cap", "buy_deferred_by_cap", "no_signal_dates", "ca_skip"]}

    def can_trade(di: int, ci: int, side: str) -> bool:
        """开盘可成交判断（停牌、涨停不可买、跌停不可卖）。"""
        if suspend[di, ci] != 0 or not (open_[di, ci] > 0):
            return False
        if side == "B":
            return not (np.isfinite(lu[di, ci]) and open_[di, ci] >= lu[di, ci] - 1e-9)
        return not (np.isfinite(ld[di, ci]) and open_[di, ci] <= ld[di, ci] + 1e-9)

    def mv(di: int, ci: int) -> float:
        """收盘市值，停牌用最近有效收盘。"""
        px = close[di, ci] if close_ok[di, ci] else last_close[di, ci]
        return float(shares[ci] * px) if np.isfinite(px) else 0.0

    prev_eq = v1.INIT_CASH
    for di in range(s0, oos1 + 1):
        d = dates[di]
        if di > s0:
            for ci in np.where(shares > 0)[0]:
                f0, f1 = fac_ff[di - 1, ci], fac_ff[di, ci]
                if np.isfinite(f0) and np.isfinite(f1) and f0 > 0:
                    shares[ci] *= f1 / f0
                else:
                    st["ca_skip"] += 1
            for ci in sorted(pending_sell):
                if shares[ci] <= 0:
                    pending_sell.discard(ci)
                    continue
                if not can_trade(di, ci, "S"):
                    continue
                px = open_[di, ci] * (1 - v1.SLIP)
                qty = shares[ci]
                notional = qty * px
                comm = max(v1.COMM * notional, v1.MIN_COMM)
                stamp = (v1.STAMP_OLD if d < v1.STAMP_CUTOFF else v1.STAMP_NEW) * notional
                tf = v1.TRANSFER * notional
                cash += notional - comm - stamp - tf
                shares[ci] = 0.0
                pending_sell.discard(ci)
                first = sell_first_day.pop(ci, di)
                st["sell_filled_t1" if first == di else "sell_filled_delayed"] += 1
                trades.append({"date": d, "code": codes[ci], "side": "SELL", "price": px, "shares": qty,
                               "amount": notional, "commission": comm, "stamp_tax": stamp, "transfer_fee": tf})
            # 买入：可执行订单按分数降序，现金不足时跨过的一只部分买入，其后当日不买（订单作废）
            exe = sorted([ci for ci, o in buy_orders.items() if di > o["sig"] and can_trade(di, ci, "B")],
                         key=lambda c: -buy_orders[c]["score"])
            cash_out = False
            for ci in exe:
                o = buy_orders.pop(ci)
                if cash_out:
                    st["buy_cash_cut"] += 1
                    continue
                px = open_[di, ci] * (1 + v1.SLIP)
                need = o["target"] * (1 + v1.COMM + v1.TRANSFER)
                if need > cash:
                    cash_out = True
                qty = lot_qty(codes[ci], o["target"], px, cash)
                if qty <= 0:
                    st["buy_cash_cut"] += 1
                    continue
                notional = qty * px
                comm = max(v1.COMM * notional, v1.MIN_COMM)
                tf = v1.TRANSFER * notional
                cash -= notional + comm + tf
                shares[ci] += qty
                buys_ratio[di] += notional / prev_eq
                st["buy_filled_t1" if di == o["sig"] + 1 else "buy_filled_delayed"] += 1
                trades.append({"date": d, "code": codes[ci], "side": "BUY", "price": px, "shares": qty,
                               "amount": notional, "commission": comm, "stamp_tax": 0.0, "transfer_fee": tf})
            for ci in [c for c, o in buy_orders.items() if di >= o["sig"] + v1.BUY_DEADLINE]:
                buy_orders.pop(ci)
                st["buy_expired"] += 1

        held = np.where(shares > 0)[0]
        eq = cash + sum(mv(di, ci) for ci in held)
        nav_rows.append({"date": d, "equity": eq, "cash": cash, "n_holdings": int(held.size)})
        if held.size:
            w = np.array([mv(di, ci) for ci in held]) / eq
            lm = np.log(ds["mcap"][di, held])
            pool = np.where(elig[di])[0]
            okm = np.isfinite(lm)
            if okm.any() and pool.size:
                mcap_expo.append({"date": d, "port_ln_mcap": float((w[okm] * lm[okm]).sum() / w[okm].sum()),
                                  "pool_ln_mcap": float(np.nanmean(np.log(ds["mcap"][di, pool])))})
            if di in sig_set:
                pos_rows += [{"date": d, "code": codes[c], "shares": shares[c], "weight": float(x)}
                             for c, x in zip(held, w)]
        prev_eq = eq

        if di in sig_set and di < oos1:
            idx = np.where(elig[di] & np.isfinite(score_m[di]))[0]
            if idx.size < v1.MIN_POOL:
                st["no_signal_dates"] += 1
                continue
            order = sorted(idx, key=lambda c: (-score_m[di, c], codes[c]))
            rank = {c: i + 1 for i, c in enumerate(order)}
            held_set = set(held.tolist())
            # V6：重新进入前 400 的待卖股撤单
            for ci in list(pending_sell):
                if rank.get(ci, 10 ** 9) <= BUFFER_RANK:
                    pending_sell.discard(ci)
                    sell_first_day.pop(ci, None)
                    st["sell_cancelled_back_in_400"] += 1
            in400 = sorted([c for c in held_set if rank.get(c, 10 ** 9) <= BUFFER_RANK], key=lambda c: rank[c])
            target_old = in400[:TOPN]
            new = [c for c in order[:TOPN] if c not in held_set][: TOPN - len(target_old)]
            tgt = target_old + new
            wsum = float(np.nansum(ffm[di, tgt])) if tgt else 0.0
            # 买入：新进股按分数降序累计目标金额，20% 上限，跨过的一只部分买入
            budget = TURN_CAP * eq
            n_new_ordered = 0
            for ci in new:  # new 已按分数降序
                amt = ffm[di, ci] / wsum * eq if wsum > 0 else 0.0
                if budget <= 0:
                    st["buy_deferred_by_cap"] += 1
                    continue
                amt = min(amt, budget)
                budget -= amt
                if ci in buy_orders:
                    continue
                buy_orders[ci] = {"target": amt, "sig": di, "score": float(score_m[di, ci])}
                st["buy_orders"] += 1
                n_new_ordered += 1
            # 卖出：跌出前 400 / 不在资格池的旧股，最差优先，按 T 收盘市值累计至 20%，跨过的一只本期不卖并停止
            out = [c for c in held_set if rank.get(c, 10 ** 9) > BUFFER_RANK and c not in pending_sell]
            out.sort(key=lambda c: (-rank.get(c, 10 ** 9), codes[c]))
            cum, n_sell = 0.0, 0
            for k, ci in enumerate(out):
                v = mv(di, ci)
                if cum + v > TURN_CAP * eq:
                    st["sell_deferred_by_cap"] += len(out) - k
                    break
                cum += v
                pending_sell.add(ci)
                sell_first_day[ci] = di + 1
                st["sell_orders"] += 1
                n_sell += 1
            period_rows.append({"date": d, "eligible": int(idx.size), "held": len(held_set),
                                "target_old": len(target_old), "buffer_old": len(in400) - len(target_old),
                                "out400": len(out), "new_target": len(new), "new_ordered": n_new_ordered,
                                "sell_ordered": n_sell, "pending_sell": len(pending_sell)})

    nav_df = pd.DataFrame(nav_rows).set_index("date")
    nav_df["nav"] = nav_df["equity"] / v1.INIT_CASH
    bidx = v1.load_bin_matrix("close", ["SH000852"], v1.load_full_calendar(), dates)[:, 0]
    bser = pd.Series(bidx, index=dates).loc[nav_df.index]
    nav_df["benchmark_nav"] = bser / bser.iloc[0]
    nav_df["buy_ratio"] = pd.Series(buys_ratio, index=dates).loc[nav_df.index]
    rn = nav_df["nav"].pct_change().fillna(0) - nav_df["benchmark_nav"].pct_change().fillna(0)
    nav_df["neutral_nav"] = (1 + rn).cumprod()

    def seg(start: str) -> dict:
        """区间指标：绝对口径（v1 函数）+ 市场中性近似 P4/P5。"""
        i0 = max(nav_df.index.get_indexer([start])[0] - 1, 0)
        sub = nav_df.iloc[i0:]
        m = v1.portfolio_metrics(sub["nav"] / sub["nav"].iloc[0],
                                 sub["benchmark_nav"] / sub["benchmark_nav"].iloc[0], sub["buy_ratio"].iloc[1:])
        nn = sub["neutral_nav"] / sub["neutral_nav"].iloc[0]
        r = nn.pct_change().iloc[1:].to_numpy()
        vol = float(np.std(r, ddof=1) * math.sqrt(252))
        a = v1.ann(float(nn.iloc[-1]), len(nn) - 1)
        m.update({"abs_sharpe": m.pop("P4_sharpe"), "abs_max_drawdown": m.pop("P5_max_drawdown"),
                  "neutral_annual_return": a, "neutral_annual_vol": vol,
                  "P4_neutral_sharpe": a / vol if vol > 0 else float("nan"),
                  "P5_neutral_max_drawdown": v1.max_dd(nn.to_numpy()), "neutral_nav_end": float(nn.iloc[-1])})
        return m

    p_full, p_l2 = seg(v1.OOS_START), seg(v1.L2_SUB_START)
    s_full = v1.signal_metrics(ic_df, dec_df)
    s_l2 = v1.signal_metrics(ic_df[ic_df["date"] >= v1.L2_SUB_START], dec_df[dec_df["date"] >= v1.L2_SUB_START])
    gates = {
        "S1_rank_ic_neutral_mean_ge_0.025": s_full["S1_rank_ic_neutral_mean"] >= 0.025,
        "S2_icir_ge_0.30": s_full["S2_icir_x_sqrt12"] >= 0.30,
        "S3_ic_pos_ratio_ge_0.55": s_full["S3_ic_positive_ratio"] >= 0.55,
        "S4_ls_mean_ge_0.01": s_full["S4_ls_mean_per_period"] >= 0.01,
        "S5_ls_sharpe_ge_0.8": s_full["S5_ls_sharpe_sqrt12"] >= 0.8,
        "P1_annual_excess_ge_0.05": p_full["P1_annual_excess"] >= 0.05,
        "P2_ir_ge_0.50": p_full["P2_info_ratio"] >= 0.50,
        "P3_te_le_0.0775": p_full["P3_tracking_error"] <= 0.0775,
        "P4_neutral_sharpe_ge_0.70": p_full["P4_neutral_sharpe"] >= 0.70,
        "P5_neutral_mdd_le_0.35": p_full["P5_neutral_max_drawdown"] <= 0.35,
        "P6_monthly_winrate_ge_0.55": p_full["P6_monthly_excess_winrate"] >= 0.55,
        "P7_turnover_le_2.50": p_full["P7_annual_one_side_turnover"] <= 2.50,
    }
    gates = {k: bool(v) for k, v in gates.items()}
    verdict = "PASS" if all(gates.values()) else "FAIL"

    yr = []
    for y, g in nav_df.iloc[1:].groupby(nav_df.index[1:].str[:4]):
        base = nav_df.iloc[nav_df.index.get_indexer([g.index[0]])[0] - 1]
        pr = float(g["nav"].iloc[-1] / base["nav"] - 1)
        br = float(g["benchmark_nav"].iloc[-1] / base["benchmark_nav"] - 1)
        nr = float(g["neutral_nav"].iloc[-1] / base["neutral_nav"] - 1)
        yr.append({"year": y, "port_return": pr, "bench_return": br, "excess_diff": pr - br, "neutral_return": nr})
    yr_df = pd.DataFrame(yr)
    gain = np.sum([np.array(m["gain"]) for m in train_meta], axis=0)
    fi = pd.DataFrame({"feature": FEATURES, "gain_sum": gain, "gain_share": gain / gain.sum()}).sort_values(
        "gain_sum", ascending=False)
    me_df = pd.DataFrame(mcap_expo)
    per_df = pd.DataFrame(period_rows)
    d6 = {**st, "buy_unfilled_first_day_ratio": 1 - st["buy_filled_t1"] / max(st["buy_orders"], 1),
          "sell_unfilled_first_day_ratio": 1 - st["sell_filled_t1"] / max(st["sell_orders"], 1)}
    cov_oos = cov[cov["date"] >= v1.OOS_START]
    cov_sum = {f: {"first_date_cov_gt_0": (cov.loc[cov[f] > 0, "date"].min() if (cov[f] > 0).any() else None),
                   "oos_mean_daily_coverage": float(cov_oos[f].mean())} for f in FEATURES}

    nav_df.reset_index().to_csv(OUT_DIR / "nav_daily.csv", index=False)
    pd.DataFrame(trades).to_csv(OUT_DIR / "trades.csv", index=False)
    pd.DataFrame(pos_rows).to_csv(OUT_DIR / "positions_on_signal_dates.csv", index=False)
    per_df.to_csv(OUT_DIR / "rebalance_periods.csv", index=False)
    ic_df.to_csv(OUT_DIR / "ic_daily.csv", index=False)
    dec_df.to_csv(OUT_DIR / "decile_returns_by_period.csv", index=False)
    yr_df.to_csv(OUT_DIR / "yearly_excess.csv", index=False)
    fi.to_csv(OUT_DIR / "feature_importance_gain.csv", index=False)
    me_df.to_csv(OUT_DIR / "mcap_exposure_daily.csv", index=False)
    pd.DataFrame([{k: v for k, v in m.items() if k != "gain"} for m in train_meta]).to_csv(
        OUT_DIR / "train_log.csv", index=False)

    fwd_after = v1.snapshot_forward()
    fwd_before = json.loads(FORWARD_BEFORE.read_text())
    fwd_ok = fwd_before["root_sha256"] == fwd_after["root_sha256"]
    (OUT_DIR / "forward_check.json").write_text(json.dumps(
        {"before": fwd_before["root_sha256"], "after": fwd_after["root_sha256"], "unchanged": fwd_ok}, indent=2))
    gate = {
        "package": PKG, "paper": "NO", "live": "NO", "forward_unchanged": fwd_ok, "verdict": verdict,
        "tradable": verdict == "PASS", "gates": gates, "signal_full": s_full, "signal_l2_sub": s_l2,
        "portfolio_full": p_full, "portfolio_l2_sub": p_l2,
        "D3_top_feature": fi["feature"].iloc[0], "D3_top_feature_share": float(fi["gain_share"].iloc[0]),
        "D4_industry_exposure": "NA（无 PIT 行业字段，不可计算）",
        "D5_mcap_exposure_ln_vs_pool_mean": float((me_df["port_ln_mcap"] - me_df["pool_ln_mcap"]).mean()),
        "D6_execution": d6, "n_signal_dates": len(sig_idx), "n_models": len(train_meta),
        "best_iter_median": float(np.median([m["best_iter"] for m in train_meta])),
        "avg_holdings": float(nav_df["n_holdings"].iloc[1:].mean()),
        "avg_cash_weight": float((nav_df["cash"] / nav_df["equity"]).iloc[1:].mean()),
        "holdings_at_end": int((shares > 0).sum()),
        "ffmcap_fallback_cells": ds["extra"]["ffmcap_fallback_cells"], "feature_coverage": cov_sum,
        "benchmark": "中证1000 价格指数（不含股息，超额可能包含股息遗漏）",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2, default=float))
    print(json.dumps(gate, ensure_ascii=False, indent=2, default=float))


if __name__ == "__main__":
    sys.exit(main())
