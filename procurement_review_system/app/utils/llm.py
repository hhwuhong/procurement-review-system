from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse


DEFAULT_LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_LLM_CHAT_COMPLETIONS_PATH = "/chat/completions"
DEFAULT_LLM_MODEL = "qwen3.6-plus"
DEFAULT_LLM_MAX_TOKENS = 1000
MAX_LLM_MAX_TOKENS = 65536

MODEL_NAME_ALIASES = {
    "qwen3.6": "qwen3.6-plus",
    "qwen-3.6": "qwen3.6-plus",
    "qwen 3.6": "qwen3.6-plus",
    "qwen3.5": "qwen3.5-plus",
    "qwen-3.5": "qwen3.5-plus",
    "qwen 3.5": "qwen3.5-plus",
}


def resolve_chat_completions_url(base_url: str) -> str:
    """将配置页填写的 Base URL 解析为真正的 chat/completions 请求地址。

    兼容两类输入：
    1. 已经填写到具体 endpoint，例如 `.../chat/completions`
    2. SDK 风格 base_url，例如 `.../compatible-mode/v1` 或 `.../v1`
    """

    normalized = (base_url or "").strip()
    if not normalized:
        return ""

    parsed = urlparse(normalized)
    path = (parsed.path or "").rstrip("/")
    if not path:
        return normalized.rstrip("/")

    if path.endswith("/chat/completions"):
        return normalized.rstrip("/")

    # 兼容 OpenAI/DashScope 常见 base_url 填法，自动补齐为 HTTP endpoint。
    if path.endswith("/v1") or path.endswith("/compatible-mode/v1"):
        new_path = f"{path}{DEFAULT_LLM_CHAT_COMPLETIONS_PATH}"
        return urlunparse(parsed._replace(path=new_path))

    return normalized.rstrip("/")


def normalize_model_name(model_name: str) -> str:
    """将管理员填写的模型名规范为兼容接口可识别的 model id。"""

    normalized = (model_name or "").strip()
    if not normalized:
        return ""
    alias_key = normalized.casefold().replace("_", "-")
    return MODEL_NAME_ALIASES.get(alias_key, normalized)


def normalize_max_tokens(max_tokens: int | None, *, default: int = DEFAULT_LLM_MAX_TOKENS) -> int:
    """将 max_tokens 规范到兼容接口允许的区间内。"""

    try:
        value = int(max_tokens)
    except (TypeError, ValueError):
        value = int(default)
    if value < 1:
        return 1
    if value > MAX_LLM_MAX_TOKENS:
        return MAX_LLM_MAX_TOKENS
    return value


def validate_api_key_format(api_key: str) -> dict:
    normalized_key = (api_key or "").strip()
    warnings = []
    if not normalized_key:
        raise ValueError("API Key 不能为空。")
    if normalized_key.lower().startswith("bearer "):
        raise ValueError("API Key 不应包含 Bearer 前缀，请仅填写密钥本身。")
    if re.search(r"\s", normalized_key):
        raise ValueError("API Key 不能包含空格、换行或制表符。")
    if len(normalized_key) < 16:
        raise ValueError("API Key 长度异常，请检查是否粘贴完整。")
    if not normalized_key.startswith("sk-"):
        warnings.append("当前 API Key 未以 sk- 开头，请确认是否为 DashScope 兼容密钥。")
    return {
        "normalized_key": normalized_key,
        "warnings": warnings,
    }
