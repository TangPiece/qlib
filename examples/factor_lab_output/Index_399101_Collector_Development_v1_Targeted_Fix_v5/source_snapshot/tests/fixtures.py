"""本地 JSON 固定样例构造。不访问网络。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def dummy_codes(n: int, start: int = 1) -> list:
    """生成 n 个 6 位代码，仅用于本地结构测试。"""
    return [str(start + i).zfill(6) for i in range(n)]


def cni_payload(date_str: str, codes: list) -> bytes:
    """构造国证 detail 风格 JSON 字节。"""
    rows = [{"dateStr": date_str, "seccode": code} for code in codes]
    payload = {"code": 200, "data": {"total": len(rows), "rows": rows}}
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def ok_response(date_str: str, n: int = 956, start: int = 1) -> dict:
    return {"http_status": 200, "raw_bytes": cni_payload(date_str, dummy_codes(n, start)), "error": None}


def http_500() -> dict:
    return {"http_status": 500, "raw_bytes": b'{"error":"server"}', "error": None}


def timeout_error() -> dict:
    return {"http_status": None, "raw_bytes": b"", "error": "TIMEOUT"}


def empty_response() -> dict:
    return {"http_status": 200, "raw_bytes": b"", "error": None}


def write_calendar(path: Path, days: list) -> Path:
    path.write_text("\n".join(days) + "\n", encoding="utf-8")
    return path


class FrozenClock:
    """可回拨的冻结时钟，供 T10 等用例使用。"""

    def __init__(self, values):
        self.values = list(values)
        self.idx = 0

    def __call__(self):
        if self.idx >= len(self.values):
            return self.values[-1]
        value = self.values[self.idx]
        self.idx += 1
        return value


def utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
