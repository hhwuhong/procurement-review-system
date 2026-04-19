from __future__ import annotations

from typing import Any, Dict, Optional

from flask import current_app

from app.extensions import db
from app.models import LLMConfig, User
from app.services.log_service import LogService
from app.utils.llm import (
    DEFAULT_LLM_BASE_URL,
    DEFAULT_LLM_MAX_TOKENS,
    DEFAULT_LLM_MODEL,
    MAX_LLM_MAX_TOKENS,
    normalize_model_name,
    normalize_max_tokens,
    resolve_chat_completions_url,
    validate_api_key_format,
)


class LLMConfigService:
    DEFAULT_PROVIDER = "阿里云 DashScope Compatible"

    @staticmethod
    def list_configs(include_deleted: bool = False):
        query = LLMConfig.query
        if not include_deleted:
            query = query.filter_by(is_deleted=False)
        return query.order_by(LLMConfig.enabled.desc(), LLMConfig.updated_at.desc(), LLMConfig.id.desc())

    @staticmethod
    def get_config(config_id: int) -> Optional[LLMConfig]:
        return LLMConfig.query.filter_by(id=config_id, is_deleted=False).first()

    @staticmethod
    def get_active_config() -> Optional[LLMConfig]:
        return (
            LLMConfig.query.filter_by(enabled=True, is_deleted=False)
            .order_by(LLMConfig.updated_at.desc(), LLMConfig.id.desc())
            .first()
        )

    @staticmethod
    def create_config(data, operator_id: int) -> LLMConfig:
        payload = LLMConfigService._validate_payload(data, is_create=True)
        config = LLMConfig(**payload)
        config.created_by = operator_id
        config.updated_by = operator_id
        db.session.add(config)
        db.session.flush()
        if config.enabled:
            LLMConfigService._set_enabled_config(config.id)
        db.session.commit()
        LLMConfigService._record_operation(operator_id, "新增配置", config, "新增大模型配置成功")
        return config

    @staticmethod
    def update_config(config_id: int, data, operator_id: int) -> LLMConfig:
        config = LLMConfigService.get_config(config_id)
        if not config:
            raise ValueError("大模型配置不存在。")
        payload = LLMConfigService._validate_payload(data, is_create=False, existing=config)
        for key, value in payload.items():
            setattr(config, key, value)
        config.updated_by = operator_id
        db.session.add(config)
        db.session.flush()
        if config.enabled:
            LLMConfigService._set_enabled_config(config.id)
        db.session.commit()
        LLMConfigService._record_operation(operator_id, "编辑配置", config, "编辑大模型配置成功")
        return config

    @staticmethod
    def enable_config(config_id: int, operator_id: int) -> LLMConfig:
        config = LLMConfigService.get_config(config_id)
        if not config:
            raise ValueError("大模型配置不存在。")
        LLMConfigService._set_enabled_config(config.id)
        config.updated_by = operator_id
        db.session.add(config)
        db.session.commit()
        LLMConfigService._record_operation(operator_id, "启用配置", config, "启用大模型配置成功")
        return config

    @staticmethod
    def disable_config(config_id: int, operator_id: int) -> LLMConfig:
        config = LLMConfigService.get_config(config_id)
        if not config:
            raise ValueError("大模型配置不存在。")
        config.enabled = False
        config.updated_by = operator_id
        db.session.add(config)
        db.session.commit()
        LLMConfigService._record_operation(operator_id, "停用配置", config, "已停用大模型配置，当前系统可能没有启用模型")
        return config

    @staticmethod
    def delete_config(config_id: int, operator_id: int) -> None:
        config = LLMConfigService.get_config(config_id)
        if not config:
            raise ValueError("大模型配置不存在。")
        if config.enabled:
            raise ValueError("启用中的大模型配置不可直接删除，请先停用后再删除。")
        config.is_deleted = True
        config.updated_by = operator_id
        db.session.add(config)
        db.session.commit()
        LLMConfigService._record_operation(operator_id, "删除配置", config, "删除大模型配置成功")

    @staticmethod
    def get_runtime_config() -> Dict[str, Any]:
        active = None
        try:
            active = LLMConfigService.get_active_config()
        except Exception:  # noqa: BLE001
            current_app.logger.warning("读取数据库大模型配置失败。", exc_info=True)

        if active:
            raw_base_url = (active.base_url or "").strip()
            return {
                "source": "database",
                "name": active.name,
                "provider_name": active.provider_name or LLMConfigService.DEFAULT_PROVIDER,
                "raw_base_url": raw_base_url,
                "base_url": raw_base_url,
                "request_url": resolve_chat_completions_url(raw_base_url),
                "api_key": active.api_key or "",
                "api_key_source": "database",
                "model": normalize_model_name(active.model or DEFAULT_LLM_MODEL),
                "timeout": active.timeout or 60,
                "max_tokens": normalize_max_tokens(active.max_tokens or DEFAULT_LLM_MAX_TOKENS),
                "temperature": active.temperature if active.temperature is not None else 0.2,
            }
        raise RuntimeError("当前未配置启用中的大模型配置，请先在页面中录入并启用数据库配置。")

    @staticmethod
    def _validate_payload(data, is_create: bool, existing: Optional[LLMConfig] = None) -> Dict[str, Any]:
        name = (data.get("name") or "").strip()
        provider_name = (data.get("provider_name") or LLMConfigService.DEFAULT_PROVIDER).strip() or LLMConfigService.DEFAULT_PROVIDER
        base_url = (data.get("base_url") or DEFAULT_LLM_BASE_URL).strip()
        api_key = (data.get("api_key") or "").strip()
        model = normalize_model_name((data.get("model") or DEFAULT_LLM_MODEL).strip())
        remarks = (data.get("remarks") or "").strip()
        enabled = str(data.get("enabled", "")).lower() in {"1", "true", "on", "yes"}

        timeout_raw = (data.get("timeout") or "").strip()
        max_tokens_raw = (data.get("max_tokens") or "").strip()
        temperature_raw = (data.get("temperature") or "").strip()

        if not name:
            raise ValueError("配置名称不能为空。")
        if not base_url:
            raise ValueError("接口地址不能为空。")
        if not model:
            raise ValueError("模型编码不能为空。")
        if is_create and not api_key:
            raise ValueError("新增配置时必须填写 API Key。")
        if api_key:
            key_validation = validate_api_key_format(api_key)
            api_key = key_validation["normalized_key"]

        timeout = 60
        if timeout_raw:
            try:
                timeout = int(timeout_raw)
            except ValueError as exc:
                raise ValueError("超时时间必须为正整数。") from exc
            if timeout <= 0:
                raise ValueError("超时时间必须为正整数。")

        max_tokens = DEFAULT_LLM_MAX_TOKENS
        if max_tokens_raw:
            try:
                max_tokens = int(max_tokens_raw)
            except ValueError as exc:
                raise ValueError("max_tokens 必须为正整数。") from exc
            if max_tokens <= 0:
                raise ValueError("max_tokens 必须为正整数。")
            if max_tokens > MAX_LLM_MAX_TOKENS:
                raise ValueError(f"max_tokens 不能超过 {MAX_LLM_MAX_TOKENS}。")
        max_tokens = normalize_max_tokens(max_tokens)

        temperature = 0.2
        if temperature_raw:
            try:
                temperature = float(temperature_raw)
            except ValueError as exc:
                raise ValueError("temperature 必须为合法数字。") from exc
            if temperature < 0 or temperature > 2:
                raise ValueError("temperature 建议在 0 到 2 之间。")

        duplicate_query = LLMConfig.query.filter(LLMConfig.name == name, LLMConfig.is_deleted.is_(False))
        if existing:
            duplicate_query = duplicate_query.filter(LLMConfig.id != existing.id)
        if duplicate_query.first():
            raise ValueError("配置名称已存在，请更换后再保存。")

        payload = {
            "name": name,
            "provider_name": provider_name,
            "base_url": base_url,
            "model": model,
            "enabled": enabled,
            "timeout": timeout,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "remarks": remarks,
        }
        if api_key:
            payload["api_key"] = api_key
        elif existing:
            payload["api_key"] = existing.api_key
        return payload

    @staticmethod
    def _set_enabled_config(config_id: int) -> None:
        configs = LLMConfig.query.filter_by(is_deleted=False).all()
        for item in configs:
            item.enabled = item.id == config_id
            db.session.add(item)

    @staticmethod
    def _record_operation(operator_id: int, action_type: str, config: LLMConfig, result: str) -> None:
        operator = db.session.get(User, operator_id)
        key_summary = config.masked_api_key if config.api_key else "未配置"
        LogService.record_operation(
            user=operator,
            action_type=action_type,
            module="大模型配置",
            summary=f"{result}：{config.name}，模型={config.model}，接口地址={config.base_url}，max_tokens={config.max_tokens or DEFAULT_LLM_MAX_TOKENS}，Key={key_summary}",
        )
