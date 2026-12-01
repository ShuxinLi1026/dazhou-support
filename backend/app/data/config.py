"""按 DATA_PROVIDER 选用数据源，并在当前进程复用实例。"""

from importlib import import_module
from threading import Lock

from app.config import settings
from app.data.base import ECommerceDataProvider
from app.data.demo_provider import DemoDataProvider


_provider: ECommerceDataProvider | None = None
_provider_lock = Lock()


def get_data_provider() -> ECommerceDataProvider:
    global _provider
    with _provider_lock:
        if _provider is None:
            if settings.data_provider in ("", "demo"):
                _provider = DemoDataProvider()
            else:
                module_name, class_name = settings.data_provider.split(":", 1)
                provider_class = getattr(import_module(module_name), class_name)
                _provider = provider_class()
        return _provider


def reset_provider() -> None:
    """清除 Provider 实例缓存，供单元测试使用。"""
    global _provider
    with _provider_lock:
        _provider = None
