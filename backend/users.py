"""User accounts, roles, permissions and login."""
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from typing import Any

from backend.errors import (AuthError, ConflictError, NotFoundError, RateLimited,
                            ValidationError)
from backend.security import (DUMMY_HASH, hash_password, normalize_username,
                              password_problem, verify_password)
from backend.storage import Store

ROLES = ("admin", "editor", "viewer")
PERMISSIONS: dict[str, frozenset[str]] = {
    "admin": frozenset({"view", "edit", "comment", "manage_users"}),
    "editor": frozenset({"view", "edit", "comment"}),
    "viewer": frozenset({"view"}),
}
ROLE_DESCRIPTIONS = {
    "admin": "Full access: view, edit, comment and manage users.",
    "editor": "View, edit records (including Stage) and add comments.",
    "viewer": "Read-only: view records only.",
}
DEFAULT_ADMIN_PASSWORD = "Admin@12345"
MAX_FAILED_LOGINS = 5
LOCK_SECONDS = 15 * 60


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def public_user(user: dict[str, Any]) -> dict[str, Any]:
    """User data that is safe to send to the browser (never the password hash)."""
    return {
        "username": user["username"],
        "full_name": user.get("full_name") or user["username"],
        "role": user["role"],
        "active": bool(user.get("active", True)),
        "must_change_password": bool(user.get("must_change_password")),
        "created_at": user.get("created_at"),
        "last_login": user.get("last_login"),
        "permissions": sorted(PERMISSIONS.get(user["role"], ())),
    }


class UserService:
    def __init__(self, store: Store, env: dict[str, str] | None = None) -> None:
        self.store = store
        self._env = os.environ if env is None else env
        self._ready = False

    # ---- bootstrap -----------------------------------------------------
    def ensure_bootstrap(self) -> None:
        """Create the first administrator when no users exist yet."""
        if self._ready:
            return
        if not self.store.hgetall("users"):
            username = normalize_username(self._env.get("ADMIN_USERNAME", "admin")) or "admin"
            password = self._env.get("ADMIN_PASSWORD") or ""
            custom = not password_problem(password, username)
            if not custom:
                password = DEFAULT_ADMIN_PASSWORD
            self.store.hset("users", username, {
                "username": username, "full_name": "Administrator", "role": "admin",
                "active": True, "password_hash": hash_password(password),
                "must_change_password": not custom,  # default password must be changed
                "created_at": utc_now(), "created_by": "system", "last_login": None,
            })
        self._ready = True

    # ---- lookups -------------------------------------------------------
    def get(self, username: str) -> dict[str, Any] | None:
        self.ensure_bootstrap()
        name = normalize_username(username)
        return self.store.hget("users", name) if name else None

    def list(self) -> list[dict[str, Any]]:
        self.ensure_bootstrap()
        users = self.store.hgetall("users").values()
        return [public_user(u) for u in sorted(users, key=lambda u: u["username"])]

    # ---- login ---------------------------------------------------------
    def authenticate(self, username: Any, password: Any) -> dict[str, Any]:
        user = self.get(username) if isinstance(username, str) else None
        if user:
            attempts = self.store.hget("attempts", user["username"]) or {}
            if attempts.get("until", 0) > time.time():
                minutes = int((attempts["until"] - time.time()) // 60) + 1
                raise RateLimited(f"Too many failed attempts. Try again in {minutes} minute(s).")
        supplied = password if isinstance(password, str) else ""
        valid = verify_password(supplied, user["password_hash"] if user else DUMMY_HASH)
        if not user or not valid:
            if user:
                self._record_failure(user["username"])
            raise AuthError("Invalid username or password.")
        if not user.get("active", True):
            raise AuthError("This account is disabled. Please contact an administrator.")
        self.store.hdel("attempts", user["username"])
        user["last_login"] = utc_now()
        self.store.hset("users", user["username"], user)
        return user

    def _record_failure(self, username: str) -> None:
        now = time.time()
        data = self.store.hget("attempts", username) or {"count": 0, "first": now}
        if now - data.get("first", now) > LOCK_SECONDS:
            data = {"count": 0, "first": now}
        data["count"] += 1
        if data["count"] >= MAX_FAILED_LOGINS:
            data["until"] = now + LOCK_SECONDS
            data["count"], data["first"] = 0, now
        self.store.hset("attempts", username, data)

    # ---- management ----------------------------------------------------
    def create(self, actor: str, username: Any, password: Any, role: Any, full_name: Any = "") -> dict[str, Any]:
        self.ensure_bootstrap()
        name = normalize_username(username)
        if not name:
            raise ValidationError("Username must be 3-32 characters: letters, numbers, dot, dash or underscore.")
        problem = password_problem(password, name)
        if problem:
            raise ValidationError(problem)
        if role not in ROLES:
            raise ValidationError("Role must be admin, editor or viewer.")
        full_name = " ".join(str(full_name or "").split())[:80] or name
        if self.store.hget("users", name):
            raise ConflictError(f"The username '{name}' is already taken.")
        user = {
            "username": name, "full_name": full_name, "role": role, "active": True,
            "password_hash": hash_password(password), "must_change_password": True,
            "created_at": utc_now(), "created_by": actor, "last_login": None,
        }
        self.store.hset("users", name, user)
        return public_user(user)

    def _active_admins(self) -> int:
        return sum(1 for u in self.store.hgetall("users").values()
                   if u["role"] == "admin" and u.get("active", True))

    def update(self, actor: str, username: str, *, role: Any = None, active: Any = None,
               full_name: Any = None, password: Any = None) -> dict[str, Any]:
        user = self.get(username)
        if not user:
            raise NotFoundError("User not found.")
        if role is not None:
            if role not in ROLES:
                raise ValidationError("Role must be admin, editor or viewer.")
            if role != user["role"] and user["username"] == actor:
                raise ConflictError("You cannot change your own role.")
        if active is not None:
            if not isinstance(active, bool):
                raise ValidationError("'active' must be true or false.")
            if not active and user["username"] == actor:
                raise ConflictError("You cannot deactivate your own account.")
        demoting = role is not None and role != "admin" and user["role"] == "admin"
        disabling = active is False and user["role"] == "admin"
        if (demoting or disabling) and user.get("active", True) and self._active_admins() <= 1:
            raise ConflictError("At least one active administrator is required.")
        if full_name is not None:
            user["full_name"] = " ".join(str(full_name).split())[:80] or user["username"]
        if role is not None:
            user["role"] = role
        if active is not None:
            user["active"] = active
        if password is not None:
            problem = password_problem(password, user["username"])
            if problem:
                raise ValidationError(problem)
            user["password_hash"] = hash_password(password)
            user["must_change_password"] = True
            self.store.hdel("attempts", user["username"])
        self.store.hset("users", user["username"], user)
        return public_user(user)

    def change_password(self, username: str, current: Any, new: Any) -> dict[str, Any]:
        user = self.get(username)
        if not user or not verify_password(current if isinstance(current, str) else "", user["password_hash"]):
            raise ValidationError("Current password is incorrect.")
        problem = password_problem(new, user["username"])
        if problem:
            raise ValidationError(problem)
        if new == current:
            raise ValidationError("New password must be different from the current password.")
        user["password_hash"] = hash_password(new)
        user["must_change_password"] = False
        self.store.hset("users", user["username"], user)
        return user
