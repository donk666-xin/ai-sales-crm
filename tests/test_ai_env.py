import configparser
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from services.ai_service import AIService


class AIEnvironmentTests(unittest.TestCase):
    def test_environment_key_overrides_ini_and_empty_value_falls_back(self):
        with tempfile.TemporaryDirectory() as directory:
            template = Path(__file__).resolve().parents[1] / "config" / "config.example.ini"
            config = configparser.ConfigParser(interpolation=None)
            config.read(template, encoding="utf-8")
            config["ai"]["api_key"] = "unit-test-ini"
            config_path = Path(directory) / "config.ini"
            with config_path.open("w", encoding="utf-8") as output:
                config.write(output)
            service = AIService(config_path)
            for setting, expected in (("unit-test-env", "unit-test-env"), ("", "unit-test-ini")):
                with self.subTest(setting=setting), patch.dict(os.environ, AI_CRM_API_KEY=setting):
                    request = service.prepare_request("What is the minimum order quantity?")
                    self.assertEqual(request.headers["Authorization"], f"Bearer {expected}")
                    self.assertNotIn(expected, repr(request))
