"""Keep packaged configuration editable and exclude developer API keys from builds."""

import os
from pathlib import Path
import sys


def application_data_directory() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    return root / "AI Sales CRM"


def resource_path(relative: str) -> Path:
    """Read-only bundled resources; never store persistent data in _MEIPASS."""
    root = Path(sys._MEIPASS) if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
    return root / "resources" / relative


def application_config_path() -> Path:
    if not getattr(sys, "frozen", False):
        destination = Path(__file__).resolve().parent / "config.ini"
        template = destination.with_name("config.example.ini")
    else:
        external = Path(sys.executable).resolve().parent / "config.ini"
        if external.is_file():
            return external
        destination = application_data_directory() / "config.ini"
        template = Path(sys._MEIPASS) / "config" / "config.example.ini"
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation preserves a configuration created by another instance.
        content = template.read_bytes()
        try:
            with destination.open("xb") as output:
                output.write(content)
        except FileExistsError:
            pass
    return destination
