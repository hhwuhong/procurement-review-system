from __future__ import annotations

import re
from urllib.parse import urlparse, urlunparse


DEFAULT_LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_LLM_CHAT_COMPLETIONS_PATH = "/chat/completions"
DEFAULT_LLM_MODEL = "Qwen3.6"
DEFAULT_LLM_MAX_TOKENS = 1000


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
