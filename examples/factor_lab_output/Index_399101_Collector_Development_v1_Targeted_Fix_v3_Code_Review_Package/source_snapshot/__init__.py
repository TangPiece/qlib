"""399101 独立采集器本地开发包。

本包仅用于本地开发与固定样例测试。默认拒绝真实网络请求，
不得写入 Registry、Qlib、Forward 或已冻结研究包。
"""

from .network_guard import RealNetworkForbidden

__all__ = ["Collector", "RealNetworkForbidden"]


def __getattr__(name: str):
    """延迟导入 Collector，避免包初始化时尚未实现的循环依赖。"""
    if name == "Collector":
        from .collector import Collector

        return Collector
    raise AttributeError(name)
