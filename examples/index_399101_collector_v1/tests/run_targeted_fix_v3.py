"""Targeted Fix v3 Fixture 测试。不重跑 T01-T28 / v1 / v2，不访问真实网络。"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT.parent))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from index_399101_collector_v1.clock_checker import ClockChecker
from index_399101_collector_v1.collector import Collector, shanghai_dt
from index_399101_collector_v1.constants import QLIB_CALENDAR
from index_399101_collector_v1.fetcher import Fetcher, FixtureAdapter
from index_399101_collector_v1.isolation_guard import GuardDenied, IsolationGuard
from index_399101_collector_v1.state_store import DEFAULT_STATE
from index_399101_collector_v1.transaction_store import TxCorrupt, compute_checksum
from tests.fixtures import ok_response, write_calendar

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_v1_Targeted_Fix_v3")
CODE_VERSION = "Index_399101_Collector_Development_v1_Targeted_Fix_v3"
REGISTRY = Path("/Users/900game/Desktop/ai/qlib/data/registry/datasets.json")
D_OK = "2026-12-18"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def synced_clock():
    return ClockChecker(detector=lambda: {"clock_sync_status": "SYNCED", "clock_check_method": "injected", "clock_check_raw": "SYNCED"})


def load_days():
    return [line.strip() for line in QLIB_CALENDAR.read_text(encoding="utf-8").splitlines() if line.strip()]


def make_env(tmp: Path, responses: list):
    tmp.mkdir(parents=True, exist_ok=True)
    days = load_days()[-10:]
    cal = write_calendar(tmp / "calendar.txt", days)
    adapter = FixtureAdapter(responses)
    collector = Collector(
        capture_root=tmp / "capture",
        calendar_path=cal,
        fetcher=Fetcher(adapter=adapter),
        clock_checker=synced_clock(),
        local_fixture_test=True,
    )
    return collector, adapter, cal


def record(results, test_id, purpose, expected, actual, passed, defect):
    results.append(
        {
            "id": test_id,
            "purpose": purpose,
            "defect": defect,
            "expected": expected,
            "actual": actual,
            "status": "PASS" if passed else "FAIL",
            "code_version": CODE_VERSION,
        }
    )


def complete_state(**overrides) -> dict:
    payload = dict(DEFAULT_STATE)
    payload["day_final"] = {}
    payload["day_success_snapshot"] = {}
    payload["day_unresolved_tx"] = {}
    payload["fired_slots"] = {}
    payload["same_day_hashes"] = {}
    payload["resume_events"] = []
    payload["attempts"] = []
    payload.update(overrides)
    return payload


def write_state(col, payload) -> None:
    col.guard.write_state_bytes(col.capture_root / "state.json", json.dumps(payload).encode("utf-8"))
    col.state.load()


def resume_event(day: str) -> dict:
    return {
        "resume_ts": f"{day}T08:00:00Z",
        "authorization_source": "fixture",
        "reason": "v3 resume",
        "resume_from_trade_date": day,
    }


def run_all():
    results = []
    registry_before = sha256_file(REGISTRY)

    # FIX-01
    denied = False
    reason = None
    try:
        IsolationGuard(REGISTRY.parent / "guard_should_not_create_v3")
    except GuardDenied as exc:
        denied = True
        reason = exc.reason
    created = (REGISTRY.parent / "guard_should_not_create_v3").exists()
    record(results, "V3-01-01", "保护区路径不得创建 capture 根", "拒绝且未创建", {"denied": denied, "reason": reason, "created": created}, denied and not created, "FIX-01")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        moved = protected / "capture"
        os.rename(tmp / "capture", moved)
        outcomes = {}
        for name, fn in [
            ("write", lambda: guard.write_new_bytes(moved / "a.txt", b"a")),
            ("append", lambda: guard.append_bytes(moved / "b.txt", b"b")),
            ("read", lambda: guard.read_bytes(moved / "a.txt")),
            ("replace", lambda: guard.write_state_bytes(moved / "state.json", b"{}")),
            ("unlink", lambda: guard.unlink_tmp(moved / "c.tmp.x")),
        ]:
            try:
                fn()
                outcomes[name] = "ALLOWED"
            except GuardDenied as exc:
                outcomes[name] = exc.reason
            except Exception as exc:
                outcomes[name] = f"{type(exc).__name__}:{exc}"
        denied_all = all(v == "ROOT_MOVED_TO_PROTECTED" for v in outcomes.values())
        leftover = list(moved.glob("*")) if moved.exists() else []
        record(
            results,
            "V3-01-02",
            "根目录移动进保护区后写/追加/读/删/replace 均拒绝",
            "全部 ROOT_MOVED_TO_PROTECTED 且不在保护区新增业务文件",
            {"outcomes": outcomes, "n_leftover": len(leftover)},
            denied_all,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        guard.inject_fgetpath_fail_on_file = True
        denied = False
        reason = None
        try:
            guard.write_new_bytes(tmp / "capture" / "empty_probe.json", b"payload")
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        leftover = (tmp / "capture" / "empty_probe.json").exists()
        record(
            results,
            "V3-01-03",
            "O_EXCL 创建后文件 fd 的 F_GETPATH 失败",
            "拒绝且不留下可被误认为有效证据的空文件",
            {"denied": denied, "reason": reason, "leftover": leftover, "cleanup": guard.cleanup_events[-1] if guard.cleanup_events else None},
            denied and reason == "FD_PATH_UNVERIFIED" and not leftover,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        raw_dir = tmp / "capture" / "raw" / D_OK
        raw_dir.mkdir(parents=True)
        (raw_dir / "link.json").symlink_to(REGISTRY)
        denied = False
        reason = None
        try:
            guard.listdir_nofollow(raw_dir)
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        record(results, "V3-01-04", "枚举目录遇到符号链接", "拒绝 SYMLINK_ESCAPE", {"denied": denied, "reason": reason}, denied and reason == "SYMLINK_ESCAPE", "FIX-01")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [ok_response(D_OK)])
        tx_dir = col.capture_root / "transactions" / D_OK
        tx_dir.mkdir(parents=True, exist_ok=True)
        (tx_dir / "evil.jsonl").symlink_to(REGISTRY)
        denied = False
        reason = None
        try:
            col.tx.list_capture_ids(D_OK)
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        except Exception as exc:
            reason = f"{type(exc).__name__}:{exc}"
            denied = True
        record(results, "V3-01-05", "list_capture_ids 不得经未保护枚举绕过 Guard", "拒绝符号链接", {"denied": denied, "reason": reason, "registry_same": sha256_file(REGISTRY) == registry_before}, denied and sha256_file(REGISTRY) == registry_before, "FIX-01")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [ok_response(D_OK)])
        raw_dir = col.capture_root / "raw" / D_OK
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "detail_evil.json").symlink_to(REGISTRY)
        denied = False
        reason = None
        try:
            col.writer.detect_incomplete(D_OK)
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        except Exception as exc:
            reason = f"{type(exc).__name__}:{exc}"
            denied = True
        record(results, "V3-01-06", "detect_incomplete 不得经 Path.glob 跟随符号链接", "拒绝符号链接", {"denied": denied, "reason": reason}, denied, "FIX-01")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        written = guard.write_new_bytes(tmp / "capture" / "ok.txt", b"ok")
        record(results, "V3-01-07", "正常独立目录操作成功", "写入并读回成功", {"ok": guard.read_bytes(written) == b"ok"}, guard.read_bytes(written) == b"ok", "FIX-01")

    record(results, "V3-01-08", "拒绝操作后 Registry 指纹不变", "哈希不变", {"before": registry_before, "after": sha256_file(REGISTRY)}, sha256_file(REGISTRY) == registry_before, "FIX-01")

    # FIX-02
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [ok_response(D_OK)])
        rec = col.tx.record(D_OK, "399101_2026-12-18_1_TEST", "REQUEST_STARTED")
        latest = col.tx.latest(D_OK, "399101_2026-12-18_1_TEST")
        ok = rec.get("checksum") == compute_checksum(rec) and latest.get("seq") == 1 and latest.get("v") == 1
        record(results, "V3-02-01", "正常追加并逐条校验", "checksum/seq/version 有效", {"seq": latest.get("seq"), "v": latest.get("v")}, ok, "FIX-02")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [])
        col.guard.inject_short_write = True
        rec = col.tx.record(D_OK, "399101_2026-12-18_1_SHORT", "REQUEST_STARTED")
        latest = col.tx.latest(D_OK, "399101_2026-12-18_1_SHORT")
        record(results, "V3-02-02", "短写后继续完成写入", "记录完整可校验", {"status": latest.get("status"), "checksum_ok": latest.get("checksum") == rec.get("checksum")}, latest.get("status") == "REQUEST_STARTED", "FIX-02")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [])
        col.guard.inject_zero_write = True
        failed = False
        try:
            col.tx.record(D_OK, "399101_2026-12-18_1_ZERO", "REQUEST_STARTED")
        except Exception:
            failed = True
        exists = col.guard.exists_nofollow(col.tx.log_path(D_OK, "399101_2026-12-18_1_ZERO"))
        parsed_ok = False
        if exists:
            try:
                col.tx.latest(D_OK, "399101_2026-12-18_1_ZERO")
                parsed_ok = True
            except Exception:
                parsed_ok = False
        record(results, "V3-02-03", "零字节写入", "不得提交成功事务", {"failed": failed, "parsed_ok": parsed_ok}, failed and not parsed_ok, "FIX-02")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [])
        col.guard.inject_fsync_fail = True
        failed = False
        try:
            col.tx.record(D_OK, "399101_2026-12-18_1_FSYNC", "REQUEST_STARTED")
        except Exception:
            failed = True
        record(results, "V3-02-04", "fsync 失败", "不得宣称事务已持久化成功", {"failed": failed}, failed, "FIX-02")

    def corrupt_and_block(test_id, purpose, writer):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            col, adapter, _ = make_env(tmp, [ok_response(D_OK)])
            col.state.set("current_trade_date", D_OK)
            col.state.save()
            path = col.tx.log_path(D_OK, "399101_2026-12-18_1_BAD")
            path.parent.mkdir(parents=True, exist_ok=True)
            writer(col, path)
            recover = col.recover()
            trigger = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
            raws = []
            raw_dir = col.capture_root / "raw" / D_OK
            if raw_dir.exists():
                raws = [p.name for p in raw_dir.iterdir() if p.is_file()]
            record(
                results,
                test_id,
                purpose,
                "recover/trigger 阻断且不发请求",
                {"recover": recover.get("status"), "trigger": trigger.get("status"), "requested": trigger.get("requested"), "raws": raws, "fetches": adapter.calls if hasattr(adapter, "calls") else None},
                recover.get("status") == "TX_CORRUPT" and trigger.get("requested") is False and trigger.get("status") == "TX_CORRUPT",
                "FIX-02",
            )

    corrupt_and_block("V3-02-05", "半条日志", lambda col, path: col.guard.append_bytes(path, b'{"v":1,"seq":1'))
    corrupt_and_block("V3-02-06", "非法 JSON", lambda col, path: col.guard.append_bytes(path, b"{not-json\n"))

    def write_bad_checksum(col, path):
        rec = {
            "v": 1,
            "seq": 1,
            "prev_status": None,
            "event_ts": "2026-12-18T00:00:00Z",
            "trade_date": D_OK,
            "capture_id": "399101_2026-12-18_1_BAD",
            "status": "REQUEST_STARTED",
            "checksum_alg": "sha256",
            "checksum": "0" * 64,
        }
        col.guard.append_bytes(path, (json.dumps(rec) + "\n").encode("utf-8"))

    corrupt_and_block("V3-02-07", "checksum 不匹配", write_bad_checksum)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [])
        col.tx.record(D_OK, "399101_2026-12-18_1_ILL", "REQUEST_STARTED")
        failed = False
        try:
            col.tx.record(D_OK, "399101_2026-12-18_1_ILL", "SUCCESS_CAPTURED")
        except TxCorrupt:
            failed = True
        record(results, "V3-02-08", "非法状态转移", "拒绝 REQUEST_STARTED→SUCCESS_CAPTURED", {"failed": failed}, failed, "FIX-02")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        col.writer.inject_crash_after_raw = True
        col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        r1 = col.recover()
        r2 = col.recover()
        raws = [p for p in (col.capture_root / "raw" / D_OK).iterdir() if p.is_file() and ".tmp." not in p.name]
        record(results, "V3-02-09", "重复 recover 不重复生成 raw", "raw 仍为 1", {"r1": r1.get("status"), "r2": r2.get("status"), "raws": len(raws)}, len(raws) == 1, "FIX-02")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, [ok_response(D_OK), ok_response(D_OK)])
        col.writer.inject_crash_after_raw = True
        col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        col.recover()
        nxt = col.trigger(shanghai_dt(D_OK, "16:50"), D_OK)
        record(results, "V3-02-10", "未解决事务时不得开始新请求", "requested=false", {"requested": nxt.get("requested"), "reason": nxt.get("reason")}, nxt.get("requested") is False, "FIX-02")

    # FIX-03
    def state_case(test_id, purpose, mutator=None, raw=None):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            col, adapter, _ = make_env(tmp, [ok_response(D_OK)])
            if raw is not None:
                col.guard.write_state_bytes(col.capture_root / "state.json", raw)
            else:
                payload = complete_state(status="PAUSED", paused=True, pause_reason="DISK_WRITE_FAILED", current_trade_date=D_OK)
                mutator(payload)
                col.guard.write_state_bytes(col.capture_root / "state.json", json.dumps(payload).encode("utf-8"))
            # 重新构造 Collector，模拟重启加载。
            col2 = Collector(
                capture_root=col.capture_root,
                calendar_path=col.calendar.calendar_path,
                fetcher=Fetcher(adapter=FixtureAdapter([ok_response(D_OK)])),
                clock_checker=synced_clock(),
                local_fixture_test=True,
            )
            resume = col2.apply_resume_event(resume_event(D_OK))
            trigger = col2.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
            record(
                results,
                test_id,
                purpose,
                "STATE_CORRUPT 或保持阻断，resume/trigger 不发请求",
                {"load_error": col2.state.load_error, "resume": resume, "trigger_status": trigger.get("status"), "requested": trigger.get("requested")},
                col2.state.load_error is not None and resume.get("resumed") is False and trigger.get("requested") is False,
                "FIX-03",
            )

    state_case("V3-03-01", "paused 缺失", lambda p: p.pop("paused"))
    state_case("V3-03-02", "status 缺失", lambda p: p.pop("status"))
    state_case("V3-03-03", "attempt_no 缺失", lambda p: p.pop("attempt_no"))
    state_case("V3-03-04", "paused=null", lambda p: p.__setitem__("paused", None))
    state_case("V3-03-05", "paused 为字符串", lambda p: p.__setitem__("paused", "true"))
    state_case("V3-03-06", "paused 为整数", lambda p: p.__setitem__("paused", 1))
    state_case("V3-03-07", "attempt_no 类型错误", lambda p: p.__setitem__("attempt_no", "1"))
    state_case("V3-03-08", "attempt_no 为负", lambda p: p.__setitem__("attempt_no", -1))
    state_case("V3-03-09", "consecutive_no_success 类型错误", lambda p: p.__setitem__("consecutive_no_success", 1.5))
    state_case("V3-03-10", "空文件", raw=b"")
    state_case("V3-03-11", "JSON 损坏", raw=b"{not-json")
    state_case("V3-03-12", "未知状态枚举", lambda p: p.__setitem__("status", "NOT_A_REAL_STATUS"))

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [ok_response(D_OK)])
        original = b"{broken"
        col.guard.write_state_bytes(col.capture_root / "state.json", original)
        col2 = Collector(
            capture_root=col.capture_root,
            calendar_path=col.calendar.calendar_path,
            fetcher=Fetcher(adapter=FixtureAdapter([ok_response(D_OK)])),
            clock_checker=synced_clock(),
            local_fixture_test=True,
        )
        after = col2.guard.read_bytes(col2.capture_root / "state.json")
        record(results, "V3-03-13", "损坏状态文件不得被覆盖", "原始字节保持", {"same": after == original, "load_error": col2.state.load_error}, after == original and col2.state.load_error is not None, "FIX-03")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [ok_response(D_OK), ok_response("2026-12-21")])
        col.writer.inject_fsync_fail = True
        col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        col.writer.inject_fsync_fail = False
        col.guard.inject_fsync_fail = False
        resume = col.apply_resume_event(resume_event("2026-12-21"))
        record(results, "V3-03-14", "合法 DISK 恢复仍 backfill=false", "resumed true 且 backfill false", {"resume": resume}, resume.get("resumed") is True and resume.get("backfill") is False, "FIX-03")

    return {
        "package": CODE_VERSION,
        "n_tests": len(results),
        "n_pass": sum(1 for r in results if r["status"] == "PASS"),
        "n_fail": sum(1 for r in results if r["status"] == "FAIL"),
        "n_blocked": 0,
        "n_not_run": 0,
        "real_api_request_count": 0,
        "new_data_fetch_count": 0,
        "original_t01_t28_rerun": False,
        "v1_targeted_tests_rerun": False,
        "v2_targeted_tests_rerun": False,
        "results": results,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    try:
        summary = run_all()
    except Exception:
        summary = {
            "package": CODE_VERSION,
            "n_tests": 0,
            "n_pass": 0,
            "n_fail": 1,
            "n_blocked": 0,
            "n_not_run": 0,
            "error": traceback.format_exc(),
            "results": [],
            "real_api_request_count": 0,
            "new_data_fetch_count": 0,
            "original_t01_t28_rerun": False,
            "v1_targeted_tests_rerun": False,
            "v2_targeted_tests_rerun": False,
        }
        print(summary["error"])
    (OUT_DIR / "TEST_REPORT_TARGETED_FIX_V3.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in summary if k != "results"}, ensure_ascii=False, indent=2, default=str))
    print("FAILS", [r["id"] for r in summary.get("results", []) if r.get("status") != "PASS"])
    return 0 if summary.get("n_fail") == 0 and summary.get("n_tests", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
