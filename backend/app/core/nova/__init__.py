"""Mr. Nova intelligence core for additive operational orchestration.

Package attributes load on first use. Importing a Nova submodule, including
the staging receptionist, does not import the rest of the platform.
"""

from __future__ import annotations

import importlib
from typing import Any

__all__ = [
    "router",
    "actions_router",
    "command_center_router",
    "health_router",
    "operational_dashboard",
    "execution_command_manager",
    "operational_timeline",
    "health_monitor",
    "event_priority_engine",
    "operational_metrics",
    "health_check_engine",
    "memory_intelligence_fabric",
    "runtime_recovery_engine",
    "operational_insights_engine",
    "command_center_hydration",
    "stress_test_validator",
    "founder_intelligence_mode",
]

_EXPORTS = {
    "router": ("app.core.nova.router", "router"),
    "actions_router": ("app.core.nova.actions_router", "router"),
    "command_center_router": ("app.core.nova.command_center_router", "router"),
    "health_router": ("app.core.nova.operational_health_router", "router"),
    "operational_dashboard": ("app.core.nova.operational_dashboard", "operational_dashboard"),
    "execution_command_manager": ("app.core.nova.execution_command", "execution_command_manager"),
    "operational_timeline": ("app.core.nova.operational_timeline", "operational_timeline"),
    "health_monitor": ("app.core.nova.health_monitoring", "health_monitor"),
    "event_priority_engine": ("app.core.nova.event_priority", "event_priority_engine"),
    "operational_metrics": ("app.core.nova.operational_metrics", "operational_metrics"),
    "health_check_engine": ("app.core.nova.health_check_engine", "health_check_engine"),
    "memory_intelligence_fabric": ("app.core.nova.memory_intelligence", "memory_intelligence_fabric"),
    "runtime_recovery_engine": ("app.core.nova.runtime_recovery_engine", "runtime_recovery_engine"),
    "operational_insights_engine": ("app.core.nova.operational_insights", "operational_insights_engine"),
    "command_center_hydration": ("app.core.nova.command_center_hydration", "command_center_hydration"),
    "stress_test_validator": ("app.core.nova.stress_test_validator", "stress_test_validator"),
    "founder_intelligence_mode": ("app.core.nova.executive_intelligence", "founder_intelligence_mode"),
}


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute = target
    value = getattr(importlib.import_module(module_name), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS))
