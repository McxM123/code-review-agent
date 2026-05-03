from typing import Optional, Any, Dict


class CodeReviewError(Exception):
    def __init__(
        self,
        message: str,
        code: str = "UNKNOWN_ERROR",
        details: Optional[Dict[str, Any]] = None,
        cause: Optional[Exception] = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}
        self.cause = cause
        if cause:
            self.__cause__ = cause

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "error_code": self.code,
            "message": self.message,
        }
        if self.details:
            result["details"] = self.details
        return result


class LLMError(CodeReviewError):
    def __init__(self, message: str, provider: str = "unknown", **kwargs):
        super().__init__(message, code="LLM_ERROR", **kwargs)
        self.provider = provider


class LLMAPIKeyError(LLMError):
    def __init__(self, provider: str = "unknown"):
        super().__init__(
            message=f"API key not configured or invalid for provider: {provider}",
            provider=provider,
        )
        self.code = "LLM_API_KEY_ERROR"


class LLMRateLimitError(LLMError):
    def __init__(self, provider: str = "unknown", retry_after: Optional[int] = None):
        super().__init__(
            message=f"Rate limit exceeded for provider: {provider}",
            provider=provider,
        )
        self.code = "LLM_RATE_LIMIT_ERROR"
        self.retry_after = retry_after


class LLMTimeoutError(LLMError):
    def __init__(self, provider: str = "unknown", timeout_seconds: int = 300):
        super().__init__(
            message=f"LLM request timed out after {timeout_seconds}s for provider: {provider}",
            provider=provider,
            details={"timeout_seconds": timeout_seconds},
        )
        self.code = "LLM_TIMEOUT_ERROR"


class LLMParseError(LLMError):
    def __init__(self, provider: str = "unknown", raw_response: str = ""):
        super().__init__(
            message=f"Failed to parse LLM response from provider: {provider}",
            provider=provider,
            details={"raw_response_preview": raw_response[:500]},
        )
        self.code = "LLM_PARSE_ERROR"
        self.raw_response = raw_response


class AgentError(CodeReviewError):
    def __init__(self, message: str, agent_name: str = "unknown", **kwargs):
        super().__init__(message, code="AGENT_ERROR", **kwargs)
        self.agent_name = agent_name


class AgentExecutionError(AgentError):
    def __init__(self, agent_name: str, task_id: str = "", cause: Optional[Exception] = None):
        super().__init__(
            message=f"Agent '{agent_name}' execution failed",
            agent_name=agent_name,
            details={"task_id": task_id},
            cause=cause,
        )
        self.code = "AGENT_EXECUTION_ERROR"
        self.task_id = task_id


class AgentConfigError(AgentError):
    def __init__(self, agent_name: str, config_issue: str = ""):
        super().__init__(
            message=f"Agent '{agent_name}' configuration error: {config_issue}",
            agent_name=agent_name,
        )
        self.code = "AGENT_CONFIG_ERROR"


class SecurityError(CodeReviewError):
    def __init__(self, message: str, **kwargs):
        super().__init__(message, code="SECURITY_ERROR", **kwargs)


class InputValidationError(SecurityError):
    def __init__(self, field: str, reason: str, value_preview: str = ""):
        super().__init__(
            message=f"Input validation failed for field '{field}': {reason}",
            details={"field": field, "reason": reason, "value_preview": value_preview[:100]},
        )
        self.code = "INPUT_VALIDATION_ERROR"
        self.field = field


class AuthenticationError(SecurityError):
    def __init__(self, message: str = "Authentication required"):
        super().__init__(message)
        self.code = "AUTHENTICATION_ERROR"


class AuthorizationError(SecurityError):
    def __init__(self, message: str = "Insufficient permissions", required_role: str = ""):
        super().__init__(
            message,
            details={"required_role": required_role} if required_role else {},
        )
        self.code = "AUTHORIZATION_ERROR"


class WebhookError(CodeReviewError):
    def __init__(self, message: str, platform: str = "unknown", **kwargs):
        super().__init__(message, code="WEBHOOK_ERROR", **kwargs)
        self.platform = platform


class WebhookSignatureError(WebhookError):
    def __init__(self, platform: str = "unknown"):
        super().__init__(
            message=f"Invalid webhook signature for platform: {platform}",
            platform=platform,
        )
        self.code = "WEBHOOK_SIGNATURE_ERROR"


class RuleEngineError(CodeReviewError):
    def __init__(self, message: str, **kwargs):
        super().__init__(message, code="RULE_ENGINE_ERROR", **kwargs)


class RuleNotFoundError(RuleEngineError):
    def __init__(self, rule_id: str):
        super().__init__(
            message=f"Rule not found: {rule_id}",
            details={"rule_id": rule_id},
        )
        self.code = "RULE_NOT_FOUND_ERROR"


class DatabaseError(CodeReviewError):
    def __init__(self, message: str, operation: str = "", **kwargs):
        super().__init__(
            message,
            code="DATABASE_ERROR",
            details={"operation": operation} if operation else {},
            **kwargs,
        )


class DiffAnalysisError(CodeReviewError):
    def __init__(self, message: str, file_path: str = "", **kwargs):
        super().__init__(
            message,
            code="DIFF_ANALYSIS_ERROR",
            details={"file_path": file_path} if file_path else {},
            **kwargs,
        )
