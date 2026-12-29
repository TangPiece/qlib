"""Fetcher：默认只允许本地 Fixture 适配器，真实网络请求一律拒绝。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

from .constants import PRIMARY_PARAMS, PRIMARY_URL, TIMEOUT_SECONDS
from .network_guard import RealNetworkForbidden, assert_network_allowed
from .timeutil import to_utc_iso, utc_now


@dataclass
class FetchResult:
    http_status: Optional[int]
    raw_bytes: bytes
    request_started_at: str
    request_finished_at: str
    retrieved_at: Optional[str]
    error: Optional[str]
    url: str
    params: dict


class FixtureAdapter:
    """本地固定样例适配器。不访问网络。"""

    def __init__(self, responses: Optional[list] = None):
        # responses: list of dicts with http_status/raw_bytes/error
        self.responses = list(responses or [])
        self.calls = 0

    def fetch(self) -> dict:
        self.calls += 1
        if not self.responses:
            return {"http_status": None, "raw_bytes": b"", "error": "NO_FIXTURE"}
        item = self.responses.pop(0)
        return item


class Fetcher:
    """采集请求入口。默认 adapter 为空时直接拒绝真实网络。"""

    def __init__(self, adapter: Optional[FixtureAdapter] = None, clock: Optional[Callable[[], datetime]] = None):
        self.adapter = adapter
        self.clock = clock or utc_now
        self.real_request_count = 0
        self.fixture_request_count = 0

    def fetch(self) -> FetchResult:
        started = self.clock()
        request_started_at = to_utc_iso(started)
        url = PRIMARY_URL
        params = dict(PRIMARY_PARAMS)

        if self.adapter is None:
            # 无 Fixture 时视为真实请求路径，默认硬拒绝。
            try:
                assert_network_allowed(url)
            except RealNetworkForbidden as exc:
                finished = self.clock()
                return FetchResult(
                    http_status=None,
                    raw_bytes=b"",
                    request_started_at=request_started_at,
                    request_finished_at=to_utc_iso(finished),
                    retrieved_at=None,
                    error=str(exc),
                    url=url,
                    params=params,
                )
            self.real_request_count += 1
            raise RealNetworkForbidden("live fetcher is not implemented in local-dev authorization")

        self.fixture_request_count += 1
        payload = self.adapter.fetch()
        finished = self.clock()
        raw = payload.get("raw_bytes", b"") or b""
        error = payload.get("error")
        retrieved_at = None
        if error is None and payload.get("http_status") is not None:
            # 完整响应到达后才记录 retrieved_at。
            retrieved_at = to_utc_iso(self.clock())
            # T10：retrieved_at 不得早于请求开始；若夹具时钟回拨则记失败。
            if retrieved_at < request_started_at:
                error = "RETRIEVED_AT_BEFORE_REQUEST_START"
                retrieved_at = None
        return FetchResult(
            http_status=payload.get("http_status"),
            raw_bytes=raw,
            request_started_at=request_started_at,
            request_finished_at=to_utc_iso(finished),
            retrieved_at=retrieved_at,
            error=error,
            url=url,
            params=params,
        )
