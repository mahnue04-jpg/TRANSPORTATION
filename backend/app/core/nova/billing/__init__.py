"""Nova SaaS subscription billing. Isolated from Health, Freight, Delivery, and Connect."""

# Keep package import side-effect free so catalog/policy modules can load in
# disposable CI without pulling FastAPI auth dependencies.

__all__ = ["nova_subscription_has_access"]


def __getattr__(name: str):
    if name == "nova_subscription_has_access":
        from app.core.nova.billing.service import nova_subscription_has_access as _fn
        return _fn
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
