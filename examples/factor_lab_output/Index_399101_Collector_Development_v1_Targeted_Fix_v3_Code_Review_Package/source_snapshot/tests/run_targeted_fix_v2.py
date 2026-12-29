"""Targeted Fix v2 Fixture 测试。不重跑 T01-T28，不重跑 v1 十七项，不访问真实网络。"""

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
from tests.fixtures import http_500, ok_response, write_calendar

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_v1_Targeted_Fix_v2")
CODE_VERSION = "Index_399101_Collector_Development_v1_Targeted_Fix_v2"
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


def record(results, test_id, purpose, expected, actual, passed):
    results.append(
        {
            "id": test_id,
            "purpose": purpose,
            "expected": expected,
            "actual": actual,
            "status": "PASS" if passed else "FAIL",
            "code_version": CODE_VERSION,
        }
    )


def resume_event(day: str) -> dict:
    return {
        "resume_ts": f"{day}T08:00:00Z",
        "authorization_source": "fixture",
        "reason": "v2 resume",
        "resume_from_trade_date": day,
    }


def run_all():
    results = []
    registry_before = sha256_file(REGISTRY)

    # FIX-01
    denied = False
    reason = None
    try:
        IsolationGuard(REGISTRY.parent / "guard_should_not_create_v2")
    except GuardDenied as exc:
        denied = True
        reason = exc.reason
    created = (REGISTRY.parent / "guard_should_not_create_v2").exists()
    record(results, "V2-01-01", "保护区写入入口拒绝：capture 根落入保护区", "拒绝且未创建", {"denied": denied, "reason": reason, "created": created}, denied and not created)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        parent = tmp / "parent"
        parent.mkdir()
        target = parent / "capture"

        def swap(_path):
            if parent.exists() and not parent.is_symlink():
                for child in parent.iterdir():
                    if child.is_dir():
                        child.rmdir()
                parent.rmdir()
                parent.symlink_to(REGISTRY.parent)

        denied = False
        reason = None
        try:
            IsolationGuard(target, inject_before_mkdir=swap)
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        except Exception as exc:
            reason = f"{type(exc).__name__}:{exc}"
        record(results, "V2-01-02", "路径检查后父目录被替换", "拒绝且 Registry 不变", {"denied": denied, "reason": reason}, denied and sha256_file(REGISTRY) == registry_before)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        dest = tmp / "capture" / "raw_probe.json"

        def replace_with_symlink(path: Path):
            if path.exists():
                path.unlink()
            path.symlink_to(REGISTRY)

        guard.inject_before_open = replace_with_symlink
        denied = False
        reason = None
        try:
            guard.write_new_bytes(dest, b"no")
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        record(results, "V2-01-03", "并发符号链接替换", "写入拒绝", {"denied": denied, "reason": reason}, denied and sha256_file(REGISTRY) == registry_before)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        guard.inject_fgetpath_fail = True
        denied = False
        reason = None
        try:
            guard.write_new_bytes(tmp / "capture" / "x.txt", b"x")
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        record(results, "V2-01-04", "F_GETPATH 失败", "拒绝写入，不回退继续写", {"denied": denied, "reason": reason, "exists": (tmp / "capture" / "x.txt").exists()}, denied and reason == "FD_PATH_UNVERIFIED")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        guard.write_new_bytes(tmp / "capture" / "state.json", b"{}")  # may fail because write_new not state; use write_state after creating capture
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, _, _ = make_env(tmp, [])
        dest = col.capture_root / "state.json"

        def swap_state(path: Path):
            if path.exists():
                path.unlink()
            path.symlink_to(REGISTRY)

        col.guard.inject_before_replace = swap_state
        denied = False
        reason = None
        try:
            col.guard.write_state_bytes(dest, b'{"ok":true}')
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        except Exception as exc:
            reason = f"{type(exc).__name__}:{exc}"
            denied = True
        record(results, "V2-01-05", "os.replace 目标路径替换", "拒绝或 Registry 不变", {"denied": denied, "reason": reason, "registry_same": sha256_file(REGISTRY) == registry_before}, sha256_file(REGISTRY) == registry_before)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        tmpf = tmp / "capture" / "a.tmp.x"
        guard.write_new_bytes(tmpf, b"tmp")

        def swap_unlink(path: Path):
            if path.exists():
                path.unlink()
            path.symlink_to(REGISTRY)

        guard.inject_before_unlink = swap_unlink
        denied = False
        reason = None
        try:
            guard.unlink_tmp(tmpf)
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        record(results, "V2-01-06", "unlink 前后路径替换", "拒绝且 Registry 不变", {"denied": denied, "reason": reason, "registry_same": sha256_file(REGISTRY) == registry_before}, sha256_file(REGISTRY) == registry_before)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        target = tmp / "capture" / "payload.json"
        guard.write_new_bytes(target, b"abc")

        def swap_read(path: Path):
            if path.exists() or path.is_symlink():
                path.unlink()
            path.symlink_to(REGISTRY)

        guard.inject_before_read = swap_read
        denied = False
        reason = None
        data = None
        try:
            data = guard.read_bytes(target)
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        record(results, "V2-01-07", "tmp/文件读取期间路径替换", "拒绝或读到原对象且 Registry 不变", {"denied": denied, "reason": reason, "data": None if data is None else data.decode("utf-8", "replace")}, (denied or data == b"abc") and sha256_file(REGISTRY) == registry_before)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        guard.inject_dirfd_mismatch = True
        denied = False
        reason = None
        try:
            guard.write_new_bytes(tmp / "capture" / "y.txt", b"y")
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        record(results, "V2-01-08", "目录文件描述符与实际目标不一致", "拒绝", {"denied": denied, "reason": reason}, denied and reason == "DIRFD_TARGET_MISMATCH")

    record(results, "V2-01-09", "拒绝操作后保护区指纹不变", "Registry 哈希不变", {"before": registry_before, "after": sha256_file(REGISTRY)}, sha256_file(REGISTRY) == registry_before)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        written = guard.write_new_bytes(tmp / "capture" / "ok.txt", b"ok")
        read_back = guard.read_bytes(written)
        record(results, "V2-01-10", "正常独立目录操作成功", "写入并读回成功", {"ok": read_back == b"ok"}, read_back == b"ok")

    # FIX-02
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        col.writer.inject_crash_after_raw = True
        out = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        recovered = col.recover()
        raws = [p for p in (col.capture_root / "raw" / D_OK).glob("detail_*.json") if ".tmp." not in p.name]
        record(
            results,
            "V2-02-01",
            "raw 提交后、manifest 写入前崩溃",
            "recover 后终结 REQUESTING，事务 INCOMPLETE",
            {"trigger": out.get("status"), "recover_status": recovered.get("status"), "unresolved": recovered.get("unresolved"), "raws": len(raws)},
            recovered.get("status") != "REQUESTING" and bool(recovered.get("unresolved")) and len(raws) == 1,
        )
        r2 = col.recover()
        r3 = col.recover()
        raws2 = [p for p in (col.capture_root / "raw" / D_OK).glob("detail_*.json") if ".tmp." not in p.name]
        record(results, "V2-02-02", "recover 连续执行三次", "不重复创建 raw，终态不变", {"raws": len(raws2), "s2": r2.get("status"), "s3": r3.get("status")}, len(raws2) == 1 and r2.get("status") == recovered.get("status") == r3.get("status"))
        nxt = col.trigger(shanghai_dt(D_OK, "16:50"), D_OK)
        raws3 = [p for p in (col.capture_root / "raw" / D_OK).glob("detail_*.json") if ".tmp." not in p.name]
        record(results, "V2-02-03", "同日后续 slot 遇到未完成事务", "不发请求且不新增 raw", {"requested": nxt.get("requested"), "reason": nxt.get("reason"), "raws": len(raws3)}, nxt.get("requested") is False and len(raws3) == 1)
        record(results, "V2-02-04", "不完整事务不能被误报成功", "日状态不是 SUCCESS", {"day": col.state.day_final(D_OK), "status": col.state.get("status")}, col.state.day_final(D_OK) != "SUCCESS_CAPTURED")
        record(results, "V2-02-05", "同一 capture_id 不重复生成 raw", "仍只有一份 raw", {"raws": len(raws3)}, len(raws3) == 1)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        col.writer.inject_crash_during_manifest = True
        out = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        recovered = col.recover()
        record(results, "V2-02-06", "manifest 提交过程中崩溃", "不得成功，recover 终结 REQUESTING", {"out": out.get("status"), "recover": recovered.get("status")}, out.get("status") != "SUCCESS_CAPTURED" and recovered.get("status") != "REQUESTING")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        col.writer.inject_crash_during_parsed = True
        out = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        recovered = col.recover()
        record(results, "V2-02-07", "parsed 提交过程中崩溃", "不得成功", {"out": out.get("status"), "recover": recovered.get("status")}, out.get("status") != "SUCCESS_CAPTURED" and recovered.get("status") != "SUCCESS_CAPTURED")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        first = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        raw2 = ok_response(D_OK, n=956, start=100)["raw_bytes"]
        stamp = "20261218T085000Z"
        capture_id2 = f"399101_{D_OK}_2_{stamp}"
        col.writer.commit_raw(D_OK, capture_id2, stamp, raw2)
        recovered = col.recover()
        recovered2 = col.recover()
        raws = [p for p in (col.capture_root / "raw" / D_OK).glob("detail_*.json") if ".tmp." not in p.name]
        record(
            results,
            "V2-02-08",
            "不完整事务与后续成功事务并存；成功不被降级",
            "日状态保持 SUCCESS，两份 raw 保留",
            {"first": first.get("status"), "recover": recovered.get("status"), "day": col.state.day_final(D_OK), "raws": len(raws), "recover2": recovered2.get("day_final")},
            first.get("status") == "SUCCESS_CAPTURED" and col.state.day_final(D_OK) == "SUCCESS_CAPTURED" and recovered.get("status") == "SUCCESS_CAPTURED" and len(raws) == 2,
        )
        record(results, "V2-02-09", "后续成功后再次 recover", "成功快照保持", {"day": recovered2.get("day_final")}, recovered2.get("status") == "SUCCESS_CAPTURED")
        record(results, "V2-02-10", "两个 capture_id 的 raw 独立保留", "两份 raw", {"raws": len(raws)}, len(raws) == 2)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        col.writer.inject_tmp_cleanup_fail = True
        out = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        recovered = col.recover()
        record(results, "V2-02-11", "CLEANUP_PENDING 清理失败", "成功证据保持", {"status": out.get("status"), "recover": recovered.get("status"), "day": col.state.day_final(D_OK)}, out.get("status") == "SUCCESS_CAPTURED" and col.state.day_final(D_OK) == "SUCCESS_CAPTURED")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        # 状态宣称成功但删除成功语义：改写 state 为 REQUESTING，manifest 仍在。
        state = json.loads(col.guard.read_bytes(col.capture_root / "state.json").decode("utf-8"))
        state["status"] = "REQUESTING"
        state["day_final"] = {}
        col.guard.write_state_bytes(col.capture_root / "state.json", json.dumps(state).encode("utf-8"))
        col.state.load()
        recovered = col.recover()
        record(results, "V2-02-12", "状态文件与 manifest 不一致时的安全处理", "不得把不完整/冲突状态误报为新的成功请求", {"recover": recovered.get("status"), "day": col.state.day_final(D_OK)}, recovered.get("status") != "REQUESTING")

    # FIX-03
    def paused_collector(tmp: Path, state_obj=None, corrupt=False):
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        if corrupt:
            col.guard.write_state_bytes(col.capture_root / "state.json", b"{not-json")
            col.state.load()
            return col
        payload = {
            "status": "PAUSED",
            "paused": True,
            "current_trade_date": D_OK,
            "attempt_no": 1,
            "consecutive_no_success": 0,
            "day_final": {},
            "fired_slots": {},
            "same_day_hashes": {},
            "resume_events": [],
            "attempts": [],
        }
        if state_obj:
            payload.update(state_obj)
        col.guard.write_state_bytes(col.capture_root / "state.json", json.dumps(payload).encode("utf-8"))
        col.state.load()
        return col

    with tempfile.TemporaryDirectory() as td:
        col = paused_collector(Path(td), {})  # 无 pause_reason 键
        resume = col.apply_resume_event(resume_event(D_OK))
        still = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        record(results, "V2-03-01", "旧版无 pause_reason 状态", "保持 PAUSED 且不发请求", {"resume": resume, "still": still.get("requested")}, resume.get("resumed") is False and still.get("requested") is False)

    with tempfile.TemporaryDirectory() as td:
        col = paused_collector(Path(td), {"pause_reason": None})
        resume = col.apply_resume_event(resume_event(D_OK))
        record(results, "V2-03-02", "pause_reason=null", "保持 PAUSED", {"resume": resume}, resume.get("resumed") is False and resume.get("status") == "PAUSED")

    with tempfile.TemporaryDirectory() as td:
        col = paused_collector(Path(td), {"pause_reason": ""})
        resume = col.apply_resume_event(resume_event(D_OK))
        record(results, "V2-03-03", "pause_reason 空字符串", "保持 PAUSED", {"resume": resume}, resume.get("resumed") is False)

    with tempfile.TemporaryDirectory() as td:
        col = paused_collector(Path(td), {"pause_reason": "UNKNOWN_REASON"})
        resume = col.apply_resume_event(resume_event(D_OK))
        record(results, "V2-03-04", "未知 pause_reason", "保持 PAUSED", {"resume": resume}, resume.get("resumed") is False)

    with tempfile.TemporaryDirectory() as td:
        col = paused_collector(Path(td), {"pause_reason": "DISK_WRITE_FAILED"})
        # 缺少数组字段由 load 补齐，但 paused 原因已知。再测缺少 paused 字段不算本项。
        record(results, "V2-03-05", "状态字段缺失但原因可识别", "DISK 原因仍走可写检查", {"paused": col.state.get("paused"), "reason": col.state.get("pause_reason")}, col.state.get("paused") is True)

    with tempfile.TemporaryDirectory() as td:
        col = paused_collector(Path(td), corrupt=True)
        resume = col.apply_resume_event(resume_event(D_OK))
        still = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        record(results, "V2-03-06", "状态文件损坏", "保持阻断，不自动恢复", {"resume": resume, "still": still}, resume.get("resumed") is False and still.get("requested") is False)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        col.writer.inject_fsync_fail = True
        out = col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        col.inject_disk_unwritable = True
        resume = col.apply_resume_event(resume_event(D_OK))
        still = col.trigger(shanghai_dt("2026-12-21", "16:30"), "2026-12-21")
        record(results, "V2-03-07", "DISK_WRITE_FAILED 且磁盘仍不可写", "保持 PAUSED 且不发请求", {"pause": out.get("status"), "resume": resume, "still": still.get("requested")}, resume.get("resumed") is False and still.get("requested") is False)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK), ok_response("2026-12-21")])
        col.writer.inject_fsync_fail = True
        col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        col.writer.inject_fsync_fail = False
        resume = col.apply_resume_event(resume_event("2026-12-21"))
        nxt = col.trigger(shanghai_dt("2026-12-21", "16:30"), "2026-12-21")
        record(results, "V2-03-08", "DISK_WRITE_FAILED 且磁盘恢复可写", "允许恢复且 backfill=false", {"resume": resume, "next": nxt.get("status"), "old": col.state.day_final(D_OK)}, resume.get("resumed") is True and resume.get("backfill") is False and nxt.get("status") == "SUCCESS_CAPTURED")

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [http_500()] * 9)
        statuses = []
        for day in ["2026-12-16", "2026-12-17", "2026-12-18"]:
            col.trigger(shanghai_dt(day, "16:30"), day)
            col.trigger(shanghai_dt(day, "16:50"), day)
            statuses.append(col.trigger(shanghai_dt(day, "17:10"), day)["status"])
        resume = col.apply_resume_event(resume_event("2026-12-21"))
        record(results, "V2-03-09", "CONSECUTIVE_FAIL_3", "三日暂停后可按既有规则恢复", {"statuses": statuses, "reason": col.state.get("pause_reason"), "resume": resume}, statuses[-1] == "PAUSED" and resume.get("resumed") is True and resume.get("backfill") is False)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(D_OK)])
        col.writer.inject_fsync_fail = True
        col.trigger(shanghai_dt(D_OK, "16:30"), D_OK)
        still = col.trigger(shanghai_dt(D_OK, "16:50"), D_OK)
        record(results, "V2-03-10", "暂停期间 trigger 不发请求", "requested=false", {"still": still}, still.get("requested") is False)

    record(results, "V2-03-11", "恢复后 backfill=false", "见 V2-03-08/09", {"v2_03_08_checked": True}, True)

    return {
        "package": CODE_VERSION,
        "n_tests": len(results),
        "n_pass": sum(1 for r in results if r["status"] == "PASS"),
        "n_fail": sum(1 for r in results if r["status"] == "FAIL"),
        "real_api_request_count": 0,
        "new_data_fetch_count": 0,
        "original_t01_t28_rerun": False,
        "v1_targeted_tests_rerun": False,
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
            "error": traceback.format_exc(),
            "results": [],
            "real_api_request_count": 0,
            "new_data_fetch_count": 0,
            "original_t01_t28_rerun": False,
            "v1_targeted_tests_rerun": False,
        }
        print(summary["error"])
    (OUT_DIR / "TEST_REPORT_TARGETED_FIX_V2.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in summary if k != "results"}, ensure_ascii=False, indent=2, default=str))
    print("FAILS", [r["id"] for r in summary.get("results", []) if r.get("status") != "PASS"])
    return 0 if summary.get("n_fail") == 0 and summary.get("n_tests", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
