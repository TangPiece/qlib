#!/usr/bin/env python3
"""LightGBM_Model_Research_v1 —— P0 Final Dividend Resolution（方案 A：官方 H00300）。

职责：
  - 从中证官网 API 接入沪深300全收益指数 H00300（不覆盖 SH000300；禁止第三方静默替代）
  - 完整性审计、标签新旧对账、COST_V1 公司行为审计（只提案不改冻结账本）
  - 更新冻结配置与 P0_Final_Gate；不训练/预测/回测/搜参；不改 EP Forward；不调 AI Relay
Paper=NO，Live=NO。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yaml

_QLIB_EXAMPLES = Path(__file__).resolve().parent
_QLIB_ROOT = _QLIB_EXAMPLES.parent
_ALPHALENS_EXAMPLES = Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples")
for _p in (str(_ALPHALENS_EXAMPLES), str(_QLIB_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import qlib_bridge as qb  # noqa: E402

PACKAGE = "LightGBM_Model_Research_v1"
PHASE = "P0_Final_Dividend_Resolution"
OUT = _QLIB_EXAMPLES / "factor_lab_output" / PACKAGE
FORWARD_ROOT = _ALPHALENS_EXAMPLES / "factor_lab_output" / "EP_Shadow_Forward_Run_v1"
QLIB_DATA = Path("~/.qlib/qlib_data/cn_data").expanduser()
RAW_DIR = OUT / "raw_data" / "H00300"
LEDGER_PATH = _ALPHALENS_EXAMPLES / "portfolio_share_ledger.py"
PROTOCOL_PATH = Path("/Users/900game/Desktop/ai/alphalens/docs/research/trading_research_protocol_v1.md")

MARKET = "csi300"
BENCH_PRICE = "SH000300"
BENCH_TR = "H00300"  # Qlib instrument 代码（features/h00300）
IS_START, OOS_END = "2017-01-03", "2026-12-02"
DATA_END = "2026-12-04"
REQ_START = "2017-01-03"
PRIMARY_H = 21
AUX_H = (10, 21, 42)

# 既有冻结超参（threads 环境适配已记录；本阶段不改）
FROZEN_HP = {
    "loss": "mse",
    "learning_rate": 0.05,
    "num_leaves": 31,
    "max_depth": -1,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 5,
    "lambda_l1": 0.0,
    "lambda_l2": 1.0,
    "min_data_in_leaf": 100,
    "max_bin": 255,
    "num_boost_round": 1000,
    "early_stopping_rounds": 100,
    "seed": 2026,
    "num_threads": -1,
}

EXECUTION = {
    "requested_num_threads": -1,
    "effective_num_threads": 1,
    "predict_num_threads": 1,
    "reason": "Local Qlib macOS compatibility constraint. Single-thread execution enforced by Qlib.",
    "reproducibility": {
        "same_environment": "required",
        "same_config": "required",
        "bitwise_identity": "not_required",
        "numerical_tolerance": "documented",
    },
}


def _write_json(path: Path, obj: Any) -> None:
    """写 JSON；NaN→null。"""
    path.parent.mkdir(parents=True, exist_ok=True)

    def _default(o: Any) -> Any:
        if isinstance(o, (pd.Timestamp, datetime)):
            return str(o.date()) if hasattr(o, "date") else str(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, (np.floating,)):
            return None if not np.isfinite(o) else float(o)
        if isinstance(o, (np.bool_,)):
            return bool(o)
        return str(o)

    text = json.dumps(obj, indent=2, ensure_ascii=False, default=_default, allow_nan=True)
    path.write_text(re.sub(r"\bNaN\b", "null", text), encoding="utf-8")


def _sha256(path: Path) -> str:
    """文件 sha256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ds(x: Any) -> Optional[str]:
    """日期 → YYYY-MM-DD。"""
    return None if x is None or (isinstance(x, float) and not np.isfinite(x)) else str(pd.Timestamp(x).date())


def snapshot_forward() -> Dict[str, str]:
    """EP Forward 指纹。"""
    return {
        str(p.relative_to(FORWARD_ROOT)): _sha256(p)
        for p in sorted(FORWARD_ROOT.rglob("*"))
        if p.is_file()
    }


def load_official_h00300() -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """加载已下载的中证官方 API 合并 JSON；校验来源，拒绝 HTML 伪 Excel。"""
    merged = RAW_DIR / "index-perf_H00300_merged.json"
    if not merged.exists():
        raise FileNotFoundError("缺少官方 API 合并文件：%s" % merged)
    obj = json.loads(merged.read_text(encoding="utf-8"))
    df = pd.DataFrame(obj["data"])
    df["date"] = pd.to_datetime(df["tradeDate"].astype(str), format="%Y%m%d")
    df = df.sort_values("date").drop_duplicates("date", keep="last").set_index("date")
    # 伪 Excel（SPA HTML）不得当作官方行情
    xls = RAW_DIR / "H00300perf.xls"
    xls_note = None
    if xls.exists():
        head = xls.read_bytes()[:32]
        if head.startswith(b"<!DOCTYPE") or head.startswith(b"<html"):
            bad = RAW_DIR / "H00300perf.xls.INVALID_HTML"
            if not bad.exists():
                shutil.move(str(xls), str(bad))
            xls_note = (
                "uploads/file/autofile/perf/H00300perf.xls 返回 HTML 壳页，非 xls 二进制；"
                "已改名为 H00300perf.xls.INVALID_HTML；不以该文件作行情 SSOT"
            )
    meta = {
        "primary_source": "https://www.csindex.com.cn/csindex-home/perf/index-perf",
        "index_code": "H00300",
        "index_name_cn": "沪深300全收益指数",
        "index_name_en": "CSI 300 Total Return Index",
        "publisher": "中证指数有限公司（csindex）",
        "merged_file": str(merged),
        "merged_sha256": _sha256(merged),
        "parts": obj.get("parts", []),
        "downloaded_at": obj.get("downloaded_at"),
        "n_rows_raw": int(len(df)),
        "date_min": _ds(df.index.min()),
        "date_max": _ds(df.index.max()),
        "invalid_excel_note": xls_note,
        "third_party_used": False,
    }
    return df, meta


def write_qlib_h00300(df: pd.DataFrame) -> Dict[str, Any]:
    """将 H00300 写入 Qlib features/h00300，不覆盖 SH000300。

    close：官方全序列写入；open：仅写入官方非空值，缺失保持 NaN（禁止用 SH000300 填充）。
    factor 恒为 1（全收益点位本身已含再投资，不作二次复权）。
    """
    cal_txt = [l.strip() for l in (QLIB_DATA / "calendars" / "day.txt").read_text().splitlines() if l.strip()]
    cal = pd.DatetimeIndex([pd.Timestamp(x) for x in cal_txt])
    cal_pos = {d: i for i, d in enumerate(cal)}

    # 仅保留落在日历上的交易日；不把指数多出的非交易日写入
    use = df.loc[df.index.isin(cal)].copy()
    if use.empty:
        raise RuntimeError("H00300 与本地日历无交集")

    start_date = use.index.min()
    end_date = use.index.max()
    start_idx = cal_pos[start_date]
    # 按日历 reindex：缺日 NaN（不回填价格指数）
    aligned = use.reindex(cal[(cal >= start_date) & (cal <= end_date)])

    feat_dir = QLIB_DATA / "features" / "h00300"
    # 若已存在则整目录重建（本包专属 instrument，不碰 sh000300）
    if feat_dir.exists():
        shutil.rmtree(feat_dir)
    feat_dir.mkdir(parents=True, exist_ok=True)

    def _dump(field: str, series: pd.Series) -> Dict[str, Any]:
        arr = series.to_numpy(dtype=np.float64)
        # Qlib day.bin：float32，首元素为日历起点索引
        payload = np.hstack([np.array([start_idx], dtype=np.float64), arr]).astype("<f4")
        path = feat_dir / ("%s.day.bin" % field)
        payload.tofile(path)
        finite = np.isfinite(arr) & (arr > 0) if field != "factor" else np.isfinite(arr)
        return {
            "field": field,
            "path": str(path),
            "sha256": _sha256(path),
            "n": int(len(arr)),
            "n_finite_positive": int(finite.sum()) if field != "factor" else int(np.isfinite(arr).sum()),
            "start_calendar_index": int(start_idx),
            "start_date": _ds(start_date),
            "end_date": _ds(end_date),
        }

    close = pd.to_numeric(aligned["close"], errors="coerce")
    open_ = pd.to_numeric(aligned["open"], errors="coerce")
    high = pd.to_numeric(aligned.get("high"), errors="coerce") if "high" in aligned else open_
    low = pd.to_numeric(aligned.get("low"), errors="coerce") if "low" in aligned else open_
    # 无官方 open 的日：high/low/open 保持 NaN；close 有值
    factor = pd.Series(1.0, index=aligned.index)
    # change：官方 changePct/100；缺失则由 close 环比
    if "changePct" in aligned:
        change = pd.to_numeric(aligned["changePct"], errors="coerce") / 100.0
    else:
        change = close.pct_change()
    volume = pd.to_numeric(aligned.get("tradingVol"), errors="coerce") if "tradingVol" in aligned else pd.Series(np.nan, index=aligned.index)
    amount = pd.to_numeric(aligned.get("tradingValue"), errors="coerce") if "tradingValue" in aligned else pd.Series(np.nan, index=aligned.index)

    dumps = [
        _dump("close", close),
        _dump("open", open_),
        _dump("high", high),
        _dump("low", low),
        _dump("factor", factor),
        _dump("change", change),
        _dump("volume", volume),
        _dump("amount", amount),
        # adjclose = close（全收益点位）；便于统一接口
        _dump("adjclose", close),
        _dump("vwap", close),
    ]

    # instruments/all.txt 追加（若不存在）
    inst_all = QLIB_DATA / "instruments" / "all.txt"
    line = "H00300\t%s\t%s" % (_ds(start_date), _ds(min(end_date, pd.Timestamp(DATA_END))))
    text = inst_all.read_text(encoding="utf-8")
    if not re.search(r"^H00300\t", text, flags=re.M):
        with inst_all.open("a", encoding="utf-8") as f:
            if not text.endswith("\n"):
                f.write("\n")
            f.write(line + "\n")
        inst_action = "appended"
    else:
        # 更新起止
        new_lines = []
        for ln in text.splitlines():
            if ln.startswith("H00300\t"):
                new_lines.append(line)
            else:
                new_lines.append(ln)
        inst_all.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        inst_action = "updated"

    # 确认未改 SH000300
    sh_dir = QLIB_DATA / "features" / "sh000300"
    sh_ok = sh_dir.is_dir() and (sh_dir / "open.day.bin").exists()

    return {
        "instrument": BENCH_TR,
        "features_dir": str(feat_dir),
        "fields_written": dumps,
        "instruments_all_action": inst_action,
        "instruments_line": line,
        "sh000300_untouched_dir_exists": sh_ok,
        "filled_from_sh000300": False,
        "open_policy": "官方非空才写入；缺失为 NaN；禁止 SH000300 填充",
        "close_policy": "官方 close 全量按日历对齐写入；日历外指数日丢弃",
    }


def integrity_audit(df: pd.DataFrame) -> Dict[str, Any]:
    """H00300 完整性：覆盖、重复、缺失、跳变、与 SH000300 日期对齐。"""
    from qlib.data import D

    cal = pd.DatetimeIndex(D.calendar(start_time=REQ_START, end_time=DATA_END, freq="day"))
    sh = D.features([BENCH_PRICE], ["$open", "$close"], start_time=REQ_START, end_time=DATA_END, freq="day").droplevel(0)
    sh.index = pd.DatetimeIndex(sh.index)

    # 官方原始（未写 bin 前）与日历
    raw = df.copy()
    dup = int(raw.index.duplicated().sum())
    win = raw.loc[(raw.index >= pd.Timestamp(REQ_START)) & (raw.index <= pd.Timestamp(DATA_END))]
    # 对齐日历
    aligned = win.reindex(cal)
    miss_close = aligned["close"][~(np.isfinite(aligned["close"].to_numpy(dtype=float)) & (aligned["close"] > 0))]
    miss_open = aligned["open"][pd.isna(aligned["open"]) | ~(np.isfinite(pd.to_numeric(aligned["open"], errors="coerce")) & (pd.to_numeric(aligned["open"], errors="coerce") > 0))]

    # H00300 有但日历无：已在写入时丢弃；这里统计
    extra = win.index.difference(cal)

    # 异常跳变：|日收益|>15% 且与 SH000300 同日 |差|>5%
    h_close = pd.to_numeric(aligned["close"], errors="coerce")
    r_h = h_close.pct_change()
    r_s = sh["$close"].reindex(cal).pct_change()
    jump_flags = (r_h.abs() > 0.15) & ((r_h - r_s).abs() > 0.05)
    jumps = [
        {"date": _ds(d), "h_ret": float(r_h.loc[d]), "sh_ret": float(r_s.loc[d]) if np.isfinite(r_s.loc[d]) else None}
        for d in r_h.index[jump_flags.fillna(False)]
    ]

    # Qlib 读回校验
    hq = D.features([BENCH_TR], ["$open", "$close", "$factor"], start_time=REQ_START, end_time=DATA_END, freq="day")
    hq = hq.droplevel(0)
    hq.index = pd.DatetimeIndex(hq.index)
    hq = hq.reindex(cal)
    readback_close_miss = int((~(np.isfinite(hq["$close"]) & (hq["$close"] > 0))).sum())
    readback_open_finite = int((np.isfinite(hq["$open"]) & (hq["$open"] > 0)).sum())

    # Close 完整且研究窗覆盖 → 数据完整性对 Close 通过；Open 不完整但标签改用 Close 腿
    close_complete = int(len(miss_close)) == 0 and readback_close_miss == 0
    covers_required = (
        _ds(win.index.min()) <= REQ_START
        and _ds(win.index.max()) >= DATA_END
        and close_complete
    )

    return {
        "required_window": [REQ_START, DATA_END],
        "official_raw_window": [_ds(df.index.min()), _ds(df.index.max())],
        "calendar_days_in_required": int(len(cal)),
        "official_rows_in_required": int(len(win)),
        "duplicate_dates_in_official": dup,
        "close_missing_on_calendar": int(len(miss_close)),
        "close_missing_examples": [_ds(x) for x in miss_close.index[:10]],
        "open_missing_on_calendar": int(len(miss_open)),
        "open_finite_on_calendar": int(len(cal) - len(miss_open)),
        "open_coverage_note": (
            "中证 API 对 H00300 的 open 在研究窗大量为 null（仅 2021-09~2023-02 零星有值）；"
            "禁止用 SH000300 填充；正式标签基准腿改用官方 Close 同偏移"
        ),
        "extra_official_dates_not_in_calendar": [_ds(x) for x in extra[:10]],
        "n_extra_official_dates": int(len(extra)),
        "abnormal_jumps_vs_sh000300": jumps,
        "n_abnormal_jumps": int(len(jumps)),
        "qlib_readback_close_missing": readback_close_miss,
        "qlib_readback_open_finite": readback_open_finite,
        "filled_from_sh000300": False,
        "close_complete": bool(close_complete),
        "covers_required_window_close": bool(covers_required),
        "pass_close_integrity": bool(covers_required and dup == 0 and len(jumps) == 0),
        "pass_open_integrity": False,
        "price_field_for_label_benchmark": "$close",
        "label_price_rationale": (
            "官方 H00300 日频 SSOT 为收盘点位；Open 不完整且不可由 SH000300 严格推出；"
            "故 H00300_TR_H = Close[t+1+H]/Close[t+1]-1；个股仍用复权 Open 同偏移"
        ),
    }


def label_expr_stock(h: int) -> str:
    """个股：Open[t+1+H]/Open[t+1]-1。"""
    return "Ref($open, -%d)/Ref($open, -1) - 1" % (h + 1)


def label_expr_bench_close(h: int) -> str:
    """基准全收益：Close[t+1+H]/Close[t+1]-1。"""
    return "Ref($close, -%d)/Ref($close, -1) - 1" % (h + 1)


def label_expr_bench_open(h: int) -> str:
    """基准 Open 口径（仅诊断；多数日 NaN）。"""
    return "Ref($open, -%d)/Ref($open, -1) - 1" % (h + 1)


def _pct(a: np.ndarray, q: float) -> Optional[float]:
    if a.size == 0:
        return None
    return float(np.nanpercentile(a, q))


def _dist(arr: np.ndarray) -> Dict[str, Any]:
    a = arr[np.isfinite(arr)]
    return {
        "n": int(a.size),
        "mean": float(a.mean()) if a.size else None,
        "std": float(a.std(ddof=1)) if a.size > 1 else None,
        "p1": _pct(a, 1),
        "p5": _pct(a, 5),
        "p50": _pct(a, 50),
        "p95": _pct(a, 95),
        "p99": _pct(a, 99),
        "min": float(a.min()) if a.size else None,
        "max": float(a.max()) if a.size else None,
    }


def reconcile_labels() -> Dict[str, Any]:
    """新旧标签对账：旧=个股Open−SH000300Open；新=个股Open−H00300Close。"""
    from qlib.data import D

    pit = qb.load_point_in_time_mask(MARKET, IS_START, OOS_END)
    pit.index = pd.DatetimeIndex(pit.index)

    out: Dict[str, Any] = {"definitions": {}, "per_h": {}, "annual_bench_return_gap": {}}
    for h in AUX_H:
        se = label_expr_stock(h)
        be_old = label_expr_stock(h)  # SH000300 也用 open
        be_new = label_expr_bench_close(h)
        out["definitions"]["H%d" % h] = {
            "stock": se,
            "old_bench_SH000300_open": be_old + " @ SH000300",
            "new_bench_H00300_close": be_new + " @ H00300",
            "formal_new_YH": "Stock_adjOpen_H − H00300_Close_H",
        }
        st = D.features(D.instruments(MARKET), [se], start_time=IS_START, end_time=OOS_END, freq="day")
        old_b = D.features([BENCH_PRICE], [be_old], start_time=IS_START, end_time=OOS_END, freq="day").droplevel(0)
        new_b = D.features([BENCH_TR], [be_new], start_time=IS_START, end_time=OOS_END, freq="day").droplevel(0)
        old_b.index = pd.DatetimeIndex(old_b.index)
        new_b.index = pd.DatetimeIndex(new_b.index)
        w = st.iloc[:, 0].unstack(level=0)
        w.index = pd.DatetimeIndex(w.index)
        y_old = w.sub(old_b.iloc[:, 0].reindex(w.index), axis=0)
        y_new = w.sub(new_b.iloc[:, 0].reindex(w.index), axis=0)
        mem = pit.reindex(index=w.index, columns=w.columns).fillna(False)
        vo = y_old.where(mem).to_numpy(dtype=float).ravel()
        vn = y_new.where(mem).to_numpy(dtype=float).ravel()
        both = np.isfinite(vo) & np.isfinite(vn)
        delta = vn[both] - vo[both]
        out["per_h"]["H%d" % h] = {
            "old_Y_dist": _dist(vo),
            "new_Y_dist": _dist(vn),
            "delta_new_minus_old": _dist(delta),
            "corr_old_new": float(np.corrcoef(vo[both], vn[both])[0, 1]) if both.sum() > 2 else None,
            "n_both_finite": int(both.sum()),
        }

    # 年度：SH000300 close vs H00300 close 收益差
    cal = pd.DatetimeIndex(D.calendar(start_time=IS_START, end_time=DATA_END, freq="day"))
    sh = D.features([BENCH_PRICE], ["$close"], start_time=IS_START, end_time=DATA_END, freq="day").droplevel(0)
    hh = D.features([BENCH_TR], ["$close"], start_time=IS_START, end_time=DATA_END, freq="day").droplevel(0)
    sh.index = pd.DatetimeIndex(sh.index)
    hh.index = pd.DatetimeIndex(hh.index)
    both = pd.DataFrame({"sh": sh["$close"].reindex(cal), "h": hh["$close"].reindex(cal)}).dropna()
    r_sh = both["sh"].pct_change()
    r_h = both["h"].pct_change()
    for y, g in both.groupby(both.index.year):
        rs = g["sh"].iloc[-1] / g["sh"].iloc[0] - 1.0
        rh = g["h"].iloc[-1] / g["h"].iloc[0] - 1.0
        out["annual_bench_return_gap"][str(y)] = {
            "SH000300_close_span_ret": float(rs),
            "H00300_close_span_ret": float(rh),
            "H00300_minus_SH000300": float(rh - rs),
        }
    out["daily_ret_corr_sh_h"] = float(r_sh.corr(r_h))
    out["ic_impact_qualitative"] = (
        "新 Y 相对旧 Y 系统性下移约等于同期股息/再投资收益（见年度 H00300−SH000300）；"
        "截面排序大体保留（高相关），IC 符号预期稳定，但绝对 IC/分层多空超额相对全收益基准会变化；"
        "不可在未重训前把旧 ALSTM 资格 IC 直接当作新基准结论"
    )
    return out


def audit_corporate_actions() -> Dict[str, Any]:
    """COST_V1 / portfolio_share_ledger 公司行为处理审计（只读，不改代码）。"""
    src = LEDGER_PATH.read_text(encoding="utf-8")
    proto = PROTOCOL_PATH.read_text(encoding="utf-8") if PROTOCOL_PATH.exists() else ""

    checks = {
        "cash_dividend_credited_to_cash": {
            "present": False,
            "evidence": "portfolio_share_ledger 无分红入账逻辑；现金仅因买卖与费用变化",
        },
        "bonus_share_or_stock_dividend_adjusts_shares": {
            "present": False,
            "evidence": "持仓 shares 字典仅在买卖时增减，无送股/转增自动调整",
        },
        "split_consolidates_shares": {
            "present": False,
            "evidence": "无拆股/合股处理",
        },
        "mark_to_market_uses_raw_price": {
            "present": True,
            "evidence": "mark_equity / rebalance 使用 raw_open；协议 raw=adj/factor",
        },
        "holding_period_total_return_includes_cash_dividend": {
            "present": False,
            "evidence": (
                "两日间权益变化来自 raw 价格变动与调仓成本；除息日 raw 下跌但现金不增加 → "
                "持有期总收益不含现金分红"
            ),
        },
    }

    # 源码关键词扫描（佐证）
    keywords = {
        "dividend": len(re.findall(r"dividend|分红|派息|除息", src, flags=re.I)),
        "bonus": len(re.findall(r"bonus|送股|转增|拆股|合股|corporate", src, flags=re.I)),
        "raw_open": len(re.findall(r"raw_open", src)),
    }

    fix_proposal = {
        "id": "CA_FIX_V1_proposal_only",
        "do_not_apply_now": True,
        "summary": "在冻结 COST_V1 账本之上增加可选公司行为层（须独立裁决后改版，不得静默改 COST_V1 标签）",
        "steps": [
            "引入 PIT 公司行为日历（现金分红、送转、拆合股），来源与 H00300 官方口径可追溯",
            "除息日：持仓股数不变，cash += shares * cash_dividend_per_share（税前/税后税率需冻结）",
            "送转/拆股除权日：shares 按比例调整，使市值连续；与 raw 价格除权对齐",
            "日终盯市仍用 raw；总收益 = 价格盈亏 + 现金分红 − 费用",
            "新版本号（如 COST_V1_CA）与旧 COST_V1 产物并存；禁止覆盖已冻结实验账本",
            "P3 与 H00300 比较时启用含分红总收益账本，否则超额口径不一致",
        ],
        "until_then": "不得宣称交易收益与 H00300 全收益同口径；交易超额报告须标注「组合未计入现金分红」",
    }

    # CONDITIONAL：审计结论明确，有修正方案，但未实施
    gate = "CONDITIONAL"
    return {
        "ledger_path": str(LEDGER_PATH),
        "protocol_path": str(PROTOCOL_PATH),
        "keyword_counts_in_ledger": keywords,
        "checks": checks,
        "protocol_excerpt_note": "trading_research_protocol_v1 规定交易价 raw=adj/factor，未规定现金分红入账",
        "same_total_return_as_H00300": False,
        "corporate_action_audit_gate": gate,
        "fix_proposal": fix_proposal,
        "conclusion": (
            "COST_V1 正确处理佣金/印花税/整手，但不处理现金分红与股本公司行为；"
            "持仓总收益不含持有期现金分红 → 与 H00300 全收益不同口径；"
            "已文档化修正方案，待裁决；本阶段不改冻结账本代码/产物"
        ),
    }


def write_frozen_config() -> None:
    """更新正式基准为 H00300；SH000300 仅诊断。"""
    cfg = {
        "package": PACKAGE,
        "frozen_by": "ChatGPT 正式裁决方案 A + P0_Final_Dividend_Resolution",
        "phase": PHASE,
        "paper": False,
        "live": False,
        "data": {
            "provider_uri": "~/.qlib/qlib_data/cn_data",
            "region": "cn",
            "freq": "day",
            "universe": "csi300 PIT",
            "benchmark": BENCH_TR,
            "benchmark_name": "沪深300全收益指数",
            "benchmark_return_type": "total_return",
            "benchmark_price_field_for_label": "$close",
            "benchmark_diagnostic_only": BENCH_PRICE,
            "benchmark_note": (
                "正式研究基准 H00300（中证官方 API）；SH000300 仅诊断；"
                "不覆盖 SH000300；H00300 Open 不完整故标签基准腿用 Close"
            ),
        },
        "features": {
            "handler": "qlib.contrib.data.handler.Alpha158",
            "n_features": 158,
            "mix_others": False,
            "availability": "T Close",
            "infer_processors": [],
            "learn_processors": ["DropnaLabel"],
            "processor_note": "原始超额回归；无 CSZScoreNorm(label)；无 Winsorize",
        },
        "label": {
            "primary": "Y_H21",
            "definition_formal": "Stock_adjOpen[t+22]/Open[t+1]-1 − H00300_Close[t+22]/Close[t+1]-1",
            "entry": "T+1",
            "exit": "T+22",
            "aux_check_only": ["Y_H10", "Y_H42"],
            "task": "regression",
            "cs_zscore_norm_label": False,
            "winsorize": False,
            "stock_adjustment": "沿用现有复权 Open（含分红复权语义，见 Label_Reconciliation）",
            "old_diagnostic_label": "Y21_old = Stock_adjOpen − SH000300_Open（保留诊断，不覆盖旧文件）",
        },
        "windows": {"is": ["2017-01-03", "2022-12-30"], "oos": ["2023-01-03", "2026-12-02"]},
        "splits": {
            "is": {
                "train": {"start": "2017-01-03", "end": "2020-12-31", "role": "早停训练"},
                "validation": {"start": "2021-01-04", "end": "2021-12-31", "role": "一次早停"},
                "holdout": {
                    "start": "2022-01-04",
                    "end": "2022-12-30",
                    "role": "早停模型直接预测、不重训、不调参",
                    "retrain": False,
                },
            },
            "oos_expanding": {
                "rule": "每年此前全部成熟标签重训；固定 best_iteration；不再早停；2023 可用 2022 成熟样本但不可用其表现调参"
            },
        },
        "hyperparams": dict(FROZEN_HP),
        "execution": dict(EXECUTION),
        "comparison": {
            "alstm_mom_formal_benchmark_at_p3": BENCH_TR,
            "alstm_pred_untouched": True,
            "old_alstm_qualification_report_retained": True,
        },
        "cost": {
            "version": "COST_V1",
            "corporate_action": "未计入现金分红；与 H00300 不同口径；修正方案见 COST_V1_Corporate_Action_Audit.md",
        },
        "forbidden": [
            "搜参",
            "按 OOS 改特征/标签/窗口/超参",
            "覆盖 SH000300",
            "用 SH000300 填充 H00300",
            "第三方数据静默替代官方 H00300",
            "擅自修改已冻结 COST_V1 账本",
            "改 EP Forward",
            "Paper/Live",
            "本阶段训练/预测/回测",
        ],
    }
    text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
    (OUT / "config" / "frozen_config.yaml").write_text(text, encoding="utf-8")
    (OUT / "Updated_Frozen_Config.yaml").write_text(text, encoding="utf-8")
    # 兼容 remediation 文件名
    (OUT / "updated_frozen_config.yaml").write_text(text, encoding="utf-8")


def write_reports(
    source_manifest: Dict[str, Any],
    write_info: Dict[str, Any],
    integ: Dict[str, Any],
    labels: Dict[str, Any],
    corp: Dict[str, Any],
    gate: Dict[str, Any],
) -> None:
    """写全部交付 Markdown。"""
    y21 = labels["per_h"]["H21"]
    (OUT / "H00300_Data_Integrity_Report.md").write_text(
        "\n".join(
            [
                "# H00300 Data Integrity Report",
                "",
                f"- phase: `{PHASE}`",
                f"- pass_close_integrity: **{integ['pass_close_integrity']}**",
                f"- pass_open_integrity: **{integ['pass_open_integrity']}**",
                f"- filled_from_SH000300: `{integ['filled_from_sh000300']}`",
                "",
                "## 覆盖",
                "",
                f"- 要求窗：{integ['required_window']}",
                f"- 官方原始：{integ['official_raw_window']}",
                f"- 日历日数：{integ['calendar_days_in_required']}",
                f"- close 缺失：{integ['close_missing_on_calendar']}；open 缺失：{integ['open_missing_on_calendar']}",
                f"- open 有限日数：{integ['open_finite_on_calendar']}",
                f"- 异常跳变数：{integ['n_abnormal_jumps']}",
                f"- Qlib 读回 close 缺失：{integ['qlib_readback_close_missing']}",
                "",
                "## Open 政策",
                "",
                integ["open_coverage_note"],
                "",
                integ["label_price_rationale"],
                "",
                "## 写入",
                "",
                f"- features: `{write_info['features_dir']}`",
                f"- SH000300 untouched dir exists: {write_info['sh000300_untouched_dir_exists']}",
                f"- instruments: {write_info['instruments_all_action']} `{write_info['instruments_line']}`",
                "",
            ]
        ),
        encoding="utf-8",
    )

    (OUT / "Dividend_Benchmark_Reconciliation.md").write_text(
        "\n".join(
            [
                "# Dividend Benchmark Reconciliation",
                "",
                "## 口径",
                "",
                "- 个股：现有复权 Open（含分红复权）",
                "- 正式基准：H00300 Close（全收益点位）",
                "- 诊断基准：SH000300 Open/Close",
                "",
                "## 年度 H00300 − SH000300（收盘 span 收益差）",
                "",
                "| Year | SH000300 | H00300 | Diff |",
                "|---:|---:|---:|---:|",
            ]
            + [
                "| %s | %.4f | %.4f | %.4f |"
                % (
                    y,
                    v["SH000300_close_span_ret"],
                    v["H00300_close_span_ret"],
                    v["H00300_minus_SH000300"],
                )
                for y, v in sorted(labels["annual_bench_return_gap"].items())
            ]
            + [
                "",
                f"- 日收益相关（SH000300 vs H00300 close）：{labels['daily_ret_corr_sh_h']:.6f}",
                "",
                "## IC 口径变化（定性）",
                "",
                labels["ic_impact_qualitative"],
                "",
                "## 旧 Y21 vs 新 Y_H21（H21）",
                "",
                f"- corr: {y21['corr_old_new']}",
                f"- old mean/std: {y21['old_Y_dist']['mean']:.6f} / {y21['old_Y_dist']['std']:.6f}",
                f"- new mean/std: {y21['new_Y_dist']['mean']:.6f} / {y21['new_Y_dist']['std']:.6f}",
                f"- delta mean: {y21['delta_new_minus_old']['mean']:.6f}",
                "",
            ]
        ),
        encoding="utf-8",
    )

    (OUT / "Label_Reconciliation.md").write_text(
        "\n".join(
            [
                "# Label Reconciliation",
                "",
                "## 正式定义（不训练，仅冻结）",
                "",
                "- `Y_H21 = Stock_TR_21D − H00300_TR_21D`",
                "- 个股：`Ref($open,-22)/Ref($open,-1)-1`（复权 Open）",
                "- H00300：`Ref($close,-22)/Ref($close,-1)-1`（官方全收益收盘点位）",
                "- 入场 T+1、退出 T+22；H10/H42 同构",
                "- 无 Winsorize；无 CSZScoreNorm(label)",
                "",
                "## 个股分红调整语义",
                "",
                "- Qlib `$open` 为复权价；`factor` 用于还原 raw=`adj/factor`",
                "- 复权通常把历史价按分红送转调整，使价格序列连续 → 个股 Open 收益近似含再投资/除权调整",
                "- 与指数全收益仍可能存在权重、税率、再投资时点差异",
                "",
                "## 旧标签（诊断，不覆盖旧文件）",
                "",
                "- `Y21_old = Stock_adjOpen − SH000300_Open`",
                "",
                "## 分布差异摘要（H21）",
                "",
                "```json",
                json.dumps(y21, ensure_ascii=False, indent=2, default=str)[:4000],
                "```",
                "",
            ]
        ),
        encoding="utf-8",
    )

    (OUT / "COST_V1_Corporate_Action_Audit.md").write_text(
        "\n".join(
            [
                "# COST_V1 Corporate Action Audit",
                "",
                f"- corporate_action_audit_gate: **{corp['corporate_action_audit_gate']}**",
                f"- same_total_return_as_H00300: `{corp['same_total_return_as_H00300']}`",
                "",
                "## 结论",
                "",
                corp["conclusion"],
                "",
                "## 检查项",
                "",
            ]
            + [
                f"- **{k}**: present=`{v['present']}` — {v['evidence']}"
                for k, v in corp["checks"].items()
            ]
            + [
                "",
                "## 修正方案（提案 only，未实施）",
                "",
                "```json",
                json.dumps(corp["fix_proposal"], ensure_ascii=False, indent=2),
                "```",
                "",
                "## 禁止",
                "",
                "- 本阶段不得擅自修改已冻结 `portfolio_share_ledger.py` / COST_V1 产物",
                "- 在启用含分红账本前，不得宣称交易收益与 H00300 同口径",
                "",
            ]
        ),
        encoding="utf-8",
    )

    (OUT / "P0_Final_Dividend_Resolution_Report.md").write_text(
        "\n".join(
            [
                "# P0 Final Dividend Resolution Report",
                "",
                f"- generated_at: {datetime.now().isoformat(timespec='seconds')}",
                f"- phase: `{PHASE}`",
                f"- p0_verdict: **{gate['p0_verdict']}**",
                f"- dividend_benchmark_gate: **{gate['dividend_benchmark_gate']}**",
                f"- corporate_action_audit_gate: **{gate['corporate_action_audit_gate']}**",
                f"- interface_gate: **{gate['interface_gate']}**",
                f"- forward_untouched: `{gate['forward_untouched']}`",
                "",
                "## H00300 接入",
                "",
                f"- 来源：中证官方 API `csindex-home/perf/index-perf`",
                f"- 覆盖：{source_manifest['date_min']} ~ {source_manifest['date_max']}（研究窗 close 完整）",
                f"- 第三方替代：{source_manifest['third_party_used']}",
                f"- SH000300 覆盖：否",
                "",
                "## 标签",
                "",
                "- 正式基准 H00300 Close；旧 SH000300 标签仅诊断",
                "",
                "## 公司行为",
                "",
                corp["conclusion"],
                "",
                "## Open Questions",
                "",
            ]
            + [f"- {q}" for q in gate["open_questions"]]
            + ["",]
        ),
        encoding="utf-8",
    )


def main() -> None:
    """P0 Final Dividend Resolution 入口。"""
    t0 = datetime.now()
    for sub in ("config", "audit", "evaluation", "raw_data/H00300"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)

    before = snapshot_forward()
    _write_json(OUT / "audit" / "forward_sha256_before_final_dividend.json", before)

    df, source_manifest = load_official_h00300()
    # 若官方 close 研究窗不完整 → 停止，不写第三方
    win = df.loc[(df.index >= pd.Timestamp(REQ_START)) & (df.index <= pd.Timestamp(DATA_END))]
    if win.empty or win["close"].isna().all():
        gate = {
            "package": PACKAGE,
            "phase": PHASE,
            "dividend_benchmark_gate": "BLOCKED",
            "p0_verdict": "BLOCKED",
            "fail_root_causes": ["官方 H00300 研究窗无可用 close"],
            "paper": False,
            "live": False,
            "forward_untouched": True,
            "artifacts_written": True,
        }
        _write_json(OUT / "P0_Final_Gate.json", gate)
        _write_json(OUT / "gate.json", gate)
        print(json.dumps({"status": "BLOCKED", "reason": "no official close"}, ensure_ascii=False))
        return

    qb.init_qlib()
    write_info = write_qlib_h00300(df)
    # 重新 init 以便读到新 instrument（部分缓存场景）
    qb.init_qlib()
    integ = integrity_audit(df)
    labels = reconcile_labels()
    corp = audit_corporate_actions()

    _write_json(OUT / "H00300_Source_Manifest.json", {**source_manifest, "qlib_write": write_info})
    _write_json(OUT / "evaluation" / "h00300_integrity.json", integ)
    _write_json(OUT / "evaluation" / "label_reconciliation.json", labels)
    _write_json(OUT / "evaluation" / "corporate_action_audit.json", corp)

    write_frozen_config()

    after = snapshot_forward()
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    forward_ok = len(changed) == 0
    _write_json(
        OUT / "audit" / "forward_check_final_dividend.json",
        {
            "n_files_before": len(before),
            "n_files_after": len(after),
            "changed_files": changed,
            "forward_untouched": forward_ok,
        },
    )

    # Gates
    div_gate = "PASS" if integ["pass_close_integrity"] and not source_manifest["third_party_used"] else "FAIL"
    if not integ["covers_required_window_close"]:
        div_gate = "BLOCKED"
    corp_gate = corp["corporate_action_audit_gate"]
    interface_gate = "PASS"  # 继承 remediation，本阶段未改超参

    open_questions = [
        "H00300 官方 Open 不完整；标签基准腿使用 Close——是否接受该冻结（与个股 Open 存在价格类型不对称）？",
        "COST_V1 不含现金分红：P3 比较前是否授权 COST_V1_CA 修正方案？",
        "ALSTM/MOM 正式比较延至 P3 并用 H00300；旧资格报告仅历史证据",
        "伪 Excel URL 返回 HTML：是否还需人工从官网另存官方 xls 作双源校验？",
    ]

    # p0_verdict：股息 PASS 且公司行为有明确结论（PASS 或 CONDITIONAL+方案）
    if div_gate == "PASS" and corp_gate in {"PASS", "CONDITIONAL"} and forward_ok:
        p0_verdict = "PASS"
    elif div_gate in {"BLOCKED", "FAIL"}:
        p0_verdict = "FAIL" if div_gate == "FAIL" else "BLOCKED"
    else:
        p0_verdict = "FAIL"

    gate = {
        "package": PACKAGE,
        "phase": PHASE,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "interface_gate": interface_gate,
        "dividend_benchmark_gate": div_gate,
        "corporate_action_audit_gate": corp_gate,
        "comparison_window_gate": "PASS",  # 继承 remediation
        "forward_untouched": forward_ok,
        "paper": False,
        "live": False,
        "p0_verdict": p0_verdict,
        "fail_root_causes": (
            []
            if p0_verdict == "PASS"
            else ["dividend_benchmark_gate=%s" % div_gate, "corporate_action_audit_gate=%s" % corp_gate]
        ),
        "open_questions": open_questions,
        "key_numbers": {
            "h00300_official_date_min": source_manifest["date_min"],
            "h00300_official_date_max": source_manifest["date_max"],
            "h00300_close_missing_on_calendar": integ["close_missing_on_calendar"],
            "h00300_open_finite_on_calendar": integ["open_finite_on_calendar"],
            "h00300_n_abnormal_jumps": integ["n_abnormal_jumps"],
            "y21_old_mean": labels["per_h"]["H21"]["old_Y_dist"]["mean"],
            "y21_new_mean": labels["per_h"]["H21"]["new_Y_dist"]["mean"],
            "y21_delta_mean": labels["per_h"]["H21"]["delta_new_minus_old"]["mean"],
            "y21_old_new_corr": labels["per_h"]["H21"]["corr_old_new"],
            "annual_tr_minus_price": labels["annual_bench_return_gap"],
            "cost_v1_includes_cash_dividend": False,
        },
        "benchmark_formal": BENCH_TR,
        "benchmark_diagnostic": BENCH_PRICE,
        "no_training": True,
        "no_prediction": True,
        "no_param_search": True,
        "no_backtest": True,
        "sh000300_overwritten": False,
        "third_party_data_used": False,
        "artifacts_written": True,
        "runtime_sec": (datetime.now() - t0).total_seconds(),
    }

    write_reports(source_manifest, write_info, integ, labels, corp, gate)
    _write_json(OUT / "P0_Final_Gate.json", gate)
    _write_json(OUT / "gate.json", gate)
    _write_json(OUT / "updated_final_gate.json", gate)

    print(
        json.dumps(
            {
                "status": "COMPLETED",
                "p0_verdict": p0_verdict,
                "dividend_benchmark_gate": div_gate,
                "corporate_action_audit_gate": corp_gate,
                "forward_untouched": forward_ok,
                "h00300_close_complete": integ["pass_close_integrity"],
                "out": str(OUT),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
