import json
import re
import time
from typing import Any, Dict, List, Optional

import requests
from flask import current_app

from app.services.llm_config_service import LLMConfigService
from app.services.log_service import LogService
from app.utils.llm import (
    DEFAULT_LLM_MAX_TOKENS,
    DEFAULT_LLM_MODEL,
    MAX_LLM_MAX_TOKENS,
    normalize_max_tokens,
    resolve_chat_completions_url,
    validate_api_key_format,
)


class LLMClient:
    """兼容 OpenAI 风格接口的通用客户端。"""

    REQUEST_MODE_PROFILES = {
        "AI初步评审": {"max_tokens_cap": 3200, "timeout_floor": 180, "timeout_retry_max_tokens": 1600},
        "AI评审": {"max_tokens_cap": 6000, "timeout_floor": 120, "timeout_retry_max_tokens": 3000},
        "AI复审": {"max_tokens_cap": 6000, "timeout_floor": 120, "timeout_retry_max_tokens": 3000},
        "DashScope开发联调": {"max_tokens_cap": 512, "timeout_floor": 30, "timeout_retry_max_tokens": 256},
        "鉴权诊断": {"max_tokens_cap": 256, "timeout_floor": 30, "timeout_retry_max_tokens": 128},
    }

    def __init__(self):
        runtime_config = LLMConfigService.get_runtime_config()
        self.config_source = runtime_config.get("source", "database")
        self.config_name = runtime_config.get("name", "默认配置")
        self.raw_base_url = runtime_config.get("raw_base_url", "") or runtime_config.get("base_url", "") or ""
        self.base_url = runtime_config.get("base_url", "") or ""
        self.request_url = runtime_config.get("request_url", "") or ""
        self.api_key = runtime_config.get("api_key", "") or ""
        self.api_key_source = runtime_config.get("api_key_source", runtime_config.get("source", "database"))
        self.model = runtime_config.get("model", "") or DEFAULT_LLM_MODEL
        self.timeout = runtime_config.get("timeout", 60) or 60
        self.max_tokens = normalize_max_tokens(runtime_config.get("max_tokens", DEFAULT_LLM_MAX_TOKENS))
        self.temperature = runtime_config.get("temperature", 0.2)
        self.auth_retry_count = 1
        self.network_retry_count = 2
        self.timeout_retry_count = 1

    @property
    def enabled(self) -> bool:
        return bool(self.request_url and self.api_key and self.model)

    @property
    def mock_enabled(self) -> bool:
        return bool(current_app.config.get("LLM_MOCK_ENABLED", True))

    def chat(self, system_prompt: str, user_prompt: str, *, request_mode: str = "通用对话", expect_json: bool = False):
        if not self.enabled:
            if self.mock_enabled:
                mock_result = self._mock_pre_review_result(user_prompt) if self._is_pre_review_prompt(system_prompt, user_prompt) else self._mock_review_result(user_prompt)
                content = json.dumps(mock_result, ensure_ascii=False)
                LogService.record_llm_call(
                    self.model or "mock-review-model",
                    user_prompt[:300],
                    content[:300],
                    True,
                    1,
                    error_message="未配置可用大模型，已使用 mock 模式返回演示结果。",
                    request_mode=request_mode,
                    max_tokens=self.max_tokens,
                    timeout=self.timeout,
                    api_key_summary=self._masked_api_key(),
                )
                return content
            raise RuntimeError("当前未配置可用大模型，请联系系统管理员在页面中完成大模型配置并启用。")

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        request_strategy = self._resolve_request_strategy(request_mode)
        payload = self.build_chat_payload(
            messages,
            self.model,
            request_strategy["max_tokens"],
            temperature=self.temperature,
            expect_json=expect_json,
        )
        self._validate_api_key_or_raise()
        headers = self._build_headers(self.api_key)
        start = time.time()
        request_summary = self._build_request_summary(messages, payload, request_mode=request_mode)
        effective_request_url = self._get_request_url_or_raise()
        effective_timeout = request_strategy["timeout"]
        api_key_summary = self._masked_api_key(self.api_key)
        response_summary = ""
        try:
            current_app.logger.info(
                "[LLM请求] source=%s config=%s mode=%s raw_base_url=%s request_url=%s model=%s max_tokens=%s timeout=%s key_source=%s key=%s payload=%s",
                self.config_source,
                self.config_name,
                request_mode,
                self.raw_base_url,
                effective_request_url,
                self.model,
                payload.get("max_tokens"),
                effective_timeout,
                self.api_key_source,
                api_key_summary,
                self._summarize_content(payload),
            )
            response_info = self.send_chat_completion_request(
                effective_request_url,
                headers=headers,
                payload=payload,
                timeout=effective_timeout,
                request_mode=request_mode,
                timeout_retry_max_tokens=request_strategy["timeout_retry_max_tokens"],
            )
            api_key_summary = self._masked_api_key(self.api_key)
            data = response_info["data"]
            status_code = response_info["status_code"]
            response_summary = self._build_response_summary(
                data,
                status_code=status_code,
                body_preview=response_info.get("body_preview", ""),
            )
            content = self.parse_chat_completion_response(data, status_code=status_code)
            duration = int((time.time() - start) * 1000)
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                True,
                duration,
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            return content
        except requests.Timeout as exc:
            duration = int((time.time() - start) * 1000)
            message = "大模型服务请求超时，请检查网络连通性、超时时间配置或稍后重试。"
            api_key_summary = self._masked_api_key(self.api_key)
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM请求超时] source=%s config=%s mode=%s request_url=%s timeout=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                effective_request_url,
                effective_timeout,
                str(exc),
            )
            raise RuntimeError(message) from exc
        except requests.ConnectionError as exc:
            duration = int((time.time() - start) * 1000)
            message = "大模型服务连接失败，请检查 Base URL、网络代理或 DNS 配置。"
            api_key_summary = self._masked_api_key(self.api_key)
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM连接失败] source=%s config=%s mode=%s request_url=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                effective_request_url,
                str(exc),
            )
            raise RuntimeError(message) from exc
        except requests.HTTPError as exc:
            duration = int((time.time() - start) * 1000)
            message = self._build_request_error_message(exc, effective_request_url)
            api_key_summary = self._masked_api_key(self.api_key)
            if getattr(getattr(exc, "response", None), "status_code", None) in {401, 403}:
                self._emit_auth_failure_alert(exc, effective_request_url)
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary or self._extract_http_error_response_preview(exc),
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM请求失败] source=%s config=%s mode=%s raw_base_url=%s request_url=%s model=%s max_tokens=%s timeout=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                self.raw_base_url,
                effective_request_url,
                self.model,
                payload.get("max_tokens"),
                effective_timeout,
                message,
            )
            raise RuntimeError(message) from exc
        except requests.RequestException as exc:
            duration = int((time.time() - start) * 1000)
            message = f"大模型服务请求失败：{exc}"
            api_key_summary = self._masked_api_key(self.api_key)
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM请求异常] source=%s config=%s mode=%s request_url=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                effective_request_url,
                str(exc),
            )
            raise RuntimeError(message) from exc
        except Exception as exc:  # noqa: BLE001
            duration = int((time.time() - start) * 1000)
            message = str(exc)
            api_key_summary = self._masked_api_key(self.api_key)
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM请求失败] source=%s config=%s mode=%s raw_base_url=%s request_url=%s model=%s max_tokens=%s timeout=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                self.raw_base_url,
                effective_request_url,
                self.model,
                payload.get("max_tokens"),
                effective_timeout,
                message,
            )
            raise

    def review_text(self, system_prompt: str, user_prompt: str, *, request_mode: str = "智能评审"):
        response_text = self.chat(system_prompt, user_prompt, request_mode=request_mode, expect_json=True)
        return self.parse_json_response(response_text)

    def review_text_stream(self, system_prompt: str, user_prompt: str, *, request_mode: str = "智能评审"):
        response_text = yield from self.chat_stream(
            system_prompt,
            user_prompt,
            request_mode=request_mode,
            expect_json=True,
        )
        return self.parse_json_response(response_text)

    def chat_stream(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        request_mode: str = "通用对话",
        expect_json: bool = False,
    ):
        if not self.enabled:
            if self.mock_enabled:
                mock_result = (
                    self._mock_pre_review_result(user_prompt)
                    if self._is_pre_review_prompt(system_prompt, user_prompt)
                    else self._mock_review_result(user_prompt)
                )
                content = json.dumps(mock_result, ensure_ascii=False, indent=2)
                for chunk in self._split_stream_text(content):
                    yield chunk
                LogService.record_llm_call(
                    self.model or "mock-review-model",
                    user_prompt[:300],
                    json.dumps({"streamed": True, "content_preview": content[:300]}, ensure_ascii=False),
                    True,
                    1,
                    error_message="未配置可用大模型，已使用 mock 模式返回演示结果。",
                    request_mode=request_mode,
                    max_tokens=self.max_tokens,
                    timeout=self.timeout,
                    api_key_summary=self._masked_api_key(),
                )
                return content
            raise RuntimeError("当前未配置可用大模型，请联系系统管理员在页面中完成大模型配置并启用。")

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        request_strategy = self._resolve_request_strategy(request_mode)
        payload = self.build_chat_payload(
            messages,
            self.model,
            request_strategy["max_tokens"],
            temperature=self.temperature,
            expect_json=expect_json,
            stream=True,
        )
        self._validate_api_key_or_raise()
        headers = self._build_headers(self.api_key)
        start = time.time()
        request_summary = self._build_request_summary(messages, payload, request_mode=request_mode)
        effective_request_url = self._get_request_url_or_raise()
        effective_timeout = request_strategy["timeout"]
        api_key_summary = self._masked_api_key(self.api_key)
        response_summary = ""
        streamed_content = ""
        try:
            current_app.logger.info(
                "[LLM流式请求] source=%s config=%s mode=%s raw_base_url=%s request_url=%s model=%s max_tokens=%s timeout=%s key_source=%s key=%s payload=%s",
                self.config_source,
                self.config_name,
                request_mode,
                self.raw_base_url,
                effective_request_url,
                self.model,
                payload.get("max_tokens"),
                effective_timeout,
                self.api_key_source,
                api_key_summary,
                self._summarize_content(payload),
            )
            streamed_content = yield from self.send_streaming_chat_completion_request(
                effective_request_url,
                headers=headers,
                payload=payload,
                timeout=effective_timeout,
                request_mode=request_mode,
                timeout_retry_max_tokens=request_strategy["timeout_retry_max_tokens"],
            )
            duration = int((time.time() - start) * 1000)
            response_summary = json.dumps(
                {
                    "streamed": True,
                    "content_preview": streamed_content[:500],
                    "content_length": len(streamed_content),
                },
                ensure_ascii=False,
            )
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                True,
                duration,
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            return streamed_content
        except requests.Timeout as exc:
            duration = int((time.time() - start) * 1000)
            message = "大模型服务请求超时，请检查网络连通性、超时时间配置或稍后重试。"
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM流式请求超时] source=%s config=%s mode=%s request_url=%s timeout=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                effective_request_url,
                effective_timeout,
                str(exc),
            )
            raise RuntimeError(message) from exc
        except requests.ConnectionError as exc:
            duration = int((time.time() - start) * 1000)
            message = "大模型服务连接失败，请检查 Base URL、网络代理或 DNS 配置。"
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM流式连接失败] source=%s config=%s mode=%s request_url=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                effective_request_url,
                str(exc),
            )
            raise RuntimeError(message) from exc
        except requests.HTTPError as exc:
            duration = int((time.time() - start) * 1000)
            message = self._build_request_error_message(exc, effective_request_url)
            if getattr(getattr(exc, "response", None), "status_code", None) in {401, 403}:
                self._emit_auth_failure_alert(exc, effective_request_url)
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary or self._extract_http_error_response_preview(exc),
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM流式请求失败] source=%s config=%s mode=%s raw_base_url=%s request_url=%s model=%s max_tokens=%s timeout=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                self.raw_base_url,
                effective_request_url,
                self.model,
                payload.get("max_tokens"),
                effective_timeout,
                message,
            )
            raise RuntimeError(message) from exc
        except requests.RequestException as exc:
            duration = int((time.time() - start) * 1000)
            message = f"大模型服务请求失败：{exc}"
            LogService.record_llm_call(
                self.model,
                request_summary,
                response_summary,
                False,
                duration,
                error_message=message[:500],
                base_url=self.raw_base_url,
                request_url=effective_request_url,
                config_source=self.config_source,
                config_name=self.config_name,
                request_mode=request_mode,
                max_tokens=payload.get("max_tokens"),
                timeout=effective_timeout,
                api_key_summary=api_key_summary,
            )
            current_app.logger.warning(
                "[LLM流式请求异常] source=%s config=%s mode=%s request_url=%s error=%s",
                self.config_source,
                self.config_name,
                request_mode,
                effective_request_url,
                str(exc),
            )
            raise RuntimeError(message) from exc

    def build_chat_payload(
        self,
        messages,
        model: str,
        max_tokens: int,
        temperature=None,
        expect_json: bool = False,
        stream: bool = False,
    ):
        normalized_max_tokens = normalize_max_tokens(max_tokens)
        if normalized_max_tokens != max_tokens:
            current_app.logger.warning(
                "[LLM参数调整] mode=payload max_tokens=%s adjusted_to=%s limit=%s",
                max_tokens,
                normalized_max_tokens,
                MAX_LLM_MAX_TOKENS,
            )
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": normalized_max_tokens or DEFAULT_LLM_MAX_TOKENS,
            "stream": stream,
        }
        if temperature is not None:
            payload["temperature"] = temperature
        if expect_json:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def send_chat_completion_request(
        self,
        request_url: str,
        *,
        headers: dict,
        payload: dict,
        timeout: int,
        request_mode: str = "",
        timeout_retry_max_tokens: Optional[int] = None,
    ):
        request_payload = dict(payload)
        connection_attempt = 0
        auth_attempt = 0
        timeout_attempt = 0
        timeout_retry_count = getattr(self, "timeout_retry_count", 1)
        while True:
            try:
                resp = requests.post(
                    request_url,
                    headers=headers,
                    json=request_payload,
                    timeout=timeout,
                )
            except requests.Timeout:
                reduced_payload = self._reduce_payload_after_timeout(
                    request_payload,
                    request_mode=request_mode,
                    timeout_retry_max_tokens=timeout_retry_max_tokens,
                )
                if reduced_payload is not None and timeout_attempt < timeout_retry_count:
                    timeout_attempt += 1
                    current_app.logger.warning(
                        "[LLM超时降级] request_url=%s mode=%s attempt=%s/%s max_tokens=%s adjusted_to=%s timeout=%s",
                        request_url,
                        request_mode or "-",
                        timeout_attempt,
                        timeout_retry_count,
                        request_payload.get("max_tokens"),
                        reduced_payload.get("max_tokens"),
                        timeout,
                    )
                    request_payload = reduced_payload
                    continue
                raise
            except requests.ConnectionError:
                if connection_attempt < self.network_retry_count:
                    connection_attempt += 1
                    current_app.logger.warning(
                        "[LLM请求重试] request_url=%s reason=network_error attempt=%s/%s",
                        request_url,
                        connection_attempt,
                        self.network_retry_count,
                    )
                    continue
                raise

            body_preview = (resp.text or "")[:2000]
            if resp.status_code == 400 and request_payload.get("response_format"):
                if "response_format" in body_preview.lower() or "json_object" in body_preview.lower():
                    request_payload = dict(request_payload)
                    request_payload.pop("response_format", None)
                    current_app.logger.warning(
                        "[LLM请求降级] 接口不支持 response_format，已自动重试。request_url=%s body_preview=%s",
                        request_url,
                        body_preview[:500],
                    )
                    continue

            if resp.status_code in {401, 403} and auth_attempt < self.auth_retry_count:
                auth_details = self._extract_auth_error_details(resp)
                refreshed = self._refresh_api_key_after_auth_failure(auth_details, request_url=request_url)
                if refreshed:
                    auth_attempt += 1
                    headers = self._build_headers(self.api_key)
                    current_app.logger.warning(
                        "[LLM鉴权恢复] request_url=%s auth_attempt=%s/%s key_source=%s key=%s",
                        request_url,
                        auth_attempt,
                        self.auth_retry_count,
                        self.api_key_source,
                        self._masked_api_key(self.api_key),
                    )
                    continue

            resp.raise_for_status()
            try:
                return {
                    "data": resp.json(),
                    "status_code": resp.status_code,
                    "body_preview": body_preview,
                }
            except ValueError as exc:
                raise RuntimeError(f"模型响应不是合法 JSON，HTTP {resp.status_code}，响应摘要：{body_preview[:300]}") from exc

    def send_streaming_chat_completion_request(
        self,
        request_url: str,
        *,
        headers: dict,
        payload: dict,
        timeout: int,
        request_mode: str = "",
        timeout_retry_max_tokens: Optional[int] = None,
    ):
        request_payload = dict(payload)
        connection_attempt = 0
        auth_attempt = 0
        timeout_attempt = 0
        timeout_retry_count = getattr(self, "timeout_retry_count", 1)
        while True:
            collected_parts: List[str] = []
            non_sse_parts: List[str] = []
            has_stream_output = False
            try:
                resp = requests.post(
                    request_url,
                    headers=headers,
                    json=request_payload,
                    timeout=(10, timeout),
                    stream=True,
                )
                body_preview = ""
                if resp.status_code == 400 and request_payload.get("response_format"):
                    body_preview = (resp.text or "")[:2000]
                    if "response_format" in body_preview.lower() or "json_object" in body_preview.lower():
                        request_payload = dict(request_payload)
                        request_payload.pop("response_format", None)
                        current_app.logger.warning(
                            "[LLM流式请求降级] 接口不支持 response_format，已自动重试。request_url=%s body_preview=%s",
                            request_url,
                            body_preview[:500],
                        )
                        continue

                if resp.status_code in {401, 403} and auth_attempt < self.auth_retry_count:
                    auth_details = self._extract_auth_error_details(resp)
                    refreshed = self._refresh_api_key_after_auth_failure(auth_details, request_url=request_url)
                    if refreshed:
                        auth_attempt += 1
                        headers = self._build_headers(self.api_key)
                        current_app.logger.warning(
                            "[LLM流式鉴权恢复] request_url=%s auth_attempt=%s/%s key_source=%s key=%s",
                            request_url,
                            auth_attempt,
                            self.auth_retry_count,
                            self.api_key_source,
                            self._masked_api_key(self.api_key),
                        )
                        continue

                resp.raise_for_status()
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if raw_line is None:
                        continue
                    line = raw_line.strip()
                    if not line:
                        continue
                    if not body_preview:
                        body_preview = line[:2000]
                    if line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        non_sse_parts.append(line)
                        continue
                    data_str = line[5:].strip()
                    if not data_str:
                        continue
                    if data_str == "[DONE]":
                        break
                    try:
                        data = json.loads(data_str)
                    except json.JSONDecodeError:
                        non_sse_parts.append(data_str)
                        continue
                    delta_text = self._extract_stream_delta_text(data)
                    if delta_text:
                        has_stream_output = True
                        collected_parts.append(delta_text)
                        yield delta_text

                content = "".join(collected_parts).strip()
                if content:
                    return content

                if non_sse_parts:
                    fallback_text = "\n".join(non_sse_parts).strip()
                    try:
                        parsed = json.loads(fallback_text)
                        content = self.parse_chat_completion_response(parsed)
                        if content:
                            yield content
                            return content
                    except (json.JSONDecodeError, RuntimeError):
                        if fallback_text:
                            yield fallback_text
                            return fallback_text

                raise RuntimeError("模型流式响应为空，未返回可解析内容。")
            except requests.Timeout:
                reduced_payload = None
                if not has_stream_output:
                    reduced_payload = self._reduce_payload_after_timeout(
                        request_payload,
                        request_mode=request_mode,
                        timeout_retry_max_tokens=timeout_retry_max_tokens,
                    )
                if reduced_payload is not None and timeout_attempt < timeout_retry_count:
                    timeout_attempt += 1
                    current_app.logger.warning(
                        "[LLM流式超时降级] request_url=%s mode=%s attempt=%s/%s max_tokens=%s adjusted_to=%s timeout=%s",
                        request_url,
                        request_mode or "-",
                        timeout_attempt,
                        timeout_retry_count,
                        request_payload.get("max_tokens"),
                        reduced_payload.get("max_tokens"),
                        timeout,
                    )
                    request_payload = reduced_payload
                    continue
                raise
            except requests.ConnectionError:
                if connection_attempt < self.network_retry_count:
                    connection_attempt += 1
                    current_app.logger.warning(
                        "[LLM流式请求重试] request_url=%s reason=network_error attempt=%s/%s",
                        request_url,
                        connection_attempt,
                        self.network_retry_count,
                    )
                    continue
                raise

    def parse_chat_completion_response(self, data: dict, *, status_code: Optional[int] = None) -> str:
        for candidate_data in self._iter_response_candidates(data):
            primary = self.safe_get_first_choice_message_content(candidate_data)
            if primary is not None:
                return primary

        for candidate_data in self._iter_response_candidates(data):
            fallback_candidates = [
                ("choices[0].text", self._extract_choice_text(candidate_data)),
                ("output_text", self._extract_output_text(candidate_data)),
                ("output[0].content[0].text", self._extract_output_block_text(candidate_data)),
            ]
            for _, value in fallback_candidates:
                if isinstance(value, str) and value.strip():
                    return value.strip()

        diagnostics = self._build_response_diagnostics(data, status_code=status_code)
        current_app.logger.warning(
            "[LLM响应解析失败] status=%s summary=%s",
            status_code or "-",
            diagnostics,
        )
        try:
            choices = data["choices"]
            if not isinstance(choices, list) or not choices:
                if isinstance(data.get("data"), dict):
                    raise RuntimeError(
                        "模型响应未在顶层返回 choices，检测到 data 包装对象，请检查上游代理返回格式。"
                    )
                raise RuntimeError("模型响应格式不符合 chat/completions 预期：choices 为空或不是数组。")
            first_choice = choices[0]
            if not isinstance(first_choice, dict):
                raise RuntimeError("模型响应格式不符合 chat/completions 预期：choices[0] 不是对象。")
            if "message" not in first_choice:
                raise RuntimeError("模型响应缺少 choices[0].message 字段。")
            message = first_choice["message"]
            if not isinstance(message, dict):
                raise RuntimeError("模型响应格式不符合 chat/completions 预期：choices[0].message 不是对象。")
            if "content" not in message:
                raise RuntimeError("模型响应缺少 choices[0].message.content 字段。")
            raise RuntimeError(
                "模型响应为空或 assistant 文本为空。"
                f" finish_reason={diagnostics.get('finish_reason')}"
                f" content_type={diagnostics.get('content_type')}"
                f" message_keys={diagnostics.get('message_keys')}"
                f" content_preview={diagnostics.get('content_preview')}"
            )
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(
                "模型响应格式不符合 chat/completions 预期。"
                f" top_level_keys={diagnostics.get('top_level_keys')}"
            ) from exc

    def parse_json_response(self, text: str):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            repaired = self._extract_json_object(text)
            if repaired:
                return json.loads(repaired)
            raise ValueError("模型返回内容不是有效 JSON，自动修复失败。")

    def _extract_json_object(self, text: str):
        fenced = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
        if fenced:
            return fenced.group(1)
        match = re.search(r"(\{.*\})", text, re.S)
        if match:
            return match.group(1)
        return None

    def _mock_review_result(self, user_prompt: str) -> Dict[str, object]:
        snippets = self._extract_prompt_snippets(user_prompt)
        issues: List[Dict[str, object]] = []
        compliance_reviews: List[Dict[str, object]] = []
        compliance_points = self._extract_compliance_points(user_prompt)

        if any(keyword in user_prompt for keyword in ["保证金", "履约", "付款", "预算"]):
            issues.append(
                {
                    "issue_no": "1",
                    "dimension": "财务",
                    "section": snippets[0]["section"],
                    "source_text": snippets[0]["source_text"],
                    "problem": "文件中存在资金安排或付款条件表述不够明确的情况，可能导致后续履约和结算争议。",
                    "risk_level": "中",
                    "basis": "采购文件涉及预算控制、付款节点和保证金要求时，应确保金额、条件、退还路径表述完整；当前文本信息不足，建议人工确认。",
                    "suggestion": "补充预算约束、付款触发条件、保证金退还方式及违约责任描述。",
                    "required_fix": True,
                    "confidence": 0.78,
                }
            )

        if any(keyword in user_prompt for keyword in ["资格", "资质", "供应商", "投标"]):
            issues.append(
                {
                    "issue_no": str(len(issues) + 1),
                    "dimension": "法规",
                    "section": snippets[min(1, len(snippets) - 1)]["section"],
                    "source_text": snippets[min(1, len(snippets) - 1)]["source_text"],
                    "problem": "供应商资格条件或响应要求可能存在表述不清、范围过窄或限制竞争的风险。",
                    "risk_level": "高",
                    "basis": "采购文件中的资格条件应与采购需求直接相关，不宜设置明显超出项目实际需要的限制性条款；如依据不足，应建议人工核验。",
                    "suggestion": "逐项核查资格条件是否与项目履约能力直接相关，并删除缺乏必要性的限制性要求。",
                    "required_fix": True,
                    "confidence": 0.84,
                }
            )

        if any(keyword in user_prompt for keyword in ["验收", "审计", "合同", "发票"]):
            issues.append(
                {
                    "issue_no": str(len(issues) + 1),
                    "dimension": "审计",
                    "section": snippets[min(2, len(snippets) - 1)]["section"],
                    "source_text": snippets[min(2, len(snippets) - 1)]["source_text"],
                    "problem": "合同执行、验收留痕或审计支撑材料要求可能不完整，影响后续审计追踪。",
                    "risk_level": "中",
                    "basis": "采购文件应对验收标准、凭证留存和责任界面进行明确约定，以支持后续审计复核。",
                    "suggestion": "增加验收记录、资料归档、付款佐证和责任分工要求。",
                    "required_fix": True,
                    "confidence": 0.76,
                }
            )

        if not issues:
            issues.append(
                {
                    "issue_no": "1",
                    "dimension": "通用",
                    "section": snippets[0]["section"],
                    "source_text": snippets[0]["source_text"],
                    "problem": "文件整体结构基本完整，但部分条款表述较原则化，执行口径仍需进一步细化。",
                    "risk_level": "低",
                    "basis": "依据当前文本，暂未发现明显高风险冲突条款；但由于信息有限，建议结合正式招标控制要求人工复核。",
                    "suggestion": "补充关键定义、时间节点、责任划分和异常处理机制。",
                    "required_fix": False,
                    "confidence": 0.65,
                }
            )

        for point in compliance_points:
            conclusion = "符合要求"
            problem = "未发现明显偏离该合规点要求的表述。"
            matched = False
            risk_level = point.get("risk_level_default", "中")
            source_text = snippets[0]["source_text"]
            if point["dimension"] == "法规" and any(keyword in user_prompt for keyword in ["资格", "资质", "品牌", "供应商"]):
                conclusion = "建议修改"
                matched = True
                risk_level = "高"
                problem = "资格或限制性条款存在倾向性风险。"
            elif point["dimension"] == "财务" and any(keyword in user_prompt for keyword in ["保证金", "付款", "预算", "结算"]):
                conclusion = "建议修改"
                matched = True
                risk_level = "中"
                problem = "财务约束条款存在表述不清，需要补充明确。"
            elif point["dimension"] == "审计" and any(keyword in user_prompt for keyword in ["验收", "审计", "档案", "发票"]):
                conclusion = "建议修改"
                matched = True
                risk_level = "中"
                problem = "审计留痕和验收资料要求可能不完整。"

            compliance_reviews.append(
                {
                    "point_code": point["point_code"],
                    "point_name": point["point_name"],
                    "dimension": point["dimension"],
                    "matched": matched,
                    "source_text": source_text,
                    "conclusion": conclusion,
                    "problem": problem,
                    "risk_level": risk_level,
                    "basis": point.get("basis_reference") or "依据不足，建议人工确认",
                    "suggestion": point.get("prompt_hint") or "建议结合制度要求进一步人工核验并优化表述。",
                    "required_fix": conclusion in {"建议修改", "建议补充"},
                    "confidence": 0.72 if conclusion == "符合要求" else 0.83,
                }
            )

        summary = "系统已使用内置 mock 模式完成演示评审，结果仅用于联调和流程验证。"
        return {"summary": summary, "issues": issues, "compliance_reviews": compliance_reviews}

    def _mock_pre_review_result(self, user_prompt: str) -> Dict[str, object]:
        snippets = self._extract_prompt_snippets(user_prompt)
        compliance_points = self._extract_compliance_points(user_prompt)
        finance_reviews: List[Dict[str, object]] = []
        legal_reviews: List[Dict[str, object]] = []
        audit_reviews: List[Dict[str, object]] = []
        compliance_reviews: List[Dict[str, object]] = []

        for point in compliance_points:
            base_item = {
                "point_code": point.get("point_code", ""),
                "point_name": point.get("point_name", ""),
                "dimension": point.get("dimension", "法规"),
                "section": snippets[0]["section"],
                "source_text": snippets[0]["source_text"],
                "problem": "建议人工确认该条款是否完整体现制度要求。",
                "risk_level": point.get("risk_level_default", "中"),
                "basis": point.get("basis_reference") or "依据不足，建议人工确认",
                "suggestion": point.get("prompt_hint") or "建议结合采购文件原文进一步人工复核。",
                "required_fix": False,
                "confidence": 0.76,
                "anchor_text": snippets[0]["source_text"][:60],
            }
            if point.get("dimension") == "财务" and any(keyword in user_prompt for keyword in ["付款", "预算", "保证金", "结算"]):
                base_item.update(
                    {
                        "problem": "财务条款存在预审关注点，建议重点核对付款节点、预算控制和保证金表述。",
                        "risk_level": "中",
                        "required_fix": True,
                        "confidence": 0.84,
                    }
                )
                finance_reviews.append(base_item)
                compliance_reviews.append(
                    {
                        "point_code": point.get("point_code", ""),
                        "point_name": point.get("point_name", ""),
                        "dimension": "财务",
                        "matched": True,
                        "source_text": snippets[0]["source_text"],
                        "conclusion": "建议修改",
                        "problem": base_item["problem"],
                        "risk_level": "中",
                        "basis": base_item["basis"],
                        "suggestion": base_item["suggestion"],
                        "required_fix": True,
                        "confidence": 0.84,
                    }
                )
            elif point.get("dimension") == "法规" and any(keyword in user_prompt for keyword in ["资格", "资质", "品牌", "供应商"]):
                base_item.update(
                    {
                        "problem": "法规条款可能存在限制竞争或资格条件边界不清的风险，建议人工重点确认。",
                        "risk_level": "高",
                        "required_fix": True,
                        "confidence": 0.9,
                    }
                )
                legal_reviews.append(base_item)
                compliance_reviews.append(
                    {
                        "point_code": point.get("point_code", ""),
                        "point_name": point.get("point_name", ""),
                        "dimension": "法规",
                        "matched": True,
                        "source_text": snippets[min(1, len(snippets) - 1)]["source_text"],
                        "conclusion": "建议修改",
                        "problem": base_item["problem"],
                        "risk_level": "高",
                        "basis": base_item["basis"],
                        "suggestion": base_item["suggestion"],
                        "required_fix": True,
                        "confidence": 0.9,
                    }
                )
            elif point.get("dimension") == "审计" and any(keyword in user_prompt for keyword in ["验收", "合同", "审计", "发票"]):
                base_item.update(
                    {
                        "problem": "审计留痕和验收资料要求可能不完整，建议人工补充核对。",
                        "risk_level": "中",
                        "required_fix": True,
                        "confidence": 0.82,
                    }
                )
                audit_reviews.append(base_item)
                compliance_reviews.append(
                    {
                        "point_code": point.get("point_code", ""),
                        "point_name": point.get("point_name", ""),
                        "dimension": "审计",
                        "matched": True,
                        "source_text": snippets[min(2, len(snippets) - 1)]["source_text"],
                        "conclusion": "建议修改",
                        "problem": base_item["problem"],
                        "risk_level": "中",
                        "basis": base_item["basis"],
                        "suggestion": base_item["suggestion"],
                        "required_fix": True,
                        "confidence": 0.82,
                    }
                )
            else:
                compliance_reviews.append(
                    {
                        "point_code": point.get("point_code", ""),
                        "point_name": point.get("point_name", ""),
                        "dimension": point.get("dimension", "法规"),
                        "matched": False,
                        "source_text": "",
                        "conclusion": "建议补充",
                        "problem": "当前文本未明确覆盖该合规点，建议补充相关条款并由人工确认。",
                        "risk_level": point.get("risk_level_default", "中"),
                        "basis": point.get("basis_reference") or "依据不足，建议人工确认",
                        "suggestion": point.get("prompt_hint") or "建议补充覆盖该合规点的条款。",
                        "required_fix": True,
                        "confidence": 0.65,
                    }
                )

        if not finance_reviews:
            finance_reviews.append(
                {
                    "point_code": "FIN-GENERAL",
                    "point_name": "财务条款完整性",
                    "dimension": "财务",
                    "section": snippets[0]["section"],
                    "source_text": snippets[0]["source_text"],
                    "problem": "建议人工关注预算控制、付款条件和保证金描述是否完整。",
                    "risk_level": "低",
                    "basis": "依据不足，建议人工确认",
                    "suggestion": "作为预审建议，重点关注付款节点和金额口径。",
                    "required_fix": False,
                    "confidence": 0.68,
                    "anchor_text": snippets[0]["source_text"][:60],
                }
            )
        if not legal_reviews:
            legal_reviews.append(
                {
                    "point_code": "LAW-GENERAL",
                    "point_name": "法规条款合规性",
                    "dimension": "法规",
                    "section": snippets[min(1, len(snippets) - 1)]["section"],
                    "source_text": snippets[min(1, len(snippets) - 1)]["source_text"],
                    "problem": "建议人工关注资格条件、公平竞争和响应要求是否存在限制性表述。",
                    "risk_level": "低",
                    "basis": "依据不足，建议人工确认",
                    "suggestion": "作为预审建议，重点关注资格条件与项目需求是否直接相关。",
                    "required_fix": False,
                    "confidence": 0.7,
                    "anchor_text": snippets[min(1, len(snippets) - 1)]["source_text"][:60],
                }
            )
        if not audit_reviews:
            audit_reviews.append(
                {
                    "point_code": "AUD-GENERAL",
                    "point_name": "审计留痕完整性",
                    "dimension": "审计",
                    "section": snippets[min(2, len(snippets) - 1)]["section"],
                    "source_text": snippets[min(2, len(snippets) - 1)]["source_text"],
                    "problem": "建议人工关注验收、归档、付款佐证和审计支撑材料要求。",
                    "risk_level": "低",
                    "basis": "依据不足，建议人工确认",
                    "suggestion": "作为预审建议，重点关注验收记录和归档资料。",
                    "required_fix": False,
                    "confidence": 0.68,
                    "anchor_text": snippets[min(2, len(snippets) - 1)]["source_text"][:60],
                }
            )

        return {
            "summary": "系统已完成 AI 初步智能评审，以下结果用于辅助人工评审员重点关注风险点，最终结论以人工确认为准。",
            "overall_risk_level": "中",
            "ai_suggestion": "建议采购管理员先查看高亮正文和分维度问题，再分派给对应专业评审员确认。",
            "finance_pre_reviews": finance_reviews,
            "legal_pre_reviews": legal_reviews,
            "audit_pre_reviews": audit_reviews,
            "compliance_reviews": compliance_reviews,
        }

    def _extract_prompt_snippets(self, user_prompt: str) -> List[Dict[str, str]]:
        lines = [line.strip() for line in user_prompt.splitlines() if line.strip()]
        document_lines = []
        collecting = False
        for line in lines:
            if line.startswith("待评审文本如下："):
                collecting = True
                continue
            if collecting:
                if line.startswith("请返回："):
                    break
                document_lines.append(line)

        if not document_lines:
            document_lines = ["采购文件正文未提供有效内容。"]

        snippets = []
        for index, line in enumerate(document_lines[:3], start=1):
            snippets.append(
                {
                    "section": "段落{0}".format(index),
                    "source_text": line[:120],
                }
            )
        return snippets

    def _extract_compliance_points(self, user_prompt: str) -> List[Dict[str, str]]:
        points = []
        collecting = False
        current: Dict[str, str] = {}
        for raw_line in user_prompt.splitlines():
            line = raw_line.rstrip()
            if line.startswith("合规点清单如下："):
                collecting = True
                continue
            if collecting and line.startswith("待评审文本如下："):
                break
            if not collecting:
                continue
            stripped = line.strip()
            if not stripped:
                continue
            if re.match(r"^\d+\.\s+编码：", stripped):
                if current.get("point_code"):
                    points.append(current)
                current = {"point_code": stripped.split("编码：", 1)[1].strip()}
            elif "：" in stripped and current:
                key, value = stripped.split("：", 1)
                field_map = {
                    "名称": "point_name",
                    "维度": "dimension",
                    "依据": "basis_reference",
                    "提示": "prompt_hint",
                    "默认风险等级": "risk_level_default",
                }
                mapped_key = field_map.get(key.strip())
                if mapped_key:
                    current[mapped_key] = value.strip()
        if current.get("point_code"):
            points.append(current)
        return points

    def _is_pre_review_prompt(self, system_prompt: str, user_prompt: str) -> bool:
        return "finance_pre_reviews" in user_prompt or "AI初步预审" in system_prompt or "AI 初步预审" in user_prompt

    def safe_get_first_choice_message_content(self, data: Any) -> Optional[str]:
        if not isinstance(data, dict):
            return None
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            return None
        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            return None
        message = first_choice.get("message")
        if not isinstance(message, dict):
            return None
        content = self._extract_text_from_content(message.get("content"))
        if content:
            return content
        for key in ("text", "output_text", "reasoning_content"):
            content = self._extract_text_from_content(message.get(key))
            if content:
                return content
        return None

    def _iter_response_candidates(self, data: Any) -> List[Any]:
        candidates = [data]
        if isinstance(data, dict):
            wrapped = data.get("data")
            if isinstance(wrapped, dict):
                candidates.append(wrapped)
        return candidates

    def _extract_text_from_content(self, content: Any) -> Optional[str]:
        if isinstance(content, str):
            stripped = content.strip()
            return stripped or None
        if isinstance(content, list):
            parts = []
            for item in content:
                part = self._extract_text_from_content(item)
                if part:
                    parts.append(part)
            joined = "\n".join(parts).strip()
            return joined or None
        if isinstance(content, dict):
            for key in ("text", "value", "content", "output_text"):
                if key in content:
                    text = self._extract_text_from_content(content.get(key))
                    if text:
                        return text
        return None

    def _extract_choice_text(self, data: Any) -> Optional[str]:
        if not isinstance(data, dict):
            return None
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return None
        content = choices[0].get("text")
        if isinstance(content, str) and content.strip():
            return content.strip()
        return None

    def _extract_output_text(self, data: Any) -> Optional[str]:
        if not isinstance(data, dict):
            return None
        content = data.get("output_text")
        if isinstance(content, str) and content.strip():
            return content.strip()
        return None

    def _extract_output_block_text(self, data: Any) -> Optional[str]:
        if not isinstance(data, dict):
            return None
        output = data.get("output")
        if not isinstance(output, list) or not output:
            return None
        return self._extract_text_from_content(output)

    def _build_response_diagnostics(self, data: Any, *, status_code: Optional[int] = None) -> dict:
        diagnostics = {
            "status_code": status_code,
            "response_type": type(data).__name__,
            "top_level_keys": [],
            "choices_exists": False,
            "choices_type": None,
            "choices_length": 0,
            "choice0_type": None,
            "choice0_keys": [],
            "finish_reason": None,
            "message_exists": False,
            "message_type": None,
            "message_keys": [],
            "content_type": None,
            "content_preview": "",
            "usage": None,
        }
        if not isinstance(data, dict):
            diagnostics["content_preview"] = str(data)[:200]
            return diagnostics

        diagnostics["top_level_keys"] = list(data.keys())[:20]
        usage = data.get("usage")
        if isinstance(usage, dict):
            diagnostics["usage"] = {
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "total_tokens": usage.get("total_tokens"),
            }
        choices = data.get("choices")
        diagnostics["choices_exists"] = "choices" in data
        diagnostics["choices_type"] = type(choices).__name__ if choices is not None else None
        if isinstance(choices, list):
            diagnostics["choices_length"] = len(choices)
            if choices:
                first_choice = choices[0]
                diagnostics["choice0_type"] = type(first_choice).__name__
                if isinstance(first_choice, dict):
                    diagnostics["choice0_keys"] = list(first_choice.keys())[:20]
                    diagnostics["finish_reason"] = first_choice.get("finish_reason")
                    message = first_choice.get("message")
                    diagnostics["message_exists"] = "message" in first_choice
                    diagnostics["message_type"] = type(message).__name__ if message is not None else None
                    if isinstance(message, dict):
                        diagnostics["message_keys"] = list(message.keys())[:20]
                        content = message.get("content")
                        diagnostics["content_type"] = type(content).__name__ if content is not None else None
                        diagnostics["content_preview"] = self._summarize_content(content)
                    else:
                        diagnostics["content_preview"] = self._summarize_content(first_choice.get("text"))
        return diagnostics

    def _build_request_summary(self, messages: List[Dict[str, Any]], payload: Dict[str, Any], *, request_mode: str) -> str:
        summary = {
            "mode": request_mode,
            "key_source": self.api_key_source,
            "key": self._masked_api_key(self.api_key),
            "payload_keys": list(payload.keys()),
            "message_count": len(messages),
            "message_roles": [item.get("role") for item in messages],
            "system_length": len(str(messages[0].get("content", ""))) if messages else 0,
            "user_length": len(str(messages[-1].get("content", ""))) if messages else 0,
            "max_tokens": payload.get("max_tokens"),
            "stream": payload.get("stream"),
            "response_format": payload.get("response_format"),
            "user_preview": str(messages[-1].get("content", ""))[:300] if messages else "",
        }
        return json.dumps(summary, ensure_ascii=False)

    def _build_response_summary(self, data: Any, *, status_code: Optional[int] = None, body_preview: str = "") -> str:
        diagnostics = self._build_response_diagnostics(data, status_code=status_code)
        diagnostics["body_preview"] = body_preview[:500]
        return json.dumps(diagnostics, ensure_ascii=False)

    def _resolve_request_strategy(self, request_mode: str) -> Dict[str, int]:
        profile = self.REQUEST_MODE_PROFILES.get(request_mode, {})
        max_tokens_cap = profile.get("max_tokens_cap", MAX_LLM_MAX_TOKENS)
        timeout_floor = profile.get("timeout_floor", self.timeout)
        timeout_retry_max_tokens = profile.get("timeout_retry_max_tokens", min(max_tokens_cap, 3000))
        effective_max_tokens = min(self.max_tokens, max_tokens_cap)
        effective_timeout = max(int(self.timeout or 60), int(timeout_floor))
        if effective_max_tokens != self.max_tokens or effective_timeout != self.timeout:
            current_app.logger.info(
                "[LLM模式策略] mode=%s configured_max_tokens=%s effective_max_tokens=%s configured_timeout=%s effective_timeout=%s",
                request_mode or "-",
                self.max_tokens,
                effective_max_tokens,
                self.timeout,
                effective_timeout,
            )
        return {
            "max_tokens": effective_max_tokens,
            "timeout": effective_timeout,
            "timeout_retry_max_tokens": timeout_retry_max_tokens,
        }

    def _reduce_payload_after_timeout(
        self,
        payload: Dict[str, Any],
        *,
        request_mode: str = "",
        timeout_retry_max_tokens: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        current_max_tokens = normalize_max_tokens(payload.get("max_tokens"))
        target_floor = normalize_max_tokens(timeout_retry_max_tokens or 3000)
        reduced_max_tokens = max(target_floor, current_max_tokens // 2)
        if reduced_max_tokens >= current_max_tokens:
            return None
        reduced_payload = dict(payload)
        reduced_payload["max_tokens"] = reduced_max_tokens
        if request_mode in {"AI初步评审", "AI评审", "AI复审"} and reduced_payload.get("response_format"):
            # 超时场景优先保留结构化输出要求，不做 response_format 降级。
            pass
        return reduced_payload

    def _extract_http_error_response_preview(self, exc: requests.HTTPError) -> str:
        response = getattr(exc, "response", None)
        if response is None:
            return ""
        try:
            return (response.text or "")[:500]
        except Exception:  # noqa: BLE001
            return ""

    def _summarize_content(self, content: Any) -> str:
        if content is None:
            return "None"
        if isinstance(content, str):
            return content[:200]
        if isinstance(content, (dict, list)):
            try:
                return json.dumps(content, ensure_ascii=False)[:200]
            except (TypeError, ValueError):
                return str(content)[:200]
        return str(content)[:200]

    def _extract_stream_delta_text(self, data: Any) -> Optional[str]:
        if not isinstance(data, dict):
            return None
        for candidate_data in self._iter_response_candidates(data):
            if not isinstance(candidate_data, dict):
                continue
            choices = candidate_data.get("choices")
            if not isinstance(choices, list) or not choices:
                continue
            first_choice = choices[0]
            if not isinstance(first_choice, dict):
                continue
            delta = first_choice.get("delta")
            if isinstance(delta, dict):
                for key in ("content", "text", "output_text", "reasoning_content"):
                    text = self._extract_text_from_content(delta.get(key))
                    if text:
                        return text
            message = first_choice.get("message")
            if isinstance(message, dict):
                for key in ("content", "text", "output_text", "reasoning_content"):
                    text = self._extract_text_from_content(message.get(key))
                    if text:
                        return text
        return None

    def _split_stream_text(self, text: str, chunk_size: int = 120) -> List[str]:
        content = str(text or "")
        if not content:
            return []
        return [content[index : index + chunk_size] for index in range(0, len(content), chunk_size)]

    def _validate_api_key_or_raise(self, api_key: Optional[str] = None) -> None:
        key = api_key if api_key is not None else self.api_key
        validation = validate_api_key_format(key)
        normalized_key = validation["normalized_key"]
        if api_key is None:
            self.api_key = normalized_key
        warnings = validation.get("warnings") or []
        if warnings:
            current_app.logger.warning(
                "[LLM密钥校验] key_source=%s key=%s warnings=%s",
                self.api_key_source,
                self._masked_api_key(normalized_key),
                "；".join(warnings),
            )

    def _collect_api_key_candidates(self, current_key: str) -> List[Dict[str, str]]:
        candidates = []
        seen = {current_key} if current_key else set()

        def add_candidate(key_value: str, source: str):
            key_value = (key_value or "").strip()
            if not key_value or key_value in seen:
                return
            try:
                normalized = validate_api_key_format(key_value)["normalized_key"]
            except ValueError:
                current_app.logger.warning("[LLM密钥跳过] source=%s reason=invalid_format", source)
                return
            if normalized in seen:
                return
            seen.add(normalized)
            candidates.append({"key": normalized, "source": source})

        try:
            refreshed_runtime = LLMConfigService.get_runtime_config()
            add_candidate(refreshed_runtime.get("api_key", ""), f"reload:{refreshed_runtime.get('api_key_source', refreshed_runtime.get('source', 'unknown'))}")
        except Exception:  # noqa: BLE001
            current_app.logger.warning("[LLM密钥刷新] 重新读取运行时配置失败。", exc_info=True)

        try:
            configs = LLMConfigService.list_configs().all()
            for item in configs:
                add_candidate(item.api_key, f"database:{item.name}")
        except Exception:  # noqa: BLE001
            current_app.logger.warning("[LLM密钥刷新] 读取数据库备用配置失败。", exc_info=True)
        return candidates

    def _refresh_api_key_after_auth_failure(self, auth_details: dict, *, request_url: str) -> bool:
        current_key = self.api_key
        reason = self._classify_auth_failure(auth_details)
        current_app.logger.warning(
            "[LLM鉴权失败排查] request_url=%s key_source=%s key=%s reason=%s details=%s",
            request_url,
            self.api_key_source,
            self._masked_api_key(current_key),
            reason,
            auth_details,
        )
        for candidate in self._collect_api_key_candidates(current_key):
            self.api_key = candidate["key"]
            self.api_key_source = candidate["source"]
            current_app.logger.warning(
                "[LLM密钥切换] request_url=%s new_key_source=%s key=%s",
                request_url,
                self.api_key_source,
                self._masked_api_key(self.api_key),
            )
            return True
        return False

    def _extract_auth_error_details(self, response) -> Dict[str, Any]:
        details = {
            "status_code": getattr(response, "status_code", None),
            "code": "",
            "message": "",
            "type": "",
            "param": "",
            "body_preview": "",
        }
        if response is None:
            return details
        details["body_preview"] = (getattr(response, "text", "") or "")[:500]
        try:
            payload = response.json()
        except Exception:  # noqa: BLE001
            return details
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                details["code"] = str(error.get("code", "") or "")
                details["message"] = str(error.get("message", "") or "")
                details["type"] = str(error.get("type", "") or "")
                details["param"] = str(error.get("param", "") or "")
        return details

    def _classify_auth_failure(self, auth_details: Dict[str, Any]) -> str:
        code = str(auth_details.get("code", "")).lower()
        message = str(auth_details.get("message", "")).lower()
        combined = f"{code} {message}"
        if any(item in combined for item in ["expired", "invalid access token", "invalid_api_key", "token expired", "disabled"]):
            return "API Key 无效、已过期或已被禁用"
        if any(item in combined for item in ["permission", "forbidden", "access denied", "no permission", "unauthorized model"]):
            return "当前账号未开通目标模型访问权限"
        if any(item in combined for item in ["missing", "authorization", "bearer"]):
            return "请求头中的 Authorization 配置异常"
        return "API Key 无效或当前账号无权限访问该模型接口"

    def _emit_auth_failure_alert(self, exc: requests.HTTPError, effective_request_url: str) -> None:
        response = getattr(exc, "response", None)
        auth_details = self._extract_auth_error_details(response)
        summary = (
            "大模型鉴权失败告警："
            f"key_source={self.api_key_source}，"
            f"key={self._masked_api_key(self.api_key)}，"
            f"request_url={effective_request_url}，"
            f"reason={self._classify_auth_failure(auth_details)}"
        )
        LogService.record_alert(module="大模型服务", level="CRITICAL", summary=summary)

    def _build_headers(self, api_key: Optional[str] = None) -> dict:
        token = api_key if api_key is not None else self.api_key
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

    def _masked_api_key(self, api_key: Optional[str] = None) -> str:
        value = api_key if api_key is not None else self.api_key
        if not value:
            return "未配置"
        if len(value) <= 8:
            return "已配置"
        return f"{value[:3]}****{value[-4:]}"

    def _get_request_url_or_raise(self) -> str:
        request_url = resolve_chat_completions_url(
            (self.request_url or self.base_url or self.raw_base_url or "").strip()
        )
        if not request_url:
            raise RuntimeError("当前未配置可用接口地址，请联系系统管理员在页面中填写原始接口地址。")
        self.base_url = request_url
        self.request_url = request_url
        return request_url

    def _build_request_error_message(self, exc: requests.HTTPError, effective_request_url: str) -> str:
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
        error_details = self._extract_auth_error_details(response)
        error_code = str(error_details.get("code", "")).strip().lower()
        error_message = str(error_details.get("message", "")).strip()

        if error_code == "model_not_found":
            return (
                f"当前模型不可用：{self.model}。"
                f" 上游返回：{error_message or 'model_not_found'}。"
                " 请在“大模型配置”中将模型编码改为百炼兼容接口支持的模型，例如 qwen3.6-plus。"
            )
        if error_code == "invalid_parameter_error":
            if "max_tokens" in error_message.lower():
                return (
                    f"请求参数无效：max_tokens 超出允许范围。"
                    f" 当前请求值={self.max_tokens}，兼容接口上限={MAX_LLM_MAX_TOKENS}。"
                    " 请降低配置中的 max_tokens 后重试。"
                )
            return f"请求参数无效：{error_message or 'invalid_parameter_error'}"
        if status_code in {401, 403}:
            return (
                "大模型服务鉴权失败："
                f"{self._classify_auth_failure(error_details)}。"
                f" key_source={self.api_key_source}"
                f" key={self._masked_api_key(self.api_key)}"
                f" auth_code={error_details.get('code') or '-'}"
            )
        if status_code == 404:
            return f"大模型接口地址无效或目标服务不存在：{effective_request_url}"
        if status_code == 429:
            return "大模型服务当前限流，请稍后重试。"
        if status_code and status_code >= 500:
            return "AI 服务暂时不可用，请稍后再试。"
        return f"大模型调用失败：{exc}"
