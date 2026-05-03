import os
import time
import logging
import secrets
import hashlib
from typing import Optional, Dict, Any, List
from datetime import datetime, timedelta
from enum import Enum
from dataclasses import dataclass, field

from core.exceptions import AuthenticationError, AuthorizationError

logger = logging.getLogger(__name__)


class Role(str, Enum):
    ADMIN = "admin"
    REVIEWER = "reviewer"
    VIEWER = "viewer"


ROLE_PERMISSIONS: Dict[Role, List[str]] = {
    Role.ADMIN: [
        "review:submit", "review:view", "review:delete",
        "config:read", "config:write",
        "agent:manage", "user:manage",
        "webhook:manage", "listener:manage",
    ],
    Role.REVIEWER: [
        "review:submit", "review:view",
        "config:read",
        "agent:status",
    ],
    Role.VIEWER: [
        "review:view",
        "config:read",
        "agent:status",
    ],
}


@dataclass
class User:
    id: str
    username: str
    email: str
    role: Role
    api_key_hash: str = ""
    is_active: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now())
    last_login: Optional[datetime] = None


@dataclass
class TokenPayload:
    user_id: str
    username: str
    role: str
    exp: float
    iat: float
    jti: str


class TokenManager:
    def __init__(self, secret_key: Optional[str] = None, token_expire_hours: int = 24):
        self.secret_key = secret_key or os.getenv("JWT_SECRET_KEY", secrets.token_hex(32))
        self.token_expire_hours = token_expire_hours

    def create_token(self, user: User) -> str:
        import json
        import base64
        import hmac

        now = time.time()
        payload = {
            "user_id": user.id,
            "username": user.username,
            "role": user.role.value,
            "exp": now + (self.token_expire_hours * 3600),
            "iat": now,
            "jti": secrets.token_hex(16),
        }

        header = base64.urlsafe_b64encode(
            json.dumps({"alg": "HS256", "typ": "JWT"}).encode()
        ).rstrip(b"=").decode()

        payload_b64 = base64.urlsafe_b64encode(
            json.dumps(payload).encode()
        ).rstrip(b"=").decode()

        message = f"{header}.{payload_b64}"
        signature = hmac.new(
            self.secret_key.encode(), message.encode(), hashlib.sha256
        ).digest()
        signature_b64 = base64.urlsafe_b64encode(signature).rstrip(b"=").decode()

        return f"{message}.{signature_b64}"

    def verify_token(self, token: str) -> Optional[TokenPayload]:
        import json
        import base64
        import hmac

        try:
            parts = token.split(".")
            if len(parts) != 3:
                return None

            header, payload_b64, signature_b64 = parts

            message = f"{header}.{payload_b64}"
            expected_sig = hmac.new(
                self.secret_key.encode(), message.encode(), hashlib.sha256
            ).digest()

            sig_padded = signature_b64 + "=" * (4 - len(signature_b64) % 4)
            actual_sig = base64.urlsafe_b64decode(sig_padded)

            if not hmac.compare_digest(expected_sig, actual_sig):
                logger.warning("Invalid token signature")
                return None

            payload_padded = payload_b64 + "=" * (4 - len(payload_b64) % 4)
            payload_data = json.loads(base64.urlsafe_b64decode(payload_padded))

            if payload_data.get("exp", 0) < time.time():
                return None

            return TokenPayload(**payload_data)
        except Exception as e:
            logger.warning(f"Token verification failed: {e}")
            return None


class UserManager:
    def __init__(self):
        self._users: Dict[str, User] = {}
        self._api_key_to_user: Dict[str, str] = {}

    def create_user(self, username: str, email: str, role: Role = Role.VIEWER) -> User:
        user_id = secrets.token_hex(8)
        user = User(id=user_id, username=username, email=email, role=role)
        self._users[user_id] = user
        return user

    def get_user(self, user_id: str) -> Optional[User]:
        return self._users.get(user_id)

    def get_user_by_username(self, username: str) -> Optional[User]:
        for user in self._users.values():
            if user.username == username:
                return user
        return None

    def generate_api_key(self, user_id: str) -> str:
        user = self._users.get(user_id)
        if not user:
            raise AuthenticationError(f"User not found: {user_id}")

        api_key = f"cr_{secrets.token_urlsafe(32)}"
        key_hash = hashlib.sha256(api_key.encode()).hexdigest()
        user.api_key_hash = key_hash
        self._api_key_to_user[key_hash] = user_id
        return api_key

    def verify_api_key(self, api_key: str) -> Optional[User]:
        key_hash = hashlib.sha256(api_key.encode()).hexdigest()
        user_id = self._api_key_to_user.get(key_hash)
        if user_id:
            user = self._users.get(user_id)
            if user and user.is_active:
                return user
        return None

    def update_role(self, user_id: str, new_role: Role) -> None:
        user = self._users.get(user_id)
        if not user:
            raise AuthenticationError(f"User not found: {user_id}")
        user.role = new_role

    def deactivate_user(self, user_id: str) -> None:
        user = self._users.get(user_id)
        if user:
            user.is_active = False

    def list_users(self) -> List[User]:
        return [u for u in self._users.values() if u.is_active]


class PermissionChecker:
    @staticmethod
    def has_permission(user: User, permission: str) -> bool:
        if not user.is_active:
            return False
        perms = ROLE_PERMISSIONS.get(user.role, [])
        return permission in perms

    @staticmethod
    def require_permission(user: User, permission: str) -> None:
        if not PermissionChecker.has_permission(user, permission):
            raise AuthorizationError(
                message=f"Permission denied: {permission}",
                required_role=user.role.value,
            )


token_manager = TokenManager()
user_manager = UserManager()
