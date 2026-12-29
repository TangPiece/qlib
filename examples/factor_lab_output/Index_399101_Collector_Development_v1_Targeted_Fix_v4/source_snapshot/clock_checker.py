"""ClockChecker：判定 SYNCED / UNSYNCED / UNKNOWN，并给出 B 阶段阻断标记。"""

from __future__ import annotations

import subprocess
from typing import Callable, Optional


class ClockChecker:
    """时钟同步检测。测试可注入 detector，生产默认探测本机网络对时开关。"""

    def __init__(self, detector: Optional[Callable[[], dict]] = None):
        self.detector = detector or self._default_detect

    def _default_detect(self) -> dict:
        """默认检测方法：macOS 读取是否启用网络对时。失败记 UNKNOWN。"""
        method = "macos_systemsetup_getusingnetworktime"
        try:
            proc = subprocess.run(
                ["systemsetup", "-getusingnetworktime"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            raw = (proc.stdout or "") + (proc.stderr or "")
            text = raw.strip().lower()
            if proc.returncode != 0 or not text:
                return {"clock_sync_status": "UNKNOWN", "clock_check_method": method, "clock_check_raw": raw}
            if "on" in text:
                return {"clock_sync_status": "SYNCED", "clock_check_method": method, "clock_check_raw": raw}
            if "off" in text:
                return {"clock_sync_status": "UNSYNCED", "clock_check_method": method, "clock_check_raw": raw}
            return {"clock_sync_status": "UNKNOWN", "clock_check_method": method, "clock_check_raw": raw}
        except Exception as exc:
            return {
                "clock_sync_status": "UNKNOWN",
                "clock_check_method": method,
                "clock_check_raw": f"{type(exc).__name__}: {exc}",
            }

    def check(self) -> dict:
        """执行检测；无法解析时强制 UNKNOWN，不得升为 SYNCED。"""
        result = self.detector()
        status = result.get("clock_sync_status")
        if status not in {"SYNCED", "UNSYNCED", "UNKNOWN"}:
            status = "UNKNOWN"
        return {
            "clock_sync_status": status,
            "clock_check_method": result.get("clock_check_method", "injected_or_default"),
            "clock_check_raw": result.get("clock_check_raw", ""),
        }

    @staticmethod
    def b_stage_blocked(status: Optional[str]) -> bool:
        """UNSYNCED / UNKNOWN / 缺失均不得用于 B 阶段。"""
        return status not in {"SYNCED"}
