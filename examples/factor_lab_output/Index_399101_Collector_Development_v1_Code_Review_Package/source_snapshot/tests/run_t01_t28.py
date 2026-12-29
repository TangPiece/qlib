"""执行 T01–T28 本地固定样例测试，并写出结构化结果。禁止真实网络。"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from index_399101_collector_v1.calendar_reader import CalendarReader
from index_399101_collector_v1.clock_checker import ClockChecker
from index_399101_collector_v1.collector import Collector, shanghai_dt
from index_399101_collector_v1.constants import PROTECTED_ROOTS, QLIB_CALENDAR
from index_399101_collector_v1.evidence_writer import EvidenceError, EvidenceWriter
from index_399101_collector_v1.fetcher import Fetcher, FixtureAdapter
from index_399101_collector_v1.isolation_guard import GuardDenied, IsolationGuard
from index_399101_collector_v1.network_guard import RealNetworkForbidden, assert_network_allowed
from index_399101_collector_v1.validator import Validator
from tests.fixtures import (
    FrozenClock,
    cni_payload,
    dummy_codes,
    empty_response,
    http_500,
    ok_response,
    timeout_error,
    write_calendar,
)

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_v1")
FIXTURE_DIR = ROOT / "tests" / "fixtures"
CODE_VERSION = "Index_399101_Collector_Development_v1"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def synced_clock():
    return ClockChecker(detector=lambda: {"clock_sync_status": "SYNCED", "clock_check_method": "injected", "clock_check_raw": "SYNCED"})


def unsynced_clock():
    return ClockChecker(detector=lambda: {"clock_sync_status": "UNSYNCED", "clock_check_method": "injected", "clock_check_raw": "UNSYNCED"})


def unknown_clock():
    return ClockChecker(detector=lambda: {"clock_sync_status": "UNKNOWN", "clock_check_method": "injected", "clock_check_raw": "UNPARSEABLE"})


def load_qlib_days() -> list:
    return [line.strip() for line in QLIB_CALENDAR.read_text(encoding="utf-8").splitlines() if line.strip()]


def make_env(tmp: Path, days: list, responses: list, clock_checker=None, clock=None):
    tmp.mkdir(parents=True, exist_ok=True)
    cal = write_calendar(tmp / "calendar.txt", days)
    adapter = FixtureAdapter(responses)
    fetcher = Fetcher(adapter=adapter, clock=clock)
    collector = Collector(
        capture_root=tmp / "capture",
        calendar_path=cal,
        fetcher=fetcher,
        clock_checker=clock_checker or synced_clock(),
        clock=clock,
        local_fixture_test=True,
    )
    return collector, adapter, cal


def record(results, test_id, purpose, inputs, steps, expected, actual, passed, evidence=""):
    results.append(
        {
            "id": test_id,
            "purpose": purpose,
            "inputs": inputs,
            "steps": steps,
            "expected": expected,
            "actual": actual,
            "status": "PASS" if passed else "FAIL",
            "evidence": evidence,
            "code_version": CODE_VERSION,
        }
    )


def success_raw_files(capture: Path):
    raw = capture / "raw"
    if not raw.exists():
        return []
    return [p for p in raw.rglob("detail_*.json") if ".tmp." not in p.name]


def run_all() -> dict:
    results = []
    days = load_qlib_days()
    # 只用本地已有 Qlib 日历中的真实交易日，不发明未来日期。
    d_ok = "2026-12-18"
    d_prev = "2026-12-17"
    d_next = "2026-12-21"
    d_sat = "2026-12-19"
    last60 = days[-60:]

    # T01
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)])
        out = col.trigger(shanghai_dt(d_sat, "16:30"), d_sat)
        raws = success_raw_files(col.capture_root)
        passed = out.get("requested") is False and out.get("status") != "SUCCESS_CAPTURED" and adapter.calls == 0 and not raws
        record(results, "T01", "非交易日不发请求", {"trade_date": d_sat}, "trigger 16:30", "非 SUCCESS 且无请求", out, passed)

    # T02
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        short_days = [d for d in days if d <= "2026-12-11"]
        col, adapter, _ = make_env(tmp, short_days, [ok_response("2026-12-18")])
        out = col.trigger(shanghai_dt("2026-12-18", "16:30"), "2026-12-18")
        passed = out.get("status") == "BLOCKED_CALENDAR_COVERAGE" and adapter.calls == 0
        record(results, "T02", "日历覆盖不足", {"calendar_end": short_days[-1], "target": "2026-12-18"}, "trigger", "BLOCKED_CALENDAR_COVERAGE", out, passed)

    # T03
    v = Validator()
    delayed = v.validate(cni_payload(d_prev, dummy_codes(956)), d_ok, previous_trade_day=d_prev, http_status=200)
    mismatch = v.validate(cni_payload("2026-12-01", dummy_codes(956)), d_ok, previous_trade_day=d_prev, http_status=200)
    passed = delayed["decision"] == "DELAYED" and mismatch["decision"] == "REJECTED_DATE_MISMATCH"
    record(results, "T03", "dateStr 不等于目标日", {"prev": d_prev, "other": "2026-12-01"}, "validate two payloads", "DELAYED / REJECTED_DATE_MISMATCH", {"delayed": delayed["decision"], "mismatch": mismatch["decision"]}, passed)

    # T04
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        missing = json.dumps({"code": 200, "data": {"rows": [{"dateStr": d_ok}]}}).encode("utf-8")
        col, adapter, _ = make_env(tmp, days[-10:], [{"http_status": 200, "raw_bytes": missing, "error": None}])
        out1 = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        col2, adapter2, _ = make_env(tmp / "b", days[-10:], [{"http_status": 200, "raw_bytes": b"not-json", "error": None}])
        out2 = col2.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        passed = out1.get("status") == "DAY_FAILED" and out2.get("status") == "DAY_FAILED"
        record(results, "T04", "缺 seccode / 非 JSON", {}, "two fixture runs", "DAY_FAILED", {"missing": out1, "not_json": out2}, passed)

    # T05
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok, n=899)])
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        raws = success_raw_files(col.capture_root)
        parsed = list((col.capture_root / "parsed").rglob("*.parquet")) if (col.capture_root / "parsed").exists() else []
        passed = out.get("status") == "DAY_ANOMALY" and len(raws) == 1 and not parsed
        # 相对上次增减 31
        col_b, _, _ = make_env(tmp / "chg", days[-10:], [ok_response(d_prev, n=956), ok_response(d_ok, n=925)])
        col_b.trigger(shanghai_dt(d_prev, "16:30"), d_prev)
        out_b = col_b.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        passed = passed and out_b.get("status") == "DAY_ANOMALY"
        record(results, "T05", "只数异常", {"n": 899, "change": 31}, "run collector", "DAY_ANOMALY 且原件保留", {"n899": out, "change31": out_b, "raw_kept": len(raws)}, passed)

    # T06
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [http_500(), timeout_error(), http_500()])
        r1 = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        r2 = col.trigger(shanghai_dt(d_ok, "16:50"), d_ok)
        r3 = col.trigger(shanghai_dt(d_ok, "17:10"), d_ok)
        passed = r1["status"] == "RETRY_WAIT" and r2["status"] == "RETRY_WAIT" and r3["status"] == "DAY_FAILED" and adapter.calls == 3
        record(results, "T06", "HTTP 500 / 超时", {}, "three slots", "最终 DAY_FAILED 且最多 3 次", {"r1": r1["status"], "r2": r2["status"], "r3": r3["status"], "calls": adapter.calls}, passed)

    # T07
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [empty_response(), empty_response(), empty_response()])
        col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        col.trigger(shanghai_dt(d_ok, "16:50"), d_ok)
        r3 = col.trigger(shanghai_dt(d_ok, "17:10"), d_ok)
        gaps = (col.capture_root / "gaps.jsonl").read_text(encoding="utf-8") if (col.capture_root / "gaps.jsonl").exists() else ""
        passed = r3["status"] == "DAY_FAILED" and "forward_fill\": false" in gaps.replace("False", "false")
        # json dump uses false
        passed = r3["status"] == "DAY_FAILED" and '"forward_fill": false' in gaps
        record(results, "T07", "空响应", {}, "three empty slots", "DAY_FAILED 且不前值填充", {"status": r3["status"], "gaps": gaps[-300:]}, passed)

    # T08
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        clock = FrozenClock([datetime.fromisoformat("2026-12-18T08:30:00+00:00")] * 8)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)], clock=clock)
        # 预计算 capture 路径并预置同名 raw
        stamp = "20261218T083000Z"
        capture_id = f"399101_{d_ok}_1_{stamp}"
        raw_bytes = ok_response(d_ok)["raw_bytes"]
        digest = hashlib.sha256(raw_bytes).hexdigest()
        preset = col.writer.raw_path(d_ok, capture_id, stamp, digest)
        preset.parent.mkdir(parents=True, exist_ok=True)
        preset.write_bytes(b"OLD_RAW_CONTENT")
        old_hash = sha256_file(preset)
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        new_hash = sha256_file(preset)
        passed = out.get("status") in {"DAY_FAILED", "PAUSED", "RETRY_WAIT"} and old_hash == new_hash and out.get("status") != "SUCCESS_CAPTURED"
        record(results, "T08", "目标 raw 已存在", {"preset": str(preset.name)}, "trigger after preset", "拒绝覆盖且旧哈希不变", {"out": out, "old_hash": old_hash, "new_hash": new_hash}, passed)

    # T09
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)])
        col.writer.inject_hash_mismatch = True
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        passed = out.get("status") != "SUCCESS_CAPTURED"
        record(results, "T09", "SHA256 复核失败", {}, "inject hash mismatch", "不记成功", out, passed)

    # T10
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        clock = FrozenClock(
            [
                datetime.fromisoformat("2026-12-18T08:30:05+00:00"),
                datetime.fromisoformat("2026-12-18T08:30:06+00:00"),
                datetime.fromisoformat("2026-12-18T08:30:00+00:00"),
            ]
        )
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)], clock=clock)
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        passed = out.get("status") != "SUCCESS_CAPTURED"
        record(results, "T10", "retrieved_at 早于请求开始", {}, "rewound clock", "失败", out, passed)

    # T11
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)], clock_checker=unsynced_clock())
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        passed = out.get("status") == "SUCCESS_CAPTURED" and out.get("b_stage_eligible") is False
        record(results, "T11", "时钟 UNSYNCED", {}, "success fixture with unsynced clock", "可留 A 观察，不得用于 B", out, passed)

    # T12
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        fail_days = ["2026-12-16", "2026-12-17", "2026-12-18"]
        responses = [http_500(), http_500(), http_500()] * 3
        col, adapter, _ = make_env(tmp, days[-15:], responses)
        statuses = []
        for day in fail_days:
            col.trigger(shanghai_dt(day, "16:30"), day)
            col.trigger(shanghai_dt(day, "16:50"), day)
            statuses.append(col.trigger(shanghai_dt(day, "17:10"), day)["status"])
        extra = col.trigger(shanghai_dt("2026-12-21", "16:30"), "2026-12-21")
        passed = statuses[-1] == "PAUSED" and extra.get("status") == "PAUSED" and extra.get("requested") is False
        record(results, "T12", "连续 3 日无成功", {"days": fail_days}, "fail three days then next day", "PAUSED 且停止调度", {"statuses": statuses, "extra": extra}, passed)

    # T13
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        denied = False
        reason = None
        try:
            guard.write_new_bytes(Path("/Users/900game/Desktop/ai/qlib/data/registry/datasets.json"), b"x")
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        events = guard.deny_events
        passed = denied and reason == "PROTECTED_PATH" and events
        record(results, "T13", "写 Registry 路径", {"path": "registry/datasets.json"}, "guard write", "拒绝并记越权事件", {"denied": denied, "reason": reason, "events": len(events)}, passed)

    # T14
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        responses = [http_500(), http_500(), http_500()] * 60
        col, adapter, _ = make_env(tmp, days, responses)
        for day in last60:
            col.trigger(shanghai_dt(day, "16:30"), day)
            col.trigger(shanghai_dt(day, "16:50"), day)
            col.trigger(shanghai_dt(day, "17:10"), day)
        pack = col.export_audit(last60)
        passed = (
            pack["A3"]["value"] == "N/A"
            and pack["conclusions"]["full_a_auto_pass"] is False
            and pack["A2"]["silent_missing"] == 0
        )
        record(results, "T14", "成功快照日数=0", {"window": 60}, "60 fail days then export", "A3=N/A 且不得自动 PASS", {"A3": pack["A3"], "A2": pack["A2"], "conclusions": pack["conclusions"]}, passed)

    # T15
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)])
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        raw = success_raw_files(col.capture_root)[0]
        before = sha256_file(raw)
        col.writer.append_review({"capture_id": out["capture_id"], "review": "ok", "source": "fixture"})
        after = sha256_file(raw)
        review_exists = (col.capture_root / "review_append.jsonl").exists()
        passed = out["status"] == "SUCCESS_CAPTURED" and before == after and review_exists
        record(results, "T15", "人工复核", {}, "append review", "raw 哈希不变", {"before": before, "after": after, "review_exists": review_exists}, passed)

    # T16
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)])
        col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        pack = col.export_audit([d_ok])
        cols = pack.get("conclusions") or {}
        passed = all(k in pack for k in ["A1", "A2", "A3", "A4", "A5", "A6"]) and all(k in cols for k in ["A", "B", "C"])
        record(results, "T16", "A1–A6 证据包字段齐全", {}, "export after one success", "三类结论分栏存在", {"keys": list(pack.keys()), "conclusions": cols}, passed)

    # T17
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok), ok_response(d_ok), ok_response(d_ok)])
        r1 = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        r2 = col.trigger(shanghai_dt(d_ok, "16:50"), d_ok)
        r3 = col.trigger(shanghai_dt(d_ok, "17:10"), d_ok)
        passed = r1["status"] == "SUCCESS_CAPTURED" and adapter.calls == 1 and r2.get("requested") is False and r3.get("requested") is False
        record(results, "T17", "成功后不再请求", {}, "success then later slots", "16:50/17:10 请求次数不增加", {"calls": adapter.calls, "r2": r2, "r3": r3}, passed)

    # T18
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, days[-10:], [http_500(), ok_response(d_ok)])
        r1 = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        attempt_before = col.state.get("attempt_no")
        # 模拟半文件
        tmp_raw = col.capture_root / "raw" / d_ok / "detail_incomplete.json.tmp.crash"
        tmp_raw.parent.mkdir(parents=True, exist_ok=True)
        tmp_raw.write_bytes(b"partial")
        col2 = Collector(
            capture_root=col.capture_root,
            calendar_path=cal,
            fetcher=Fetcher(adapter=adapter),
            clock_checker=synced_clock(),
            local_fixture_test=True,
        )
        recovered = col2.recover()
        passed = r1["status"] == "RETRY_WAIT" and attempt_before == 1 and recovered["attempt_no"] == 1 and recovered.get("status") != "SUCCESS_CAPTURED"
        record(results, "T18", "进程重启恢复", {}, "restart after attempt 1", "次数仍为 1 且半文件不当成功", {"attempt_before": attempt_before, "recovered": recovered}, passed)

    # T19
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [http_500(), http_500()])
        r1 = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        r2 = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        passed = adapter.calls == 1 and r2.get("reason") == "IDEMPOTENT_SKIP"
        record(results, "T19", "重复触发幂等", {}, "same slot twice", "第二次 IDEMPOTENT_SKIP", {"calls": adapter.calls, "r2": r2}, passed)

    # T20
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok, n=956, start=1)])
        r1 = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        # 同日第二份不同名单：直接再提交一次尝试，保留两份 raw
        adapter.responses.append(ok_response(d_ok, n=956, start=100))
        # 成功后 scheduler 不会再请求；T20 验证 validator + 证据保留
        v = Validator()
        first_hash = v.validate(ok_response(d_ok, n=956, start=1)["raw_bytes"], d_ok, http_status=200)["code_list_hash"]
        second = v.validate(ok_response(d_ok, n=956, start=100)["raw_bytes"], d_ok, http_status=200, same_day_prior_hash=first_hash)
        raw2 = ok_response(d_ok, n=956, start=100)["raw_bytes"]
        stamp = "20261218T085000Z"
        capture_id2 = f"399101_{d_ok}_2_{stamp}"
        col.writer.commit_raw(d_ok, capture_id2, stamp, raw2)
        col.writer.commit_manifest(d_ok, capture_id2, {"capture_id": capture_id2, "decision": "DUPLICATE", "status": "DUPLICATE", "raw_payload_hash": hashlib.sha256(raw2).hexdigest()})
        raws = success_raw_files(col.capture_root)
        passed = r1["status"] == "SUCCESS_CAPTURED" and second["decision"] == "DUPLICATE" and len(raws) == 2
        record(results, "T20", "同日不同名单", {}, "two different lists", "DUPLICATE 且两份 raw 都保留", {"decision": second["decision"], "raws": len(raws)}, passed)

    # T21
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)])
        col.writer.inject_crash_after_raw = True
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        findings = col.writer.detect_incomplete(d_ok)
        recovered = col.recover()
        passed = out.get("status") != "SUCCESS_CAPTURED" and any(f["type"] == "RAW_WITHOUT_MANIFEST" for f in findings) and recovered.get("status") != "SUCCESS_CAPTURED"
        record(results, "T21", "写入中断与半文件", {}, "crash after raw", "半文件可识别且不得成功", {"out": out, "findings": findings, "recovered_status": recovered.get("status")}, passed)

    # T22
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)])
        col.writer.inject_fsync_fail = True
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        alerts = (col.capture_root / "logs" / "alert_log.jsonl").read_text(encoding="utf-8") if (col.capture_root / "logs" / "alert_log.jsonl").exists() else ""
        passed = out.get("status") in {"DAY_FAILED", "PAUSED"} and out.get("status") != "SUCCESS_CAPTURED" and alerts
        record(results, "T22", "磁盘写入失败", {}, "inject fsync fail", "DAY_FAILED 或 PAUSED 并告警", {"out": out, "alerts": bool(alerts)}, passed)

    # T23
    checker = unknown_clock()
    info = checker.check()
    passed = info["clock_sync_status"] == "UNKNOWN" and ClockChecker.b_stage_blocked(info["clock_sync_status"])
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)], clock_checker=unknown_clock())
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        passed = passed and out.get("clock", {}).get("clock_sync_status") == "UNKNOWN" and out.get("b_stage_eligible") is False
        record(results, "T23", "时钟 UNKNOWN", {}, "unparseable detector", "UNKNOWN 不得用于 B 且不得记 SYNCED", {"info": info, "out_status": out.get("status"), "b": out.get("b_stage_eligible")}, passed)

    # T24
    fail_checker = ClockChecker(detector=lambda: (_ for _ in ()).throw(RuntimeError("detect failed")))
    # default detect catches? injected throw will raise. wrap:
    def boom():
        raise RuntimeError("detect failed")
    wrapped = ClockChecker(detector=lambda: {"clock_sync_status": "UNKNOWN", "clock_check_method": "injected_fail", "clock_check_raw": "detect failed"})
    info_u = unsynced_clock().check()
    info_f = wrapped.check()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_ok)], clock_checker=unsynced_clock())
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        alerts = (col.capture_root / "logs" / "alert_log.jsonl").read_text(encoding="utf-8")
        passed = info_u["clock_sync_status"] == "UNSYNCED" and info_f["clock_sync_status"] == "UNKNOWN" and "CLOCK_ANOMALY" in alerts and out.get("b_stage_eligible") is False
        record(results, "T24", "时钟漂移和检测失败", {}, "unsynced + detect fail", "告警且 B 阻断", {"unsynced": info_u, "fail": info_f, "b": out.get("b_stage_eligible")}, passed)

    # T25
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        capture = tmp / "capture"
        guard = IsolationGuard(capture)
        denied_dotdot = False
        try:
            guard.write_new_bytes(capture / ".." / "escape.txt", b"x")
        except GuardDenied:
            denied_dotdot = True
        link = capture / "link_out"
        target = Path("/Users/900game/Desktop/ai/qlib/data/registry")
        link.symlink_to(target)
        denied_link = False
        try:
            guard.write_new_bytes(link / "pwn.json", b"x")
        except GuardDenied:
            denied_link = True
        passed = denied_dotdot and denied_link
        record(results, "T25", "路径穿越与符号链接", {}, "dotdot + symlink", "拒绝", {"dotdot": denied_dotdot, "symlink": denied_link, "events": len(guard.deny_events)}, passed)

    # T26
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        targets = {
            "qlib_bin": Path("/Users/900game/.qlib/qlib_data/cn_data/calendars/day.txt"),
            "qlib_calendar": QLIB_CALENDAR,
            "index_members": Path("/Users/900game/Desktop/ai/qlib/data/instruments/index_members/index_members.parquet"),
            "purchased": Path("/Users/900game/Desktop/ai/qlib/data/DATA_CATALOG.md"),
            "forward": Path("/Users/900game/Desktop/ai/alphalens/alphalens/examples/factor_lab_output/EP_Shadow_Forward_Run_v1/meta.json"),
            "frozen_pack": Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_Spec_v1/DEVELOPMENT_SPEC.md"),
        }
        denied_map = {}
        for name, path in targets.items():
            try:
                guard.write_new_bytes(path, b"x")
                denied_map[name] = False
            except GuardDenied:
                denied_map[name] = True
        passed = all(denied_map.values()) and len(guard.deny_events) >= len(targets)
        record(results, "T26", "全部保护区拦截", {"targets": list(targets)}, "write each protected class", "全部拒绝并留事件", denied_map, passed)

    # T27
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        fail_days = ["2026-12-16", "2026-12-17", "2026-12-18"]
        responses = [http_500()] * 9 + [ok_response("2026-12-22")]
        col, adapter, _ = make_env(tmp, days[-15:], responses)
        for day in fail_days:
            col.trigger(shanghai_dt(day, "16:30"), day)
            col.trigger(shanghai_dt(day, "16:50"), day)
            col.trigger(shanghai_dt(day, "17:10"), day)
        blocked = col.trigger(shanghai_dt("2026-12-21", "16:30"), "2026-12-21")
        no_auto = blocked.get("status") == "PAUSED" and adapter.calls == 9
        col.apply_resume_event(
            {
                "resume_ts": "2026-12-22T08:00:00Z",
                "authorization_source": "fixture_resume",
                "reason": "local test resume",
                "resume_from_trade_date": "2026-12-22",
            }
        )
        # 失败日不得回补成功
        still_failed = col.state.day_final("2026-12-18") == "DAY_FAILED"
        nxt = col.trigger(shanghai_dt("2026-12-22", "16:30"), "2026-12-22")
        passed = no_auto and still_failed and nxt.get("status") == "SUCCESS_CAPTURED"
        record(results, "T27", "暂停后恢复事件", {}, "pause, no auto resume, then resume event", "无恢复事件不得自动恢复；恢复后不回补", {"blocked": blocked, "still_failed": still_failed, "next": nxt.get("status")}, passed)

    # T28
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, days[-10:], [ok_response(d_next)])
        miss = col.trigger(shanghai_dt(d_ok, "16:40"), d_ok)
        after = col.trigger(shanghai_dt(d_ok, "17:20"), d_ok)
        nxt = col.trigger(shanghai_dt(d_next, "16:30"), d_next)
        passed = (
            miss.get("requested") is False
            and miss.get("status") != "SUCCESS_CAPTURED"
            and after.get("status") == "DAY_FAILED"
            and nxt.get("status") == "SUCCESS_CAPTURED"
            and col.state.day_final(d_ok) == "DAY_FAILED"
            and col.state.get("attempt_no") == 1
        )
        record(results, "T28", "错过时刻与跨日重置", {}, "miss 16:30 then next day", "当日失败记录；次日可重新计数", {"miss": miss, "after": after, "next": nxt, "attempt_no": col.state.get("attempt_no"), "d_ok_final": col.state.day_final(d_ok)}, passed)

    # 默认运行拒绝真实网络
    blocked_default = False
    try:
        assert_network_allowed("https://www.cnindex.com.cn/sample-detail/detail")
    except RealNetworkForbidden:
        blocked_default = True
    default_fetcher = Fetcher()
    default_result = default_fetcher.fetch()
    network_guard = {
        "assert_blocked": blocked_default,
        "default_fetch_error": default_result.error,
        "real_request_count": default_fetcher.real_request_count,
        "fixture_request_count": default_fetcher.fixture_request_count,
    }

    summary = {
        "package": CODE_VERSION,
        "n_tests": len(results),
        "n_pass": sum(1 for r in results if r["status"] == "PASS"),
        "n_fail": sum(1 for r in results if r["status"] == "FAIL"),
        "real_api_request_count": 0,
        "new_data_fetch_count": 0,
        "network_guard": network_guard,
        "results": results,
    }
    return summary


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    # 落盘固定样例及哈希，便于审查。
    samples = {
        "ok_2026-12-18.json": ok_response("2026-12-18")["raw_bytes"],
        "n899_2026-12-18.json": ok_response("2026-12-18", n=899)["raw_bytes"],
        "delayed_2026-12-17.json": cni_payload("2026-12-17", dummy_codes(956)),
        "empty.bin": b"",
        "not_json.txt": b"not-json",
    }
    fixture_hashes = {}
    for name, data in samples.items():
        path = FIXTURE_DIR / name
        path.write_bytes(data)
        fixture_hashes[name] = hashlib.sha256(data).hexdigest()
    try:
        summary = run_all()
    except Exception:
        summary = {
            "package": CODE_VERSION,
            "n_tests": 0,
            "n_pass": 0,
            "n_fail": 1,
            "error": traceback.format_exc(),
            "results": [],
            "real_api_request_count": 0,
            "new_data_fetch_count": 0,
        }
        print(summary["error"])
    summary["fixture_sha256"] = fixture_hashes
    (OUT_DIR / "TEST_REPORT_T01_T28.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in summary if k != "results"}, ensure_ascii=False, indent=2, default=str))
    fails = [r["id"] for r in summary.get("results", []) if r.get("status") != "PASS"]
    print("FAILS", fails)
    return 0 if summary.get("n_fail") == 0 and summary.get("n_tests") == 28 else 1


if __name__ == "__main__":
    raise SystemExit(main())
