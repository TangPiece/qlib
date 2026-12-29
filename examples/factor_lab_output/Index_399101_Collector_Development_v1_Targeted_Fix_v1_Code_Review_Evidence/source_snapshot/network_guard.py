"""真实网络请求硬阻断。默认环境不得发出官方或其他 HTTP 请求。"""

from .constants import ALLOW_REAL_NETWORK


class RealNetworkForbidden(RuntimeError):
    """默认开发/测试环境拒绝真实网络请求。"""


def assert_network_allowed(url: str) -> None:
    """任何真实 URL 请求前必须调用；未授权则立即失败。"""
    if not ALLOW_REAL_NETWORK:
        raise RealNetworkForbidden(f"real network forbidden: {url}")
