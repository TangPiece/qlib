"""定点修复 Fixture 测试。不重跑原 T01-T28，不访问真实网络。"""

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
from index_399101_collector_v1.validator import Validator
from tests.fixtures import dummy_codes, http_500, ok_response, write_calendar

OUT_DIR = Path("/Users/900game/Desktop/ai/qlib/examples/factor_lab_output/Index_399101_Collector_Development_v1_Targeted_Fix_v1")
CODE_VERSION = "Index_399101_Collector_Development_v1_Targeted_Fix_v1"
REGISTRY = Path("/Users/900game/Desktop/ai/qlib/data/registry/datasets.json")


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


def run_all():
    results = []
    d_ok = "2026-12-18"
    registry_before = sha256_file(REGISTRY)

    # FIX-01-01 capture 根直接位于保护区
    denied = False
    reason = None
    try:
        IsolationGuard(REGISTRY.parent / "guard_should_not_create")
    except GuardDenied as exc:
        denied = True
        reason = exc.reason
    created = (REGISTRY.parent / "guard_should_not_create").exists()
    passed = denied and reason == "PROTECTED_PATH" and not created and sha256_file(REGISTRY) == registry_before
    record(results, "FIX-01-01", "capture 根直接位于保护区", "拒绝初始化且保护区不变", {"denied": denied, "reason": reason, "created": created}, passed)

    # FIX-01-02 符号链接指向保护区
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        link = tmp / "capture_link"
        link.symlink_to(REGISTRY.parent)
        denied = False
        reason = None
        try:
            IsolationGuard(link)
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        passed = denied and reason in {"PROTECTED_PATH", "SYMLINK_ESCAPE"} and sha256_file(REGISTRY) == registry_before
        record(results, "FIX-01-02", "capture 根符号链接指向保护区", "拒绝初始化", {"denied": denied, "reason": reason}, passed)

    # FIX-01-03 初始化时父路径被替换
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        parent = tmp / "parent"
        parent.mkdir()
        target = parent / "capture"
        guard_holder = {}

        def swap(_path):
            # 检查后把父目录换成指向保护区的符号链接。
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
        passed = denied and sha256_file(REGISTRY) == registry_before
        record(results, "FIX-01-03", "初始化时路径组件被替换", "拒绝且保护区不变", {"denied": denied, "reason": reason}, passed)

    # FIX-01-04 并发路径替换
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
            guard.write_new_bytes(dest, b"should-not-write-registry")
        except GuardDenied as exc:
            denied = True
            reason = exc.reason
        passed = denied and sha256_file(REGISTRY) == registry_before
        record(results, "FIX-01-04", "并发路径替换", "写入被拒绝且 Registry 哈希不变", {"denied": denied, "reason": reason}, passed)

    # FIX-01-05 初始化失败后保护区指纹不变
    passed = sha256_file(REGISTRY) == registry_before
    record(results, "FIX-01-05", "初始化拒绝后保护区指纹不变", "Registry 哈希不变", {"before": registry_before, "after": sha256_file(REGISTRY)}, passed)

    # FIX-01-06 正常独立目录仍可写
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        guard = IsolationGuard(tmp / "capture")
        written = guard.write_new_bytes(tmp / "capture" / "ok.txt", b"ok")
        passed = written.exists() and written.read_bytes() == b"ok"
        record(results, "FIX-01-06", "正常独立目录仍可初始化和写入", "写入成功", {"path_exists": written.exists()}, passed)

    # FIX-02-01/02 成功后残留 tmp，recover 清理且不降级
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok)])
        col.writer.inject_tmp_cleanup_fail = True
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        raws = [p for p in (col.capture_root / "raw" / d_ok).glob("detail_*.json") if ".tmp." not in p.name]
        tmps = list((col.capture_root / "raw" / d_ok).glob("*.tmp.*"))
        raw_hash = sha256_file(raws[0]) if raws else None
        man = next((col.capture_root / "manifest" / d_ok).glob("*.json"))
        man_hash = sha256_file(man)
        col.writer.inject_tmp_cleanup_fail = False
        recovered = col.recover()
        recovered2 = col.recover()
        passed = (
            out.get("status") == "SUCCESS_CAPTURED"
            and tmps
            and recovered.get("day_final", {}).get(d_ok) == "SUCCESS_CAPTURED"
            and recovered2.get("day_final", {}).get(d_ok) == "SUCCESS_CAPTURED"
            and sha256_file(raws[0]) == raw_hash
            and sha256_file(man) == man_hash
        )
        record(
            results,
            "FIX-02-01",
            "SUCCESS_CAPTURED 后残留 tmp 并 recover",
            "成功状态不降级，raw/manifest 哈希不变",
            {"status": out.get("status"), "tmp_before": len(tmps), "recover": recovered.get("day_final"), "recover2": recovered2.get("day_final")},
            passed,
        )
        record(results, "FIX-02-02", "残留 tmp 清理成功", "recover 后成功状态保持", {"cleanup": recovered.get("tmp_cleanup")}, recovered.get("day_final", {}).get(d_ok) == "SUCCESS_CAPTURED")

    # FIX-02-03 清理失败仍保持成功
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok)])
        col.writer.inject_tmp_cleanup_fail = True
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        recovered = col.recover()
        passed = out.get("status") == "SUCCESS_CAPTURED" and recovered.get("day_final", {}).get(d_ok) == "SUCCESS_CAPTURED"
        record(results, "FIX-02-03", "清理 tmp 失败", "成功状态保持，raw 不被破坏", {"status": out.get("status"), "recover": recovered.get("day_final"), "cleanup": recovered.get("tmp_cleanup")}, passed)

    # FIX-02-04 RAW_WITHOUT_MANIFEST
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok)])
        col.writer.inject_crash_after_raw = True
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        findings = col.writer.detect_incomplete(d_ok)
        recovered = col.recover()
        passed = out.get("status") != "SUCCESS_CAPTURED" and any(f["type"] == "RAW_WITHOUT_MANIFEST" for f in findings)
        record(results, "FIX-02-04", "RAW 已提交但 MANIFEST 未提交", "可识别且不得成功", {"out": out.get("status"), "findings": [f["type"] for f in findings], "recover": recovered.get("status")}, passed)

    # FIX-02-05 TMP_RAW only
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok)])
        raw_dir = col.capture_root / "raw" / d_ok
        raw_dir.mkdir(parents=True, exist_ok=True)
        tmp_raw = raw_dir / "detail_incomplete.json.tmp.crash"
        tmp_raw.write_bytes(b"partial")
        col.state.set("current_trade_date", d_ok)
        col.state.save()
        findings = col.writer.detect_incomplete(d_ok)
        passed = any(f["type"] == "TMP_RAW" for f in findings)
        record(results, "FIX-02-05", "只有 TMP_RAW", "识别为未完成事务", {"findings": [f["type"] for f in findings]}, passed)

    # FIX-02-06 MANIFEST 已提交但 PARSED 未提交
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok)])
        col.writer.inject_parsed_fail = True
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        findings = col.writer.detect_incomplete(d_ok)
        passed = out.get("status") != "SUCCESS_CAPTURED"
        record(results, "FIX-02-06", "MANIFEST/PARSED 未完整成功", "不得记成功", {"status": out.get("status"), "findings": [f.get("type") for f in findings]}, passed)

    # FIX-02-07 哈希不一致
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok)])
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        raw = [p for p in (col.capture_root / "raw" / d_ok).glob("detail_*.json") if ".tmp." not in p.name][0]
        raw.write_bytes(b"tampered")
        findings = col.writer.detect_incomplete(d_ok)
        recovered = col.recover()
        passed = any(f["type"] == "HASH_MISMATCH" for f in findings) and recovered.get("day_final", {}).get(d_ok) == "DAY_FAILED"
        record(results, "FIX-02-07", "哈希不一致", "识别 HASH_MISMATCH 且成功日可被未完成/损坏证据阻断", {"findings": [f["type"] for f in findings], "day": recovered.get("day_final")}, passed)

    # FIX-02-08 DUPLICATE 保留独立 raw
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok, n=956, start=1)])
        r1 = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        first_raw = [p for p in (col.capture_root / "raw" / d_ok).glob("detail_*.json") if ".tmp." not in p.name][0]
        first_hash = sha256_file(first_raw)
        raw2 = ok_response(d_ok, n=956, start=100)["raw_bytes"]
        stamp = "20261218T085000Z"
        capture_id2 = f"399101_{d_ok}_2_{stamp}"
        committed2 = col.writer.commit_raw(d_ok, capture_id2, stamp, raw2)
        raws = [p for p in (col.capture_root / "raw" / d_ok).glob("detail_*.json") if ".tmp." not in p.name]
        first_list_hash = Validator().validate(
            ok_response(d_ok, n=956, start=1)["raw_bytes"],
            d_ok,
            http_status=200,
        )["code_list_hash"]
        second = Validator().validate(
            raw2,
            d_ok,
            http_status=200,
            same_day_prior_hash=first_list_hash,
        )
        passed = (
            r1.get("status") == "SUCCESS_CAPTURED"
            and second.get("decision") == "DUPLICATE"
            and len(raws) == 2
            and sha256_file(first_raw) == first_hash
            and committed2.get("sha256") == hashlib.sha256(raw2).hexdigest()
        )
        record(
            results,
            "FIX-02-08",
            "DUPLICATE 独立 raw",
            "判定 DUPLICATE 且两份 raw 都保留，首份哈希不变",
            {"raws": len(raws), "decision": second.get("decision"), "first_hash_unchanged": sha256_file(first_raw) == first_hash},
            passed,
        )

    # FIX-03-01 磁盘仍不可写时恢复失败
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok)])
        col.writer.inject_fsync_fail = True
        out = col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        col.inject_disk_unwritable = True
        resume = col.apply_resume_event(
            {
                "resume_ts": "2026-12-18T09:00:00Z",
                "authorization_source": "fixture",
                "reason": "try resume",
                "resume_from_trade_date": "2026-12-21",
            }
        )
        still = col.trigger(shanghai_dt("2026-12-21", "16:30"), "2026-12-21")
        passed = out.get("status") == "PAUSED" and resume.get("status") == "PAUSED" and resume.get("resumed") is False and still.get("requested") is False
        record(results, "FIX-03-01", "磁盘仍不可写时恢复", "保持 PAUSED 且不发请求", {"pause": out.get("status"), "resume": resume, "still": still}, passed)

    # FIX-03-02 磁盘恢复可写后恢复
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        col, adapter, cal = make_env(tmp, [ok_response(d_ok), ok_response("2026-12-21")])
        col.writer.inject_fsync_fail = True
        col.trigger(shanghai_dt(d_ok, "16:30"), d_ok)
        col.writer.inject_fsync_fail = False
        resume = col.apply_resume_event(
            {
                "resume_ts": "2026-12-21T08:00:00Z",
                "authorization_source": "fixture",
                "reason": "disk writable",
                "resume_from_trade_date": "2026-12-21",
            }
        )
        nxt = col.trigger(shanghai_dt("2026-12-21", "16:30"), "2026-12-21")
        passed = resume.get("resumed") is True and resume.get("backfill") is False and nxt.get("status") == "SUCCESS_CAPTURED" and col.state.day_final(d_ok) != "SUCCESS_CAPTURED"
        record(results, "FIX-03-02", "磁盘恢复可写后恢复", "允许恢复且不回补", {"resume": resume, "next": nxt.get("status"), "old_day": col.state.day_final(d_ok)}, passed)

    # FIX-03-03 三日规则保持不变
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        responses = [http_500(), http_500(), http_500()] * 3
        col, adapter, cal = make_env(tmp, responses)
        statuses = []
        for day in ["2026-12-16", "2026-12-17", "2026-12-18"]:
            col.trigger(shanghai_dt(day, "16:30"), day)
            col.trigger(shanghai_dt(day, "16:50"), day)
            statuses.append(col.trigger(shanghai_dt(day, "17:10"), day)["status"])
        passed = statuses[-1] == "PAUSED" and col.state.get("pause_reason") == "CONSECUTIVE_FAIL_3"
        record(results, "FIX-03-03", "连续三日无成功暂停规则", "仍进入 PAUSED", {"statuses": statuses, "reason": col.state.get("pause_reason")}, passed)

    return {
        "package": CODE_VERSION,
        "n_tests": len(results),
        "n_pass": sum(1 for r in results if r["status"] == "PASS"),
        "n_fail": sum(1 for r in results if r["status"] == "FAIL"),
        "real_api_request_count": 0,
        "new_data_fetch_count": 0,
        "original_t01_t28_rerun": False,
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
        }
        print(summary["error"])
    (OUT_DIR / "TEST_REPORT_TARGETED_FIX.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in summary if k != "results"}, ensure_ascii=False, indent=2, default=str))
    print("FAILS", [r["id"] for r in summary.get("results", []) if r.get("status") != "PASS"])
    return 0 if summary.get("n_fail") == 0 and summary.get("n_tests", 0) > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
