import unittest
from unittest import mock

from flask import Flask
import requests
from requests import HTTPError

from app.services.llm_client import LLMClient
from app.services.llm_config_service import LLMConfigService
from app.utils.crypto import decrypt_text, encrypt_text
from app.utils.llm import (
    DEFAULT_LLM_MODEL,
    MAX_LLM_MAX_TOKENS,
    normalize_model_name,
    normalize_max_tokens,
    resolve_chat_completions_url,
    validate_api_key_format,
)


class FakeResponse:
    def __init__(self, status_code=200, text="", json_data=None):
        self.status_code = status_code
        self.text = text
        self._json_data = json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            error = HTTPError(f"HTTP {self.status_code}")
            error.response = self
            raise error

    def json(self):
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data

    def iter_lines(self, decode_unicode=False):
        text = self.text if isinstance(self.text, str) else str(self.text)
        for line in text.splitlines():
            yield line if decode_unicode else line.encode("utf-8")


class DashScopeLLMConfigTests(unittest.TestCase):
    def test_validate_api_key_format_rejects_bearer_prefix(self):
        with self.assertRaisesRegex(ValueError, "Bearer 前缀"):
            validate_api_key_format("Bearer sk-invalid")

    def test_encrypt_and_decrypt_api_key(self):
        app = Flask(__name__)
        app.config["SECRET_KEY"] = "unit-test-secret"
        with app.app_context():
            encrypted = encrypt_text("sk-test-key-1234567890")
            self.assertNotEqual(encrypted, "sk-test-key-1234567890")
            self.assertEqual(decrypt_text(encrypted), "sk-test-key-1234567890")

    def test_resolve_chat_completions_url_appends_endpoint_for_base_url(self):
        self.assertEqual(
            resolve_chat_completions_url("https://dashscope.aliyuncs.com/compatible-mode/v1"),
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        )
        self.assertEqual(
            resolve_chat_completions_url("https://api.openai.com/v1"),
            "https://api.openai.com/v1/chat/completions",
        )

    def test_resolve_chat_completions_url_keeps_full_endpoint_unchanged(self):
        self.assertEqual(
            resolve_chat_completions_url("https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"),
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        )

    def test_normalize_model_name_maps_legacy_qwen_label(self):
        self.assertEqual(normalize_model_name("Qwen3.6"), "qwen3.6-plus")
        self.assertEqual(normalize_model_name("qwen3.6"), "qwen3.6-plus")
        self.assertEqual(normalize_model_name("qwen-plus"), "qwen-plus")

    def test_normalize_max_tokens_clamps_to_supported_range(self):
        self.assertEqual(normalize_max_tokens(100000), MAX_LLM_MAX_TOKENS)
        self.assertEqual(normalize_max_tokens(0), 1)
        self.assertEqual(normalize_max_tokens(2048), 2048)


class FakeConfig:
    def __init__(self, name, api_key):
        self.name = name
        self.api_key = api_key


class DashScopeLLMClientTests(unittest.TestCase):
    def setUp(self):
        self.client = LLMClient.__new__(LLMClient)
        self.client.api_key = "sk-test-key-1234567890"
        self.client.api_key_source = "test"
        self.client.timeout = 30
        self.client.auth_retry_count = 1
        self.client.network_retry_count = 1
        self.client.timeout_retry_count = 1
        self.app = Flask(__name__)
        self.app.config["TESTING"] = True
        self.app.config["SECRET_KEY"] = "unit-test-secret"
        self.app_context = self.app.app_context()
        self.app_context.push()

    def tearDown(self):
        self.app_context.pop()

    def test_build_headers_uses_bearer_auth(self):
        headers = self.client._build_headers()
        self.assertEqual(headers["Authorization"], "Bearer sk-test-key-1234567890")
        self.assertEqual(headers["Content-Type"], "application/json")

    def test_build_chat_payload_for_dashscope_json_mode(self):
        payload = self.client.build_chat_payload(
            [{"role": "user", "content": "你好"}],
            DEFAULT_LLM_MODEL,
            2048,
            temperature=0.2,
            expect_json=True,
        )
        self.assertEqual(payload["model"], DEFAULT_LLM_MODEL)
        self.assertEqual(payload["max_tokens"], 2048)
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["response_format"], {"type": "json_object"})

    def test_build_chat_payload_clamps_oversized_max_tokens(self):
        payload = self.client.build_chat_payload(
            [{"role": "user", "content": "你好"}],
            DEFAULT_LLM_MODEL,
            100000,
            temperature=0.2,
            expect_json=False,
        )
        self.assertEqual(payload["max_tokens"], MAX_LLM_MAX_TOKENS)

    def test_resolve_request_strategy_applies_ai_pre_review_limits(self):
        self.client.max_tokens = MAX_LLM_MAX_TOKENS
        self.client.timeout = 60
        strategy = self.client._resolve_request_strategy("AI初步评审")
        self.assertEqual(strategy["max_tokens"], 3200)
        self.assertEqual(strategy["timeout"], 180)
        self.assertEqual(strategy["timeout_retry_max_tokens"], 1600)

    def test_runtime_config_preserves_raw_base_url_and_resolves_request_url(self):
        active = mock.Mock()
        active.name = "原始地址配置"
        active.provider_name = "阿里云 DashScope Compatible"
        active.base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
        active.api_key = "sk-db-key-1234567890"
        active.model = "Qwen3.6"
        active.timeout = 60
        active.max_tokens = 100000
        active.temperature = 0.2
        with mock.patch("app.services.llm_config_service.LLMConfigService.get_active_config", return_value=active):
            runtime = LLMConfigService.get_runtime_config()
        self.assertEqual(runtime["raw_base_url"], "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.assertEqual(runtime["base_url"], "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.assertEqual(runtime["request_url"], "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions")
        self.assertEqual(runtime["model"], "qwen3.6-plus")
        self.assertEqual(runtime["max_tokens"], MAX_LLM_MAX_TOKENS)

    def test_parse_chat_completion_response_uses_reasoning_fallback(self):
        response = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": '{"summary":"ok"}',
                    }
                }
            ]
        }
        self.assertEqual(self.client.parse_chat_completion_response(response), '{"summary":"ok"}')

    def test_send_chat_completion_request_retries_without_response_format(self):
        calls = []

        def fake_post(_url, headers=None, json=None, timeout=None):
            calls.append({"headers": headers, "json": dict(json), "timeout": timeout})
            if len(calls) == 1:
                return FakeResponse(
                    status_code=400,
                    text='{"error":{"message":"response_format json_object is not supported"}}',
                    json_data={"error": {"message": "response_format json_object is not supported"}},
                )
            return FakeResponse(
                status_code=200,
                text='{"choices":[{"message":{"content":"{\\"summary\\":\\"ok\\"}"}}]}',
                json_data={"choices": [{"message": {"content": '{"summary":"ok"}'}}]},
            )

        with mock.patch("app.services.llm_client.requests.post", side_effect=fake_post):
            result = self.client.send_chat_completion_request(
                "https://example.com/raw/chat/completions",
                headers=self.client._build_headers(),
                payload={
                    "model": DEFAULT_LLM_MODEL,
                    "messages": [{"role": "user", "content": "你好"}],
                    "max_tokens": 1000,
                    "stream": False,
                    "response_format": {"type": "json_object"},
                },
                timeout=30,
                request_mode="AI初步评审",
                timeout_retry_max_tokens=3000,
            )

        self.assertEqual(result["status_code"], 200)
        self.assertEqual(result["data"]["choices"][0]["message"]["content"], '{"summary":"ok"}')
        self.assertEqual(len(calls), 2)
        self.assertIn("response_format", calls[0]["json"])
        self.assertNotIn("response_format", calls[1]["json"])

    def test_send_chat_completion_request_retries_with_reduced_max_tokens_after_timeout(self):
        calls = []

        def fake_post(_url, headers=None, json=None, timeout=None):
            calls.append({"headers": headers, "json": dict(json), "timeout": timeout})
            if len(calls) == 1:
                raise requests.Timeout("read timeout")
            return FakeResponse(
                status_code=200,
                text='{"choices":[{"message":{"content":"{\\"summary\\":\\"ok\\"}"}}]}',
                json_data={"choices": [{"message": {"content": '{"summary":"ok"}'}}]},
            )

        with mock.patch("app.services.llm_client.requests.post", side_effect=fake_post):
            result = self.client.send_chat_completion_request(
                "https://example.com/raw/chat/completions",
                headers=self.client._build_headers(),
                payload={
                    "model": DEFAULT_LLM_MODEL,
                    "messages": [{"role": "user", "content": "你好"}],
                    "max_tokens": 6000,
                    "stream": False,
                    "response_format": {"type": "json_object"},
                },
                timeout=120,
                request_mode="AI初步评审",
                timeout_retry_max_tokens=3000,
            )

        self.assertEqual(result["status_code"], 200)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]["json"]["max_tokens"], 6000)
        self.assertEqual(calls[1]["json"]["max_tokens"], 3000)

    def test_send_streaming_chat_completion_request_returns_combined_delta_text(self):
        response = FakeResponse(
            status_code=200,
            text=(
                'data: {"choices":[{"delta":{"content":"{\\"summary\\":\\""}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"ok\\"}"}}]}\n\n'
                "data: [DONE]\n\n"
            ),
        )

        with mock.patch("app.services.llm_client.requests.post", return_value=response):
            generator = self.client.send_streaming_chat_completion_request(
                "https://example.com/raw/chat/completions",
                headers=self.client._build_headers(),
                payload={
                    "model": DEFAULT_LLM_MODEL,
                    "messages": [{"role": "user", "content": "你好"}],
                    "max_tokens": 1200,
                    "stream": True,
                    "response_format": {"type": "json_object"},
                },
                timeout=30,
                request_mode="AI初步评审",
                timeout_retry_max_tokens=1600,
            )
            chunks = list(generator)

        self.assertEqual("".join(chunks), '{"summary":"ok"}')

    def test_build_request_error_message_for_auth_failure(self):
        response = FakeResponse(
            status_code=401,
            text='{"error":{"code":"invalid_api_key","message":"Invalid access token"}}',
            json_data={"error": {"code": "invalid_api_key", "message": "Invalid access token"}},
        )
        error = HTTPError("401")
        error.response = response
        message = self.client._build_request_error_message(
            error,
            "https://example.com/raw/chat/completions",
        )
        self.assertIn("鉴权失败", message)
        self.assertIn("已过期", message)

    def test_build_request_error_message_for_model_not_found(self):
        self.client.model = "Qwen3.6"
        response = FakeResponse(
            status_code=404,
            text='{"error":{"message":"The model `Qwen3.6` does not exist or you do not have access to it.","type":"invalid_request_error","param":null,"code":"model_not_found"}}',
            json_data={
                "error": {
                    "code": "model_not_found",
                    "message": "The model `Qwen3.6` does not exist or you do not have access to it.",
                    "type": "invalid_request_error",
                    "param": None,
                }
            },
        )
        error = HTTPError("404")
        error.response = response
        message = self.client._build_request_error_message(
            error,
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        )
        self.assertIn("当前模型不可用", message)
        self.assertIn("qwen3.6-plus", message)

    def test_build_request_error_message_for_invalid_max_tokens(self):
        self.client.max_tokens = MAX_LLM_MAX_TOKENS
        response = FakeResponse(
            status_code=400,
            text='{"error":{"message":"<400> InternalError.Algo.InvalidParameter: Range of max_tokens should be [1, 65536]","type":"invalid_request_error","param":null,"code":"invalid_parameter_error"}}',
            json_data={
                "error": {
                    "code": "invalid_parameter_error",
                    "message": "<400> InternalError.Algo.InvalidParameter: Range of max_tokens should be [1, 65536]",
                    "type": "invalid_request_error",
                    "param": None,
                }
            },
        )
        error = HTTPError("400")
        error.response = response
        message = self.client._build_request_error_message(
            error,
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        )
        self.assertIn("max_tokens", message)
        self.assertIn(str(MAX_LLM_MAX_TOKENS), message)

    def test_refresh_api_key_after_auth_failure_uses_backup_key(self):
        auth_details = {
            "status_code": 401,
            "code": "invalid_api_key",
            "message": "Invalid access token",
            "type": "",
            "body_preview": "",
        }
        fake_list_result = mock.Mock()
        fake_list_result.all.return_value = [FakeConfig("数据库备用Key", "sk-backup-key-1234567890")]
        with mock.patch("app.services.llm_client.LLMConfigService.get_runtime_config", return_value={"api_key": self.client.api_key, "api_key_source": "database"}), mock.patch(
            "app.services.llm_client.LLMConfigService.list_configs",
            return_value=fake_list_result,
        ):
            refreshed = self.client._refresh_api_key_after_auth_failure(
                auth_details,
                request_url="https://example.com/raw/chat/completions",
            )
        self.assertTrue(refreshed)
        self.assertEqual(self.client.api_key, "sk-backup-key-1234567890")
        self.assertEqual(self.client.api_key_source, "database:数据库备用Key")


if __name__ == "__main__":
    unittest.main()
