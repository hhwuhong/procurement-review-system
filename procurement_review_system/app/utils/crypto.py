from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken
from flask import current_app


def _get_fernet() -> Fernet:
    secret = (current_app.config.get("SECRET_KEY") or "").strip()
    if not secret:
        raise RuntimeError("系统未配置 SECRET_KEY，无法加密或解密大模型 API Key。")
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_text(plain_text: str) -> str:
    value = (plain_text or "").strip()
    if not value:
        raise ValueError("待加密内容不能为空。")
    return _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_text(cipher_text: str) -> str:
    value = (cipher_text or "").strip()
    if not value:
        return ""
    try:
        return _get_fernet().decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("大模型 API Key 解密失败，请检查 SECRET_KEY 是否变更或历史数据是否损坏。") from exc


def looks_like_encrypted_token(value: str) -> bool:
    raw = (value or "").strip()
    return raw.startswith("gAAAAA")
