# Copyright (c) Microsoft Corporation.
# Licensed under the MIT License.

"""L2 日频流水线单测：列名 strip、全 NaN 记 fail。"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from qlib.contrib.data.l2_daily.csv_io import normalize, read_csv_bytes
from qlib.contrib.data.l2_daily.engine import _append_symbol_result, _group_all_nan
from qlib.contrib.data.l2_daily.groups.trade import calc_trade_factors
from qlib.contrib.data.l2_daily._prep import prepare_trades


def test_normalize_strips_leading_spaces_in_headers() -> None:
    """2018 万得 CSV 逗号后带空格，列名必须 strip 才能被 prepare_trades 识别。"""
    raw = pd.DataFrame(
        {
            " 时间": ["093000000"],
            " 成交价格": ["100000"],
            " 成交数量": ["100"],
            " 成交代码": ["0"],
            " BS标志": ["B"],
            " 叫买序号": ["1"],
            " 叫卖序号": ["2"],
        }
    )
    frame = normalize(raw, "逐笔成交")
    assert "时间" in frame.columns
    assert "成交价格" in frame.columns
    assert " 时间" not in frame.columns


def test_read_csv_bytes_strips_spaced_headers() -> None:
    """gb18030 CSV 表头含前导空格时，读入后列名应干净。"""
    text = " 时间, 成交价格, 成交数量, 成交代码, BS标志, 叫买序号, 叫卖序号\n093000001,100000,200,0,B,1,2\n"
    frame = read_csv_bytes(text.encode("gb18030"), "逐笔成交")
    assert list(frame.columns)[:3] == ["时间", "成交价格", "成交数量"]
    prepared = prepare_trades(frame, "600000.SH")
    assert len(prepared) == 1


def test_group_all_nan_is_fail() -> None:
    """组内有效列全是 NaN 不能标 done。"""
    columns = ["l2_trade_count", "l2_vwap"]
    assert _group_all_nan({"l2_trade_count": float("nan"), "l2_vwap": float("nan")}, columns)
    assert not _group_all_nan({"l2_trade_count": 10937.0, "l2_vwap": 10.1}, columns)

    rows: list[dict] = []
    status_rows: list[dict] = []
    ok, fail = _append_symbol_result(
        trade_date="20180731",
        code="600000.SH",
        factor_group="trade",
        result={"l2_trade_count": float("nan"), "l2_vwap": float("nan")},
        columns=columns,
        rows=rows,
        status_rows=status_rows,
    )
    assert (ok, fail) == (0, 1)
    assert status_rows[0]["status"] == "failed"
    assert rows == []


def test_empty_trades_are_all_nan_fail() -> None:
    """成交明细为空时 trade 组返回全 NaN，编排应记 fail。"""
    result = calc_trade_factors(pd.DataFrame(), "600000.SH")
    columns = [k for k in result if k.startswith("l2_")]
    assert columns
    assert _group_all_nan(result, columns)
    assert math.isnan(float(result["l2_trade_count"]))


def test_canonical_symbol_normalizes_suffix() -> None:
    """万得目录大小写不稳，写入宽表必须统一成 .SH/.SZ。"""
    from qlib.contrib.data.l2_daily.util import canonical_symbol

    assert canonical_symbol("600000.sh") == "600000.SH"
    assert canonical_symbol("000001.sz") == "000001.SZ"
    assert canonical_symbol("600000.SH") == "600000.SH"
    # 沪市 5xxxxx 即使目录后缀错成 .SZ，也要规范成 .SH
    assert canonical_symbol("510050.SZ") == "510050.SH"
    assert canonical_symbol("501001.sz") == "501001.SH"


def test_market_of_treats_sh_funds_as_shanghai() -> None:
    """5xxxxx 为沪市基金/ETF；厂商错后缀也不能改市场判断。"""
    from qlib.contrib.data.l2_daily.util import market_of

    assert market_of("510300.SH") == "SH"
    assert market_of("501001.SZ") == "SH"
    assert market_of("588000") == "SH"
    assert market_of("600000.SH") == "SH"
    assert market_of("000001.SZ") == "SZ"
    assert market_of("159919.SZ") == "SZ"


def test_prepare_trades_keeps_sh_fund_empty_trade_code() -> None:
    """沪市基金成交代码常为空；误判 SZ 会滤光，必须按 SH 保留。"""
    # 模拟万得沪市 ETF：有成交代码列但值为空
    frame = pd.DataFrame(
        {
            "时间": ["093000001", "093001000"],
            "成交价格": [29570, 29580],
            "成交数量": [100, 200],
            "成交代码": ["", ""],
            "BS标志": ["B", "S"],
            "叫买序号": ["1", "2"],
            "叫卖序号": ["3", "4"],
        }
    )
    for code in ("510050.SH", "510050.SZ", "501001.SZ"):
        prepared = prepare_trades(frame, code)
        assert len(prepared) == 2, code
        assert not math.isnan(float(calc_trade_factors(frame, code)["l2_trade_count"]))


def test_prepare_trades_sz_equity_still_requires_trade_code_zero() -> None:
    """深市股票仍只保留成交代码 0；撤单 C 且价格 0 不进成交。"""
    equity = pd.DataFrame(
        {
            "时间": ["093000001", "093001000"],
            "成交价格": [100000, 0],
            "成交数量": [100, 200],
            "成交代码": ["0", "C"],
            "BS标志": ["B", ""],
            "叫买序号": ["1", "0"],
            "叫卖序号": ["2", "3"],
        }
    )
    prepared = prepare_trades(equity, "000001.SZ")
    assert len(prepared) == 1
    assert float(prepared.iloc[0]["qty"]) == 100.0

    # 仅撤单的深市 LOF：无有效成交，prep 为空
    cancel_only = pd.DataFrame(
        {
            "时间": ["093024960", "095625170"],
            "成交价格": [0, 0],
            "成交数量": [100, 1000],
            "成交代码": ["C", "C"],
            "BS标志": ["B", ""],
            "叫买序号": ["49035", "25913"],
            "叫卖序号": ["0", "0"],
        }
    )
    assert len(prepare_trades(cancel_only, "160142.SZ")) == 0
    assert math.isnan(float(calc_trade_factors(cancel_only, "160142.SZ")["l2_trade_count"]))


def test_is_default_symbol_includes_funds_excludes_convertible() -> None:
    """日频默认标的：A 股 + 场内基金/ETF；可转债仍排除。"""
    from qlib.contrib.data.l2_daily.util import is_default_symbol, is_equity, is_fund

    assert is_equity("600000.SH") and is_default_symbol("600000.SH")
    assert is_fund("510300.SH") and is_default_symbol("510300.SH")
    assert is_fund("159919.SZ") and is_default_symbol("159919.sz")
    assert is_fund("588000.SH") and is_default_symbol("588000")
    assert not is_fund("110059.SH")
    assert not is_default_symbol("110059.SH")
    assert not is_default_symbol("123456.SZ")


def test_list_codes_includes_funds(tmp_path: Path) -> None:
    """list_codes 应枚举股票与场内基金目录，跳过可转债。"""
    from qlib.contrib.data.l2_daily.engine import list_codes

    day = "20170510"
    for name in ("600000.SH", "159919.sz", "510300.SH", "110059.SH"):
        (tmp_path / day / name).mkdir(parents=True)
    codes = list_codes(tmp_path, day)
    assert "600000.SH" in codes
    assert "159919.sz" in codes
    assert "510300.SH" in codes
    assert "110059.SH" not in codes


def test_as_time_short_hhmmss_right_pads_ms() -> None:
    """沪市 HHMMSS（≤6 位或 000HHMMSS）应右补毫秒，不能停在 000091500。"""
    from qlib.contrib.data.l2_daily.util import CONTINUOUS_QUOTE_START, as_time

    clock = as_time(
        pd.Series([91500, "84518", "093000", "000093015", 93000000, "091500000", "000091500"])
    )
    assert clock.tolist() == [
        "091500000",
        "084518000",
        "093000000",
        "093015000",
        "093000000",
        "091500000",
        "091500000",
    ]
    # 连续竞价起点附近的短戳 / 左填充戳必须能进窗
    assert clock.iloc[2] >= CONTINUOUS_QUOTE_START
    assert clock.iloc[3] >= CONTINUOUS_QUOTE_START
    assert clock.iloc[4] >= CONTINUOUS_QUOTE_START



def test_canonicalize_panel_collapses_case_duplicates() -> None:
    """旧 .sh 空行和 .SH 实值折成一行，非空优先。"""
    from qlib.contrib.data.l2_daily.storage import canonicalize_panel

    frame = pd.DataFrame(
        [
            {"trade_date": "20170510", "symbol": "600000.sh", "l2_trade_count": float("nan"), "l2_vwap": float("nan")},
            {"trade_date": "20170510", "symbol": "600000.SH", "l2_trade_count": 12586.0, "l2_vwap": 14.7},
        ]
    )
    out = canonicalize_panel(frame)
    assert len(out) == 1
    assert out.iloc[0]["symbol"] == "600000.SH"
    assert out.iloc[0]["l2_trade_count"] == 12586.0
    assert out.iloc[0]["l2_vwap"] == 14.7


def test_merge_group_columns_folds_lowercase_existing() -> None:
    """existing 小写 + incoming 规范名只留一行，新旧列都在。"""
    from qlib.contrib.data.l2_daily.storage import merge_group_columns

    existing = pd.DataFrame(
        [
            {
                "trade_date": "20170510",
                "symbol": "600000.sh",
                "l2_trade_count": 12586.0,
                "l2_vwap": 14.7,
                "l2_obi5_mean": 0.1,
            }
        ]
    )
    incoming = [{"trade_date": "20170510", "symbol": "600000.SH", "l2_obi5_mean": 0.9}]
    merged = merge_group_columns(existing, incoming, ["l2_obi5_mean"], "20170510")
    assert len(merged) == 1
    assert merged.iloc[0]["symbol"] == "600000.SH"
    assert merged.iloc[0]["l2_trade_count"] == 12586.0
    assert merged.iloc[0]["l2_obi5_mean"] == 0.9


def test_zero_byte_quote_skips_book_keeps_trade(tmp_path: Path) -> None:
    """0 字节行情当缺源：book skipped，成交仍算，进程不抛。"""
    from qlib.contrib.data.l2_daily.catalog import ALL_GROUPS, GROUP_BOOK, factor_ids_for_group
    from qlib.contrib.data.l2_daily.engine import (
        _append_symbol_result,
        calc_groups_for_symbol,
        source_file_path,
    )

    code_dir = tmp_path / "20170510" / "600519.sh"
    code_dir.mkdir(parents=True)
    (code_dir / "行情.csv").write_bytes(b"")
    _write_gb18030(
        code_dir / "逐笔成交.csv",
        "时间,成交价格,成交数量,成交代码,BS标志,叫买序号,叫卖序号\n"
        "093000001,100000,200,0,B,1,2\n",
    )
    assert source_file_path(tmp_path, "20170510", "600519.sh", "行情") is None
    results = calc_groups_for_symbol(tmp_path, "20170510", "600519.sh", list(ALL_GROUPS))
    assert results["trade"] is not None
    assert results["trade"]["l2_trade_count"] == 1
    assert results["book"] is None

    rows: list[dict] = []
    status_rows: list[dict] = []
    ok, fail = _append_symbol_result(
        trade_date="20170510",
        code="600519.sh",
        factor_group=GROUP_BOOK,
        result=None,
        columns=factor_ids_for_group(GROUP_BOOK),
        rows=rows,
        status_rows=status_rows,
        books_root=tmp_path,
    )
    assert (ok, fail) == (0, 0)
    assert status_rows[0]["status"] == "skipped"
    assert status_rows[0]["symbol"] == "600519.SH"


def test_check_day_matches_lowercase_wide_symbol(tmp_path: Path) -> None:
    """宽表 600000.sh 也能对上 SAMPLE_CODES 的 600000.SH。"""
    from qlib.contrib.data.l2_daily.catalog import wide_columns
    from qlib.contrib.data.l2_daily.engine import calc_group_for_symbol
    from qlib.contrib.data.l2_daily.qa import check_day
    from qlib.contrib.data.l2_daily.util import canonical_symbol

    day = "20170510"
    _write_gb18030(
        tmp_path / day / "600000.sh" / "逐笔成交.csv",
        "时间,成交价格,成交数量,成交代码,BS标志,叫买序号,叫卖序号\n"
        "093000001,147000,100,0,B,1,2\n"
        "093100001,148000,100,0,S,3,4\n",
    )
    # ETF 同样进入日频宽表；补进 wide，避免随机补样对账误报。
    _write_gb18030(
        tmp_path / day / "159919.sz" / "逐笔成交.csv",
        "时间,成交价格,成交数量,成交代码,BS标志,叫买序号,叫卖序号\n"
        "093000001,100000,50,0,B,1,2\n",
    )
    live = calc_group_for_symbol(tmp_path, day, "600000.sh", "trade")
    assert live is not None
    live_etf = calc_group_for_symbol(tmp_path, day, "159919.sz", "trade")
    assert live_etf is not None
    row = {col: 1.0 for col in wide_columns()}
    row["trade_date"] = day
    row["symbol"] = "600000.sh"
    row["l2_trade_count"] = live["l2_trade_count"]
    row["l2_vwap"] = live["l2_vwap"]
    etf_row = {col: 1.0 for col in wide_columns()}
    etf_row["trade_date"] = day
    etf_row["symbol"] = "159919.sz"
    etf_row["l2_trade_count"] = live_etf["l2_trade_count"]
    etf_row["l2_vwap"] = live_etf["l2_vwap"]
    report = check_day(
        day=day,
        wide=pd.DataFrame([row, etf_row]),
        raw_root=tmp_path,
        old_wide=None,
        qa_dir=tmp_path / "qa",
    )
    assert report["ok"], report["errors"]
    sample = next(item for item in report["samples"] if canonical_symbol(item["symbol"]) == "600000.SH")
    assert sample["l2_trade_count"]["match"]
    assert sample["l2_vwap"]["match"]


def test_missing_trade_source_is_skipped_not_failed(tmp_path: Path) -> None:
    """没有逐笔成交文件时记 skipped，不抬失败率。"""
    from qlib.contrib.data.l2_daily.engine import _append_symbol_result

    day = tmp_path / "20170104" / "000029.SZ"
    day.mkdir(parents=True)
    (day / "行情.csv").write_text("x", encoding="utf-8")
    rows: list[dict] = []
    status_rows: list[dict] = []
    ok, fail = _append_symbol_result(
        trade_date="20170104",
        code="000029.SZ",
        factor_group="trade",
        result=None,
        columns=["l2_trade_count"],
        rows=rows,
        status_rows=status_rows,
        books_root=tmp_path,
    )
    assert (ok, fail) == (0, 0)
    assert rows == []
    assert status_rows[0]["status"] == "skipped"


def test_onesided_limit_down_book_is_skipped(tmp_path: Path) -> None:
    """全日跌停（买一=0）book 记 skipped，不抬失败率。"""
    from qlib.contrib.data.l2_daily.catalog import GROUP_BOOK, factor_ids_for_group
    from qlib.contrib.data.l2_daily.engine import _append_symbol_result, calc_group_for_symbol
    from qlib.contrib.data.l2_daily.groups.book import ONESIDED_LOCK_KEY, snapshot_onesided_lock
    from qlib.contrib.data.l2_daily.csv_io import read_csv_bytes

    day = "20200203"
    code_dir = tmp_path / day / "000004.SZ"
    _write_gb18030(
        code_dir / "行情.csv",
        "时间,申买价1,申卖价1,申买量1,申卖量1\n"
        "093100000,0,205400,0,100\n"
        "100000000,0,205400,0,100\n"
        "140000000,0,205400,0,100\n",
    )
    snap = read_csv_bytes((code_dir / "行情.csv").read_bytes(), "行情")
    assert snapshot_onesided_lock(snap)
    result = calc_group_for_symbol(tmp_path, day, "000004.SZ", GROUP_BOOK)
    assert result is not None
    assert result.get(ONESIDED_LOCK_KEY) is True

    rows: list[dict] = []
    status_rows: list[dict] = []
    ok, fail = _append_symbol_result(
        trade_date=day,
        code="000004.SZ",
        factor_group=GROUP_BOOK,
        result=result,
        columns=factor_ids_for_group(GROUP_BOOK),
        rows=rows,
        status_rows=status_rows,
        books_root=tmp_path,
    )
    assert (ok, fail) == (0, 0)
    assert rows == []
    assert status_rows[0]["status"] == "skipped"


def test_check_day_excludes_onesided_book_from_null_rate(tmp_path: Path) -> None:
    """涨跌停锁死标的不进 book 空值率；应算标的足够时 QA 通过。"""
    from qlib.contrib.data.l2_daily.catalog import factor_ids_for_group, wide_columns
    from qlib.contrib.data.l2_daily.engine import calc_group_for_symbol
    from qlib.contrib.data.l2_daily.qa import BOOK_NULL_MAX, check_day, group_null_rates

    day = "20200203"
    book_cols = factor_ids_for_group("book")
    # 两行都填满非 book 列，避免 trade 空值率误杀；仅锁死行 book 全 NaN
    ok_row = {col: 1.0 for col in wide_columns()}
    ok_row.update({"trade_date": day, "symbol": "000001.SZ"})
    locked_row = {col: 1.0 for col in wide_columns()}
    locked_row.update({"trade_date": day, "symbol": "000004.SZ"})
    for col in book_cols:
        ok_row[col] = 0.1
        locked_row[col] = float("nan")
    wide = pd.DataFrame([ok_row, locked_row])

    raw_rates = group_null_rates(wide)
    assert raw_rates["book"] >= BOOK_NULL_MAX
    excl_rates = group_null_rates(wide, book_exclude_symbols={"000004.SZ"})
    assert excl_rates["book"] < BOOK_NULL_MAX

    # 只建宽表内标的目录，避免 SAMPLE_CODES 抽到未入表的 600000.SH
    for code in ("000001.SZ", "000004.SZ"):
        _write_gb18030(
            tmp_path / day / code / "逐笔成交.csv",
            "时间,成交价格,成交数量,成交代码,BS标志,叫买序号,叫卖序号\n"
            "093000001,100000,100,0,B,1,2\n",
        )
    live = calc_group_for_symbol(tmp_path, day, "000001.SZ", "trade")
    assert live is not None
    wide.loc[wide["symbol"] == "000001.SZ", "l2_trade_count"] = live["l2_trade_count"]
    wide.loc[wide["symbol"] == "000001.SZ", "l2_vwap"] = live["l2_vwap"]
    live_locked = calc_group_for_symbol(tmp_path, day, "000004.SZ", "trade")
    assert live_locked is not None
    wide.loc[wide["symbol"] == "000004.SZ", "l2_trade_count"] = live_locked["l2_trade_count"]
    wide.loc[wide["symbol"] == "000004.SZ", "l2_vwap"] = live_locked["l2_vwap"]

    report = check_day(
        day=day,
        wide=wide,
        raw_root=tmp_path,
        old_wide=None,
        qa_dir=tmp_path / "qa",
        book_exclude_symbols={"000004.SZ"},
    )
    assert report["ok"], report["errors"]
    assert report["book_exclude_n"] == 1
    assert report["group_null_rates"]["book"] < BOOK_NULL_MAX


def test_drop_rows_without_trade_source(tmp_path: Path) -> None:
    """宽表丢掉缺逐笔成交的股票；缺源率按目录统计。"""
    from qlib.contrib.data.l2_daily.qa import (
        drop_rows_without_trade_source,
        trade_source_miss_rate,
    )

    day = tmp_path / "20170104"
    ok_dir = day / "000001.SZ"
    miss_dir = day / "000029.SZ"
    ok_dir.mkdir(parents=True)
    miss_dir.mkdir()
    (ok_dir / "逐笔成交.csv").write_text("t", encoding="utf-8")
    (miss_dir / "行情.csv").write_text("q", encoding="utf-8")
    wide = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000029.SZ"],
            "l2_trade_count": [10.0, float("nan")],
        }
    )
    kept = drop_rows_without_trade_source(wide, tmp_path, "20170104")
    assert list(kept["symbol"]) == ["000001.SZ"]
    assert trade_source_miss_rate(tmp_path, "20170104", ["000001.SZ", "000029.SZ"]) == 0.5


def test_resolve_code_dir_falls_back_on_wrong_market_suffix(tmp_path: Path) -> None:
    """沪市基金目录被打成 .SZ 时，用 .SH / 数字码仍能解析到真目录。"""
    from qlib.contrib.data.l2_daily.engine import resolve_code_dir, source_file_path
    from qlib.contrib.data.l2_daily.qa import drop_rows_without_trade_source, has_trade_source

    day = tmp_path / "20261201"
    vendor = day / "563850.SZ"
    vendor.mkdir(parents=True)
    (vendor / "逐笔成交.csv").write_text("t", encoding="utf-8")

    assert resolve_code_dir(day, "563850.SH") == "563850.SZ"
    assert resolve_code_dir(day, "563850.SZ") == "563850.SZ"
    assert source_file_path(tmp_path, "20261201", "563850.SH", "逐笔成交") is not None
    assert has_trade_source(tmp_path, "20261201", "563850.SH")

    # canonical 宽表行不能因后缀错配被 drop
    wide = pd.DataFrame({"symbol": ["563850.SH"], "l2_trade_count": [503.0]})
    kept = drop_rows_without_trade_source(wide, tmp_path, "20261201")
    assert list(kept["symbol"]) == ["563850.SH"]


def test_source_file_path_skips_empty_exact_dir_for_sibling(tmp_path: Path) -> None:
    """空壳 .SH 精确目录不能挡住同码有数据的 .SZ 兄弟。"""
    from qlib.contrib.data.l2_daily.engine import list_code_dir_candidates, source_file_path

    day = tmp_path / "20261201"
    shell = day / "563850.SH"
    real = day / "563850.SZ"
    shell.mkdir(parents=True)
    real.mkdir(parents=True)
    (shell / "逐笔成交.csv").write_bytes(b"")  # 0 字节占位
    (real / "逐笔成交.csv").write_text("ok", encoding="utf-8")

    cands = list_code_dir_candidates(day, "563850.SH")
    assert cands[0] == "563850.SH"
    assert "563850.SZ" in cands

    hit = source_file_path(tmp_path, "20261201", "563850.SH", "逐笔成交")
    assert hit is not None
    assert hit.parent.name == "563850.SZ"


def test_list_code_dir_candidates_prefers_canonical_suffix(tmp_path: Path) -> None:
    """同码双后缀且都有文件时，优先 canonical 市场目录。"""
    from qlib.contrib.data.l2_daily.engine import list_code_dir_candidates, source_file_path

    day = tmp_path / "20261201"
    for name in ("510050.SZ", "510050.SH"):
        path = day / name
        path.mkdir(parents=True)
        (path / "逐笔成交.csv").write_text(name, encoding="utf-8")

    cands = list_code_dir_candidates(day, "510050")
    assert cands[0] == "510050.SH"
    hit = source_file_path(tmp_path, "20261201", "510050", "逐笔成交")
    assert hit is not None and hit.parent.name == "510050.SH"


def test_sh_fund_wrong_suffix_uses_shanghai_order_cancel_path() -> None:
    """厂商 510050.SZ 目录名仍必须走沪市委托 A + 委托流撤单 D。"""
    from qlib.contrib.data.l2_daily._prep import cancel_records, reconstruct_orders

    orders = pd.DataFrame(
        {
            "交易所委托号": ["100", "200", "300"],
            "委托类型": ["A", "0", "D"],
            "委托代码": ["B", "S", "B"],
            "委托数量": [100, 200, 50],
            "委托价格": [100000, 100000, 100000],
            "时间": ["093000000", "093001000", "093002000"],
        }
    )
    # 沪市风格成交：成交代码为空；主动买对应叫买序号
    trades = pd.DataFrame(
        {
            "时间": ["093030000"],
            "成交价格": [100000],
            "成交数量": [100],
            "成交代码": [""],
            "BS标志": ["B"],
            "叫买序号": ["100"],
            "叫卖序号": ["999"],
        }
    )
    # 错后缀仍按 SH：只保留委托类型 A，并与成交补量 outer merge
    book = reconstruct_orders(orders, trades, "510050.SZ")
    assert set(book["order_id"].astype(str)) == {"100"}
    assert float(book.loc[book["order_id"].astype(str).eq("100"), "qty"].iloc[0]) == 200.0

    # 沪市撤单只看委托流 D，不看成交里的 C
    cancels = cancel_records(orders, trades, "510050.SZ")
    assert list(cancels["order_id"].astype(str)) == ["300"]

    trades_only_c = pd.DataFrame(
        {
            "时间": ["093040000"],
            "成交价格": [0],
            "成交数量": [10],
            "成交代码": ["C"],
            "BS标志": [""],
            "叫买序号": ["400"],
            "叫卖序号": ["0"],
        }
    )
    assert len(cancel_records(orders.iloc[:1], trades_only_c, "510050.SZ")) == 0
    # 对照：真深市会吃成交 C
    assert len(cancel_records(orders.iloc[:1], trades_only_c, "159919.SZ")) == 1


def test_dropna_cols_drops_missing_trade_count() -> None:
    """Fillna 之前丢掉 l2_trade_count 为空的行。"""
    from qlib.data.dataset.processor import DropnaCols

    frame = pd.DataFrame(
        {
            "l2_trade_count": [10.0, float("nan"), 3.0],
            "l2_vwap": [1.0, 2.0, float("nan")],
        }
    )
    out = DropnaCols(col_list=["l2_trade_count"])(frame)
    assert list(out.index) == [0, 2]
    multi = pd.DataFrame(
        [[10.0, 1.0], [float("nan"), 2.0]],
        columns=pd.MultiIndex.from_tuples([("feature", "l2_trade_count"), ("feature", "l2_vwap")]),
    )
    out_multi = DropnaCols(col_list=["l2_trade_count"])(multi)
    assert len(out_multi) == 1


def test_delete_day_sources_keep_archive(tmp_path: Path) -> None:
    """失败只删解压目录；通过才连 7z 一起删。"""
    from qlib.contrib.data.l2_daily.prepare import delete_day_sources

    day_dir = tmp_path / "20220601"
    archive = tmp_path / "20220601.7z"
    day_dir.mkdir()
    (day_dir / "x.csv").write_text("ok", encoding="utf-8")
    archive.write_bytes(b"7z")

    removed = delete_day_sources("20220601", tmp_path, keep_archive=True)
    assert str(day_dir) in removed
    assert not day_dir.exists()
    assert archive.is_file()

    day_dir.mkdir()
    (day_dir / "x.csv").write_text("ok", encoding="utf-8")
    removed = delete_day_sources("20220601", tmp_path, keep_archive=False)
    assert str(archive) in removed
    assert not archive.exists()
    assert not day_dir.exists()


def _write_gb18030(path: Path, text: str) -> None:
    """写入万得同款 gb18030 CSV，供计算单测使用。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("gb18030"))


def test_source_file_path_ignores_parquet_only(tmp_path: Path) -> None:
    """只有 Parquet、没有 CSV 时视为缺源。"""
    from qlib.contrib.data.l2_daily.engine import source_file_path
    from qlib.contrib.data.l2_daily.prepare import day_has_sources

    code_dir = tmp_path / "20170116" / "000001.SZ"
    code_dir.mkdir(parents=True)
    (code_dir / "逐笔成交.parquet").write_bytes(b"parq")
    assert source_file_path(tmp_path, "20170116", "000001.SZ", "逐笔成交") is None
    assert not day_has_sources(tmp_path, "20170116")


def test_calc_groups_for_symbol_reads_each_file_once(tmp_path: Path, monkeypatch) -> None:
    """四组同算时每类 CSV 只读一次，且四组都有结果。"""
    from qlib.contrib.data.l2_daily import engine
    from qlib.contrib.data.l2_daily.catalog import ALL_GROUPS

    code_dir = tmp_path / "20170116" / "000001.SZ"
    _write_gb18030(
        code_dir / "逐笔成交.csv",
        "时间,成交价格,成交数量,成交代码,BS标志,叫买序号,叫卖序号\n"
        "093000001,100000,200,0,B,1,2\n"
        "093100001,100100,100,0,S,3,4\n",
    )
    _write_gb18030(
        code_dir / "行情.csv",
        "时间,申买价1,申卖价1,申买量1,申卖量1\n093100000,100000,100200,100,80\n",
    )
    _write_gb18030(
        code_dir / "逐笔委托.csv",
        "时间,交易所委托号,委托类型,委托代码,委托价格,委托数量\n093000000,1,A,1,100000,200\n",
    )

    reads: list[str] = []
    original = engine._read_path

    def _count_read(path, ftype):
        reads.append(ftype)
        return original(path, ftype)

    monkeypatch.setattr(engine, "_read_path", _count_read)
    results = engine.calc_groups_for_symbol(tmp_path, "20170116", "000001.SZ", list(ALL_GROUPS))
    assert set(results) == set(ALL_GROUPS)
    assert results["trade"] is not None
    assert results["trade"]["l2_trade_count"] == 2
    assert set(reads) == {"行情", "逐笔成交", "逐笔委托"}
    assert len(reads) == 3


def test_run_one_day_recycles_csv_dir_on_fail(tmp_path: Path) -> None:
    """计算/质检失败也要删解压目录，只留 7z。"""
    from qlib.contrib.data.l2_daily.pipeline import run_one_day

    day = "20170116"
    code_dir = tmp_path / day / "000001.SZ"
    _write_gb18030(
        code_dir / "行情.csv",
        "时间,申买价1,申卖价1,申买量1,申卖量1\n093100000,100000,100200,100,80\n",
    )
    archive = tmp_path / f"{day}.7z"
    archive.write_bytes(b"7z")
    out = tmp_path / "out"
    summary = run_one_day(
        day,
        books_root=tmp_path,
        output_root=out,
        workers=1,
        upload_r2=False,
        compact_months=False,
        delete_sources=True,
    )
    assert int(summary["failed"]) > 0
    assert not (tmp_path / day).exists()
    assert archive.is_file()
    assert any(str(tmp_path / day) in item for item in summary.get("deleted") or [])


def test_load_r2_env_fills_empty_keys_only(tmp_path: Path, monkeypatch) -> None:
    """本仓库 .env 只填空键，不覆盖已有环境变量。"""
    import os

    from qlib.contrib.data.l2_daily import r2_env

    r2_env.reset_r2_network_for_tests()
    env = tmp_path / ".env"
    env.write_text(
        "R2_ENDPOINT_URL=https://example.r2.cloudflarestorage.com\n"
        "R2_ACCESS_KEY_ID=from-file\n"
        "R2_SECRET_ACCESS_KEY=secret\n"
        "R2_BUCKET=level2\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("R2_ENV_FILE", str(env))
    monkeypatch.delenv("R2_ENDPOINT_URL", raising=False)
    monkeypatch.delenv("R2_BUCKET", raising=False)
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "keep-me")
    r2_env._LOADED = None
    assert r2_env.load_r2_env() == env
    assert os.environ["R2_ENDPOINT_URL"].startswith("https://example")
    assert os.environ["R2_ACCESS_KEY_ID"] == "keep-me"
    assert os.environ["R2_BUCKET"] == "level2"


def test_r2_client_bypasses_env_proxy(tmp_path: Path, monkeypatch) -> None:
    """默认直连：HTTPS_PROXY 指向死代理时，R2 client 也不走它。"""
    import os

    from qlib.contrib.data.l2_daily import r2_env, storage

    r2_env.reset_r2_network_for_tests()
    storage._client = None
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7890")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:7890")
    monkeypatch.delenv("LEVEL2_L2_DAILY_NO_PROXY", raising=False)
    monkeypatch.setenv("R2_ENV_FILE", str(tmp_path / "missing.env"))
    monkeypatch.setenv("R2_ENDPOINT_URL", "https://example.r2.cloudflarestorage.com")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "id")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "secret")
    monkeypatch.setenv("R2_BUCKET", "level2")

    r2_env.load_r2_env()
    assert "HTTPS_PROXY" not in os.environ
    assert "HTTP_PROXY" not in os.environ
    client = storage._r2_client()
    assert client.meta.config.proxies == {}
    storage._client = None
    r2_env.reset_r2_network_for_tests()


def test_upload_day_to_r2_none_when_unconfigured(tmp_path: Path, monkeypatch) -> None:
    """未配置时不假装 uploaded。"""
    from qlib.contrib.data.l2_daily import storage

    monkeypatch.setenv("R2_ENV_FILE", str(tmp_path / "missing.env"))
    for key in ("R2_ENDPOINT_URL", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
        monkeypatch.delenv(key, raising=False)
    storage.set_r2_uploader(None)
    storage._client = None
    path = storage.day_path(tmp_path, "20170103")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"parquet")
    assert storage.upload_day_to_r2(tmp_path, "20170103") is None


def test_parse_reupload_dates_from_local_factors(tmp_path: Path) -> None:
    """reupload --start/--end 按本地宽表筛日期，不看 raw。"""
    import argparse

    from qlib.contrib.data.l2_daily import storage
    from qlib.contrib.data.l2_daily.__main__ import _parse_explicit_dates

    for day in ("20170103", "20170313", "20170401"):
        path = storage.day_path(tmp_path, day)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    args = argparse.Namespace(
        dates="",
        start="20170101",
        end="20170313",
        output=str(tmp_path),
        factor_version=1,
        raw_dir="",
    )
    assert _parse_explicit_dates(args, from_factors=True) == ["20170103", "20170313"]


def test_publish_day_marks_r2_failure_without_raise(tmp_path: Path) -> None:
    """上传抛错时本地宽表已写、账本有该日、不往上抛。"""
    from qlib.contrib.data.l2_daily import publish, storage
    from qlib.contrib.data.l2_daily.catalog import wide_columns

    def _boom(_key: str, _payload: bytes) -> None:
        raise RuntimeError("r2 down")

    storage.set_r2_uploader(_boom)
    try:
        frame = pd.DataFrame([{col: ("20170103" if col == "trade_date" else "000001.SZ" if col == "symbol" else 1.0) for col in wide_columns()}])
        result = publish.publish_day(tmp_path, "20170103", frame)
        assert result["r2_failed"] is True
        assert result["uri"] is None
        assert storage.day_path(tmp_path, "20170103").is_file()
        assert storage.list_r2_failed(tmp_path) == ["20170103"]
    finally:
        storage.set_r2_uploader(None)


def test_run_continues_after_r2_upload_failure(tmp_path: Path, monkeypatch) -> None:
    """run() 两天时第一天 R2 失败不阻断第二天计算。"""
    from qlib.contrib.data.l2_daily import pipeline, storage

    seen: list[str] = []

    def _fake_day(trade_date: str, **kwargs):
        # 只验证编排：第一天 R2 失败不应 break 第二天。
        seen.append(trade_date)
        if trade_date == "20170103":
            return {"processed": 1, "skipped": 0, "failed": 0, "deleted": [], "r2_failed": ["20170103"]}
        return {"processed": 1, "skipped": 0, "failed": 0, "deleted": [], "r2_failed": []}

    monkeypatch.setattr(pipeline, "run_one_day", _fake_day)
    summary = pipeline.run(
        ["20170103", "20170104"],
        books_root=tmp_path,
        output_root=tmp_path / "out",
        upload_r2=True,
        compact_months=False,
        delete_sources=False,
    )
    assert seen == ["20170103", "20170104"]
    assert summary["failed"] == 0
    assert summary["r2_failed"] == ["20170103"]
    assert int(summary["processed"]) == 2


def test_reupload_failed_retries_and_clears(tmp_path: Path) -> None:
    """reupload --failed 只选账本日期；成功清标记，再失败则保留并继续后面的天。"""
    from qlib.contrib.data.l2_daily import storage
    from qlib.contrib.data.l2_daily.__main__ import main

    for day in ("20170103", "20170104", "20170401"):
        path = storage.day_path(tmp_path, day)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"parquet")
    storage.mark_r2_failed(tmp_path, "20170103", "timeout")
    storage.mark_r2_failed(tmp_path, "20170104", "timeout")

    uploaded: list[str] = []

    def _fail_first(key: str, _payload: bytes) -> None:
        uploaded.append(key)
        if "20170103" in key:
            raise RuntimeError("still down")

    storage.set_r2_uploader(_fail_first)
    try:
        code = main(
            [
                "reupload",
                "--failed",
                "--output",
                str(tmp_path),
                "--keep-old-r2",
            ]
        )
        assert code == 1
        assert storage.list_r2_failed(tmp_path) == ["20170103"]
        assert any("20170103" in item for item in uploaded)
        assert any("20170104" in item for item in uploaded)
        assert not any("20170401" in item for item in uploaded)
    finally:
        storage.set_r2_uploader(None)


def test_discover_downloading_dates(tmp_path: Path) -> None:
    """识别百度云/aria2/part，忽略完整 7z。"""
    from qlib.contrib.data.l2_daily.prepare import discover_downloading_dates

    (tmp_path / "20170410.7z.baiduyun.p.downloading").write_text("x", encoding="utf-8")
    (tmp_path / "20170411.7z.aria2").write_text("x", encoding="utf-8")
    (tmp_path / "20170412.7z.part").write_text("x", encoding="utf-8")
    (tmp_path / "20170413.7z").write_text("z", encoding="utf-8")
    (tmp_path / "readme.txt").write_text("n", encoding="utf-8")
    assert discover_downloading_dates(tmp_path) == ["20170410", "20170411", "20170412"]


def test_run_batch_waits_for_download(tmp_path: Path, monkeypatch) -> None:
    """只有 downloading 时不结束，变成 .7z 后进入 planned。"""
    from qlib.contrib.data.l2_daily import pipeline, prepare

    raw = tmp_path / "raw"
    raw.mkdir()
    marker = raw / "20170410.7z.baiduyun.p.downloading"
    marker.write_text("x", encoding="utf-8")
    out = tmp_path / "out"
    slept = {"n": 0}

    def _sleep(_seconds: float) -> None:
        slept["n"] += 1
        marker.unlink()
        (raw / "20170410.7z").write_text("z", encoding="utf-8")

    monkeypatch.setenv("LEVEL2_DOWNLOAD_POLL_SEC", "1")
    monkeypatch.setattr(pipeline.time, "sleep", _sleep)
    monkeypatch.setattr(prepare, "ensure_day_csv", lambda *args, **kwargs: raw / "20170410")
    monkeypatch.setattr(
        pipeline,
        "run_one_day",
        lambda *args, **kwargs: {
            "processed": 1,
            "skipped": 0,
            "failed": 0,
            "deleted": [],
            "r2_failed": [],
            "qa_failed": False,
        },
    )
    summary = pipeline.run_batch(raw_root=raw, output_root=out, workers=1, delete_sources=False)
    assert slept["n"] >= 1
    assert summary["dates"] == ["20170410"]
    assert summary["failed"] == 0


def test_run_batch_qa_fail_continues_and_skips_ledger(tmp_path: Path, monkeypatch) -> None:
    """质检失败记账后继续下一天；下次 all 跳过账本日期。"""
    from qlib.contrib.data.l2_daily import pipeline, prepare, storage

    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "20170104.7z").write_text("z", encoding="utf-8")
    (raw / "20170105.7z").write_text("z", encoding="utf-8")
    out = tmp_path / "out"
    monkeypatch.setattr(prepare, "ensure_day_csv", lambda *args, **kwargs: raw)

    def _run(day: str, **kwargs):
        if day == "20170104":
            storage.mark_qa_failed(out, day, "trade 空值率")
            return {
                "processed": 1,
                "skipped": 0,
                "failed": 1,
                "qa_failed": True,
                "error": "trade 空值率",
                "deleted": [],
                "r2_failed": [],
            }
        return {
            "processed": 1,
            "skipped": 0,
            "failed": 0,
            "deleted": [],
            "r2_failed": [],
            "qa_failed": False,
        }

    monkeypatch.setattr(pipeline, "run_one_day", _run)
    first = pipeline.run_batch(raw_root=raw, output_root=out, workers=1, delete_sources=False)
    assert first["dates"] == ["20170104", "20170105"]
    assert first["qa_failed"] == ["20170104"]
    assert storage.list_qa_failed(out) == ["20170104"]

    ran: list[str] = []

    def _run_again(day: str, **kwargs):
        ran.append(day)
        return {
            "processed": 1,
            "skipped": 0,
            "failed": 0,
            "deleted": [],
            "r2_failed": [],
            "qa_failed": False,
        }

    monkeypatch.setattr(pipeline, "run_one_day", _run_again)
    second = pipeline.run_batch(raw_root=raw, output_root=out, workers=1, delete_sources=False)
    assert ran == ["20170105"]
    assert "20170104" not in second["dates"]


def test_list_day_failed_missing_kind_is_qa(tmp_path: Path) -> None:
    """旧账本没有 kind 时按质检失败，仍会被 all 跳过。"""
    from qlib.contrib.data.l2_daily import storage

    out = tmp_path / "out"
    out.mkdir()
    (out / storage.QA_FAILED_NAME).write_text(
        '{"20170104": {"error": "trade 空值率", "updated_at": "2026-01-01T00:00:00+08:00"}}',
        encoding="utf-8",
    )
    assert storage.list_day_failed(out) == ["20170104"]
    assert storage.list_day_failed(out, kind="qa") == ["20170104"]
    assert storage.list_qa_failed(out) == ["20170104"]
    assert storage.list_day_failed(out, kind="extract") == []


def test_run_batch_extract_fail_continues_and_skips_ledger(tmp_path: Path, monkeypatch) -> None:
    """解压失败记账后继续下一天；下次 all 跳过账本日期。"""
    from qlib.contrib.data.l2_daily import pipeline, prepare, storage

    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "20170104.7z").write_text("z", encoding="utf-8")
    (raw / "20170105.7z").write_text("z", encoding="utf-8")
    out = tmp_path / "out"

    def _ensure(day: str, *args, **kwargs):
        if day == "20170104":
            raise RuntimeError("7z broken")
        return raw / day

    monkeypatch.setattr(prepare, "ensure_day_csv", _ensure)
    monkeypatch.setattr(
        pipeline,
        "run_one_day",
        lambda day, **kwargs: {
            "processed": 1,
            "skipped": 0,
            "failed": 0,
            "deleted": [],
            "r2_failed": [],
            "qa_failed": False,
        },
    )
    first = pipeline.run_batch(raw_root=raw, output_root=out, workers=1, delete_sources=False)
    assert first["dates"] == ["20170104", "20170105"]
    assert first["extract_failed"] == ["20170104"]
    assert first["failed"] == 1
    assert storage.list_day_failed(out) == ["20170104"]
    assert storage.list_day_failed(out, kind="extract") == ["20170104"]
    ledger = json.loads(storage.qa_failed_path(out).read_text(encoding="utf-8"))
    assert ledger["20170104"]["kind"] == "extract"

    ran: list[str] = []

    def _run_again(day: str, **kwargs):
        ran.append(day)
        return {
            "processed": 1,
            "skipped": 0,
            "failed": 0,
            "deleted": [],
            "r2_failed": [],
            "qa_failed": False,
        }

    monkeypatch.setattr(pipeline, "run_one_day", _run_again)
    second = pipeline.run_batch(raw_root=raw, output_root=out, workers=1, delete_sources=False)
    assert ran == ["20170105"]
    assert "20170104" not in second["dates"]


def test_run_batch_compute_fail_continues_and_skips_ledger(tmp_path: Path, monkeypatch) -> None:
    """计算未捕获异常记账后继续下一天；下次 all 跳过账本日期。"""
    from qlib.contrib.data.l2_daily import pipeline, prepare, storage

    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "20170104.7z").write_text("z", encoding="utf-8")
    (raw / "20170105.7z").write_text("z", encoding="utf-8")
    out = tmp_path / "out"
    monkeypatch.setattr(prepare, "ensure_day_csv", lambda *args, **kwargs: raw)

    def _run(day: str, **kwargs):
        if day == "20170104":
            raise RuntimeError("pool crashed")
        return {
            "processed": 1,
            "skipped": 0,
            "failed": 0,
            "deleted": [],
            "r2_failed": [],
            "qa_failed": False,
        }

    monkeypatch.setattr(pipeline, "run_one_day", _run)
    first = pipeline.run_batch(raw_root=raw, output_root=out, workers=1, delete_sources=False)
    assert first["dates"] == ["20170104", "20170105"]
    assert first["compute_failed"] == ["20170104"]
    assert first["failed"] == 1
    assert storage.list_day_failed(out) == ["20170104"]
    assert storage.list_day_failed(out, kind="compute") == ["20170104"]
    ledger = json.loads(storage.qa_failed_path(out).read_text(encoding="utf-8"))
    assert ledger["20170104"]["kind"] == "compute"

    ran: list[str] = []

    def _run_again(day: str, **kwargs):
        ran.append(day)
        return {
            "processed": 1,
            "skipped": 0,
            "failed": 0,
            "deleted": [],
            "r2_failed": [],
            "qa_failed": False,
        }

    monkeypatch.setattr(pipeline, "run_one_day", _run_again)
    second = pipeline.run_batch(raw_root=raw, output_root=out, workers=1, delete_sources=False)
    assert ran == ["20170105"]
    assert "20170104" not in second["dates"]


def test_run_one_day_group_fail_records_compute(tmp_path: Path, monkeypatch) -> None:
    """整组计算失败记 kind=compute，删解压留 7z。"""
    from qlib.contrib.data.l2_daily import pipeline, storage

    day = "20170116"
    code_dir = tmp_path / day / "000001.SZ"
    code_dir.mkdir(parents=True)
    (code_dir / "行情.csv").write_text("时间\n093100000\n", encoding="utf-8")
    archive = tmp_path / f"{day}.7z"
    archive.write_bytes(b"7z")
    out = tmp_path / "out"
    monkeypatch.setattr(
        pipeline,
        "calc_groups_day",
        lambda *args, **kwargs: {"trade": ([], [], 0, 10)},
    )
    summary = pipeline.run_one_day(
        day,
        books_root=tmp_path,
        output_root=out,
        groups=["trade"],
        workers=1,
        upload_r2=False,
        compact_months=False,
        delete_sources=True,
    )
    assert summary["fail_kind"] == "compute"
    assert int(summary["failed"]) == 1
    assert not (tmp_path / day).exists()
    assert archive.is_file()
    assert storage.list_day_failed(out, kind="compute") == [day]
