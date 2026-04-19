from __future__ import annotations

import re


DEFAULT_LLM_BASE_URL = "https://coding.dashscope.aliyuncs.com/v1/chat/completions"
DEFAULT_LLM_MODEL = "Qwen3.6"
DEFAULT_LLM_MAX_TOKENS = 1000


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
