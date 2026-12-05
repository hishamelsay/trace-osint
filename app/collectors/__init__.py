"""Username collectors: one module per approved public platform.

The package is deliberately small and declarative. A platform is described by
data (URL templates, the field that carries the account identifier, its policy
link), and one shared interpreter turns an HTTP response into a finding. Adding
a platform is a data change; it does not require a new code path, and it cannot
bypass the network policy because every request still goes through the engine's
request manager.
"""

from app.collectors.base import UsernameCollector
from app.collectors.models import Detection, Platform
from app.collectors.platforms import EXCLUDED_PLATFORMS, PLATFORMS, platform_by_name
from app.collectors.registry import CollectorRegistry
from app.collectors.runner import CollectorRunner

__all__ = [
    "CollectorRegistry",
    "CollectorRunner",
    "Detection",
    "EXCLUDED_PLATFORMS",
    "PLATFORMS",
    "Platform",
    "UsernameCollector",
    "platform_by_name",
]
