"""399101 采集器编排：默认拒绝真实网络与真实启动，仅本地固定样例测试可跑状态机。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from .alerter import Alerter
from .audit_exporter import AuditExporter
from .calendar_reader import CalendarReader
from .clock_checker import ClockChecker
from .constants import (
    INDEX_CODE,
    MAX_ATTEMPTS_PER_DAY,
    PRIMARY_PARAMS,
    PRIMARY_URL,
    QLIB_CALENDAR,
    SCHEDULE_SLOTS,
)
from .evidence_writer import EvidenceError, EvidenceWriter
from .fetcher import Fetcher, FixtureAdapter
from .isolation_guard import GuardDenied, IsolationGuard
from .parser import Parser
from .scheduler import Scheduler
from .state_store import KNOWN_PAUSE_REASONS, StateStore
from .timeutil import parse_utc_iso, shanghai_hhmm, to_utc_iso, utc_filename_stamp, utc_now
from .transaction_store import TransactionStore, TxCorrupt
from .validator import Validator


NO_SUCCESS_DAY = {"DAY_FAILED", "DAY_ANOMALY", "DUPLICATE"}
RETRYABLE_DECISIONS = {"RETRYABLE_FAIL", "DELAYED", "REJECTED_DATE_MISMATCH"}
# 损坏状态必须从所有入口阻断，即使 paused=false。
CORRUPT_BLOCK_STATUS = {"STATE_CORRUPT", "TX_CORRUPT"}


class Collector:
    """独立采集器。runtime 启动默认未授权；测试必须显式打开 local_fixture_test。"""

    def __init__(
        self,
        capture_root: Path,
        calendar_path: Optional[Path] = None,
        fetcher: Optional[Fetcher] = None,
        clock_checker: Optional[ClockChecker] = None,
        clock: Optional[Callable[[], datetime]] = None,
        local_fixture_test: bool = False,
        extra_protected=None,
    ):
        self.capture_root = Path(capture_root)
        self.guard = IsolationGuard(self.capture_root, extra_protected=extra_protected)
        self.calendar = CalendarReader(Path(calendar_path) if calendar_path else QLIB_CALENDAR)
        self.fetcher = fetcher or Fetcher()
        self.clock_checker = clock_checker or ClockChecker()
        self.clock = clock or utc_now
        self.local_fixture_test = bool(local_fixture_test)
        self.writer = EvidenceWriter(self.guard, self.capture_root)
        self.validator = Validator()
        self.parser = Parser()
        self.state = StateStore(self.guard, self.capture_root)
        self.tx = TransactionStore(self.guard, self.capture_root)
        self.alerter = Alerter(self.guard, self.capture_root)
        self.audit = AuditExporter(self.guard, self.capture_root)
        self.scheduler = Scheduler(self)
        self.state.load()
        self._persist_legacy_state_if_needed()
        if self.state.load_error or self.state.get("status") in {"STATE_CORRUPT", "TX_CORRUPT"}:
            # 状态或事务损坏时保持阻断，不得自动恢复或改写损坏文件。
            return
        if not self.local_fixture_test:
            self.state.set("status", "NOT_AUTHORIZED")
            self.state.save()
        elif self.state.get("status") in {None, "NOT_AUTHORIZED"}:
            # 本地固定样例模式只开放状态机测试，不开放真实启动。
            self.state.set("status", "WAIT_SESSION")
            self.state.save()

    def _persist_legacy_state_if_needed(self) -> None:
        """旧状态缺少 pause_reason 时保留原始证据，不推断暂停原因。"""
        if not self.state.migrated_from_legacy or not self.state.raw_loaded:
            return
        audit = self.capture_root / "audit" / "state_legacy_original.json"
        if not self.guard.exists_nofollow(audit):
            payload = json.dumps(self.state.raw_loaded, ensure_ascii=False, indent=2).encode("utf-8")
            self.guard.write_new_bytes(audit, payload)
        marker = self.capture_root / "audit" / "state_legacy_migration.json"
        if not self.guard.exists_nofollow(marker):
            rec = {
                "migrated": True,
                "pause_reason_present": False,
                "pause_reason_inferred": False,
                "fail_closed": True,
            }
            self.guard.write_new_bytes(marker, json.dumps(rec, ensure_ascii=False, indent=2).encode("utf-8"))

    def _log(self, name: str, record: dict) -> None:
        path = self.capture_root / "logs" / name
        self.guard.append_bytes(path, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))

    def _append_jsonl(self, filename: str, record: dict) -> None:
        path = self.capture_root / filename
        self.guard.append_bytes(path, (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))

    def start_runtime(self) -> dict:
        """真实采集启动入口。本授权范围内永远拒绝。"""
        return {
            "status": "NOT_AUTHORIZED",
            "collector_runtime": "NOT_AUTHORIZED",
            "reason": "real capture start is not authorized",
        }

    def _corrupt_block_status(self) -> Optional[str]:
        """load_error 或 STATE_CORRUPT/TX_CORRUPT 一律视为阻断，不看 paused。"""
        if self.state.load_error:
            return "STATE_CORRUPT"
        status = self.state.get("status")
        if status in CORRUPT_BLOCK_STATUS:
            return status
        return None

    def recover(self) -> dict:
        """进程重启恢复：按 capture_id 终结未完成事务，不得把成功快照降级。"""
        self.state.load()
        blocked = self._corrupt_block_status()
        if blocked:
            return {
                "status": blocked,
                "paused": True,
                "resumed": False,
                "requested": False,
                "load_error": self.state.load_error,
            }
        trade_date = self.state.get("current_trade_date")
        try:
            # 即使 current_trade_date 为空，也必须扫描全部事务目录。
            self.tx.scan_all_trade_dates()
            leftover = self.tx.unresolved_anywhere()
            recon = self._reconcile_transactions(trade_date) if trade_date else {}
        except TxCorrupt as exc:
            # 事务日志损坏必须阻断，不得当成无未完成事务。
            return {
                "status": "TX_CORRUPT",
                "paused": True,
                "resumed": False,
                "load_error": str(exc),
            }
        unresolved = leftover or recon.get("unresolved", [])
        status = self.state.get("status")
        success_held = bool(
            trade_date
            and (
                self.state.success_snapshot(trade_date)
                or self.state.day_final(trade_date) == "SUCCESS_CAPTURED"
            )
        )
        if leftover and not success_held:
            # 遗留未完成事务不得被当成成功，也不得因日期为空被忽略。
            status = "INCOMPLETE"
        return {
            "attempt_no": self.state.get("attempt_no"),
            "status": status,
            "day_final": self.state.get("day_final"),
            "incomplete": recon.get("findings", []),
            "blocking": recon.get("blocking", []),
            "residual_tmp": recon.get("residual", []),
            "tmp_cleanup": recon.get("cleanup", []),
            "unresolved": unresolved,
            "success_snapshot": recon.get("success_snapshot"),
            "paused": self.state.get("paused"),
        }

    def _reconcile_transactions(self, trade_date: str) -> dict:
        """扫描证据与事务日志，终结 REQUESTING，隔离不完整事务。"""
        self.tx.scan_trade_date(trade_date)
        findings = self.writer.detect_incomplete(trade_date)
        residual = [item for item in findings if item.get("type") == "RESIDUAL_TMP_AFTER_COMMIT"]
        blocking = [item for item in findings if item.get("type") != "RESIDUAL_TMP_AFTER_COMMIT"]
        cleanup_results = []
        for item in residual:
            capture_id = item.get("capture_id") or ""
            if capture_id:
                self.tx.record(trade_date, capture_id, "CLEANUP_PENDING")
            cleanup_results.append(self.writer.cleanup_tmp(Path(item["path"])))
            if cleanup_results[-1].get("residual"):
                self.alerter.alert(
                    alert_type="INCOMPLETE_FILE",
                    target_trade_date=trade_date,
                    message="RESIDUAL_TMP_AFTER_COMMIT",
                    evidence_ref=item.get("path", ""),
                    severity="WARN",
                )
            elif capture_id:
                self.tx.record(trade_date, capture_id, "CLEANUP_COMPLETED")
        unresolved = []
        success_ids = set(self.tx.success_ids(trade_date))
        if self.state.success_snapshot(trade_date):
            success_ids.add(self.state.success_snapshot(trade_date))
        for item in blocking:
            capture_id = item.get("capture_id")
            kind = item.get("type")
            if not capture_id:
                continue
            if capture_id in success_ids and kind != "HASH_MISMATCH":
                # 其他不完整事务不得追溯破坏已成功 capture。
                unresolved.append(capture_id)
                continue
            if kind == "HASH_MISMATCH":
                success_ids.discard(capture_id)
                if self.state.success_snapshot(trade_date) == capture_id:
                    mapping = dict(self.state.get("day_success_snapshot") or {})
                    mapping.pop(trade_date, None)
                    self.state.set("day_success_snapshot", mapping)
                self.tx.record(trade_date, capture_id, "HASH_MISMATCH")
            else:
                latest = self.tx.latest(trade_date, capture_id)
                if not latest or latest.get("status") not in {"INCOMPLETE", "HASH_MISMATCH", "SUCCESS_CAPTURED", "DAY_FAILED"}:
                    self.tx.record(trade_date, capture_id, "INCOMPLETE", {"finding": kind})
            unresolved.append(capture_id)
            self.alerter.alert(
                alert_type="INCOMPLETE_FILE",
                target_trade_date=trade_date,
                message=kind or "INCOMPLETE",
                evidence_ref=item.get("path", ""),
            )
        # 事务日志中尚未终态的 capture 也视为未解决。
        for capture_id in self.tx.unresolved_ids(trade_date):
            if capture_id not in unresolved and capture_id not in success_ids:
                self.tx.record(trade_date, capture_id, "INCOMPLETE")
                unresolved.append(capture_id)
        unresolved = sorted(set(unresolved) - success_ids)
        self.state.set_unresolved(trade_date, unresolved)
        success_snapshot = self.state.success_snapshot(trade_date)
        if success_ids and not success_snapshot:
            success_snapshot = sorted(success_ids)[0]
            self.state.set_success_snapshot(trade_date, success_snapshot)
        if success_snapshot:
            # 已有成功快照时，日状态保持成功，不因其他不完整事务降级。
            self.state.set_day_final(trade_date, "SUCCESS_CAPTURED")
            self.state.set("status", "SUCCESS_CAPTURED")
        elif self.state.get("status") == "REQUESTING" or unresolved:
            self.state.set("status", "INCOMPLETE")
        self.state.save()
        return {
            "findings": findings,
            "blocking": blocking,
            "residual": residual,
            "cleanup": cleanup_results,
            "unresolved": unresolved,
            "success_snapshot": success_snapshot,
        }

    def apply_resume_event(self, event: dict) -> dict:
        """暂停恢复必须另写独立审计事件，且不得回补失败日。"""
        required = ["resume_ts", "authorization_source", "reason", "resume_from_trade_date"]
        missing = [k for k in required if not event.get(k)]
        if missing:
            raise ValueError(f"resume event missing: {missing}")
        self.state.load()
        blocked = self._corrupt_block_status()
        if blocked:
            return {"status": blocked, "resumed": False, "backfill": False, "pause_reason": blocked}
        try:
            # 恢复入口也必须扫描事务日志；损坏日志不得被 resume 绕过。
            self.tx.scan_all_trade_dates()
        except TxCorrupt as exc:
            return {"status": "TX_CORRUPT", "resumed": False, "backfill": False, "pause_reason": "TX_CORRUPT", "reason": str(exc)}
        pause_reason = self.state.get("pause_reason")
        if self.state.get("paused"):
            recognized = (
                self.state.pause_reason_present
                and pause_reason in KNOWN_PAUSE_REASONS
            )
            if not recognized:
                # 缺失、null、空字符串或未知原因一律 fail-closed，不得解除暂停。
                self.alerter.alert(
                    alert_type="PRIMARY_FAIL",
                    target_trade_date=event.get("resume_from_trade_date") or "",
                    message="PAUSE_REASON_UNRECOGNIZED",
                )
                return {
                    "status": "PAUSED",
                    "resumed": False,
                    "backfill": False,
                    "pause_reason": pause_reason,
                    "fail_closed": True,
                }
            if pause_reason == "DISK_WRITE_FAILED":
                # 磁盘故障暂停必须先确认 capture 根可写，失败则保持 PAUSED。
                writable = False if getattr(self, "inject_disk_unwritable", False) else self.guard.probe_writable()
                if not writable:
                    self.alerter.alert(
                        alert_type="PRIMARY_FAIL",
                        target_trade_date=event.get("resume_from_trade_date") or "",
                        message="DISK_STILL_UNWRITABLE",
                    )
                    return {"status": "PAUSED", "resumed": False, "backfill": False, "pause_reason": pause_reason}
        self.guard.write_new_bytes(
            self.capture_root / "resume" / f"resume_{event['resume_ts'].replace(':', '')}.json",
            json.dumps(event, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        events = list(self.state.get("resume_events") or [])
        events.append(event)
        self.state.set("resume_events", events)
        self.state.set("paused", False)
        self.state.set("pause_reason", None)
        self.state.set("status", "WAIT_SESSION")
        self.state.set("consecutive_no_success", 0)
        self.state.save()
        return {"status": self.state.get("status"), "resumed": True, "backfill": False}

    def trigger(self, now: datetime, trade_date: str) -> dict:
        """测试用单次触发。默认非 fixture 模式直接拒绝。"""
        if not self.local_fixture_test:
            return self.start_runtime()
        if now.tzinfo is None:
            raise ValueError("now must be timezone-aware")

        self.state.load()
        blocked = self._corrupt_block_status()
        if blocked:
            return {"status": blocked, "requested": False, "reason": self.state.load_error or blocked}
        try:
            # 日期为空时也扫描全部事务目录，避免遗留未完成事务被绕过。
            self.tx.scan_all_trade_dates()
            leftover_before_roll = self.tx.unresolved_anywhere()
        except TxCorrupt as exc:
            return {"status": "TX_CORRUPT", "requested": False, "reason": str(exc)}
        clock_info = self.clock_checker.check()
        if clock_info["clock_sync_status"] != "SYNCED":
            self.alerter.alert(
                alert_type="CLOCK_ANOMALY",
                target_trade_date=trade_date,
                severity="WARN",
                message=clock_info["clock_sync_status"],
            )

        self._roll_trade_date(trade_date)
        if self.state.get("current_trade_date"):
            try:
                self._reconcile_transactions(self.state.get("current_trade_date"))
            except TxCorrupt as exc:
                return {"status": "TX_CORRUPT", "requested": False, "reason": str(exc)}
        cal = self.calendar.inspect(trade_date)

        if self.state.get("paused"):
            # 暂停日必须留记录，且不得发请求。
            if cal["is_trade_day"] and not self.state.day_final(trade_date):
                self.state.set_day_final(trade_date, "PAUSED")
                self._append_jsonl(
                    "gaps.jsonl",
                    {"trade_date": trade_date, "failure_reason": "PAUSED", "status": "PAUSED", "forward_fill": False},
                )
                self.state.save()
            self._log("scheduler_log.jsonl", {"event": "PAUSED_SKIP", "trade_date": trade_date, "ts": to_utc_iso(now)})
            return {"status": "PAUSED", "requested": False, "clock": clock_info}

        if not cal["coverage_ok"]:
            self.state.set("status", "BLOCKED_CALENDAR_COVERAGE")
            self.state.save()
            self.alerter.alert(alert_type="CALENDAR_MISSING", target_trade_date=trade_date, message="calendar coverage insufficient")
            return {"status": "BLOCKED_CALENDAR_COVERAGE", "requested": False, "calendar": cal, "clock": clock_info}

        if not cal["is_trade_day"]:
            self.state.set("status", "WAIT_SESSION")
            self.state.save()
            self._log("scheduler_log.jsonl", {"event": "NON_TRADE_DAY", "trade_date": trade_date, "ts": to_utc_iso(now)})
            return {"status": "WAIT_SESSION", "requested": False, "reason": "NON_TRADE_DAY", "clock": clock_info}

        self._record_missed_slots(now, trade_date)
        slot = self.scheduler.slot_of(now)
        hhmm = shanghai_hhmm(now)

        if self.state.day_final(trade_date) == "SUCCESS_CAPTURED" or self.state.success_snapshot(trade_date):
            self._log("scheduler_log.jsonl", {"event": "SUCCESS_HOLD", "trade_date": trade_date, "slot": slot, "ts": to_utc_iso(now)})
            return {"status": "SUCCESS_CAPTURED", "requested": False, "clock": clock_info}

        leftover_after = []
        try:
            leftover_after = self.tx.unresolved_anywhere()
        except TxCorrupt as exc:
            return {"status": "TX_CORRUPT", "requested": False, "reason": str(exc)}
        if self.state.unresolved(trade_date) or leftover_before_roll or leftover_after:
            self.state.set("status", "INCOMPLETE")
            self.state.save()
            self._log("scheduler_log.jsonl", {"event": "UNRESOLVED_TX", "trade_date": trade_date, "slot": slot, "ts": to_utc_iso(now)})
            return {"status": "INCOMPLETE", "requested": False, "reason": "UNRESOLVED_TX", "clock": clock_info}

        if slot is None:
            # 17:10 之后且当日未成功：记失败，不夜间补跑。
            if hhmm > "17:10" and not self.state.day_final(trade_date):
                return self._finalize_day(trade_date, "DAY_FAILED", "MISSED_ALL_SLOTS_OR_AFTER_LAST_SLOT", clock_info)
            return {"status": "WAIT_SESSION", "requested": False, "reason": "OFF_SLOT", "clock": clock_info}

        decision = self.scheduler.should_request(trade_date, slot)
        if not decision["allow"]:
            reason = decision["reason"]
            self._log(
                "scheduler_log.jsonl",
                {"event": reason, "trade_date": trade_date, "slot": slot, "ts": to_utc_iso(now)},
            )
            status = self.state.day_final(trade_date) or self.state.get("status")
            return {"status": status, "requested": False, "reason": reason, "clock": clock_info}

        return self._run_attempt(trade_date, slot, now, clock_info)

    def export_audit(self, trade_dates) -> dict:
        matches = {}
        for attempt in self.state.get("attempts") or []:
            if attempt.get("day_status") == "SUCCESS_CAPTURED":
                matches[attempt["target_trade_date"]] = attempt.get("dateStr") == attempt["target_trade_date"]
        return self.audit.export(
            trade_dates=trade_dates,
            day_final=self.state.get("day_final") or {},
            attempts=self.state.get("attempts") or [],
            success_date_matches=matches,
        )

    def _roll_trade_date(self, trade_date: str) -> None:
        current = self.state.get("current_trade_date")
        if current and current != trade_date:
            prev = self.calendar.previous_trade_day(trade_date)
            if prev and not self.state.day_final(prev):
                # 上一日无最终记录必须补失败，不得补成功。
                self.state.set_day_final(prev, "DAY_FAILED")
                self._append_jsonl("gaps.jsonl", {"trade_date": prev, "failure_reason": "MISSING_FINAL_RECORD", "forward_fill": False})
                self._bump_no_success()
            if self.calendar.inspect(trade_date)["is_trade_day"]:
                self.state.reset_for_new_trade_date(trade_date)
                if not self.state.get("paused"):
                    self.state.set("status", "WAIT_SESSION")
                self.state.save()
        elif not current:
            self.state.reset_for_new_trade_date(trade_date)
            self.state.save()

    def _record_missed_slots(self, now: datetime, trade_date: str) -> None:
        if self.state.day_final(trade_date) == "SUCCESS_CAPTURED":
            return
        for slot in self.scheduler.missed_slots_before(now):
            if self.state.fired(trade_date, slot):
                continue
            # 漏跑只补失败记录，不得补造成功请求。
            self.state.mark_fired(trade_date, slot, {"result": "MISSED", "request": False})
            self._log(
                "scheduler_log.jsonl",
                {"event": "MISSED_SLOT", "trade_date": trade_date, "slot": slot, "ts": to_utc_iso(now)},
            )
            self._append_jsonl(
                "gaps.jsonl",
                {"trade_date": trade_date, "slot": slot, "failure_reason": "MISSED_SLOT", "forward_fill": False},
            )
        self.state.save()

    def _run_attempt(self, trade_date: str, slot: str, now: datetime, clock_info: dict) -> dict:
        attempt_no = int(self.state.get("attempt_no") or 0) + 1
        self.state.set("attempt_no", attempt_no)
        self.state.set("status", "REQUESTING")
        self.state.save()

        fetch = self.fetcher.fetch()
        started_dt = parse_utc_iso(fetch.request_started_at)
        stamp = utc_filename_stamp(started_dt)
        capture_id = f"{INDEX_CODE}_{trade_date}_{attempt_no}_{stamp}"
        self.tx.record(trade_date, capture_id, "REQUEST_STARTED")

        if fetch.retrieved_at and fetch.retrieved_at < fetch.request_started_at:
            fetch.error = "RETRIEVED_AT_BEFORE_REQUEST_START"

        raw_bytes = fetch.raw_bytes or b""
        raw_info = None
        day_status = None
        decision = "RETRYABLE_FAIL"
        failure_reason = fetch.error
        validation = {
            "parse_ok": False,
            "dateStr": None,
            "n_codes": None,
            "code_list_hash": None,
            "codes": [],
            "decision": "RETRYABLE_FAIL",
            "reason": fetch.error or "FETCH_FAIL",
        }

        try:
            if self.writer.inject_crash_after_raw:
                raw_info = self.writer.commit_raw(trade_date, capture_id, stamp, raw_bytes)
                self.tx.record(trade_date, capture_id, "RAW_COMMITTED")
                # 模拟 raw 已提交但进程崩溃，manifest 未写。
                self.state.mark_fired(trade_date, slot, {"result": "CRASH_AFTER_RAW", "capture_id": capture_id, "request": True})
                self.state.set("status", "REQUESTING")
                self.state.save()
                return {
                    "status": "INCOMPLETE",
                    "requested": True,
                    "capture_id": capture_id,
                    "raw": raw_info,
                    "clock": clock_info,
                }

            raw_info = self.writer.commit_raw(trade_date, capture_id, stamp, raw_bytes)
            self.tx.record(trade_date, capture_id, "RAW_COMMITTED")
        except (EvidenceError, GuardDenied) as exc:
            failure_reason = str(exc)
            alert_type = "PATH_DENIED" if isinstance(exc, GuardDenied) else "SHA256_FAIL"
            if str(exc) == "DISK_WRITE_FAILED" or "DISK" in str(exc):
                alert_type = "SHA256_FAIL"
                self.state.set("paused", True)
                self.state.set("pause_reason", "DISK_WRITE_FAILED")
                self.state.set("status", "PAUSED")
            self.alerter.alert(alert_type=alert_type, target_trade_date=trade_date, capture_id=capture_id, message=str(exc))
            self.tx.record(trade_date, capture_id, "DAY_FAILED", {"reason": failure_reason})
            self.state.mark_fired(trade_date, slot, {"result": "WRITE_FAIL", "capture_id": capture_id, "request": True})
            self.state.save()
            if self.state.get("paused"):
                return {"status": "PAUSED", "requested": True, "capture_id": capture_id, "reason": failure_reason, "clock": clock_info}
            return self._after_retryable_or_fail(trade_date, slot, attempt_no, "DAY_FAILED", failure_reason, clock_info, capture_id, requested=True)

        if fetch.error == "RETRIEVED_AT_BEFORE_REQUEST_START":
            decision = "RETRYABLE_FAIL"
            failure_reason = fetch.error
            validation["decision"] = decision
            validation["reason"] = failure_reason
        elif fetch.error:
            decision = "RETRYABLE_FAIL"
            failure_reason = fetch.error
        else:
            prev_day = self.calendar.previous_trade_day(trade_date)
            prior_hashes = list((self.state.get("same_day_hashes") or {}).get(trade_date) or [])
            same_day_prior_hash = prior_hashes[0] if prior_hashes else None
            validation = self.validator.validate(
                raw_bytes,
                trade_date,
                previous_success_n=self.state.get("last_success_n_codes"),
                previous_trade_day=prev_day,
                http_status=fetch.http_status,
                same_day_prior_hash=same_day_prior_hash,
            )
            decision = validation["decision"]
            failure_reason = validation.get("reason")

        retrieved_at = fetch.retrieved_at
        available_time = retrieved_at
        b_blocked = ClockChecker.b_stage_blocked(clock_info.get("clock_sync_status"))
        success_candidate = decision == "SUCCESS" and retrieved_at is not None

        parsed_ok = False
        if success_candidate:
            try:
                table = self.parser.to_parquet_bytes(
                    asof_date=trade_date,
                    codes=validation["codes"],
                    retrieved_at=retrieved_at,
                    available_time=available_time,
                    source=PRIMARY_URL,
                    raw_payload_hash=raw_info["sha256"],
                    capture_id=capture_id,
                )
                self.writer.commit_parsed_parquet(trade_date, capture_id, table)
                self.tx.record(trade_date, capture_id, "PARSED_COMMITTED")
                parsed_ok = True
            except Exception as exc:
                success_candidate = False
                decision = "RETRYABLE_FAIL"
                failure_reason = f"PARSED_WRITE_FAILED:{exc}"
                self.tx.record(trade_date, capture_id, "INCOMPLETE", {"reason": failure_reason})
                self.state.set_unresolved(trade_date, sorted(set(self.state.unresolved(trade_date) + [capture_id])))
                self.state.set("status", "INCOMPLETE")
                self.state.mark_fired(trade_date, slot, {"result": "INCOMPLETE", "capture_id": capture_id, "request": True})
                self.state.save()
                return {
                    "status": "INCOMPLETE",
                    "requested": True,
                    "capture_id": capture_id,
                    "reason": failure_reason,
                    "clock": clock_info,
                }
                self.alerter.alert(
                    alert_type="PRIMARY_FAIL",
                    target_trade_date=trade_date,
                    capture_id=capture_id,
                    message=failure_reason,
                )

        manifest_status = "SUCCESS_CAPTURED" if success_candidate and parsed_ok else (
            "DAY_ANOMALY" if decision == "ANOMALY" else (
                "DUPLICATE" if decision == "DUPLICATE" else (
                    "RETRY_WAIT" if decision in RETRYABLE_DECISIONS and attempt_no < MAX_ATTEMPTS_PER_DAY else "DAY_FAILED"
                )
            )
        )
        if decision == "SCHEMA_FAIL":
            manifest_status = "DAY_FAILED"
        if decision == "ANOMALY":
            manifest_status = "DAY_ANOMALY"
        if decision == "DUPLICATE":
            manifest_status = "DUPLICATE"

        manifest = {
            "capture_id": capture_id,
            "target_trade_date": trade_date,
            "attempt_no": attempt_no,
            "slot": slot,
            "url": fetch.url,
            "params": fetch.params,
            "http_status": fetch.http_status,
            "request_started_at": fetch.request_started_at,
            "request_finished_at": fetch.request_finished_at,
            "retrieved_at": retrieved_at,
            "publish_time": None,
            "available_time": available_time,
            "clock_sync_status": clock_info.get("clock_sync_status"),
            "clock_check_method": clock_info.get("clock_check_method"),
            "clock_check_raw": clock_info.get("clock_check_raw"),
            "raw_payload_hash": raw_info["sha256"] if raw_info else None,
            "raw_path": raw_info["path"] if raw_info else None,
            "dateStr": validation.get("dateStr"),
            "n_codes": validation.get("n_codes"),
            "code_list_hash": validation.get("code_list_hash"),
            "decision": decision if not (success_candidate and parsed_ok) else "SUCCESS",
            "status": manifest_status if not (success_candidate and parsed_ok) else "SUCCESS_CAPTURED",
            "failure_reason": None if (success_candidate and parsed_ok) else failure_reason,
            "b_stage_eligible": bool(success_candidate and parsed_ok and not b_blocked),
            "time_evidence_anomaly": b_blocked,
            "pit_qualified": False,
            "usable_for_same_day_close_decision": False,
        }
        try:
            self.writer.commit_manifest(trade_date, capture_id, manifest)
            self.tx.record(trade_date, capture_id, "MANIFEST_COMMITTED")
        except EvidenceError as exc:
            self.tx.record(trade_date, capture_id, "INCOMPLETE", {"reason": str(exc)})
            self.state.set_unresolved(trade_date, sorted(set(self.state.unresolved(trade_date) + [capture_id])))
            self.state.set("status", "INCOMPLETE")
            self.state.mark_fired(trade_date, slot, {"result": "INCOMPLETE", "capture_id": capture_id, "request": True})
            self.state.save()
            return {
                "status": "INCOMPLETE",
                "requested": True,
                "capture_id": capture_id,
                "reason": str(exc),
                "clock": clock_info,
            }

        hashes = list((self.state.get("same_day_hashes") or {}).get(trade_date) or [])
        if validation.get("code_list_hash"):
            hashes.append(validation["code_list_hash"])
            self.state.state["same_day_hashes"][trade_date] = hashes

        attempt_rec = {
            "capture_id": capture_id,
            "target_trade_date": trade_date,
            "attempt_no": attempt_no,
            "slot": slot,
            "decision": manifest["decision"],
            "status": manifest["status"],
            "dateStr": validation.get("dateStr"),
            "has_raw": True,
            "no_response_evidence": raw_bytes == b"",
            "sha256_ok": True,
            "day_status": None,
        }
        attempts = list(self.state.get("attempts") or [])
        attempts.append(attempt_rec)
        self.state.set("attempts", attempts)
        self.state.mark_fired(trade_date, slot, {"result": manifest["status"], "capture_id": capture_id, "request": True})
        self._log("capture_log.jsonl", manifest)

        if not (success_candidate and parsed_ok):
            # 已提交失败/重试 manifest 的尝试视为该 capture 终态，不得占用未解决事务阻断。
            self.tx.record(trade_date, capture_id, "DAY_FAILED", {"decision": manifest.get("decision")})

        if success_candidate and parsed_ok:
            self.tx.record(trade_date, capture_id, "SUCCESS_CAPTURED")
            self.state.set_success_snapshot(trade_date, capture_id)
            self.state.set_day_final(trade_date, "SUCCESS_CAPTURED")
            self.state.set("status", "SUCCESS_CAPTURED")
            self.state.set("consecutive_no_success", 0)
            self.state.set("last_success_n_codes", validation.get("n_codes"))
            self.state.set("last_success_trade_date", trade_date)
            attempts[-1]["day_status"] = "SUCCESS_CAPTURED"
            self.state.set("attempts", attempts)
            self.state.save()
            return {
                "status": "SUCCESS_CAPTURED",
                "requested": True,
                "capture_id": capture_id,
                "decision": "SUCCESS",
                "clock": clock_info,
                "b_stage_eligible": manifest["b_stage_eligible"],
                "manifest": manifest,
            }

        if decision == "ANOMALY":
            self.alerter.alert(alert_type="SCHEMA_CHANGE", target_trade_date=trade_date, capture_id=capture_id, message="N_CODES_ANOMALY")
            return self._finalize_day(trade_date, "DAY_ANOMALY", failure_reason, clock_info, capture_id)
        if decision == "DUPLICATE":
            self._append_jsonl("duplicates.jsonl", {"trade_date": trade_date, "capture_id": capture_id, "code_list_hash": validation.get("code_list_hash")})
            self.alerter.alert(alert_type="DUPLICATE", target_trade_date=trade_date, capture_id=capture_id, message="SAME_DAY_DIFFERENT_LIST")
            return self._finalize_day(trade_date, "DUPLICATE", "DUPLICATE", clock_info, capture_id)
        if decision == "SCHEMA_FAIL":
            self.alerter.alert(alert_type="SCHEMA_CHANGE", target_trade_date=trade_date, capture_id=capture_id, message=failure_reason or "SCHEMA_FAIL")
            return self._finalize_day(trade_date, "DAY_FAILED", failure_reason, clock_info, capture_id)
        if decision in {"DELAYED", "REJECTED_DATE_MISMATCH"}:
            self.alerter.alert(alert_type="DATE_MISMATCH", target_trade_date=trade_date, capture_id=capture_id, message=decision)

        return self._after_retryable_or_fail(
            trade_date,
            slot,
            attempt_no,
            "RETRY_WAIT" if attempt_no < MAX_ATTEMPTS_PER_DAY and slot != "17:10" else "DAY_FAILED",
            failure_reason or decision,
            clock_info,
            capture_id,
            requested=True,
        )

    def _after_retryable_or_fail(self, trade_date, slot, attempt_no, status, reason, clock_info, capture_id, requested):
        if status == "DAY_FAILED":
            if attempt_no >= MAX_ATTEMPTS_PER_DAY or slot == "17:10":
                self.alerter.alert(alert_type="RETRY_EXHAUSTED", target_trade_date=trade_date, capture_id=capture_id, message=str(reason))
            return self._finalize_day(trade_date, "DAY_FAILED", reason, clock_info, capture_id)
        self.state.set("status", "RETRY_WAIT")
        self.state.save()
        self.alerter.alert(alert_type="PRIMARY_FAIL", target_trade_date=trade_date, capture_id=capture_id, message=str(reason), severity="WARN")
        return {
            "status": "RETRY_WAIT",
            "requested": requested,
            "capture_id": capture_id,
            "reason": reason,
            "clock": clock_info,
        }

    def _finalize_day(self, trade_date, status, reason, clock_info, capture_id="") -> dict:
        self.state.set_day_final(trade_date, status)
        self.state.set("status", status)
        self._append_jsonl("gaps.jsonl", {"trade_date": trade_date, "failure_reason": reason, "status": status, "forward_fill": False, "capture_id": capture_id})
        if status in NO_SUCCESS_DAY:
            self._bump_no_success()
        self.state.save()
        final_status = "PAUSED" if self.state.get("paused") else status
        return {
            "status": final_status,
            "day_status": status,
            "requested": bool(capture_id),
            "capture_id": capture_id,
            "reason": reason,
            "clock": clock_info,
        }

    def _bump_no_success(self) -> None:
        count = int(self.state.get("consecutive_no_success") or 0) + 1
        self.state.set("consecutive_no_success", count)
        if count >= 3:
            self.state.set("paused", True)
            self.state.set("pause_reason", "CONSECUTIVE_FAIL_3")
            self.state.set("status", "PAUSED")
            self.alerter.alert(alert_type="CONSECUTIVE_FAIL_3", target_trade_date=self.state.get("current_trade_date") or "", message="paused after 3 no-success days")


def shanghai_dt(date_str: str, hhmm: str) -> datetime:
    """构造 Asia/Shanghai 时刻，供本地测试夹具使用。"""
    from .timeutil import SHANGHAI

    hour, minute = [int(x) for x in hhmm.split(":")]
    year, month, day = [int(x) for x in date_str.split("-")]
    return datetime(year, month, day, hour, minute, tzinfo=SHANGHAI)
