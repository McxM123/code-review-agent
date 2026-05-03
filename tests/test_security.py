import pytest
import time
from core.security import (
    InputSanitizer,
    RateLimiter,
    WebhookVerifier,
    SecurityHeaders,
    generate_api_key,
    hash_api_key,
)
from core.exceptions import InputValidationError


class TestInputSanitizer:
    def test_sanitize_code_valid(self, sample_clean_code):
        result = InputSanitizer.sanitize_code(sample_clean_code)
        assert result == sample_clean_code

    def test_sanitize_code_empty(self):
        with pytest.raises(InputValidationError):
            InputSanitizer.sanitize_code("")

    def test_sanitize_code_too_long(self):
        huge_code = "x" * 600_000
        with pytest.raises(InputValidationError):
            InputSanitizer.sanitize_code(huge_code)

    def test_sanitize_string_valid(self):
        result = InputSanitizer.sanitize_string("hello", "test_field")
        assert result == "hello"

    def test_sanitize_string_strips_whitespace(self):
        result = InputSanitizer.sanitize_string("  hello  ", "test_field")
        assert result == "hello"

    def test_sanitize_string_required_empty(self):
        with pytest.raises(InputValidationError):
            InputSanitizer.sanitize_string("", "test_field", required=True)

    def test_sanitize_string_none_not_required(self):
        result = InputSanitizer.sanitize_string(None, "test_field")
        assert result is None

    def test_sanitize_string_too_long(self):
        long_str = "x" * 20_000
        with pytest.raises(InputValidationError):
            InputSanitizer.sanitize_string(long_str, "test_field")

    def test_sanitize_language_valid(self):
        assert InputSanitizer.sanitize_language("python") == "python"
        assert InputSanitizer.sanitize_language("JavaScript") == "javascript"

    def test_sanitize_language_invalid(self):
        with pytest.raises(InputValidationError):
            InputSanitizer.sanitize_language("brainfuck")

    def test_sanitize_language_none(self):
        assert InputSanitizer.sanitize_language(None) is None

    def test_sanitize_file_path_valid(self):
        assert InputSanitizer.sanitize_file_path("src/main.py") == "src/main.py"

    def test_sanitize_file_path_traversal(self):
        with pytest.raises(InputValidationError):
            InputSanitizer.sanitize_file_path("../../../etc/passwd")

    def test_sanitize_file_path_null_byte(self):
        with pytest.raises(InputValidationError):
            InputSanitizer.sanitize_file_path("file\x00.txt")

    def test_detect_injection_script_tag(self):
        assert InputSanitizer.detect_injection("<script>alert(1)</script>") is True

    def test_detect_injection_javascript_uri(self):
        assert InputSanitizer.detect_injection("javascript:alert(1)") is True

    def test_detect_injection_clean(self):
        assert InputSanitizer.detect_injection("Hello, World!") is False

    def test_escape_output(self):
        result = InputSanitizer.escape_output('<script>alert("xss")</script>')
        assert "<script>" not in result
        assert "&lt;" in result


class TestRateLimiter:
    def test_allows_under_limit(self):
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        for _ in range(5):
            assert limiter.is_allowed("client1") is True

    def test_blocks_over_limit(self):
        limiter = RateLimiter(max_requests=3, window_seconds=60)
        for _ in range(3):
            limiter.is_allowed("client1")
        assert limiter.is_allowed("client1") is False

    def test_separate_clients(self):
        limiter = RateLimiter(max_requests=2, window_seconds=60)
        limiter.is_allowed("client1")
        limiter.is_allowed("client1")
        assert limiter.is_allowed("client2") is True

    def test_remaining_count(self):
        limiter = RateLimiter(max_requests=5, window_seconds=60)
        limiter.is_allowed("client1")
        limiter.is_allowed("client1")
        assert limiter.get_remaining("client1") == 3

    def test_window_expiry(self):
        limiter = RateLimiter(max_requests=2, window_seconds=1)
        limiter.is_allowed("client1")
        limiter.is_allowed("client1")
        assert limiter.is_allowed("client1") is False
        time.sleep(1.1)
        assert limiter.is_allowed("client1") is True

    def test_cleanup(self):
        limiter = RateLimiter(max_requests=5, window_seconds=1)
        limiter.is_allowed("client1")
        time.sleep(1.1)
        limiter.cleanup()
        assert "client1" not in limiter._requests


class TestWebhookVerifier:
    def test_verify_github_signature_valid(self):
        import hmac
        import hashlib
        secret = "test-secret"
        payload = b'{"action": "opened"}'
        signature = "sha256=" + hmac.new(
            secret.encode(), payload, hashlib.sha256
        ).hexdigest()
        assert WebhookVerifier.verify_github_signature(payload, signature, secret) is True

    def test_verify_github_signature_invalid(self):
        assert WebhookVerifier.verify_github_signature(b"test", "sha256=bad", "secret") is False

    def test_verify_github_signature_empty(self):
        assert WebhookVerifier.verify_github_signature(b"test", "", "secret") is False

    def test_verify_gitlab_token_valid(self):
        assert WebhookVerifier.verify_gitlab_token("my-token", "my-token") is True

    def test_verify_gitlab_token_invalid(self):
        assert WebhookVerifier.verify_gitlab_token("wrong", "correct") is False

    def test_verify_gitlab_token_empty(self):
        assert WebhookVerifier.verify_gitlab_token("", "secret") is False


class TestSecurityHeaders:
    def test_get_headers_returns_dict(self):
        headers = SecurityHeaders.get_headers()
        assert isinstance(headers, dict)

    def test_contains_security_headers(self):
        headers = SecurityHeaders.get_headers()
        assert "X-Content-Type-Options" in headers
        assert "X-Frame-Options" in headers
        assert "Content-Security-Policy" in headers

    def test_x_frame_options_deny(self):
        headers = SecurityHeaders.get_headers()
        assert headers["X-Frame-Options"] == "DENY"


class TestAPIKeyGeneration:
    def test_generate_api_key_has_prefix(self):
        key = generate_api_key()
        assert key.startswith("cr_")

    def test_generate_api_key_custom_prefix(self):
        key = generate_api_key(prefix="test")
        assert key.startswith("test_")

    def test_generate_api_key_unique(self):
        keys = {generate_api_key() for _ in range(100)}
        assert len(keys) == 100

    def test_hash_api_key_deterministic(self):
        key = "cr_abc123"
        assert hash_api_key(key) == hash_api_key(key)

    def test_hash_api_key_different_inputs(self):
        assert hash_api_key("key1") != hash_api_key("key2")
