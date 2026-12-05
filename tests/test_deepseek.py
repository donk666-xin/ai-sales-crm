"""DeepSeek V4.1 Flash contract against a local fake endpoint only."""
import configparser
from pathlib import Path
import tempfile
import unittest
from ai_test_support import LocalAIEndpoint, response_body, RESULT, write_config
from services.ai_service import AIService


class DeepSeekTests(unittest.TestCase):
    def test_distribution_defaults_have_no_key_and_use_official_model(self):
        template = Path(__file__).resolve().parents[1] / "config/config.example.ini"
        config = configparser.ConfigParser(interpolation=None)
        config.read(template, encoding="utf-8-sig")
        self.assertEqual(config.get("ai", "api_key"), "")
        self.assertEqual(config.get("ai", "base_url"), "https://api.deepseek.com")
        self.assertEqual(config.get("ai", "model"), "deepseek-flash")
        self.assertEqual(config.get("ai", "response_format"), "json_object")

    def test_chat_completions_json_and_non_thinking_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            endpoint = LocalAIEndpoint()
            self.addCleanup(endpoint.close)
            path = Path(directory) / "config.ini"
            write_config(path, base_url=endpoint.base_url, model="deepseek-flash", response_format="json_object")
            endpoint.enqueue(body=response_body(RESULT))
            service = AIService(path)
            self.assertEqual(service.analyze("Customer requests wholesale prices for 500 bags."), RESULT)
            request_path, headers, body = endpoint.requests.get_nowait()
            self.assertEqual(request_path, "/v1/chat/completions")
            self.assertEqual(body["model"], "deepseek-flash")
            self.assertEqual(body["response_format"], {"type": "json_object"})
            self.assertEqual(body["thinking"], {"type": "disabled"})
            self.assertFalse(body["stream"])
