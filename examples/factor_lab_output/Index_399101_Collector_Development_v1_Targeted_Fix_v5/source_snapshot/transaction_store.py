"""按 capture_id 持久化采集事务状态。终态一经确定不得被 recover 改写。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional

from .isolation_guard import IsolationGuard
from .timeutil import to_utc_iso, utc_now

# 事务日志格式版本。变更格式必须升版本，旧版本不得静默兼容。
TX_LOG_VERSION = 1
TX_CHECKSUM_ALG = "sha256"

# 允许的事务状态。名称与审查要求对齐。
TX_STATES = {
    "REQUEST_STARTED",
    "RAW_TEMP_WRITTEN",
    "RAW_COMMITTED",
    "MANIFEST_COMMITTED",
    "PARSED_COMMITTED",
    "SUCCESS_CAPTURED",
    "INCOMPLETE",
    "HASH_MISMATCH",
    "CLEANUP_PENDING",
    "CLEANUP_COMPLETED",
    "DAY_FAILED",
}

TERMINAL_TX = {"SUCCESS_CAPTURED", "INCOMPLETE", "HASH_MISMATCH", "DAY_FAILED", "CLEANUP_COMPLETED"}
UNRESOLVED_TX = {
    "REQUEST_STARTED",
    "RAW_TEMP_WRITTEN",
    "RAW_COMMITTED",
    "MANIFEST_COMMITTED",
    "PARSED_COMMITTED",
    "INCOMPLETE",
    "HASH_MISMATCH",
}

# 允许的状态转移。未列出的转移一律拒绝。
ALLOWED_TX_TRANSITIONS = {
    None: {"REQUEST_STARTED"},
    "REQUEST_STARTED": {"RAW_TEMP_WRITTEN", "RAW_COMMITTED", "DAY_FAILED", "INCOMPLETE"},
    "RAW_TEMP_WRITTEN": {"RAW_COMMITTED", "INCOMPLETE", "DAY_FAILED"},
    "RAW_COMMITTED": {"PARSED_COMMITTED", "MANIFEST_COMMITTED", "INCOMPLETE", "HASH_MISMATCH", "DAY_FAILED"},
    "PARSED_COMMITTED": {"MANIFEST_COMMITTED", "INCOMPLETE", "DAY_FAILED"},
    "MANIFEST_COMMITTED": {"SUCCESS_CAPTURED", "DAY_FAILED", "INCOMPLETE"},
    "SUCCESS_CAPTURED": {"CLEANUP_PENDING"},
    "CLEANUP_PENDING": {"CLEANUP_PENDING", "CLEANUP_COMPLETED"},
    "CLEANUP_COMPLETED": set(),
    "INCOMPLETE": set(),
    "HASH_MISMATCH": set(),
    "DAY_FAILED": set(),
}


class TxCorrupt(RuntimeError):
    """事务日志损坏或非法。不得解释为空日志。"""


def _canonical_payload(record: dict) -> bytes:
    """计算校验和时排除 checksum 字段本身。"""
    payload = {k: record[k] for k in sorted(record) if k != "checksum"}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def compute_checksum(record: dict) -> str:
    return hashlib.sha256(_canonical_payload(record)).hexdigest()


class TransactionStore:
    """事务日志只追加，不覆盖已提交终态。损坏时 fail-closed。"""

    def __init__(self, guard: IsolationGuard, capture_root: Path):
        self.guard = guard
        self.capture_root = Path(capture_root)
        self.corrupt_error = None

    def log_path(self, trade_date: str, capture_id: str) -> Path:
        return self.capture_root / "transactions" / trade_date / f"{capture_id}.jsonl"

    def _date_dir(self, trade_date: str) -> Path:
        return self.capture_root / "transactions" / trade_date

    def record(self, trade_date: str, capture_id: str, status: str, extra: Optional[dict] = None) -> dict:
        """追加一条带校验和的事务状态。非法转移或写入失败不得假装成功。"""
        if status not in TX_STATES:
            raise ValueError(f"unknown tx status: {status}")
        history = self.history(trade_date, capture_id)
        current = history[-1] if history else None
        prev_status = current.get("status") if current else None
        if current and current.get("status") in {"SUCCESS_CAPTURED", "INCOMPLETE", "HASH_MISMATCH", "DAY_FAILED"}:
            if status not in {"CLEANUP_PENDING", "CLEANUP_COMPLETED"} and status != current.get("status"):
                # 已确定终态只允许清理子状态，不允许改写成其他结果。
                return current
        allowed = ALLOWED_TX_TRANSITIONS.get(prev_status, set())
        if status not in allowed and not (current and status == current.get("status") and status in {"CLEANUP_PENDING"}):
            raise TxCorrupt(f"ILLEGAL_TX_TRANSITION:{prev_status}->{status}")
        event = {
            "v": TX_LOG_VERSION,
            "seq": (current.get("seq") + 1) if current else 1,
            "prev_status": prev_status,
            "event_ts": to_utc_iso(utc_now()),
            "trade_date": trade_date,
            "capture_id": capture_id,
            "status": status,
            "checksum_alg": TX_CHECKSUM_ALG,
        }
        if extra:
            event.update(extra)
        event["checksum"] = compute_checksum(event)
        line = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")
        self.guard.append_bytes(self.log_path(trade_date, capture_id), line)
        # 写后回读校验，确认落盘记录完整。
        verified = self.history(trade_date, capture_id)
        if not verified or verified[-1].get("checksum") != event["checksum"]:
            raise TxCorrupt("TX_WRITE_VERIFY_FAILED")
        return event

    def _parse_log_bytes(self, raw: bytes, trade_date: str, capture_id: str) -> list:
        """解析并校验整份事务日志。任何损坏都升级为 TxCorrupt。"""
        if raw == b"":
            raise TxCorrupt("TX_LOG_EMPTY")
        if not raw.endswith(b"\n"):
            raise TxCorrupt("TX_LOG_TRUNCATED")
        text = raw.decode("utf-8")
        records = []
        prev_status = None
        expected_seq = 1
        seen = set()
        for idx, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                raise TxCorrupt(f"TX_LOG_BLANK_LINE:{idx}")
            try:
                rec = json.loads(line)
            except Exception as exc:
                raise TxCorrupt(f"TX_LOG_INVALID_JSON:{idx}:{exc}") from exc
            if not isinstance(rec, dict):
                raise TxCorrupt(f"TX_LOG_NOT_OBJECT:{idx}")
            if rec.get("v") != TX_LOG_VERSION:
                raise TxCorrupt(f"TX_LOG_UNSUPPORTED_VERSION:{rec.get('v')}")
            if rec.get("checksum_alg") != TX_CHECKSUM_ALG:
                raise TxCorrupt("TX_LOG_UNSUPPORTED_CHECKSUM_ALG")
            if rec.get("checksum") != compute_checksum(rec):
                raise TxCorrupt(f"TX_LOG_CHECKSUM_MISMATCH:{idx}")
            if rec.get("seq") != expected_seq:
                raise TxCorrupt(f"TX_LOG_SEQ_ANOMALY:{rec.get('seq')}!={expected_seq}")
            if rec.get("trade_date") != trade_date or rec.get("capture_id") != capture_id:
                raise TxCorrupt("TX_LOG_ID_MISMATCH")
            status = rec.get("status")
            if status not in TX_STATES:
                raise TxCorrupt(f"TX_LOG_UNKNOWN_STATUS:{status}")
            if rec.get("prev_status") != prev_status:
                raise TxCorrupt("TX_LOG_PREV_STATUS_MISMATCH")
            allowed = ALLOWED_TX_TRANSITIONS.get(prev_status, set())
            if status not in allowed and not (status == prev_status == "CLEANUP_PENDING"):
                raise TxCorrupt(f"ILLEGAL_TX_TRANSITION:{prev_status}->{status}")
            key = (rec.get("seq"), rec.get("checksum"))
            if key in seen:
                raise TxCorrupt("TX_LOG_DUPLICATE_RECORD")
            seen.add(key)
            records.append(rec)
            prev_status = status
            expected_seq += 1
        return records

    def history(self, trade_date: str, capture_id: str) -> list:
        path = self.log_path(trade_date, capture_id)
        if not self.guard.exists_nofollow(path):
            return []
        try:
            raw = self.guard.read_bytes(path)
            return self._parse_log_bytes(raw, trade_date, capture_id)
        except TxCorrupt:
            self.corrupt_error = "TX_CORRUPT"
            raise
        except Exception as exc:
            self.corrupt_error = f"TX_CORRUPT:{exc}"
            raise TxCorrupt(self.corrupt_error) from exc

    def latest(self, trade_date: str, capture_id: str) -> Optional[dict]:
        records = self.history(trade_date, capture_id)
        if not records:
            return None
        return records[-1]

    def list_capture_ids(self, trade_date: str) -> list:
        directory = self._date_dir(trade_date)
        names = self.guard.listdir_nofollow(directory)
        ids = []
        for name in names:
            if name.endswith(".jsonl"):
                ids.append(name[: -len(".jsonl")])
        return sorted(ids)

    def unresolved_ids(self, trade_date: str) -> list:
        ids = []
        for capture_id in self.list_capture_ids(trade_date):
            latest = self.latest(trade_date, capture_id)
            if latest and latest.get("status") in UNRESOLVED_TX and latest.get("status") != "SUCCESS_CAPTURED":
                # CLEANUP_PENDING 对已成功事务不算未解决采集事务。
                if latest.get("status") == "CLEANUP_PENDING":
                    continue
                ids.append(capture_id)
        return ids

    def success_ids(self, trade_date: str) -> list:
        ids = []
        for capture_id in self.list_capture_ids(trade_date):
            latest = self.latest(trade_date, capture_id)
            if latest and latest.get("status") in {"SUCCESS_CAPTURED", "CLEANUP_PENDING", "CLEANUP_COMPLETED"}:
                # 成功后的清理状态仍视为成功事务。
                history = self.history(trade_date, capture_id)
                if any(item.get("status") == "SUCCESS_CAPTURED" for item in history):
                    ids.append(capture_id)
        return ids

    def list_trade_dates(self) -> list:
        """枚举事务根下全部交易日目录；目录缺失视为空，不得 mkdir。"""
        directory = self.capture_root / "transactions"
        return self.guard.listdir_nofollow(directory)

    def scan_trade_date(self, trade_date: str) -> None:
        """扫描当日全部事务日志；任一损坏立即失败，不得当成无事务。"""
        for capture_id in self.list_capture_ids(trade_date):
            self.history(trade_date, capture_id)

    def scan_all_trade_dates(self) -> None:
        """扫描全部交易日事务日志。current_trade_date 为空时也不得跳过。"""
        for trade_date in self.list_trade_dates():
            self.scan_trade_date(trade_date)

    def unresolved_anywhere(self) -> list:
        """返回所有交易日尚未解决的事务。日期为空不得默认无遗留。"""
        found = []
        for trade_date in self.list_trade_dates():
            for capture_id in self.unresolved_ids(trade_date):
                found.append({"trade_date": trade_date, "capture_id": capture_id})
        return found
