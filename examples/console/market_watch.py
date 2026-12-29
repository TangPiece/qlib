"""在控制台里启动或复用独立运行的 MarketWatch Streamlit 应用。

进程与控制台任务队列无关，也不修改 MarketWatch 本身。
"""
from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
from http.client import HTTPConnection
from pathlib import Path
from typing import Any, Dict, List, Optional

CONSOLE_DIR = Path(__file__).resolve().parent
REPO_ROOT = CONSOLE_DIR.parents[1]
MW_ROOT = REPO_ROOT.parent / "MarketWatch"
STREAMLIT = REPO_ROOT / ".venv" / "bin" / "streamlit"
LOG_PATH = CONSOLE_DIR / ".jobs" / "market_watch.out"
HOST = "127.0.0.1"
PORT = 8501
URL = f"http://{HOST}:{PORT}/"
START_TIMEOUT = 45.0

_lock = threading.Lock()
_proc: Optional[subprocess.Popen] = None


def _port_open() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((HOST, PORT)) == 0


def _healthy() -> bool:
    """Streamlit 自带的健康检查。"""
    conn = HTTPConnection(HOST, PORT, timeout=2)
    try:
        conn.request("GET", "/_stcore/health")
        resp = conn.getresponse()
        return resp.status == 200 and resp.read().strip() == b"ok"
    except OSError:
        return False
    finally:
        conn.close()


def _listener_pids() -> List[str]:
    out = subprocess.run(["lsof", "-nP", f"-iTCP:{PORT}", "-sTCP:LISTEN", "-t"],
                         capture_output=True, text=True, timeout=10).stdout
    return sorted(set(out.split()))


def _is_market_watch(pid: str) -> bool:
    """监听进程的工作目录是 MarketWatch 根目录，且命令行是 streamlit。"""
    cmd = subprocess.run(["ps", "-o", "command=", "-p", pid], capture_output=True, text=True, timeout=10).stdout
    cwd = subprocess.run(["lsof", "-a", "-p", pid, "-d", "cwd", "-Fn"], capture_output=True, text=True, timeout=10).stdout
    dirs = [Path(ln[1:]) for ln in cwd.splitlines() if ln.startswith("n")]
    return "streamlit" in cmd and any(d == MW_ROOT for d in dirs)


def _wait_ready(proc: Optional[subprocess.Popen]) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        if _healthy():
            return
        if proc is not None and proc.poll() is not None:
            tail = LOG_PATH.read_text(errors="replace")[-600:] if LOG_PATH.exists() else ""
            raise RuntimeError(f"MarketWatch 启动失败（exit {proc.returncode}）：{tail.strip()}")
        time.sleep(0.4)
    raise RuntimeError(f"MarketWatch 在 {int(START_TIMEOUT)} 秒内未就绪")


def ensure_running() -> Dict[str, Any]:
    """复用已运行的 MarketWatch，否则后台启动一个独立进程。"""
    global _proc
    with _lock:
        if _proc is not None and _proc.poll() is None:
            _wait_ready(_proc)
            return {"ok": True, "url": URL, "started": False, "pid": _proc.pid}
        if _port_open():
            pids = _listener_pids()
            if not pids or not all(_is_market_watch(p) for p in pids):
                raise RuntimeError(f"端口 {PORT} 已被其他程序占用（PID {', '.join(pids) or '未知'}）")
            _wait_ready(None)
            return {"ok": True, "url": URL, "started": False, "pid": int(pids[0])}
        if not (MW_ROOT / "app.py").is_file():
            raise RuntimeError(f"未找到 MarketWatch 应用：{MW_ROOT / 'app.py'}")
        if not STREAMLIT.is_file():
            raise RuntimeError(f"未找到 streamlit：{STREAMLIT}")
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        with LOG_PATH.open("w") as logf:
            # 新会话启动，控制台退出后 MarketWatch 仍可继续使用
            _proc = subprocess.Popen(
                [str(STREAMLIT), "run", "app.py", "--server.address", HOST, "--server.port", str(PORT),
                 "--server.headless", "true"],
                cwd=str(MW_ROOT), stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                start_new_session=True, env=env,
            )
        _wait_ready(_proc)
        return {"ok": True, "url": URL, "started": True, "pid": _proc.pid}
