import pytest
from core.exceptions import (
    CodeReviewError,
    LLMError, LLMAPIKeyError, LLMRateLimitError, LLMTimeoutError, LLMParseError,
    AgentError, AgentExecutionError, AgentConfigError,
    SecurityError, InputValidationError, AuthenticationError, AuthorizationError,
    WebhookError, WebhookSignatureError,
    RuleEngineError, RuleNotFoundError,
    DatabaseError,
    DiffAnalysisError,
)


class TestCodeReviewError:
    def test_base_error_attributes(self):
        err = CodeReviewError("test error", code="TEST_ERR", details={"key": "val"})
        assert err.message == "test error"
        assert err.code == "TEST_ERR"
        assert err.details == {"key": "val"}

    def test_to_dict(self):
        err = CodeReviewError("fail", code="FAIL")
        d = err.to_dict()
        assert d["error_code"] == "FAIL"
        assert d["message"] == "fail"

    def test_to_dict_with_details(self):
        err = CodeReviewError("fail", code="FAIL", details={"x": 1})
        d = err.to_dict()
        assert d["details"] == {"x": 1}

    def test_cause_chaining(self):
        cause = ValueError("original")
        err = CodeReviewError("wrapped", cause=cause)
        assert err.__cause__ is cause


class TestLLMErrors:
    def test_llm_error_has_provider(self):
        err = LLMError("fail", provider="openai")
        assert err.provider == "openai"
        assert err.code == "LLM_ERROR"

    def test_api_key_error(self):
        err = LLMAPIKeyError(provider="anthropic")
        assert err.code == "LLM_API_KEY_ERROR"
        assert "anthropic" in err.message

    def test_rate_limit_error(self):
        err = LLMRateLimitError(provider="openai", retry_after=60)
        assert err.code == "LLM_RATE_LIMIT_ERROR"
        assert err.retry_after == 60

    def test_timeout_error(self):
        err = LLMTimeoutError(provider="deepseek", timeout_seconds=120)
        assert err.code == "LLM_TIMEOUT_ERROR"
        assert err.details["timeout_seconds"] == 120

    def test_parse_error(self):
        err = LLMParseError(provider="openai", raw_response="not json")
        assert err.code == "LLM_PARSE_ERROR"
        assert err.raw_response == "not json"


class TestAgentErrors:
    def test_agent_error(self):
        err = AgentError("fail", agent_name="SecurityAgent")
        assert err.agent_name == "SecurityAgent"

    def test_execution_error(self):
        err = AgentExecutionError("SecurityAgent", task_id="t1")
        assert err.code == "AGENT_EXECUTION_ERROR"
        assert err.task_id == "t1"

    def test_config_error(self):
        err = AgentConfigError("RefactorAgent", config_issue="missing model")
        assert err.code == "AGENT_CONFIG_ERROR"


class TestSecurityErrors:
    def test_input_validation_error(self):
        err = InputValidationError(field="code", reason="too long")
        assert err.code == "INPUT_VALIDATION_ERROR"
        assert err.field == "code"

    def test_authentication_error(self):
        err = AuthenticationError()
        assert err.code == "AUTHENTICATION_ERROR"

    def test_authorization_error(self):
        err = AuthorizationError(required_role="admin")
        assert err.code == "AUTHORIZATION_ERROR"
        assert err.details["required_role"] == "admin"


class TestWebhookErrors:
    def test_signature_error(self):
        err = WebhookSignatureError(platform="github")
        assert err.code == "WEBHOOK_SIGNATURE_ERROR"
        assert err.platform == "github"


class TestRuleEngineErrors:
    def test_rule_not_found(self):
        err = RuleNotFoundError("RULE_001")
        assert err.code == "RULE_NOT_FOUND_ERROR"
        assert err.details["rule_id"] == "RULE_001"


class TestDatabaseError:
    def test_database_error(self):
        err = DatabaseError("connection failed", operation="insert")
        assert err.code == "DATABASE_ERROR"
        assert err.details["operation"] == "insert"


class TestDiffAnalysisError:
    def test_diff_analysis_error(self):
        err = DiffAnalysisError("empty diff", file_path="test.py")
        assert err.code == "DIFF_ANALYSIS_ERROR"
        assert err.details["file_path"] == "test.py"


class TestExceptionHierarchy:
    def test_llm_error_is_code_review_error(self):
        assert issubclass(LLMError, CodeReviewError)

    def test_agent_error_is_code_review_error(self):
        assert issubclass(AgentError, CodeReviewError)

    def test_security_error_is_code_review_error(self):
        assert issubclass(SecurityError, CodeReviewError)

    def test_all_custom_errors_are_code_review_errors(self):
        error_classes = [
            LLMError, LLMAPIKeyError, LLMRateLimitError, LLMTimeoutError, LLMParseError,
            AgentError, AgentExecutionError, AgentConfigError,
            SecurityError, InputValidationError, AuthenticationError, AuthorizationError,
            WebhookError, WebhookSignatureError,
            RuleEngineError, RuleNotFoundError,
            DatabaseError, DiffAnalysisError,
        ]
        for cls in error_classes:
            assert issubclass(cls, CodeReviewError), f"{cls.__name__} should inherit CodeReviewError"
