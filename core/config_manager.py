import os
import yaml
import logging
from typing import Dict, Any, Optional, List

logger = logging.getLogger(__name__)

CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.yaml")

SUPPORTED_PROVIDERS = {
    "anthropic": {
        "name": "Anthropic",
        "description": "Claude 系列模型，擅长代码分析与推理",
        "models": ["claude-sonnet-4-20250514", "claude-3-5-sonnet-20241022", "claude-3-opus-20240229", "claude-3-haiku-20240307"],
        "default_base_url": "https://api.anthropic.com",
        "env_key": "ANTHROPIC_API_KEY",
        "icon": "anthropic",
    },
    "openai": {
        "name": "OpenAI",
        "description": "GPT 系列模型，通用能力出色",
        "models": ["gpt-4o", "gpt-4-turbo-preview", "gpt-4", "gpt-4o-mini", "gpt-3.5-turbo"],
        "default_base_url": "https://api.openai.com/v1",
        "env_key": "OPENAI_API_KEY",
        "icon": "openai",
    },
    "deepseek": {
        "name": "DeepSeek",
        "description": "DeepSeek 代码模型，性价比高",
        "models": ["deepseek-coder", "deepseek-chat", "deepseek-reasoner"],
        "default_base_url": "https://api.deepseek.com",
        "env_key": "DEEPSEEK_API_KEY",
        "icon": "deepseek",
    },
}

DEFAULT_CONFIG = {
    "anthropic": {
        "model": "claude-sonnet-4-20250514",
        "max_tokens": 4096,
        "temperature": 0.3,
        "base_url": "https://api.anthropic.com",
        "enabled": True,
    },
    "openai": {
        "model": "gpt-4o",
        "max_tokens": 4096,
        "temperature": 0.3,
        "base_url": "https://api.openai.com/v1",
        "enabled": True,
    },
    "deepseek": {
        "model": "deepseek-coder",
        "max_tokens": 4096,
        "temperature": 0.3,
        "base_url": "https://api.deepseek.com",
        "enabled": True,
    },
    "agents": {"max_concurrent": 5, "timeout_seconds": 300, "retry_attempts": 3},
    "review": {
        "max_file_size_kb": 512,
        "supported_languages": ["python", "javascript", "typescript", "java", "go", "rust", "cpp", "c"],
        "exclude_patterns": ["*.min.js", "*.map.js", "**/node_modules/**", "**/__pycache__/**", "**/dist/**"],
    },
}


class ConfigManager:
    _instance: Optional["ConfigManager"] = None

    def __init__(self):
        self._config: Dict[str, Any] = {}
        self.load()

    @classmethod
    def get_instance(cls) -> "ConfigManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def load(self) -> Dict[str, Any]:
        try:
            if os.path.isfile(CONFIG_PATH):
                with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                    self._config = yaml.safe_load(f) or {}
            else:
                self._config = {}
                self.save()
        except Exception as e:
            logger.error(f"Failed to load config.yaml: {e}")
            self._config = {}
        return self._config

    def save(self) -> None:
        try:
            with open(CONFIG_PATH, "w", encoding="utf-8") as f:
                yaml.dump(self._config, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
            logger.info("config.yaml saved")
        except Exception as e:
            logger.error(f"Failed to save config.yaml: {e}")
            raise

    def get(self, key: str, default: Any = None) -> Any:
        return self._config.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._config[key] = value

    def get_model_config(self, provider: str) -> Dict[str, Any]:
        cfg = self._config.get(provider, {})
        defaults = DEFAULT_CONFIG.get(provider, {})
        merged = {**defaults, **cfg}
        return merged

    def set_model_config(self, provider: str, **kwargs) -> None:
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError(f"Unsupported provider: {provider}")
        current = self._config.get(provider, {**DEFAULT_CONFIG.get(provider, {})})
        for k, v in kwargs.items():
            if v is not None:
                current[k] = v
        self._config[provider] = current
        self.save()

    def get_primary_provider(self) -> str:
        if self._config.get("primary_provider"):
            return self._config["primary_provider"]
        if os.getenv("ANTHROPIC_API_KEY"):
            return "anthropic"
        if os.getenv("OPENAI_API_KEY"):
            return "openai"
        if os.getenv("DEEPSEEK_API_KEY"):
            return "deepseek"
        return "anthropic"

    def set_primary_provider(self, provider: str) -> None:
        if provider not in SUPPORTED_PROVIDERS:
            raise ValueError(f"Unsupported provider: {provider}")
        self._config["primary_provider"] = provider
        self.save()

    def get_api_key(self, provider: str) -> Optional[str]:
        cfg = self._config.get(provider, {})
        stored_key = cfg.get("api_key")
        if stored_key:
            return stored_key
        env_key = SUPPORTED_PROVIDERS.get(provider, {}).get("env_key", "")
        return os.getenv(env_key)

    def mask_key(self, key: Optional[str]) -> str:
        if not key:
            return ""
        if len(key) <= 8:
            return "****"
        return key[:4] + "****" + key[-4:]

    def get_all_configs(self) -> Dict[str, Any]:
        result = {}
        for provider, info in SUPPORTED_PROVIDERS.items():
            cfg = self.get_model_config(provider)
            raw_key = self.get_api_key(provider)
            result[provider] = {
                "name": info["name"],
                "description": info["description"],
                "icon": info["icon"],
                "model": cfg.get("model", info["models"][0]),
                "max_tokens": cfg.get("max_tokens", 4096),
                "temperature": cfg.get("temperature", 0.3),
                "base_url": cfg.get("base_url", info["default_base_url"]),
                "enabled": cfg.get("enabled", True),
                "available_models": info["models"],
                "has_api_key": bool(raw_key),
                "api_key_masked": self.mask_key(raw_key),
                "is_primary": provider == self.get_primary_provider(),
            }
        return result

    def get_agents_config(self) -> Dict[str, Any]:
        return self._config.get("agents", DEFAULT_CONFIG["agents"])

    def get_review_config(self) -> Dict[str, Any]:
        return self._config.get("review", DEFAULT_CONFIG["review"])


def get_config_manager() -> ConfigManager:
    return ConfigManager.get_instance()
