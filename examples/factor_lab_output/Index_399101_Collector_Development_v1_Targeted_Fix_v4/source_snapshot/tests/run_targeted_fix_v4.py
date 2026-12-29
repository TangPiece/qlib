"""Targeted Fix v4 Fixture 测试。不重跑 T01-T28 / v1 / v2 / v3，不访问真实网络。"""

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
from index_399101_collector_v1.transaction_store import compute_checksum
from tests.fixtures import ok_response, write_calendar

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_v1_Targeted_Fix_v4")
CODE_VERSION = "Index_399101_Collector_Development_v1_Targeted_Fix_v4"
REGISTRY = Path("/Users/900game/Desktop/ai/qlib/data/registry/datasets.json")
D_OK = "2026-12-18"
D_PREV = "2026-12-17"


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


def resume_event(day: str) -> dict:
    return {
        "resume_ts": f"{day}T08:00:00Z",
        "authorization_source": "fixture",
        "reason": "v4 resume",
        "resume_from_trade_date": day,
    }


def list_files(directory: Path) -> list:
    if not directory.exists():
        return []
    return sorted(p.name for p in directory.iterdir() if p.is_file())


def tx_record(seq, prev, status, trade_date, capture_id) -> dict:
    rec = {
        "v": 1,
        "seq": seq,
        "prev_status": prev,
        "event_ts": "2026-12-18T00:00:00Z",
        "trade_date": trade_date,
        "capture_id": capture_id,
        "status": status,
        "checksum_alg": "sha256",
    }
    rec["checksum"] = compute_checksum(rec)
    return rec


def write_tx_lines(col, trade_date, capture_id, records) -> Path:
    path = col.tx.log_path(trade_date, capture_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = b"".join((json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8") for item in records)
    if col.guard.exists_nofollow(path):
        path.write_bytes(payload)
    else:
        col.guard.append_bytes(path, payload)
    return path


def evidence_counts(col, trade_date) -> dict:
    raw_dir = col.capture_root / "raw" / trade_date
    man_dir = col.capture_root / "manifest" / trade_date
    return {"raws": list_files(raw_dir), "manifests": list_files(man_dir)}


def run_all():
    results = []
    registry_before = sha256_file(REGISTRY)

    # FIX-01
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [ok_response(D_OK)])
        audit_dir = col.capture_root / "audit"
        audit_dir.mkdir(parents=True, exist_ok=True)
        (audit_dir / "a1_a6_pack.json").symlink_to(REGISTRY)
        denied = False
        reason = None
        try:
            col.export_audit([D_OK])
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        except Exception as exc:
            denied = True
            reason = f"{type(exc).__name__}:{exc}"
        record(
            results,
            "V4-01-01",
            "audit_exporter 枚举不得绕过 Guard",
            "拒绝符号链接且 Registry 不变",
            {"denied": denied, "reason": reason, "registry_same": sha256_file(REGISTRY) == registry_before},
            denied and sha256_file(REGISTRY) == registry_before,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        original = guard.write_new_bytes(tmp / "capture" / "keep.txt", b"keep")
        os.rename(tmp / "capture", tmp / "capture_old")
        replacement = tmp / "capture"
        replacement.mkdir()
        (replacement / "marker.txt").write_text("new", encoding="utf-8")
        outcomes = {}
        for name, fn in [
            ("write", lambda: guard.write_new_bytes(replacement / "a.txt", b"a")),
            ("append", lambda: guard.append_bytes(replacement / "b.txt", b"b")),
            ("read", lambda: guard.read_bytes(original)),
            ("listdir", lambda: guard.listdir_nofollow(replacement)),
            ("replace", lambda: guard.write_state_bytes(replacement / "state.json", b"{}")),
            ("unlink", lambda: guard.unlink_tmp(replacement / "c.tmp.x")),
        ]:
            try:
                fn()
                outcomes[name] = "ALLOWED"
            except GuardDenied as exc:
                outcomes[name] = exc.reason
            except Exception as exc:
                outcomes[name] = f"{type(exc).__name__}:{exc}"
        denied_all = all(v == "ROOT_PATH_FD_MISMATCH" for v in outcomes.values())
        replacement_files = sorted(p.name for p in replacement.iterdir())
        protected_files = list(protected.iterdir())
        old_keep = (tmp / "capture_old" / "keep.txt").read_bytes() == b"keep"
        record(
            results,
            "V4-01-02",
            "根路径与已打开 fd 指向不同对象时拒绝写/追加/读/枚举/replace/unlink",
            "全部 ROOT_PATH_FD_MISMATCH，替换目录无新业务文件，保护区未变",
            {
                "outcomes": outcomes,
                "replacement_files": replacement_files,
                "protected_n": len(protected_files),
                "old_keep": old_keep,
            },
            denied_all and replacement_files == ["marker.txt"] and not protected_files and old_keep,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        missing = tmp / "capture" / "no_such_dir" / "x.json"
        existed_before = (tmp / "capture" / "no_such_dir").exists()
        present = guard.exists_nofollow(missing)
        created = (tmp / "capture" / "no_such_dir").exists()
        record(
            results,
            "V4-01-03",
            "exists_nofollow 不得 mkdir 缺失父目录",
            "返回 False 且未创建目录",
            {"present": present, "existed_before": existed_before, "created": created},
            present is False and not existed_before and not created,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        written = guard.write_new_bytes(tmp / "capture" / "ok.txt", b"ok")
        record(results, "V4-01-04", "正常独立目录操作成功", "写入并读回成功", {"ok": guard.read_bytes(written) == b"ok"}, guard.read_bytes(written) == b"ok", "FIX-01")

    record(
        results,
        "V4-01-05",
        "拒绝操作后 Registry 指纹不变",
        "哈希不变",
        {"before": registry_before, "after": sha256_file(REGISTRY)},
        sha256_file(REGISTRY) == registry_before,
        "FIX-01",
    )

    # FIX-02
    def corrupt_and_block(test_id, purpose, writer):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            col, adapter, _ = make_env(tmp, [ok_response(D_OK)])
            col.state.set("current_trade_date", D_OK)
            col.state.save()
            path = col.tx.log_path(D_OK, "399101_2026-12-18_1_BAD")
            writer(col, path)
            original = path.read_bytes() if path.exists() else b""
            recover = col.recover()
            trigger = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
            counts = evidence_counts(col, D_OK)
            after = path.read_bytes() if path.exists() else b""
            actual = {
                "recover": recover.get("status"),
                "trigger": trigger.get("status"),
                "requested": trigger.get("requested"),
                "fetches": adapter.calls,
                "raws": counts["raws"],
                "manifests": counts["manifests"],
                "log_same": after == original,
            }
            passed = (
                recover.get("status") == "TX_CORRUPT"
                and trigger.get("requested") is False
                and trigger.get("status") == "TX_CORRUPT"
                and adapter.calls == 0
                and counts["raws"] == []
                and counts["manifests"] == []
                and after == original
            )
            record(results, test_id, purpose, "TX_CORRUPT 且 fetches=0、无新 raw/manifest、原日志不变", actual, passed, "FIX-02")

    def write_two_valid(col, path):
        cid = "399101_2026-12-18_1_BAD"
        recs = [
            tx_record(1, None, "REQUEST_STARTED", D_OK, cid),
            tx_record(2, "REQUEST_STARTED", "RAW_COMMITTED", D_OK, cid),
        ]
        write_tx_lines(col, D_OK, cid, recs)

    def drop_middle(col, path):
        cid = "399101_2026-12-18_1_BAD"
        recs = [
            tx_record(1, None, "REQUEST_STARTED", D_OK, cid),
            tx_record(2, "REQUEST_STARTED", "RAW_COMMITTED", D_OK, cid),
            tx_record(3, "RAW_COMMITTED", "PARSED_COMMITTED", D_OK, cid),
        ]
        write_tx_lines(col, D_OK, cid, [recs[0], recs[2]])

    def reorder(col, path):
        cid = "399101_2026-12-18_1_BAD"
        recs = [
            tx_record(1, None, "REQUEST_STARTED", D_OK, cid),
            tx_record(2, "REQUEST_STARTED", "RAW_COMMITTED", D_OK, cid),
        ]
        write_tx_lines(col, D_OK, cid, [recs[1], recs[0]])

    def duplicate(col, path):
        cid = "399101_2026-12-18_1_BAD"
        rec = tx_record(1, None, "REQUEST_STARTED", D_OK, cid)
        write_tx_lines(col, D_OK, cid, [rec, rec])

    def empty_log(col, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        col.guard.write_new_bytes(path, b"")

    def illegal_disk(col, path):
        cid = "399101_2026-12-18_1_BAD"
        recs = [
            tx_record(1, None, "REQUEST_STARTED", D_OK, cid),
            tx_record(2, "REQUEST_STARTED", "SUCCESS_CAPTURED", D_OK, cid),
        ]
        write_tx_lines(col, D_OK, cid, recs)

    def seq_gap(col, path):
        cid = "399101_2026-12-18_1_BAD"
        recs = [
            tx_record(1, None, "REQUEST_STARTED", D_OK, cid),
            tx_record(3, "REQUEST_STARTED", "RAW_COMMITTED", D_OK, cid),
        ]
        write_tx_lines(col, D_OK, cid, recs)

    def prev_mismatch(col, path):
        cid = "399101_2026-12-18_1_BAD"
        recs = [
            tx_record(1, None, "REQUEST_STARTED", D_OK, cid),
            tx_record(2, "RAW_COMMITTED", "PARSED_COMMITTED", D_OK, cid),
        ]
        write_tx_lines(col, D_OK, cid, recs)

    def bad_checksum(col, path):
        rec = tx_record(1, None, "REQUEST_STARTED", D_OK, "399101_2026-12-18_1_BAD")
        rec["checksum"] = "0" * 64
        write_tx_lines(col, D_OK, "399101_2026-12-18_1_BAD", [rec])

    corrupt_and_block("V4-02-01", "中间记录删除", drop_middle)
    corrupt_and_block("V4-02-02", "记录重排", reorder)
    corrupt_and_block("V4-02-03", "重复记录", duplicate)
    corrupt_and_block("V4-02-04", "空日志", empty_log)
    corrupt_and_block("V4-02-05", "磁盘上非法状态转移", illegal_disk)
    corrupt_and_block("V4-02-06", "seq 缺口", seq_gap)
    corrupt_and_block("V4-02-07", "prev_status 不匹配", prev_mismatch)
    corrupt_and_block("V4-02-08", "checksum 不匹配", bad_checksum)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, [ok_response(D_OK)])
        # 保持 current_trade_date 为空，同时留下未完成事务。
        col.state.set("current_trade_date", None)
        col.state.save()
        write_tx_lines(
            col,
            D_OK,
            "399101_2026-12-18_1_LEFT",
            [tx_record(1, None, "REQUEST_STARTED", D_OK, "399101_2026-12-18_1_LEFT")],
        )
        recover = col.recover()
        trigger = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        counts = evidence_counts(col, D_OK)
        actual = {
            "recover": recover.get("status"),
            "unresolved": recover.get("unresolved"),
            "trigger": trigger.get("status"),
            "requested": trigger.get("requested"),
            "fetches": adapter.calls,
            "raws": counts["raws"],
            "manifests": counts["manifests"],
        }
        passed = (
            recover.get("status") != "SUCCESS_CAPTURED"
            and trigger.get("requested") is False
            and adapter.calls == 0
            and counts["raws"] == []
            and counts["manifests"] == []
        )
        record(results, "V4-02-09", "current_trade_date 为空时不得忽略遗留未完成事务", "不发请求且不升 SUCCESS", actual, passed, "FIX-02")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, [ok_response(D_OK)])
        col.state.set("current_trade_date", None)
        col.state.save()
        path = col.tx.log_path(D_PREV, "399101_2026-12-17_1_BAD")
        write_tx_lines(col, D_PREV, "399101_2026-12-17_1_BAD", [tx_record(1, None, "REQUEST_STARTED", D_PREV, "399101_2026-12-17_1_BAD")])
        # 破坏另一日日志，日期为空时仍须发现。
        path.write_bytes(b'{"v":1\n')
        original = path.read_bytes()
        recover = col.recover()
        trigger = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        counts = evidence_counts(col, D_OK)
        actual = {
            "recover": recover.get("status"),
            "trigger": trigger.get("status"),
            "requested": trigger.get("requested"),
            "fetches": adapter.calls,
            "raws": counts["raws"],
            "manifests": counts["manifests"],
            "log_same": path.read_bytes() == original,
        }
        passed = (
            recover.get("status") == "TX_CORRUPT"
            and trigger.get("status") == "TX_CORRUPT"
            and trigger.get("requested") is False
            and adapter.calls == 0
            and counts["raws"] == []
            and counts["manifests"] == []
            and path.read_bytes() == original
        )
        record(results, "V4-02-10", "current_trade_date 为空时仍扫描其他交易日损坏日志", "TX_CORRUPT 且不发请求", actual, passed, "FIX-02")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [])
        rec = col.tx.record(D_OK, "399101_2026-12-18_1_OK", "REQUEST_STARTED")
        latest = col.tx.latest(D_OK, "399101_2026-12-18_1_OK")
        record(
            results,
            "V4-02-11",
            "正常追加仍保留 checksum/seq",
            "记录完整",
            {"seq": latest.get("seq"), "checksum_ok": latest.get("checksum") == rec.get("checksum")},
            latest.get("seq") == 1 and latest.get("checksum") == rec.get("checksum"),
            "FIX-02",
        )

    # FIX-03
    def state_case(test_id, purpose, mutator=None, raw=None):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            col, adapter, _ = make_env(tmp, [ok_response(D_OK)])
            state_path = col.capture_root / "state.json"
            if raw is not None:
                col.guard.write_state_bytes(state_path, raw)
            else:
                payload = complete_state(status="PAUSED", paused=True, pause_reason="DISK_WRITE_FAILED", current_trade_date=D_OK)
                mutator(payload)
                col.guard.write_state_bytes(state_path, json.dumps(payload).encode("utf-8"))
            original = state_path.read_bytes()
            col2 = Collector(
                capture_root=col.capture_root,
                calendar_path=col.calendar.calendar_path,
                fetcher=Fetcher(adapter=FixtureAdapter([ok_response(D_OK)])),
                clock_checker=synced_clock(),
                local_fixture_test=True,
            )
            resume = col2.apply_resume_event(resume_event(D_OK))
            trigger = col2.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
            counts = evidence_counts(col2, D_OK)
            after = state_path.read_bytes()
            fetches = col2.fetcher.adapter.calls if hasattr(col2.fetcher, "adapter") else None
            actual = {
                "load_error": col2.state.load_error,
                "resume": resume,
                "trigger_status": trigger.get("status"),
                "requested": trigger.get("requested"),
                "fetches": fetches,
                "raws": counts["raws"],
                "manifests": counts["manifests"],
                "state_same": after == original,
            }
            passed = (
                col2.state.load_error is not None
                and resume.get("resumed") is False
                and trigger.get("requested") is False
                and fetches == 0
                and counts["raws"] == []
                and counts["manifests"] == []
                and after == original
            )
            record(results, test_id, purpose, "STATE_CORRUPT，不恢复不请求，无新产物，原文件不覆盖", actual, passed, "FIX-03")

    state_case("V4-03-01", "current_trade_date 格式错误", lambda p: p.__setitem__("current_trade_date", "2026-13-40"))
    state_case("V4-03-02", "day_final 键不是交易日", lambda p: p.__setitem__("day_final", {"bad": "SUCCESS_CAPTURED"}))
    state_case("V4-03-03", "day_final 值类型错误", lambda p: p.__setitem__("day_final", {D_OK: 1}))
    state_case("V4-03-04", "attempt_no 超界", lambda p: p.__setitem__("attempt_no", 4))
    state_case("V4-03-05", "paused=true 且 status=WAIT_SESSION", lambda p: p.update({"paused": True, "status": "WAIT_SESSION", "pause_reason": "DISK_WRITE_FAILED"}))
    state_case("V4-03-06", "paused=false 且 status=PAUSED", lambda p: p.update({"paused": False, "status": "PAUSED", "pause_reason": None}))
    state_case("V4-03-07", "day_success_snapshot 值类型错误", lambda p: p.__setitem__("day_success_snapshot", {D_OK: 1}))
    state_case("V4-03-08", "fired_slots 内部类型错误", lambda p: p.__setitem__("fired_slots", {D_OK: ["16:30"]}))
    state_case("V4-03-09", "consecutive_no_success 超界", lambda p: p.__setitem__("consecutive_no_success", 4))

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [ok_response(D_OK), ok_response("2026-12-21")])
        col.writer.inject_fsync_fail = True
        col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        col.writer.inject_fsync_fail = False
        col.guard.inject_fsync_fail = False
        resume = col.apply_resume_event(resume_event("2026-12-21"))
        record(
            results,
            "V4-03-10",
            "合法 DISK 恢复仍 backfill=false",
            "resumed true 且 backfill false",
            {"resume": resume},
            resume.get("resumed") is True and resume.get("backfill") is False,
            "FIX-03",
        )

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
        "v3_targeted_tests_rerun": False,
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
            "v3_targeted_tests_rerun": False,
        }
        print(summary["error"])
    (OUT_DIR / "TEST_REPORT_TARGETED_FIX_V4.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in summary if k != "results"}, ensure_ascii=False, indent=2, default=str))
    print("FAILS", [r["id"] for r in summary.get("results", []) if r.get("status") != "PASS"])
    return 0 if summary.get("n_fail") == 0 and summary.get("n_tests", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
