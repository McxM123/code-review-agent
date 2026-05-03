import os
import json
import logging
import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, AsyncIterator
from datetime import datetime

from core.exceptions import (
    LLMError,
    LLMAPIKeyError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMParseError,
)

logger = logging.getLogger(__name__)


@dataclass
class LLMConfig:
    provider: str = "anthropic"
    model: str = "claude-3-5-sonnet-20241022"
    max_tokens: int = 4096
    temperature: float = 0.3
    timeout_seconds: int = 300
    retry_attempts: int = 3
    retry_base_delay: float = 1.0
    fallback_provider: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None


@dataclass
class LLMResponse:
    content: str
    provider: str
    model: str
    usage: Dict[str, int] = field(default_factory=dict)
    finish_reason: str = ""
    raw_response: Any = None


@dataclass
class LLMUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


def _sanitize_base_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return url
    url = url.rstrip("/")
    suffixes = ["/chat/completions", "/completions", "/v1/chat/completions"]
    for suffix in suffixes:
        if url.lower().endswith(suffix.lower()):
            url = url[: -len(suffix)]
            break
    return url or None


class BaseLLMProvider(ABC):
    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._client: Optional[Any] = None
        self._initialize_client()

    @abstractmethod
    def _initialize_client(self) -> None:
        pass

    @abstractmethod
    async def chat(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        pass

    @abstractmethod
    def is_available(self) -> bool:
        pass

    async def chat_with_json(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
    ) -> Dict[str, Any]:
        response = await self.chat(messages, system_prompt, temperature)
        return self._parse_json_response(response.content)

    def _parse_json_response(self, content: str) -> Dict[str, Any]:
        try:
            if "```json" in content:
                start = content.find("```json") + 7
                end = content.find("```", start)
                if end > start:
                    content = content[start:end].strip()
            elif "```" in content:
                start = content.find("```") + 3
                end = content.find("```", start)
                if end > start:
                    content = content[start:end].strip()
            return json.loads(content)
        except json.JSONDecodeError as e:
            raise LLMParseError(
                provider=self.config.provider,
                raw_response=content,
            ) from e


class AnthropicProvider(BaseLLMProvider):
    def _initialize_client(self) -> None:
        try:
            import anthropic
            api_key = self.config.api_key or os.getenv("ANTHROPIC_API_KEY")
            if api_key:
                kwargs: Dict[str, Any] = {"api_key": api_key}
                base_url = _sanitize_base_url(self.config.base_url)
                if base_url:
                    kwargs["base_url"] = base_url
                self._client = anthropic.AsyncAnthropic(**kwargs)
            else:
                self._client = None
        except ImportError:
            logger.warning("anthropic package not installed")
            self._client = None

    def is_available(self) -> bool:
        return self._client is not None

    async def chat(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        if not self._client:
            raise LLMAPIKeyError(provider="anthropic")

        kwargs: Dict[str, Any] = {
            "model": self.config.model,
            "max_tokens": max_tokens or self.config.max_tokens,
            "temperature": temperature if temperature is not None else self.config.temperature,
            "messages": messages,
        }
        if system_prompt:
            kwargs["system"] = system_prompt

        try:
            response = await self._client.messages.create(**kwargs)
            content = response.content[0].text if response.content else ""
            usage = {}
            if response.usage:
                usage = {
                    "prompt_tokens": response.usage.input_tokens,
                    "completion_tokens": response.usage.output_tokens,
                }
            return LLMResponse(
                content=content,
                provider="anthropic",
                model=self.config.model,
                usage=usage,
                finish_reason=response.stop_reason or "",
                raw_response=response,
            )
        except Exception as e:
            error_str = str(e).lower()
            if "rate" in error_str and "limit" in error_str:
                raise LLMRateLimitError(provider="anthropic") from e
            if "timeout" in error_str or "timed out" in error_str:
                raise LLMTimeoutError(provider="anthropic") from e
            if "auth" in error_str or "api_key" in error_str or "401" in error_str:
                raise LLMAPIKeyError(provider="anthropic") from e
            raise LLMError(message=str(e), provider="anthropic") from e


class OpenAIProvider(BaseLLMProvider):
    def _initialize_client(self) -> None:
        try:
            import openai
            api_key = self.config.api_key or os.getenv("OPENAI_API_KEY")
            if api_key:
                kwargs: Dict[str, Any] = {"api_key": api_key}
                base_url = _sanitize_base_url(self.config.base_url)
                if base_url:
                    kwargs["base_url"] = base_url
                self._client = openai.AsyncOpenAI(**kwargs)
            else:
                self._client = None
        except ImportError:
            logger.warning("openai package not installed")
            self._client = None

    def is_available(self) -> bool:
        return self._client is not None

    async def chat(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        if not self._client:
            raise LLMAPIKeyError(provider="openai")

        openai_messages = []
        if system_prompt:
            openai_messages.append({"role": "system", "content": system_prompt})
        openai_messages.extend(messages)

        kwargs: Dict[str, Any] = {
            "model": self.config.model,
            "max_tokens": max_tokens or self.config.max_tokens,
            "temperature": temperature if temperature is not None else self.config.temperature,
            "messages": openai_messages,
        }

        try:
            response = await self._client.chat.completions.create(**kwargs)
            content = response.choices[0].message.content if response.choices else ""
            usage = {}
            if response.usage:
                usage = {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                }
            return LLMResponse(
                content=content,
                provider="openai",
                model=self.config.model,
                usage=usage,
                finish_reason=response.choices[0].finish_reason or "" if response.choices else "",
                raw_response=response,
            )
        except Exception as e:
            error_str = str(e).lower()
            if "rate" in error_str and "limit" in error_str:
                raise LLMRateLimitError(provider="openai") from e
            if "timeout" in error_str or "timed out" in error_str:
                raise LLMTimeoutError(provider="openai") from e
            if "auth" in error_str or "api_key" in error_str or "401" in error_str:
                raise LLMAPIKeyError(provider="openai") from e
            raise LLMError(message=str(e), provider="openai") from e


class DeepSeekProvider(BaseLLMProvider):
    def _initialize_client(self) -> None:
        try:
            import openai
            api_key = self.config.api_key or os.getenv("DEEPSEEK_API_KEY")
            if api_key:
                base_url = _sanitize_base_url(self.config.base_url) or "https://api.deepseek.com/v1"
                self._client = openai.AsyncOpenAI(
                    api_key=api_key,
                    base_url=base_url,
                )
            else:
                self._client = None
        except ImportError:
            logger.warning("openai package not installed (required for DeepSeek)")
            self._client = None

    def is_available(self) -> bool:
        return self._client is not None

    async def chat(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        if not self._client:
            raise LLMAPIKeyError(provider="deepseek")

        openai_messages = []
        if system_prompt:
            openai_messages.append({"role": "system", "content": system_prompt})
        openai_messages.extend(messages)

        kwargs: Dict[str, Any] = {
            "model": self.config.model,
            "max_tokens": max_tokens or self.config.max_tokens,
            "temperature": temperature if temperature is not None else self.config.temperature,
            "messages": openai_messages,
        }

        try:
            response = await self._client.chat.completions.create(**kwargs)
            content = response.choices[0].message.content if response.choices else ""
            usage = {}
            if response.usage:
                usage = {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                }
            return LLMResponse(
                content=content,
                provider="deepseek",
                model=self.config.model,
                usage=usage,
                finish_reason=response.choices[0].finish_reason or "" if response.choices else "",
                raw_response=response,
            )
        except Exception as e:
            error_str = str(e).lower()
            if "rate" in error_str and "limit" in error_str:
                raise LLMRateLimitError(provider="deepseek") from e
            if "timeout" in error_str or "timed out" in error_str:
                raise LLMTimeoutError(provider="deepseek") from e
            if "auth" in error_str or "api_key" in error_str or "401" in error_str:
                raise LLMAPIKeyError(provider="deepseek") from e
            raise LLMError(message=str(e), provider="deepseek") from e


class LLMProviderFactory:
    _providers: Dict[str, type] = {
        "anthropic": AnthropicProvider,
        "openai": OpenAIProvider,
        "deepseek": DeepSeekProvider,
    }

    @classmethod
    def create(cls, config: LLMConfig) -> BaseLLMProvider:
        provider_class = cls._providers.get(config.provider.lower())
        if not provider_class:
            raise LLMError(
                message=f"Unknown LLM provider: {config.provider}",
                provider=config.provider,
            )
        return provider_class(config)

    @classmethod
    def register_provider(cls, name: str, provider_class: type):
        cls._providers[name.lower()] = provider_class


class LLMManager:
    def __init__(self, primary_config: LLMConfig, fallback_config: Optional[LLMConfig] = None):
        self.primary = LLMProviderFactory.create(primary_config)
        self.fallback = LLMProviderFactory.create(fallback_config) if fallback_config else None
        self._usage_log: List[Dict[str, Any]] = []

    async def chat(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> LLMResponse:
        if self.primary.is_available():
            try:
                response = await self._retry_with_backoff(
                    self.primary.chat, messages, system_prompt, temperature, max_tokens
                )
                self._log_usage(response)
                return response
            except (LLMAPIKeyError, LLMError) as e:
                logger.warning(f"Primary provider ({self.primary.config.provider}) failed: {e}")
                if self.fallback and self.fallback.is_available():
                    logger.info(f"Falling back to {self.fallback.config.provider}")
                    response = await self._retry_with_backoff(
                        self.fallback.chat, messages, system_prompt, temperature, max_tokens
                    )
                    self._log_usage(response)
                    return response
                raise
        elif self.fallback and self.fallback.is_available():
            response = await self._retry_with_backoff(
                self.fallback.chat, messages, system_prompt, temperature, max_tokens
            )
            self._log_usage(response)
            return response
        else:
            raise LLMError(message="No LLM provider available. Configure ANTHROPIC_API_KEY, OPENAI_API_KEY, or DEEPSEEK_API_KEY.")

    async def chat_with_json(
        self,
        messages: List[Dict[str, str]],
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
    ) -> Dict[str, Any]:
        response = await self.chat(messages, system_prompt, temperature)
        return self.primary._parse_json_response(response.content)

    async def _retry_with_backoff(
        self,
        func,
        *args,
        max_retries: int = 3,
        base_delay: float = 1.0,
    ) -> Any:
        last_error = None
        for attempt in range(max_retries + 1):
            try:
                return await func(*args)
            except LLMRateLimitError as e:
                last_error = e
                delay = base_delay * (2 ** attempt)
                if e.retry_after:
                    delay = max(delay, e.retry_after)
                logger.warning(f"Rate limited, retrying in {delay}s (attempt {attempt + 1})")
                await asyncio.sleep(delay)
            except (LLMTimeoutError, LLMError) as e:
                last_error = e
                if attempt < max_retries:
                    delay = base_delay * (2 ** attempt)
                    logger.warning(f"LLM error, retrying in {delay}s (attempt {attempt + 1}): {e}")
                    await asyncio.sleep(delay)
                else:
                    raise
            except Exception as e:
                raise LLMError(message=str(e), provider="unknown") from e
        raise last_error

    def _log_usage(self, response: LLMResponse) -> None:
        self._usage_log.append({
            "provider": response.provider,
            "model": response.model,
            "usage": response.usage,
            "timestamp": datetime.utcnow().isoformat(),
        })

    def get_usage_stats(self) -> Dict[str, Any]:
        total_prompt = sum(log["usage"].get("prompt_tokens", 0) for log in self._usage_log)
        total_completion = sum(log["usage"].get("completion_tokens", 0) for log in self._usage_log)
        return {
            "total_requests": len(self._usage_log),
            "total_prompt_tokens": total_prompt,
            "total_completion_tokens": total_completion,
            "total_tokens": total_prompt + total_completion,
        }


def create_llm_manager_from_env() -> LLMManager:
    from core.config_manager import get_config_manager
    cfg = get_config_manager()

    primary_provider = cfg.get_primary_provider()
    provider_conf = cfg.get_model_config(primary_provider)
    primary_config = LLMConfig(
        provider=primary_provider,
        model=provider_conf.get("model", _default_model(primary_provider)),
        max_tokens=provider_conf.get("max_tokens", 4096),
        temperature=provider_conf.get("temperature", 0.3),
        api_key=cfg.get_api_key(primary_provider),
        base_url=provider_conf.get("base_url"),
    )

    fallback_config = None
    fallback_provider = _detect_fallback(primary_provider)
    if fallback_provider:
        fb_conf = cfg.get_model_config(fallback_provider)
        fallback_config = LLMConfig(
            provider=fallback_provider,
            model=fb_conf.get("model", _default_model(fallback_provider)),
            max_tokens=fb_conf.get("max_tokens", 4096),
            temperature=fb_conf.get("temperature", 0.3),
            api_key=cfg.get_api_key(fallback_provider),
            base_url=fb_conf.get("base_url"),
        )

    return LLMManager(primary_config, fallback_config)


def _default_model(provider: str) -> str:
    defaults = {
        "anthropic": "claude-3-5-sonnet-20241022",
        "openai": "gpt-4-turbo-preview",
        "deepseek": "deepseek-coder",
    }
    return defaults.get(provider, "gpt-4-turbo-preview")


def _detect_fallback(primary: str) -> Optional[str]:
    from core.config_manager import get_config_manager
    cfg = get_config_manager()
    fallback_order = {
        "anthropic": ["openai", "deepseek"],
        "openai": ["anthropic", "deepseek"],
        "deepseek": ["anthropic", "openai"],
    }
    for candidate in fallback_order.get(primary, []):
        if cfg.get_api_key(candidate):
            return candidate
    return None
