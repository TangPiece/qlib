"""Targeted Fix v5 Fixture 测试。不重跑 T01-T28 / v1 / v2 / v3 / v4，不访问真实网络。"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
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

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_v1_Targeted_Fix_v5")
CODE_VERSION = "Index_399101_Collector_Development_v1_Targeted_Fix_v5"
REGISTRY = Path("/Users/900game/Desktop/ai/qlib/data/registry/datasets.json")
D_OK = "2026-12-18"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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
        "reason": "v5 resume",
        "resume_from_trade_date": day,
    }


def list_rel_files(root: Path) -> list:
    """列出目录内相对文件路径，用于核对拒绝后是否新增业务文件。"""
    if not root.exists():
        return []
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            rel = str((Path(dirpath) / name).relative_to(root)).replace("\\", "/")
            out.append(rel)
    return sorted(out)


def snapshot_tree(root: Path) -> dict:
    files = {}
    for rel in list_rel_files(root):
        files[rel] = sha256_file(root / rel)
    return files


def evidence_counts(col, trade_date) -> dict:
    raw_dir = col.capture_root / "raw" / trade_date
    man_dir = col.capture_root / "manifest" / trade_date
    raws = sorted(p.name for p in raw_dir.iterdir()) if raw_dir.exists() else []
    manifests = sorted(p.name for p in man_dir.iterdir()) if man_dir.exists() else []
    return {"raws": raws, "manifests": manifests}


def try_call(fn):
    try:
        fn()
        return {"denied": False, "reason": None}
    except GuardDenied as exc:
        return {"denied": True, "reason": exc.reason}
    except Exception as exc:
        return {"denied": True, "reason": f"{type(exc).__name__}:{exc}"}


def move_root_into_protected(capture: Path, protected: Path) -> Path:
    protected.mkdir(parents=True, exist_ok=True)
    dest = protected / "moved_capture"
    os.rename(capture, dest)
    return dest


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


def reopen_collector(col, responses):
    adapter = FixtureAdapter(responses)
    return Collector(
        capture_root=col.capture_root,
        calendar_path=col.calendar.calendar_path,
        fetcher=Fetcher(adapter=adapter),
        clock_checker=synced_clock(),
        local_fixture_test=True,
    ), adapter


def run_all():
    results = []
    registry_before = sha256_file(REGISTRY)

    # FIX-01：根已移入保护区后，后续全部写入入口必须拒绝，并核对实际文件系统。
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        (protected / "keep.txt").write_bytes(b"keep")
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        guard.write_new_bytes(tmp / "capture" / "keep.txt", b"orig")
        moved = move_root_into_protected(tmp / "capture", protected)
        before = snapshot_tree(protected)
        outcomes = {
            "write": try_call(lambda: guard.write_new_bytes(moved / "new.txt", b"n")),
            "append": try_call(lambda: guard.append_bytes(moved / "keep.txt", b"x")),
            "replace": try_call(lambda: guard.write_state_bytes(moved / "state.json", b"{}")),
            "unlink_tmp": try_call(lambda: guard.unlink_tmp(moved / "a.tmp.x")),
            "unlink_probe": try_call(lambda: guard.unlink_probe(moved / "health" / "probe_1.tmp.probe")),
            "listdir": try_call(lambda: guard.listdir_nofollow(moved)),
            "audit_log": try_call(lambda: guard.append_bytes(moved / "logs" / "deny_events.jsonl", b"{}\n")),
        }
        after = snapshot_tree(protected)
        new_files = sorted(set(after) - set(before))
        keep_same = (protected / "keep.txt").read_bytes() == b"keep"
        orig_same = (moved / "keep.txt").read_bytes() == b"orig"
        denied_all = all(item["denied"] for item in outcomes.values())
        record(
            results,
            "V5-01-01",
            "根已移入保护区后拒绝 write/append/replace/unlink/listdir/audit，并核对实际文件",
            "全部拒绝，保护区无新增文件，原文件哈希不变",
            {
                "outcomes": outcomes,
                "new_files": new_files,
                "keep_same": keep_same,
                "orig_same": orig_same,
                "protected_files_after": sorted(after),
            },
            denied_all and not new_files and keep_same and orig_same,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        os.rename(tmp / "capture", tmp / "capture_real")
        (tmp / "capture").symlink_to(protected)
        before = snapshot_tree(protected)
        outcome = try_call(lambda: guard.write_new_bytes(tmp / "capture" / "via_link.txt", b"x"))
        after = snapshot_tree(protected)
        record(
            results,
            "V5-01-02",
            "根路径被替换为指向保护区的符号链接后拒绝写入",
            "拒绝且保护区无新增文件",
            {"outcome": outcome, "new_files": sorted(set(after) - set(before)), "protected_files": sorted(after)},
            outcome["denied"] and after == before,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        capture = tmp / "capture"

        def move_after_check(_root):
            move_root_into_protected(capture, protected)

        guard.inject_after_root_check = move_after_check
        before_names = set(list_rel_files(protected))
        outcome = try_call(lambda: guard.write_new_bytes(capture / "window_open.txt", b"payload"))
        moved = protected / "moved_capture"
        after_names = set(list_rel_files(protected))
        created = (moved / "window_open.txt").exists() if moved.exists() else False
        record(
            results,
            "V5-01-03",
            "check-then-open 窗口内把根移入保护区",
            "拒绝；window_open.txt 不得作为新业务文件残留",
            {
                "outcome": outcome,
                "created": created,
                "new_files": sorted(after_names - before_names),
                "moved_files": list_rel_files(moved) if moved.exists() else [],
            },
            outcome["denied"] and not created,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        capture = tmp / "capture"

        def move_after_open(_fd):
            move_root_into_protected(capture, protected)

        guard.inject_after_open = move_after_open
        outcome = try_call(lambda: guard.write_new_bytes(capture / "after_open.txt", b"payload-bytes"))
        moved = protected / "moved_capture"
        leftover = (moved / "after_open.txt").exists() if moved.exists() else False
        leftover_size = (moved / "after_open.txt").stat().st_size if leftover else 0
        record(
            results,
            "V5-01-04",
            "open-then-write 窗口内把根移入保护区，核对是否残留文件",
            "拒绝；记录实际残留，不得只看 denied",
            {
                "outcome": outcome,
                "leftover": leftover,
                "leftover_size": leftover_size,
                "moved_files": list_rel_files(moved) if moved.exists() else [],
                "isolation_claim": "DETECT_AND_CLEANUP_IF_NEW_FILE",
            },
            outcome["denied"] and not leftover,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        capture = tmp / "capture"
        payload = b"A" * 128
        observed = {"moved": False, "bytes_after_move": None}

        def move_during_write(_fd, written):
            if not observed["moved"]:
                move_root_into_protected(capture, protected)
                observed["moved"] = True
                observed["bytes_after_move"] = written

        guard.inject_during_write = move_during_write
        outcome = try_call(lambda: guard.write_new_bytes(capture / "during_write.txt", payload))
        moved = protected / "moved_capture"
        leftover_path = moved / "during_write.txt"
        leftover = leftover_path.exists()
        leftover_size = leftover_path.stat().st_size if leftover else 0
        # 写入过程中移动无法被 OS 严格阻断；本测试只记录实际残留与是否继续写完全文。
        isolation = "NOT_PROVEN" if observed["moved"] else "NO_WINDOW"
        record(
            results,
            "V5-01-05",
            "write-in-progress 窗口：记录移动后是否仍有字节落地",
            "拒绝继续写；如实记录残留大小，隔离结论 NOT_PROVEN",
            {
                "outcome": outcome,
                "moved": observed["moved"],
                "bytes_written_before_detect": observed["bytes_after_move"],
                "leftover": leftover,
                "leftover_size": leftover_size,
                "full_payload_landed": leftover_size == len(payload),
                "isolation_claim": isolation,
                "moved_files": list_rel_files(moved) if moved.exists() else [],
            },
            outcome["denied"] and observed["moved"] and leftover_size < len(payload) and isolation == "NOT_PROVEN",
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        capture = tmp / "capture"
        guard.write_new_bytes(capture / "keep.txt", b"keep")

        def move_before_replace(_dest):
            move_root_into_protected(capture, protected)

        guard.inject_before_replace = move_before_replace
        outcome = try_call(lambda: guard.write_state_bytes(capture / "state.json", b'{"ok":true}'))
        moved = protected / "moved_capture"
        state_exists = (moved / "state.json").exists() if moved.exists() else False
        tmp_left = [name for name in list_rel_files(moved) if ".tmp." in name] if moved.exists() else []
        record(
            results,
            "V5-01-06",
            "replace 窗口内移动根目录，核对 state/tmp 实际残留",
            "拒绝；state.json 不得出现，本次 tmp 应被清理或按实际残留记录",
            {
                "outcome": outcome,
                "state_exists": state_exists,
                "tmp_left": tmp_left,
                "moved_files": list_rel_files(moved) if moved.exists() else [],
            },
            outcome["denied"] and not state_exists and not tmp_left,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        capture = tmp / "capture"
        tmp_path = capture / "gone.tmp.x"
        guard.write_new_bytes(tmp_path, b"tmp")

        def move_before_unlink(_dest):
            move_root_into_protected(capture, protected)

        guard.inject_before_unlink = move_before_unlink
        outcome = try_call(lambda: guard.unlink_tmp(tmp_path))
        moved = protected / "moved_capture"
        still_there = (moved / "gone.tmp.x").exists() if moved.exists() else False
        record(
            results,
            "V5-01-07",
            "unlink 窗口内移动根目录，核对目标文件是否被删",
            "拒绝；原 tmp 文件仍在或按实际结果记录",
            {
                "outcome": outcome,
                "tmp_still_there": still_there,
                "moved_files": list_rel_files(moved) if moved.exists() else [],
            },
            outcome["denied"] and still_there,
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        protected = tmp / "protected"
        protected.mkdir()
        guard = IsolationGuard(tmp / "capture", extra_protected=[protected])
        capture = tmp / "capture"
        started = threading.Event()
        moved_flag = {"done": False}

        def mover():
            started.wait(timeout=2)
            if capture.exists():
                move_root_into_protected(capture, protected)
                moved_flag["done"] = True

        def write_after_start(_fd):
            started.set()
            # 给并发线程一个移动窗口。该窗口无法在同 UID 下被严格关闭。
            for _ in range(50):
                if moved_flag["done"] or not capture.exists():
                    break
                threading.Event().wait(0.001)

        thread = threading.Thread(target=mover)
        thread.start()
        guard.inject_after_open = write_after_start
        outcome = try_call(lambda: guard.write_new_bytes(capture / "concurrent.txt", b"C" * 64))
        thread.join(timeout=2)
        moved = protected / "moved_capture"
        leftover = (moved / "concurrent.txt").exists() if moved.exists() else (capture / "concurrent.txt").exists()
        leftover_size = 0
        leftover_path = moved / "concurrent.txt" if (moved / "concurrent.txt").exists() else capture / "concurrent.txt"
        if leftover_path.exists():
            leftover_size = leftover_path.stat().st_size
        record(
            results,
            "V5-01-08",
            "并发把根移入保护区，核对 write 实际结果",
            "不得在保护区新增无关文件；记录 concurrent.txt 实际残留",
            {
                "outcome": outcome,
                "moved": moved_flag["done"] or moved.exists(),
                "leftover": leftover,
                "leftover_size": leftover_size,
                "protected_files": list_rel_files(protected),
                "isolation_claim": "NOT_PROVEN",
            },
            (outcome["denied"] or leftover_size < 64) and "keep.txt" not in list_rel_files(protected),
            "FIX-01",
        )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        written = guard.write_new_bytes(tmp / "capture" / "ok.txt", b"ok")
        probe = guard.probe_writable()
        record(
            results,
            "V5-01-09",
            "正常独立目录写入、probe、fsync 仍可用",
            "读写成功",
            {"ok": guard.read_bytes(written) == b"ok", "probe": probe},
            guard.read_bytes(written) == b"ok" and probe is True,
            "FIX-01",
        )

    record(
        results,
        "V5-01-10",
        "拒绝操作后 Registry 指纹不变",
        "哈希不变",
        {"before": registry_before, "after": sha256_file(REGISTRY)},
        sha256_file(REGISTRY) == registry_before,
        "FIX-01",
    )

    # FIX-03
    def corrupt_entries(test_id, purpose, mutator, expect_status):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            col, _, _ = make_env(tmp, [ok_response(D_OK)])
            state_path = col.capture_root / "state.json"
            payload = complete_state(current_trade_date=D_OK, status="WAIT_SESSION", paused=False, pause_reason=None)
            mutator(payload)
            col.guard.write_state_bytes(state_path, json.dumps(payload).encode("utf-8"))
            original = state_path.read_bytes()
            original_sha = sha256_bytes(original)
            col2, adapter = reopen_collector(col, [ok_response(D_OK)])
            recover = col2.recover()
            resume = col2.apply_resume_event(resume_event(D_OK))
            trigger = col2.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
            decision = col2.scheduler.should_request(D_OK, "16:30")
            counts = evidence_counts(col2, D_OK)
            after = state_path.read_bytes()
            actual = {
                "load_error": col2.state.load_error,
                "status": col2.state.get("status"),
                "paused": col2.state.get("paused"),
                "recover": recover,
                "resume": resume,
                "trigger_status": trigger.get("status"),
                "requested": trigger.get("requested"),
                "scheduler": decision,
                "fetches": adapter.calls,
                "raws": counts["raws"],
                "manifests": counts["manifests"],
                "state_sha_same": sha256_bytes(after) == original_sha,
            }
            passed = (
                recover.get("resumed") is False
                and resume.get("resumed") is False
                and trigger.get("requested") is False
                and decision.get("allow") is False
                and adapter.calls == 0
                and counts["raws"] == []
                and counts["manifests"] == []
                and sha256_bytes(after) == original_sha
                and recover.get("status") == expect_status
            )
            record(results, test_id, purpose, "全入口阻断，fetches=0，原状态 SHA256 不变", actual, passed, "FIX-03")

    corrupt_entries(
        "V5-03-01",
        "paused=false 且 status=STATE_CORRUPT",
        lambda p: p.update({"paused": False, "status": "STATE_CORRUPT", "pause_reason": None}),
        "STATE_CORRUPT",
    )
    corrupt_entries(
        "V5-03-02",
        "paused=false 且 status=TX_CORRUPT",
        lambda p: p.update({"paused": False, "status": "TX_CORRUPT", "pause_reason": None}),
        "STATE_CORRUPT",
    )
    corrupt_entries(
        "V5-03-03",
        "paused=true 且 status=STATE_CORRUPT 仍不得恢复请求",
        lambda p: p.update({"paused": True, "status": "STATE_CORRUPT", "pause_reason": "STATE_CORRUPT"}),
        "STATE_CORRUPT",
    )
    corrupt_entries(
        "V5-03-04",
        "paused=true 且 status=TX_CORRUPT 仍不得恢复请求",
        lambda p: p.update({"paused": True, "status": "TX_CORRUPT", "pause_reason": "TX_CORRUPT"}),
        "TX_CORRUPT",
    )

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [ok_response(D_OK)])
        col.state.set("current_trade_date", D_OK)
        col.state.set("paused", True)
        col.state.set("status", "PAUSED")
        col.state.set("pause_reason", "DISK_WRITE_FAILED")
        col.state.save()
        cid = "399101_2026-12-18_1_BAD"
        rec = tx_record(1, None, "REQUEST_STARTED", D_OK, cid)
        rec["checksum"] = "0" * 64
        path = write_tx_lines(col, D_OK, cid, [rec])
        state_path = col.capture_root / "state.json"
        state_sha = sha256_file(state_path)
        tx_sha = sha256_file(path)
        col2, adapter = reopen_collector(col, [ok_response(D_OK)])
        recover = col2.recover()
        resume = col2.apply_resume_event(resume_event(D_OK))
        trigger = col2.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        counts = evidence_counts(col2, D_OK)
        actual = {
            "recover": recover.get("status"),
            "resume": resume,
            "trigger": trigger.get("status"),
            "requested": trigger.get("requested"),
            "fetches": adapter.calls,
            "raws": counts["raws"],
            "manifests": counts["manifests"],
            "state_sha_same": sha256_file(state_path) == state_sha,
            "tx_sha_same": sha256_file(path) == tx_sha,
        }
        passed = (
            recover.get("status") == "TX_CORRUPT"
            and resume.get("resumed") is False
            and trigger.get("requested") is False
            and adapter.calls == 0
            and counts["raws"] == []
            and counts["manifests"] == []
            and sha256_file(state_path) == state_sha
            and sha256_file(path) == tx_sha
        )
        record(results, "V5-03-05", "损坏事务日志在 recover/resume/trigger 均阻断", "TX_CORRUPT 且原日志/状态 SHA256 不变", actual, passed, "FIX-03")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, _ = make_env(tmp, [ok_response(D_OK)])
        trigger = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        counts = evidence_counts(col, D_OK)
        record(
            results,
            "V5-03-06",
            "合法未暂停状态仍可走 fixture 请求",
            "requested true 且产生 raw/manifest",
            {
                "requested": trigger.get("requested"),
                "status": trigger.get("status"),
                "fetches": adapter.calls,
                "raws": counts["raws"],
                "manifests": counts["manifests"],
            },
            trigger.get("requested") is True and adapter.calls == 1 and counts["raws"] and counts["manifests"],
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
        "v4_targeted_tests_rerun": False,
        "fix01_isolation_claim": "NOT_PROVEN",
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
            "v4_targeted_tests_rerun": False,
            "fix01_isolation_claim": "NOT_PROVEN",
        }
        print(summary["error"])
    (OUT_DIR / "TEST_REPORT_TARGETED_FIX_V5.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in summary if k != "results"}, ensure_ascii=False, indent=2, default=str))
    print("FAILS", [r["id"] for r in summary.get("results", []) if r.get("status") != "PASS"])
    return 0 if summary.get("n_fail") == 0 and summary.get("n_tests", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
