# -*- coding: utf-8 -*-
"""DeepSeek 冻结规格 v3：中证1000 全成分指数增强（自由流通市值基准权重 × exp(0.6·z) 倾斜 + 0.15% 权重死区）。

模型与 v2 完全相同（F1–F11、LightGBM 含 subsample_freq=1、同种子同窗口），直接复用 v2 已缓存的预测分数；
本脚本只实现 v3 组合构建与 W1–W8 口径：
- 死区仅作用于已有持仓的加减仓；新建仓（含强制卖出后重新合格）不适用死区，按目标权重全额买；
- T+1 先卖后买；买单总额超过可用现金时 pro-rata 等比缩减；合格成分内不可交易订单当期不顺延；
- 非合格成分强制整只清仓，跌停顺延，下个信号日重新合格则撤单；
- 科创板 ≥200 股、1 股递增，卖后剩余 <200 股则清仓；主板/创业板 100 股整数倍，零股仅清仓时卖出；
- S5 年化因子冻结为 √(252/20)。
Paper=NO，Live=NO。不改 EP Forward。
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deepseek_csi1000_lgbm_n20m20_v1 as v1  # noqa: E402
import deepseek_csi1000_lgbm_n20m20_v2 as v2  # noqa: E402

PKG = "DeepSeek_CSI1000_LGBM_N20M20_v3"
OUT_DIR = Path(__file__).resolve().parent / "factor_lab_output" / PKG
V2_CACHE = Path(__file__).resolve().parent / "factor_lab_output" / v2.PKG / "_cache"
FORWARD_BEFORE = Path("/tmp/forward_sha256_before_csi1000_lgbm_v3.json")
LAMBDA = 0.6
DEADZONE = 0.0015


def target_weights(ffm_row: np.ndarray, s: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """合格成分内：基准权重 = 自由流通市值归一；目标 = w^b·exp(λz) 归一（z：1%/99% 缩尾后 ddof=0 标准化）。"""
    wb = ffm_row / ffm_row.sum()
    lo, hi = np.quantile(s, [0.01, 0.99])
    sc = np.clip(s, lo, hi)
    sd = sc.std()
    z = np.zeros_like(sc) if sd <= 1e-12 else (sc - sc.mean()) / sd
    w = wb * np.exp(LAMBDA * z)
    return wb, w / w.sum()


def buy_qty(code: str, amount: float, px: float) -> int:
    """买入股数：科创板 ≥200 股 1 股递增；其余 100 股整数倍（向下取整）。"""
    raw = amount / (px * (1 + v1.COMM + v1.TRANSFER))
    if v2.is_star(code):
        q = int(math.floor(raw))
        return q if q >= 200 else 0
    return int(math.floor(raw / v1.LOT) * v1.LOT)


def sell_qty(code: str, amount: float, px: float, held: float) -> float:
    """减仓股数：主板/创业板 100 股整数倍、零股仅清仓；科创板 ≥200 股、卖后剩余 <200 股则清仓、应卖 <200 且非清仓则不卖。"""
    raw = amount / px
    if v2.is_star(code):
        q = math.floor(raw)
        if held - q < 200:
            return held
        return float(q) if q >= 200 else 0.0
    q = math.floor(raw / v1.LOT) * v1.LOT
    full_lots = math.floor(held / v1.LOT) * v1.LOT
    # 应卖覆盖全部整手 → 连同零股一并清仓
    return held if q >= full_lots else float(q)


def main() -> None:
    """数据 → 复用 v2 预测 → 信号层 → v3 账本 → 指标 → 落盘。"""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if not FORWARD_BEFORE.exists():
        FORWARD_BEFORE.write_text(json.dumps(v1.snapshot_forward()))
    ds = v1.build_dataset(extra_mask_fn=v2.ffmcap_mask)
    dates, codes, dpos = ds["dates"], ds["codes"], ds["date_pos"]
    n_d, n_c = len(dates), len(codes)
    ffm, elig = ds["extra"]["ffmcap"], ds["elig"]
    score = np.load(V2_CACHE / "predictions.npy")
    train_meta = json.loads((V2_CACHE / "train_meta.json").read_text())
    score_m = np.full((n_d, n_c), np.nan)
    score_m[ds["rd"], ds["rc"]] = score
    s0, oos1 = dpos[v1.FIRST_SIGNAL], dpos[v1.OOS_END]
    sig_idx = list(range(s0, n_d - 1, v1.REBAL_STEP))
    sig_set = set(sig_idx)

    # ---------------- 信号层（与 v2 同分数；S4 退出顺延口径同 v2） ----------------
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
    adj_open, adj_ff = ds["adj_open"], ds["adj_ff"]
    fwd_open = np.full((n_d, n_c), np.nan)
    for di in range(n_d - 26):
        ext = adj_ff[di + 25].copy()
        for k in range(25, 20, -1):
            ext = np.where(np.isfinite(adj_open[di + k]), adj_open[di + k], ext)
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

    # ---------------- 账本 ----------------
    open_, close, suspend = ds["open_"], ds["close"], ds["suspend"]
    lu, ld = ds["limit_up"], ds["limit_down"]
    fac_ff = pd.DataFrame(np.where(ds["factor"] > 0, ds["factor"], np.nan)).ffill().to_numpy()
    close_ok = (suspend == 0) & (close > 0)
    last_close = pd.DataFrame(np.where(close_ok, close, np.nan)).ffill().to_numpy()
    cash = v1.INIT_CASH
    shares = np.zeros(n_c)
    forced_sell: set[int] = set()  # 非合格成分强制清仓（跌停顺延）
    forced_first: dict[int, int] = {}  # 强制卖单首个可执行日，用于区分 T+1 成交与顺延成交
    period_orders: list[dict] = []  # 当期合格成分订单（只在 T+1 执行一次）
    trades, nav_rows, per_rows, as_rows, mcap_expo, pos_rows = [], [], [], [], [], []
    buys_ratio = np.zeros(n_d)
    st = {k: 0 for k in ["new_build", "adj_trade", "deadzone_skip", "forced_sell_orders", "forced_sell_t1",
                         "forced_sell_delayed", "forced_sell_cancelled", "rebal_buy_filled", "rebal_sell_filled",
                         "untradable_skip", "lot_zero_skip", "cash_scaled_periods", "no_signal_dates", "ca_skip"]}
    k_list, d11 = [], []

    def can_trade(di: int, ci: int, side: str) -> bool:
        """开盘可成交判断。"""
        if suspend[di, ci] != 0 or not (open_[di, ci] > 0):
            return False
        if side == "B":
            return not (np.isfinite(lu[di, ci]) and open_[di, ci] >= lu[di, ci] - 1e-9)
        return not (np.isfinite(ld[di, ci]) and open_[di, ci] <= ld[di, ci] + 1e-9)

    def mv_vec(di: int, cis: np.ndarray) -> np.ndarray:
        """收盘市值向量，停牌用最近有效收盘。"""
        px = np.where(close_ok[di, cis], close[di, cis], last_close[di, cis])
        return shares[cis] * np.nan_to_num(px)

    def do_sell(di: int, ci: int, qty: float, tag: str) -> float:
        """开盘卖出 qty 股，返回回款。"""
        nonlocal cash
        px = open_[di, ci] * (1 - v1.SLIP)
        notional = qty * px
        comm = max(v1.COMM * notional, v1.MIN_COMM)
        stamp = (v1.STAMP_OLD if dates[di] < v1.STAMP_CUTOFF else v1.STAMP_NEW) * notional
        tf = v1.TRANSFER * notional
        cash += notional - comm - stamp - tf
        shares[ci] = max(shares[ci] - qty, 0.0)
        trades.append({"date": dates[di], "code": codes[ci], "side": "SELL", "price": px, "shares": qty,
                       "amount": notional, "commission": comm, "stamp_tax": stamp, "transfer_fee": tf, "tag": tag})
        return notional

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
            # 强制清仓（跌停顺延）
            for ci in sorted(forced_sell):
                if shares[ci] <= 0:
                    forced_sell.discard(ci)
                    continue
                if can_trade(di, ci, "S"):
                    first = forced_first.pop(ci, di)
                    do_sell(di, ci, shares[ci], "forced")
                    forced_sell.discard(ci)
                    st["forced_sell_t1" if first == di else "forced_sell_delayed"] += 1
            # 当期合格成分订单：仅在信号日次日执行一次
            if period_orders:
                untrad = 0.0
                for o in [o for o in period_orders if o["side"] == "S"]:
                    ci = o["ci"]
                    if not can_trade(di, ci, "S"):
                        untrad += o["dw"]
                        st["untradable_skip"] += 1
                        continue
                    q = sell_qty(codes[ci], o["amount"], open_[di, ci], shares[ci])
                    if q <= 0:
                        st["lot_zero_skip"] += 1
                        continue
                    do_sell(di, ci, q, "rebal")
                    st["rebal_sell_filled"] += 1
                buys = []
                for o in [o for o in period_orders if o["side"] == "B"]:
                    if can_trade(di, o["ci"], "B"):
                        buys.append(o)
                    else:
                        untrad += o["dw"]
                        st["untradable_skip"] += 1
                need = sum(o["amount"] for o in buys) * (1 + v1.COMM + v1.TRANSFER)
                kf = min(1.0, cash / need) if need > 0 else 1.0
                if kf < 1.0:
                    st["cash_scaled_periods"] += 1
                k_list.append({"date": d, "k": kf, "n_buys": len(buys)})
                for o in buys:
                    ci = o["ci"]
                    px = open_[di, ci] * (1 + v1.SLIP)
                    q = buy_qty(codes[ci], o["amount"] * kf, px)
                    unit = 1 if v2.is_star(codes[ci]) else v1.LOT
                    while q > 0:
                        notional = q * px
                        fee = max(v1.COMM * notional, v1.MIN_COMM) + v1.TRANSFER * notional
                        if notional + fee <= cash + 1e-6:
                            break
                        q -= unit
                        if v2.is_star(codes[ci]) and q < 200:
                            q = 0
                    if q <= 0:
                        st["lot_zero_skip"] += 1
                        continue
                    notional = q * px
                    comm = max(v1.COMM * notional, v1.MIN_COMM)
                    tf = v1.TRANSFER * notional
                    cash -= notional + comm + tf
                    shares[ci] += q
                    buys_ratio[di] += notional / prev_eq
                    st["rebal_buy_filled"] += 1
                    trades.append({"date": d, "code": codes[ci], "side": "BUY", "price": px, "shares": q,
                                   "amount": notional, "commission": comm, "stamp_tax": 0.0, "transfer_fee": tf,
                                   "tag": o["tag"]})
                # 强制卖出未成交部分计入 D11
                fs_unt = sum(mv_vec(di - 1, np.array([c]))[0] for c in forced_sell) / prev_eq if forced_sell else 0.0
                d11.append({"date": d, "untradable_weight": untrad + fs_unt})
                period_orders = []

        held = np.where(shares > 0)[0]
        mvh = mv_vec(di, held)
        eq = cash + float(mvh.sum())
        nav_rows.append({"date": d, "equity": eq, "cash": cash, "n_holdings": int(held.size)})
        # D7 主动份额（日频）：实际权重 vs 当日合格成分自由流通市值基准权重
        pool = np.where(elig[di] & np.isfinite(ffm[di]))[0]
        if pool.size and eq > 0:
            wb_full = np.zeros(n_c)
            wb_full[pool] = ffm[di, pool] / ffm[di, pool].sum()
            wa = np.zeros(n_c)
            wa[held] = mvh / eq
            as_rows.append({"date": d, "active_share": 0.5 * float(np.abs(wa - wb_full).sum()),
                            "cash_weight": cash / eq, "n_eligible": int(pool.size)})
            lm = np.log(ds["mcap"][di, held])
            okm = np.isfinite(lm)
            if okm.any():
                ww = mvh[okm] / mvh[okm].sum()
                mcap_expo.append({"date": d, "port_ln_mcap": float((ww * lm[okm]).sum()),
                                  "pool_ln_mcap": float(np.nanmean(np.log(ds["mcap"][di, pool])))})
        prev_eq = eq

        if di in sig_set and di < oos1:
            idx = np.where(elig[di] & np.isfinite(score_m[di]) & np.isfinite(ffm[di]))[0]
            if idx.size < v1.MIN_POOL:
                st["no_signal_dates"] += 1
                continue
            for c in [x for x in held]:
                pos_rows.append({"date": d, "code": codes[c], "shares": shares[c], "weight": float(mv_vec(di, np.array([c]))[0] / eq)})
            wb, w = target_weights(ffm[di, idx], score_m[di, idx])
            wmap = dict(zip(idx.tolist(), w.tolist()))
            cancelled = set()
            for ci in list(forced_sell):
                if ci in wmap:
                    forced_sell.discard(ci)
                    forced_first.pop(ci, None)
                    cancelled.add(ci)
                    st["forced_sell_cancelled"] += 1
            # 非合格持仓：强制清仓
            for ci in held:
                if ci not in wmap and ci not in forced_sell:
                    forced_sell.add(ci)
                    forced_first[ci] = di + 1
                    st["forced_sell_orders"] += 1
            orders = []
            n_dz = n_new = n_adj = 0
            for ci, wt in wmap.items():
                wc = float(mv_vec(di, np.array([ci]))[0] / eq) if shares[ci] > 0 else 0.0
                if wc == 0.0 or ci in cancelled:
                    if wt - wc > 0:
                        orders.append({"ci": ci, "side": "B", "amount": (wt - wc) * eq, "dw": abs(wt - wc), "tag": "new"})
                        n_new += 1
                    continue
                if abs(wt - wc) < DEADZONE:
                    n_dz += 1
                    continue
                n_adj += 1
                side = "B" if wt > wc else "S"
                orders.append({"ci": ci, "side": side, "amount": abs(wt - wc) * eq, "dw": abs(wt - wc), "tag": "adj"})
            st["new_build"] += n_new
            st["adj_trade"] += n_adj
            st["deadzone_skip"] += n_dz
            period_orders = orders
            per_rows.append({"date": d, "eligible": int(idx.size), "held": int(held.size), "new_build": n_new,
                             "adj_trade": n_adj, "deadzone_skip": n_dz,
                             "deadzone_skip_ratio": n_dz / max(n_dz + n_adj, 1),
                             "forced_sell_pending": len(forced_sell),
                             "target_active_share": 0.5 * float(np.abs(w - wb).sum())})

    nav_df = pd.DataFrame(nav_rows).set_index("date")
    nav_df["nav"] = nav_df["equity"] / v1.INIT_CASH
    bidx = v1.load_bin_matrix("close", ["SH000852"], v1.load_full_calendar(), dates)[:, 0]
    bser = pd.Series(bidx, index=dates).loc[nav_df.index]
    nav_df["benchmark_nav"] = bser / bser.iloc[0]
    nav_df["buy_ratio"] = pd.Series(buys_ratio, index=dates).loc[nav_df.index]
    rn = nav_df["nav"].pct_change().fillna(0) - nav_df["benchmark_nav"].pct_change().fillna(0)
    nav_df["neutral_nav"] = (1 + rn).cumprod()

    def seg(start: str) -> dict:
        """绝对口径 + 市场中性近似 P4/P5。"""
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
        "S5_ls_sharpe_sqrt12_6_ge_0.8": s_full["S5_ls_sharpe_sqrt12_6"] >= 0.8,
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

    as_df = pd.DataFrame(as_rows)
    d11_df = pd.DataFrame(d11)
    per_df = pd.DataFrame(per_rows)
    yr = []
    for y, g in nav_df.iloc[1:].groupby(nav_df.index[1:].str[:4]):
        base = nav_df.iloc[nav_df.index.get_indexer([g.index[0]])[0] - 1]
        pr = float(g["nav"].iloc[-1] / base["nav"] - 1)
        br = float(g["benchmark_nav"].iloc[-1] / base["benchmark_nav"] - 1)
        nr = float(g["neutral_nav"].iloc[-1] / base["neutral_nav"] - 1)
        a = as_df[as_df["date"].str[:4] == y]
        u = d11_df[d11_df["date"].str[:4] == y] if len(d11_df) else d11_df
        yr.append({"year": y, "port_return": pr, "bench_return": br, "excess_diff": pr - br, "neutral_return": nr,
                   "D7_active_share_mean": float(a["active_share"].mean()), "D10_cash_weight_mean": float(a["cash_weight"].mean()),
                   "D11_untradable_weight_mean": float(u["untradable_weight"].mean()) if len(u) else float("nan")})
    yr_df = pd.DataFrame(yr)
    gain = np.sum([np.array(m["gain"]) for m in train_meta], axis=0)
    fi = pd.DataFrame({"feature": v2.FEATURES, "gain_sum": gain, "gain_share": gain / gain.sum()}).sort_values(
        "gain_sum", ascending=False)
    me_df = pd.DataFrame(mcap_expo)

    nav_df.reset_index().to_csv(OUT_DIR / "nav_daily.csv", index=False)
    pd.DataFrame(trades).to_csv(OUT_DIR / "trades.csv", index=False)
    pd.DataFrame(pos_rows).to_csv(OUT_DIR / "positions_on_signal_dates.csv", index=False)
    per_df.to_csv(OUT_DIR / "rebalance_periods.csv", index=False)
    as_df.to_csv(OUT_DIR / "active_share_cash_daily.csv", index=False)
    d11_df.to_csv(OUT_DIR / "untradable_weight_by_period.csv", index=False)
    pd.DataFrame(k_list).to_csv(OUT_DIR / "cash_scale_by_period.csv", index=False)
    ic_df.to_csv(OUT_DIR / "ic_daily.csv", index=False)
    dec_df.to_csv(OUT_DIR / "decile_returns_by_period.csv", index=False)
    yr_df.to_csv(OUT_DIR / "yearly.csv", index=False)
    fi.to_csv(OUT_DIR / "feature_importance_gain.csv", index=False)
    me_df.to_csv(OUT_DIR / "mcap_exposure_daily.csv", index=False)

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
        "D6_execution": st,
        "D7_active_share_daily_mean": float(as_df["active_share"].iloc[1:].mean()),
        "D7_target_active_share_mean": float(per_df["target_active_share"].mean()),
        "D8_deadzone_skip_ratio_mean": float(per_df["deadzone_skip_ratio"].iloc[1:].mean()),
        "D8_deadzone_skip_total": st["deadzone_skip"], "D8_adj_trade_total": st["adj_trade"],
        "D8_new_build_total_not_in_denominator": st["new_build"],
        "D9_eligible_mean": float(per_df["eligible"].mean()),
        "D9_avg_holdings": float(nav_df["n_holdings"].iloc[1:].mean()),
        "D10_cash_weight_daily_mean": float(as_df["cash_weight"].iloc[1:].mean()),
        "D11_untradable_weight_period_mean": float(d11_df["untradable_weight"].mean()) if len(d11_df) else float("nan"),
        "cash_scaled_periods": st["cash_scaled_periods"],
        "cash_scale_k_mean": float(pd.DataFrame(k_list)["k"].mean()) if k_list else float("nan"),
        "model_reused_from": v2.PKG, "n_signal_dates": len(sig_idx),
        "benchmark": "中证1000 价格指数（不含股息，超额可能包含股息遗漏）；w^b 为自由流通市值近似权重，非官方调整市值权重",
    }
    (OUT_DIR / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2, default=float))
    print(json.dumps({k: gate[k] for k in ["verdict", "gates", "portfolio_full"]}, ensure_ascii=False, indent=2, default=float))


if __name__ == "__main__":
    sys.exit(main())
