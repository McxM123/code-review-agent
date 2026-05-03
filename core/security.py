import re
import hashlib
import hmac
import secrets
import html
import time
import logging
from typing import Optional, Any, Dict, List
from functools import wraps
from collections import defaultdict

from core.exceptions import InputValidationError, SecurityError

logger = logging.getLogger(__name__)


class InputSanitizer:
    MAX_CODE_LENGTH = 500_000
    MAX_FIELD_LENGTH = 10_000
    DANGEROUS_PATTERNS = [
        r"<script[\s>]",
        r"javascript:",
        r"on\w+\s*=",
        r"data:text/html",
    ]

    @classmethod
    def sanitize_code(cls, code: str, field_name: str = "code") -> str:
        if not code:
            raise InputValidationError(field=field_name, reason="Code cannot be empty")
        if len(code) > cls.MAX_CODE_LENGTH:
            raise InputValidationError(
                field=field_name,
                reason=f"Code length exceeds maximum of {cls.MAX_CODE_LENGTH} characters",
                value_preview=code[:100],
            )
        return code

    @classmethod
    def sanitize_string(cls, value: str, field_name: str, max_length: Optional[int] = None, required: bool = False) -> Optional[str]:
        if required and not value:
            raise InputValidationError(field=field_name, reason="Field is required")

        if value is None:
            return None

        value = value.strip()

        max_len = max_length or cls.MAX_FIELD_LENGTH
        if len(value) > max_len:
            raise InputValidationError(
                field=field_name,
                reason=f"Field length exceeds maximum of {max_len} characters",
                value_preview=value[:100],
            )
        return value

    @classmethod
    def sanitize_language(cls, language: Optional[str]) -> Optional[str]:
        if language is None:
            return None
        allowed = {
            "python", "javascript", "typescript", "java",
            "go", "rust", "cpp", "c",
        }
        normalized = language.lower().strip()
        if normalized and normalized not in allowed:
            raise InputValidationError(
                field="language",
                reason=f"Unsupported language: {normalized}",
            )
        return normalized or None

    @classmethod
    def sanitize_file_path(cls, path: Optional[str]) -> Optional[str]:
        if path is None:
            return None
        path = path.strip()
        if not path:
            return None

        if ".." in path:
            raise InputValidationError(
                field="file_path",
                reason="Path traversal detected",
            )
        if any(char in path for char in ["<", ">", "|", "\0"]):
            raise InputValidationError(
                field="file_path",
                reason="Invalid characters in file path",
            )
        return path

    @classmethod
    def detect_injection(cls, value: str) -> bool:
        for pattern in cls.DANGEROUS_PATTERNS:
            if re.search(pattern, value, re.IGNORECASE):
                logger.warning(f"Potential injection detected: {pattern}")
                return True
        return False

    @classmethod
    def escape_output(cls, value: str) -> str:
        return html.escape(value, quote=True)


class RateLimiter:
    def __init__(self, max_requests: int = 60, window_seconds: int = 60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: Dict[str, List[float]] = defaultdict(list)

    def is_allowed(self, client_id: str) -> bool:
        now = time.time()
        window_start = now - self.window_seconds

        self._requests[client_id] = [
            t for t in self._requests[client_id] if t > window_start
        ]

        if len(self._requests[client_id]) >= self.max_requests:
            return False

        self._requests[client_id].append(now)
        return True

    def get_remaining(self, client_id: str) -> int:
        now = time.time()
        window_start = now - self.window_seconds
        current = sum(1 for t in self._requests[client_id] if t > window_start)
        return max(0, self.max_requests - current)

    def get_retry_after(self, client_id: str) -> int:
        if not self._requests[client_id]:
            return 0
        oldest = self._requests[client_id][0]
        return max(0, int(self.window_seconds - (time.time() - oldest)))

    def cleanup(self) -> None:
        now = time.time()
        expired_keys = []
        for key, timestamps in self._requests.items():
            self._requests[key] = [t for t in timestamps if t > now - self.window_seconds]
            if not self._requests[key]:
                expired_keys.append(key)
        for key in expired_keys:
            del self._requests[key]


class WebhookVerifier:
    @staticmethod
    def verify_github_signature(payload: bytes, signature: str, secret: str) -> bool:
        if not signature or not secret:
            return False
        expected = "sha256=" + hmac.new(
            secret.encode("utf-8"),
            payload,
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(signature, expected)

    @staticmethod
    def verify_gitlab_token(token: str, secret: str) -> bool:
        if not token or not secret:
            return False
        return hmac.compare_digest(token, secret)


class SecurityHeaders:
    @staticmethod
    def get_headers() -> Dict[str, str]:
        return {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "X-XSS-Protection": "1; mode=block",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' data:; img-src 'self' data:",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        }


def generate_api_key(prefix: str = "cr") -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


def hash_api_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()
