"""Validator：校验 HTTP/结构/dateStr/只数，不自动修正名单。"""

from __future__ import annotations

import hashlib
import json
from typing import Optional

from .constants import N_CODES_CHANGE_MAX, N_CODES_MAX, N_CODES_MIN


def _code6(value: str) -> str:
    text = str(value).strip()
    if "." in text:
        text = text.split(".")[0]
    return text.zfill(6)[-6:]


class Validator:
    """解析本地原始字节并给出 decision。"""

    def validate(
        self,
        raw_bytes: bytes,
        target_trade_date: str,
        previous_success_n: Optional[int] = None,
        previous_trade_day: Optional[str] = None,
        http_status: Optional[int] = None,
        same_day_prior_hash: Optional[str] = None,
    ) -> dict:
        if http_status is not None and http_status != 200:
            return self._fail("RETRYABLE_FAIL", parse_ok=False, reason=f"HTTP_{http_status}")
        if raw_bytes is None or raw_bytes == b"":
            return self._fail("RETRYABLE_FAIL", parse_ok=False, reason="EMPTY_RESPONSE")
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except Exception:
            return self._fail("SCHEMA_FAIL", parse_ok=False, reason="NOT_JSON")

        rows = None
        if isinstance(payload, dict):
            data = payload.get("data")
            if isinstance(data, dict):
                rows = data.get("rows")
            elif isinstance(payload.get("rows"), list):
                rows = payload.get("rows")
        if not isinstance(rows, list) or not rows:
            return self._fail("SCHEMA_FAIL", parse_ok=False, reason="MISSING_ROWS")

        codes = []
        date_values = set()
        for row in rows:
            if not isinstance(row, dict) or "seccode" not in row or "dateStr" not in row:
                return self._fail("SCHEMA_FAIL", parse_ok=False, reason="MISSING_SECODE_OR_DATESTR")
            codes.append(_code6(row["seccode"]))
            date_values.add(str(row["dateStr"]))
        if len(date_values) != 1:
            return self._fail("SCHEMA_FAIL", parse_ok=False, reason="MIXED_DATESTR")

        date_str = next(iter(date_values))
        uniq = sorted(set(codes))
        n_codes = len(uniq)
        code_list_hash = hashlib.sha256(",".join(uniq).encode("utf-8")).hexdigest()

        if date_str != target_trade_date:
            decision = "DELAYED" if previous_trade_day and date_str == previous_trade_day else "REJECTED_DATE_MISMATCH"
            return {
                "parse_ok": True,
                "dateStr": date_str,
                "n_codes": n_codes,
                "code_list_hash": code_list_hash,
                "codes": uniq,
                "decision": decision,
                "reason": decision,
            }

        if n_codes < N_CODES_MIN or n_codes > N_CODES_MAX:
            return {
                "parse_ok": True,
                "dateStr": date_str,
                "n_codes": n_codes,
                "code_list_hash": code_list_hash,
                "codes": uniq,
                "decision": "ANOMALY",
                "reason": "N_CODES_OUT_OF_RANGE",
            }
        if previous_success_n is not None and abs(n_codes - previous_success_n) > N_CODES_CHANGE_MAX:
            return {
                "parse_ok": True,
                "dateStr": date_str,
                "n_codes": n_codes,
                "code_list_hash": code_list_hash,
                "codes": uniq,
                "decision": "ANOMALY",
                "reason": "N_CODES_CHANGE",
            }
        if same_day_prior_hash and same_day_prior_hash != code_list_hash:
            return {
                "parse_ok": True,
                "dateStr": date_str,
                "n_codes": n_codes,
                "code_list_hash": code_list_hash,
                "codes": uniq,
                "decision": "DUPLICATE",
                "reason": "SAME_DAY_DIFFERENT_LIST",
            }
        return {
            "parse_ok": True,
            "dateStr": date_str,
            "n_codes": n_codes,
            "code_list_hash": code_list_hash,
            "codes": uniq,
            "decision": "SUCCESS",
            "reason": "OK",
        }

    def _fail(self, decision: str, parse_ok: bool, reason: str) -> dict:
        return {
            "parse_ok": parse_ok,
            "dateStr": None,
            "n_codes": None,
            "code_list_hash": None,
            "codes": [],
            "decision": decision,
            "reason": reason,
        }
