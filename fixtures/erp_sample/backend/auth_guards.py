"""Permission guard helpers for Northstar ERP."""

from collections.abc import Callable
from functools import wraps
from typing import Any

from fixtures.erp_sample.backend.models import Role, UserContext


class PermissionDeniedError(Exception):
    """Raised when a user lacks the required role or permission."""


def require_roles(*allowed_roles: Role) -> Callable[..., Any]:
    """Decorator enforcing role-based authorization on ERP service methods."""

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            user = kwargs.get("user")
            if user is None and len(args) > 1 and isinstance(args[1], UserContext):
                user = args[1]
            if user is None or (Role.ADMIN not in user.roles and not user.roles.intersection(allowed_roles)):
                raise PermissionDeniedError(
                    f"Action requires one of roles: {[r.value for r in allowed_roles]}"
                )
            return func(*args, **kwargs)

        return wrapper

    return decorator
