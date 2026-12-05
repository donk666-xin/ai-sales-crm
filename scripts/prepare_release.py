"""Assemble a clean distributable without copying live configuration or databases."""
import configparser
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DOCS = ("使用说明.txt", "安装说明.txt", "更新日志.md")


def prepare_release(root=ROOT):
    target = root / "AI_CRM_release"
    # Validate all source artifacts before changing an existing release.
    for source in [root / "dist/AI_CRM.exe", *(root / "docs" / name for name in RELEASE_DOCS)]:
        if not source.is_file():
            raise FileNotFoundError(f"Missing release artifact: {source.name}")
    config = configparser.ConfigParser(interpolation=None)
    config.read(root / "config" / "config.example.ini", encoding="utf-8-sig")
    config.set("ai", "api_key", "")
    target.mkdir(exist_ok=True)
    destination = target / "config.ini"
    # Do not silently replace settings if the release was used locally.
    if destination.exists():
        current = configparser.ConfigParser(interpolation=None)
        current.read(destination, encoding="utf-8-sig")
        # Only migrate pristine templates. A personal provider configuration,
        # even with an empty key, must never be replaced by a release build.
        original_version = current.get("app", "version", fallback="")
        if current.has_option("app", "version") and original_version in {"0.6.0", "1.0.0", "1.0.1", "1.0.2"}:
            current.set("app", "version", config.get("app", "version"))
        previous = configparser.ConfigParser(interpolation=None)
        release_version = config.get("app", "version", fallback="")
        previous.read_string(f"""[app]
name = AI Sales CRM
version = {release_version}
[window]
width = 1100
height = 720
[database]
filename = ai_sales_crm.db
[ai]
api_key =
base_url = https://api.openai.com/v1
model = gpt-4o-mini
timeout_seconds = 45
response_format = json_schema
""")
        previous_version = original_version in {"0.6.0", "1.0.0"}
        if dict(current) != dict(config) and not (previous_version and dict(current) == dict(previous)):
            raise RuntimeError("Release config was modified. Move AI_CRM_release to a backup location before rebuilding.")
    shutil.copy2(root / "dist" / "AI_CRM.exe", target / "AI_CRM.exe")
    with destination.open("w", encoding="utf-8-sig") as output:
        config.write(output)
    for name in RELEASE_DOCS:
        shutil.copy2(root / "docs" / name, target / name)
    print("Release ready:", target)


if __name__ == "__main__":
    prepare_release()
