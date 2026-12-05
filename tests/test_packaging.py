import configparser
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from config.settings import application_config_path, application_data_directory, resource_path
from scripts.prepare_release import prepare_release, RELEASE_DOCS
from scripts.release import create_archive, FILES


class PackagingTests(unittest.TestCase):
    def fixture(self, root):
        for folder in ("dist", "config", "docs"):
            (root / folder).mkdir()
        (root / "dist/AI_CRM.exe").write_bytes(b"release fixture")
        (root / "config/config.example.ini").write_text("[app]\nversion=1.0.1\n[ai]\napi_key=\nmodel=test", encoding="utf-8")
        for name in RELEASE_DOCS:
            (root / "docs" / name).write_text("发布说明", encoding="utf-8")

    def test_old_pristine_template_updates_but_custom_settings_survive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); self.fixture(root); prepare_release(root)
            config = root / "AI_CRM_release/config.ini"
            config.write_text(config.read_text(encoding="utf-8-sig").replace("1.0.1", "0.6.0"), encoding="utf-8")
            prepare_release(root)
            self.assertIn("1.0.1", config.read_text(encoding="utf-8-sig"))
            customized = config.read_text(encoding="utf-8-sig").replace("model = test", "model = user-model")
            config.write_text(customized, encoding="utf-8")
            before = config.read_bytes()
            with self.assertRaises(RuntimeError): prepare_release(root)
            self.assertEqual(config.read_bytes(), before)

    def test_pristine_previous_provider_template_switches_to_deepseek(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); self.fixture(root)
            (root / "config/config.example.ini").write_bytes(
                (Path(__file__).resolve().parents[1] / "config/config.example.ini").read_bytes())
            prepare_release(root)
            target = root / "AI_CRM_release/config.ini"
            old = configparser.ConfigParser(interpolation=None)
            old.read(target, encoding="utf-8-sig")
            old.set("app", "version", "1.0.0")
            old.set("ai", "base_url", "https://api.openai.com/v1")
            old.set("ai", "model", "gpt-4o-mini")
            old.set("ai", "response_format", "json_schema")
            with target.open("w", encoding="utf-8-sig") as output: old.write(output)
            prepare_release(root)
            updated = configparser.ConfigParser(interpolation=None)
            updated.read(target, encoding="utf-8-sig")
            self.assertEqual(updated.get("ai", "model"), "deepseek-flash")
            self.assertEqual(updated.get("ai", "api_key"), "")
            customized = target.read_text(encoding="utf-8-sig").replace("model = deepseek-flash", "model = my-model")
            target.write_text(customized, encoding="utf-8")
            before = target.read_bytes()
            with self.assertRaises(RuntimeError): prepare_release(root)
            self.assertEqual(target.read_bytes(), before)

    def test_archive_allowlist_empty_key_and_roundtrip_checksums(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); self.fixture(root); prepare_release(root)
            folder = root / "AI_CRM_release"
            (folder / "系统测试报告.md").write_text("Test fixture, not a real release", encoding="utf-8")
            (folder / "customers.db").write_bytes(b"private data")
            with self.assertRaises(RuntimeError): create_archive(root)
            (folder / "customers.db").unlink()
            config = folder / "config.ini"; pristine = config.read_text(encoding="utf-8-sig")
            config.write_text(pristine.replace("api_key =", "api_key = private-key"), encoding="utf-8")
            with self.assertRaises(RuntimeError): create_archive(root)
            config.write_text(pristine, encoding="utf-8")
            archive = create_archive(root)
            with zipfile.ZipFile(archive) as bundle:
                self.assertEqual(set(bundle.namelist()), {f"AI_CRM_release/{name}" for name in (*FILES, "SHA256SUMS.txt")})
                for name in FILES:
                    self.assertEqual(bundle.read(f"AI_CRM_release/{name}"), (folder/name).read_bytes())
            self.assertIn(hashlib.sha256(archive.read_bytes()).hexdigest(), archive.with_suffix(".zip.sha256").read_text())

    def test_missing_document_does_not_replace_previous_exe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); self.fixture(root); prepare_release(root)
            original = (root / "AI_CRM_release/AI_CRM.exe").read_bytes()
            (root / "dist/AI_CRM.exe").write_bytes(b"new build")
            (root / "docs/安装说明.txt").unlink()
            with self.assertRaises(FileNotFoundError): prepare_release(root)
            self.assertEqual((root / "AI_CRM_release/AI_CRM.exe").read_bytes(), original)

    def test_external_config_precedes_legacy_and_ignores_cwd(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            external = root / "config.ini"
            external.write_text("[ai]\napi_key=external", encoding="utf-8")
            with patch("sys.frozen", True, create=True), patch("sys.executable", str(root / "AI_CRM.exe")), patch("sys._MEIPASS", str(root / "extracted"), create=True):
                self.assertTrue(application_config_path().samefile(external))
                self.assertEqual(resource_path("logo.png"), root / "extracted" / "resources" / "logo.png")

    def test_database_directory_independent_of_bundle(self):
        with patch.dict(os.environ, {"LOCALAPPDATA": "C:/Users/test/AppData/Local"}):
            self.assertEqual(application_data_directory(), Path("C:/Users/test/AppData/Local/AI Sales CRM"))
        self.assertEqual(resource_path(".gitkeep"), Path(__file__).resolve().parents[1] / "resources" / ".gitkeep")

    def test_release_strips_key_and_preserves_modified_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ("dist", "config", "docs"):
                (root / folder).mkdir()
            (root / "dist/AI_CRM.exe").write_bytes(b"test exe")
            (root / "config/config.example.ini").write_text("[ai]\napi_key=developer-secret\nmodel=test", encoding="utf-8")
            for name in RELEASE_DOCS:
                (root / "docs" / name).write_text("发布说明", encoding="utf-8")
            prepare_release(root)
            prepare_release(root)
            target = root / "AI_CRM_release"
            self.assertEqual({p.name for p in target.iterdir()}, {"AI_CRM.exe", "config.ini", *RELEASE_DOCS})
            config = target / "config.ini"
            self.assertNotIn("developer-secret", config.read_text(encoding="utf-8-sig"))
            config.write_text("[ai]\napi_key=user-key", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                prepare_release(root)
            self.assertIn("user-key", config.read_text(encoding="utf-8"))
