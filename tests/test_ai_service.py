import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from ai_test_support import LocalAIEndpoint, RESULT, response_body, write_config
from config.settings import application_config_path
from domain.ai_analysis import AIError, MAX_CHAT_CHARACTERS, MAX_RESPONSE_BYTES, validate_result
from services.ai_service import AIService


class AIServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "config.ini"
        write_config(self.path)
        self.service = AIService(self.path)

    def test_config_key_and_exact_request_contract(self):
        request = self.service.prepare_request("客户：预算 5000 USD，采购 500 件。")
        self.assertEqual(request.url, "https://api.openai.com/v1/chat/completions")
        self.assertEqual(request.headers["Authorization"], "Bearer test-only%key")
        payload = json.loads(request.body)
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["messages"][1]["content"], "客户：预算 5000 USD，采购 500 件。")
        self.assertEqual(payload["response_format"]["json_schema"]["schema"]["required"], list(RESULT))
        self.assertNotIn("test-only", repr(request))

    def test_configuration_reloaded_and_json_object_mode(self):
        write_config(self.path, api_key="new-key", response_format="json_object")
        request = self.service.prepare_request("chat")
        self.assertEqual(request.headers["Authorization"], "Bearer new-key")
        self.assertEqual(json.loads(request.body)["response_format"], {"type": "json_object"})

    def test_missing_key_malformed_config_and_missing_file(self):
        write_config(self.path, api_key="")
        with self.assertRaisesRegex(AIError, "API KEY"):
            self.service.prepare_request("chat")
        self.path.write_text("malformed PRIVATE-KEY", encoding="utf-8")
        with self.assertRaises(AIError) as error:
            self.service.prepare_request("chat")
        self.assertNotIn("PRIVATE-KEY", str(error.exception))
        self.path.unlink()
        with self.assertRaises(AIError):
            self.service.prepare_request("chat")

    def test_empty_and_oversized_input_rejected(self):
        for chat in ("", " \n", "x" * (MAX_CHAT_CHARACTERS + 1)):
            with self.assertRaises(AIError):
                self.service.prepare_request(chat)

    def test_invalid_endpoint_timeout_and_model(self):
        for options in (
            {"base_url": "http://example.com/v1"}, {"base_url": "https://user:secret@example.com/v1"},
            {"base_url": "https://example.com/v1?api_key=secret"}, {"base_url": "https://example.com:bad"},
            {"timeout_seconds": "NaN"}, {"timeout_seconds": "0"}, {"timeout_seconds": "121"},
            {"model": ""}, {"response_format": "unknown"}, {"api_key": "secret with spaces"},
        ):
            write_config(self.path, **options)
            with self.subTest(options=options), self.assertRaises(AIError):
                self.service.prepare_request("chat")

    def test_valid_response_and_all_customer_types(self):
        for kind in ("B端批发", "C端零售", "无效客户"):
            result = {**RESULT, "客户类型": kind}
            self.assertEqual(self.service.parse_response(200, response_body(result)), result)

    def test_malformed_result_and_duplicate_fields(self):
        for content in (
            "not JSON", "```json\n{}\n```", "[]", "{}",
            json.dumps({**RESULT, "客户类型": "未知"}), json.dumps({**RESULT, "预计金额": 5000}),
            json.dumps({**RESULT, "额外字段": "x"}), json.dumps({**RESULT, "采购意向": " "}),
            '{"客户类型":"B端批发","客户类型":"C端零售","采购意向":"高","预计金额":"未知","下一步动作":"询问"}',
        ):
            with self.subTest(content=content), self.assertRaises(AIError):
                validate_result(content)

    def test_truncated_refused_oversized_and_invalid_envelopes(self):
        for body in (
            b"not-json", b"{}", b'{"choices":[]}', b"x" * (MAX_RESPONSE_BYTES + 1),
            response_body(finish_reason="length"), response_body(refusal="refused"),
            response_body(finish_reason="content_filter"),
        ):
            with self.assertRaises(AIError):
                self.service.parse_response(200, body)

    def test_http_errors_do_not_echo_provider_secrets(self):
        for status in (301, 400, 401, 403, 404, 429, 500, 503):
            with self.assertRaises(AIError) as error:
                self.service.parse_response(status, b"PRIVATE-KEY private chat")
            self.assertNotIn("PRIVATE", str(error.exception))

    def test_sync_real_local_http_and_no_redirect(self):
        endpoint = LocalAIEndpoint()
        self.addCleanup(endpoint.close)
        write_config(self.path, base_url=endpoint.base_url)
        endpoint.enqueue()
        self.assertEqual(self.service.analyze("test chat"), RESULT)
        path, headers, payload = endpoint.requests.get(timeout=1)
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer test-only%key")
        self.assertEqual(payload["messages"][1]["content"], "test chat")
        endpoint.enqueue(302, headers={"Location": endpoint.base_url + "/other"})
        with self.assertRaisesRegex(AIError, "重定向"):
            self.service.analyze("test chat")

    def test_network_timeout_and_connection_errors(self):
        for error, expected in ((TimeoutError(), "超时"), (URLError("secret-key"), "无法连接")):
            with patch("services.ai_service.build_opener") as opener:
                opener.return_value.open.side_effect = error
                with self.assertRaisesRegex(AIError, expected) as raised:
                    self.service.analyze("chat")
                self.assertNotIn("secret-key", str(raised.exception))

    def test_packaged_config_uses_template_and_preserves_user_key(self):
        root = Path(self.temp.name)
        bundle = root / "bundle"
        (bundle / "config").mkdir(parents=True)
        write_config(bundle / "config" / "config.example.ini", api_key="")
        with patch("config.settings.sys.frozen", True, create=True), patch("config.settings.sys._MEIPASS", str(bundle), create=True), patch.dict("os.environ", {"LOCALAPPDATA": str(root / "local")}):
            path = application_config_path()
            self.assertEqual(path, root / "local" / "AI Sales CRM" / "config.ini")
            write_config(path, api_key="saved-user-key")
            self.assertEqual(application_config_path(), path)
            self.assertEqual(AIService(path).prepare_request("chat").headers["Authorization"], "Bearer saved-user-key")
